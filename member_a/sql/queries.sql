-- Q01 上映年份统计
SELECT release_year,COUNT(*) AS movie_count,SUM(product_count) AS product_count,SUM(review_count) AS review_count
FROM dim_movie WHERE release_year BETWEEN :start_year AND :end_year GROUP BY release_year ORDER BY release_year;

-- Q02 评论时间分布
SELECT CASE CAST(:grain AS VARCHAR(12)) WHEN 'month' THEN d.month_no WHEN 'quarter' THEN d.quarter_no ELSE d.iso_weekday END AS period_no,
 COUNT(*) AS review_count,ROUND(CAST(AVG(r.score) AS NUMERIC),3) AS avg_score
FROM fact_review r JOIN dim_day d ON d.day_id=r.day_id WHERE d.calendar_year=:year GROUP BY 1 ORDER BY 1;

-- Q03 片名与版本
SELECT m.title,m.release_year,COUNT(*) AS version_count,m.review_count,m.work_id FROM dim_movie m
JOIN dim_edition e ON m.work_id=e.work_id
WHERE lower(m.title) LIKE lower(:title) ESCAPE '!' OR lower(m.original_title) LIKE lower(:title) ESCAPE '!'
GROUP BY m.work_id,m.title,m.release_year,m.review_count ORDER BY m.release_year,m.work_id LIMIT :limit;

-- Q04 导演作品数
SELECT p.canonical_name,COUNT(*) AS movie_count,MIN(m.release_year) AS first_year,MAX(m.release_year) AS last_year,p.identity_key
FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key JOIN dim_movie m ON m.work_id=c.work_id
WHERE c.credit_role='director' AND lower(p.canonical_name) LIKE lower(:director) ESCAPE '!'
GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT :limit;

-- Q05 演员参演作品
SELECT p.canonical_name,COUNT(DISTINCT c.work_id) AS movie_count,
 NULLIF(COUNT(DISTINCT CASE WHEN c.credit_role='starring' THEN c.work_id END),0) AS starring_count,p.identity_key
 FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key
 WHERE c.credit_role IN ('actor','starring') AND lower(p.canonical_name) LIKE lower(:actor) ESCAPE '!'
 GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT :limit;

-- Q06 电影类型统计
SELECT g.genre,COUNT(*) AS movie_count,SUM(m.review_count) AS review_count FROM movie_genre g JOIN dim_movie m ON m.work_id=g.work_id
 WHERE (:genre='*' OR g.genre=:genre) AND m.release_year BETWEEN :start_year AND :end_year GROUP BY g.genre ORDER BY movie_count DESC,g.genre;

-- Q07 评分分布
SELECT score,COUNT(*) AS review_count FROM fact_review WHERE day_id BETWEEN :day_min AND :day_max GROUP BY score ORDER BY score;

-- Q08 高分电影
SELECT title,release_year,avg_score,review_count,work_id FROM dim_movie
 WHERE avg_score>=:min_score AND review_count>=:min_reviews ORDER BY avg_score DESC,review_count DESC,work_id LIMIT :limit;

-- Q09 演员合作排行
SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,x.movie_count,x.id_a,x.id_b FROM
 (SELECT a.identity_key AS id_a,b.identity_key AS id_b,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<b.identity_key
 WHERE a.credit_role='actor' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=:min_films) x
 JOIN dim_person p ON x.id_a=p.identity_key JOIN dim_person q ON x.id_b=q.identity_key
 ORDER BY x.movie_count DESC,x.id_a,x.id_b LIMIT :limit;

-- Q10 组合筛选
SELECT m.title,m.release_year,m.avg_score,m.review_count,m.work_id FROM dim_movie m
 WHERE m.release_year BETWEEN :start_year AND :end_year AND (lower(m.title) LIKE lower(:title) ESCAPE '!' OR lower(m.original_title) LIKE lower(:title) ESCAPE '!')
 AND (:genre='*' OR m.work_id IN (SELECT g.work_id FROM movie_genre g WHERE g.genre=:genre))
 AND (:actor='%%' OR m.work_id IN (SELECT c.work_id FROM work_credit c JOIN dim_person p ON p.identity_key=c.identity_key WHERE c.credit_role='actor' AND lower(p.canonical_name) LIKE lower(:actor) ESCAPE '!'))
 AND (:director='%%' OR m.work_id IN (SELECT c.work_id FROM work_credit c JOIN dim_person p ON p.identity_key=c.identity_key WHERE c.credit_role='director' AND lower(p.canonical_name) LIKE lower(:director) ESCAPE '!'))
 ORDER BY m.review_count DESC,m.work_id LIMIT :limit;

