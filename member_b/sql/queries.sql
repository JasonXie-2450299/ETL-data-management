-- Q01 上映年份统计
-- args = [2000, 2012]
SELECT release_year,movie_count,product_count,review_count FROM ads_release_year WHERE release_year BETWEEN ? AND ? ORDER BY release_year;

-- Q02 评论时间分布
-- args = [2010]
SELECT month(review_date) AS period_no, sum(n) AS review_count, round(sum(score*n)/sum(n),3) AS avg_score FROM dws_score_day WHERE review_year=? GROUP BY 1 ORDER BY 1;

-- Q03 片名与版本
-- args = ["%Harry Potter%", "%Harry Potter%", 20]
SELECT m.title,m.release_year,COUNT(*) AS version_count,m.review_count,m.work_id FROM dim_movie m
JOIN dim_edition e ON m.work_id=e.work_id
WHERE lower(m.title) LIKE lower(?) ESCAPE '!' OR lower(m.original_title) LIKE lower(?) ESCAPE '!'
GROUP BY m.work_id,m.title,m.release_year,m.review_count ORDER BY m.release_year,m.work_id LIMIT ?;

-- Q04 导演作品数
-- args = ["%Steven Spielberg%", 20]
SELECT p.canonical_name,COUNT(*) AS movie_count,MIN(m.release_year) AS first_year,MAX(m.release_year) AS last_year,p.identity_key
FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key JOIN dim_movie m ON m.work_id=c.work_id
WHERE c.credit_role='director' AND lower(p.canonical_name) LIKE lower(?) ESCAPE '!'
GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT ?;

-- Q05 演员参演作品
-- args = ["%Tom Hanks%", 20]
SELECT p.canonical_name,COUNT(DISTINCT c.work_id) AS movie_count,
 NULLIF(COUNT(DISTINCT CASE WHEN c.credit_role='starring' THEN c.work_id END),0) AS starring_count,p.identity_key
 FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key
 WHERE c.credit_role IN ('actor','starring') AND lower(p.canonical_name) LIKE lower(?) ESCAPE '!'
 GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT ?;

-- Q06 电影类型统计
-- args = ["*", "*", 1914, 2012]
SELECT g.genre,COUNT(*) AS movie_count,SUM(m.review_count) AS review_count FROM movie_genre g JOIN dim_movie m ON m.work_id=g.work_id
 WHERE (?='*' OR g.genre=?) AND m.release_year BETWEEN ? AND ? GROUP BY g.genre ORDER BY movie_count DESC,g.genre;

-- Q07 评分分布
-- args = [2011]
SELECT score, sum(n) AS review_count FROM dws_score_day WHERE review_year=? GROUP BY 1 ORDER BY 1;

-- Q08 高分电影
-- args = [4.0, 100, 20]
SELECT title,release_year,avg_score,review_count,work_id FROM dim_movie
 WHERE avg_score>=? AND review_count>=? ORDER BY avg_score DESC,review_count DESC,work_id LIMIT ?;

-- Q09 演员合作排行
-- args = [2, 20]
SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,x.movie_count,x.id_a,x.id_b FROM
 (SELECT a.identity_key AS id_a,b.identity_key AS id_b,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<b.identity_key
 WHERE a.credit_role='actor' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=?) x
 JOIN dim_person p ON x.id_a=p.identity_key JOIN dim_person q ON x.id_b=q.identity_key
 ORDER BY x.movie_count DESC,x.id_a,x.id_b LIMIT ?;

-- Q10 组合筛选
-- args = [1990, 2012, "%%", "%%", "Drama", 20]
SELECT m.title,m.release_year,m.avg_score,m.review_count,m.work_id FROM dim_movie m
 WHERE m.release_year BETWEEN ? AND ? AND (lower(m.title) LIKE lower(?) ESCAPE '!' OR lower(m.original_title) LIKE lower(?) ESCAPE '!')
 AND m.work_id IN (SELECT g.work_id FROM movie_genre g WHERE g.genre=?)
 ORDER BY m.review_count DESC,m.work_id LIMIT ?;

-- Q11 筛选与排除审计
-- args = []
SELECT CASE category WHEN 'movie' THEN '电影' WHEN 'tv' THEN '电视作品' WHEN 'collection' THEN '合集'
 WHEN 'non_movie' THEN '明确非电影' WHEN 'other' THEN '其他' ELSE '待确认' END AS category,
 product_count,raw_reviews,valid_reviews,dedup_reviews,quarantine_reviews FROM scope_audit ORDER BY product_count DESC, scope_audit.category ASC;

-- Q12 哈利波特溯源
-- args = []
SELECT work_id,title,release_year,version_count,page_count,success_count,snapshot_refs,verified_snapshots,review_count FROM hp_work ORDER BY release_year,work_id;

-- Q13 导演与演员合作
-- args = [2, 20]
SELECT p.canonical_name AS director,q.canonical_name AS actor,x.movie_count,x.director_id,x.actor_id FROM
 (SELECT a.identity_key AS director_id,b.identity_key AS actor_id,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<>b.identity_key
 WHERE a.credit_role='director' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=?) x
 JOIN dim_person p ON x.director_id=p.identity_key JOIN dim_person q ON x.actor_id=q.identity_key
 ORDER BY x.movie_count DESC,x.director_id,x.actor_id LIMIT ?;

-- Q14 类型内演员组合
-- args = ["2", "Action", "2", 20]
SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,s.canonical_name AS actor_c,x.movie_count,x.attention,x.id_a,x.id_b,x.id_c
 FROM (SELECT a.identity_key AS id_a,b.identity_key AS id_b,c.identity_key AS id_c,COUNT(*) AS movie_count,SUM(m.review_count) AS attention
 FROM movie_genre g JOIN dim_movie m ON g.work_id=m.work_id JOIN work_credit a ON a.work_id=m.work_id AND a.credit_role='actor'
 JOIN work_credit b ON b.work_id=a.work_id AND b.credit_role='actor' AND b.identity_key>a.identity_key
 LEFT JOIN work_credit c ON c.work_id=a.work_id AND c.credit_role='actor' AND c.identity_key>b.identity_key AND ?='3'
 WHERE g.genre=? AND (?='2' OR c.identity_key IS NOT NULL) GROUP BY a.identity_key,b.identity_key,c.identity_key) x
 JOIN dim_person p ON p.identity_key=x.id_a JOIN dim_person q ON q.identity_key=x.id_b LEFT JOIN dim_person s ON s.identity_key=x.id_c
 ORDER BY x.attention DESC,x.movie_count DESC,x.id_a,x.id_b,x.id_c LIMIT ?;

-- Q15 正面评价电影
-- args = [1, 20]
SELECT m.work_id,m.title,COUNT(*) AS positive_reviews
 FROM fact_review r JOIN review_sentiment s ON s.logical_review_id=r.logical_review_id
 JOIN dim_movie m ON m.work_id=r.work_id
 WHERE s.label='positive' AND s.method_version='en-body-count-v1'
 GROUP BY m.work_id,m.title HAVING COUNT(*)>=?
 ORDER BY positive_reviews DESC,m.work_id ASC LIMIT ?;

-- Q16 上映日期分布
-- args = [2001]
SELECT month(release_date) AS period_no, count(*) AS movie_count FROM dim_movie WHERE precision='day' AND year(release_date)=? GROUP BY 1 ORDER BY 1;