-- Q11 筛选与排除审计
SELECT CASE category WHEN 'movie' THEN '电影' WHEN 'tv' THEN '电视作品' WHEN 'collection' THEN '合集'
 WHEN 'non_movie' THEN '明确非电影' WHEN 'other' THEN '其他' ELSE '待确认' END AS category,
 product_count,raw_reviews,valid_reviews,dedup_reviews,quarantine_reviews FROM scope_audit ORDER BY product_count DESC, scope_audit.category ASC;

-- Q12 哈利波特溯源
SELECT work_id,title,release_year,version_count,page_count,success_count,snapshot_refs,verified_snapshots,review_count FROM hp_work ORDER BY release_year,work_id;

-- Q13 导演与演员合作
SELECT p.canonical_name AS director,q.canonical_name AS actor,x.movie_count,x.director_id,x.actor_id FROM
 (SELECT a.identity_key AS director_id,b.identity_key AS actor_id,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<>b.identity_key
 WHERE a.credit_role='director' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=:min_films) x
 JOIN dim_person p ON x.director_id=p.identity_key JOIN dim_person q ON x.actor_id=q.identity_key
 ORDER BY x.movie_count DESC,x.director_id,x.actor_id LIMIT :limit;

-- Q14 类型内演员组合
SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,s.canonical_name AS actor_c,x.movie_count,x.attention,x.id_a,x.id_b,x.id_c
 FROM (SELECT a.identity_key AS id_a,b.identity_key AS id_b,c.identity_key AS id_c,COUNT(*) AS movie_count,SUM(m.review_count) AS attention
 FROM movie_genre g JOIN dim_movie m ON g.work_id=m.work_id JOIN work_credit a ON a.work_id=m.work_id AND a.credit_role='actor'
 JOIN work_credit b ON b.work_id=a.work_id AND b.credit_role='actor' AND b.identity_key>a.identity_key
 LEFT JOIN work_credit c ON c.work_id=a.work_id AND c.credit_role='actor' AND c.identity_key>b.identity_key AND :size='3'
 WHERE g.genre=:genre AND (:size='2' OR c.identity_key IS NOT NULL) GROUP BY a.identity_key,b.identity_key,c.identity_key) x
 JOIN dim_person p ON p.identity_key=x.id_a JOIN dim_person q ON q.identity_key=x.id_b LEFT JOIN dim_person s ON s.identity_key=x.id_c
 ORDER BY x.attention DESC,x.movie_count DESC,x.id_a,x.id_b,x.id_c LIMIT :limit;

-- Q15 正面评价电影
SELECT m.work_id,m.title,COUNT(*) AS positive_reviews
 FROM fact_review r JOIN review_sentiment s ON s.logical_review_id=r.logical_review_id
 JOIN dim_movie m ON m.work_id=r.work_id
 WHERE s.label='positive' AND s.method_version='en-body-count-v1'
 GROUP BY m.work_id,m.title HAVING COUNT(*)>=:min_positive
 ORDER BY positive_reviews DESC,m.work_id ASC LIMIT :limit;

-- Q16 上映日期分布
WITH parts AS (
 SELECT CAST(substr(CAST(release_date AS VARCHAR(32)),1,4) AS INTEGER) AS yy,
        CAST(substr(CAST(release_date AS VARCHAR(32)),6,2) AS INTEGER) AS mm,
        CAST(substr(CAST(release_date AS VARCHAR(32)),9,2) AS INTEGER) AS dd
 FROM dim_movie WHERE release_date IS NOT NULL
), calendar AS (
 SELECT mm,dd,yy-CASE WHEN mm<3 THEN 1 ELSE 0 END AS y,
        mm+CASE WHEN mm<3 THEN 12 ELSE 0 END AS m
 FROM parts WHERE yy=:year
)
SELECT CASE CAST(:grain AS VARCHAR(12)) WHEN 'month' THEN mm
 WHEN 'quarter' THEN CAST(FLOOR((mm-1)/3.0) AS INTEGER)+1
 ELSE 1+CAST(dd+FLOOR(13*(m+1)/5.0)+y+FLOOR(y/4.0)-FLOOR(y/100.0)+FLOOR(y/400.0)+5 AS INTEGER)%7 END AS period_no,
 COUNT(*) AS movie_count FROM calendar GROUP BY 1 ORDER BY 1;
