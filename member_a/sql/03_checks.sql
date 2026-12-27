-- Expected 0 for every statement. These also run in qa.py.
SELECT COUNT(*) AS invalid_release FROM dim_movie WHERE release_year>2012 OR NOT (
    (date_precision='year' AND release_date IS NULL) OR
    ((SELECT version_id FROM dw_release)='movies-v3' AND date_precision='day' AND release_date IS NOT NULL
     AND length(CAST(release_date AS VARCHAR(32)))=10 AND release_type IS NOT NULL));
SELECT COUNT(*) AS starring_without_actor FROM work_credit s WHERE s.credit_role='starring'
 AND NOT EXISTS (SELECT 1 FROM work_credit c WHERE s.work_id=c.work_id AND s.identity_key=c.identity_key AND c.credit_role='actor');
SELECT COUNT(*) AS orphaned_edition FROM dim_edition e LEFT JOIN dim_movie m ON e.work_id=m.work_id WHERE m.work_id IS NULL;
SELECT COUNT(*) AS missing_page
FROM dim_edition e LEFT JOIN product_page p ON e.asin=p.asin AND e.work_id=p.work_id
WHERE p.asin IS NULL OR p.fetch_status IS NULL OR p.fetch_status<>'success'
   OR p.http_status IS NULL OR p.http_status<>200
   OR p.content_sha256 IS NULL OR length(p.content_sha256)<>64
   OR e.source_sha256 IS NULL OR e.source_sha256<>p.content_sha256;
SELECT COUNT(*) AS bad_credit FROM work_credit c LEFT JOIN dim_person p ON p.identity_key=c.identity_key LEFT JOIN dim_movie m ON m.work_id=c.work_id WHERE p.identity_key IS NULL OR m.work_id IS NULL;
SELECT COUNT(*) AS invalid_fact FROM fact_review r LEFT JOIN dim_edition e ON e.asin=r.asin AND e.work_id=r.work_id LEFT JOIN dim_day d ON d.day_id=r.day_id WHERE e.asin IS NULL OR d.day_id IS NULL OR r.score NOT BETWEEN 1 AND 5 OR r.helpful_votes>r.total_votes OR r.helpful_votes<0 OR (r.total_votes=0 AND r.helpfulness_ratio IS NOT NULL) OR (r.total_votes>0 AND abs(r.helpfulness_ratio-1.0*r.helpful_votes/r.total_votes)>0.000001);
SELECT COUNT(*) AS missing_body FROM fact_review r LEFT JOIN review_text t ON r.record_number=t.record_number WHERE t.record_number IS NULL;
SELECT COUNT(*) AS wrong_movie_rating
FROM dim_movie m LEFT JOIN (SELECT work_id,COUNT(*) cnt,AVG(score) rating FROM fact_review GROUP BY work_id) r ON r.work_id=m.work_id
WHERE COALESCE(r.cnt,0)<>m.review_count
   OR (r.rating IS NULL AND m.avg_score IS NOT NULL) OR (r.rating IS NOT NULL AND m.avg_score IS NULL)
   OR ABS(m.avg_score-r.rating)>0.00000051;
SELECT COUNT(*) AS wrong_product_count
FROM dim_movie m LEFT JOIN (SELECT work_id,COUNT(*) cnt FROM dim_edition GROUP BY work_id) e ON e.work_id=m.work_id
WHERE COALESCE(e.cnt,0)<>m.product_count;
SELECT COUNT(*) AS wrong_edition_rating
FROM dim_edition e LEFT JOIN (SELECT asin,COUNT(*) cnt,AVG(score) rating FROM fact_review GROUP BY asin) r ON r.asin=e.asin
WHERE COALESCE(r.cnt,0)<>e.dedup_valid_count
   OR (r.rating IS NULL AND e.dedup_avg_score IS NOT NULL) OR (r.rating IS NOT NULL AND e.dedup_avg_score IS NULL)
   OR ABS(e.dedup_avg_score-r.rating)>0.000001;
SELECT COUNT(*) AS hp_conflict FROM hp_work h LEFT JOIN (
    SELECT work_id, COUNT(DISTINCT asin) n, COUNT(DISTINCT edition_id) v,
           COUNT(DISTINCT CASE WHEN fetch_status='success' AND http_status=200 THEN asin END) successes,
           COUNT(DISTINCT CASE WHEN length(trim(source_snapshot))>0 THEN asin END) refs,
           COUNT(DISTINCT CASE WHEN snapshot_verified=1 THEN asin END) checked_html
    FROM hp_evidence WHERE category='movie' GROUP BY work_id
) a ON a.work_id=h.work_id
WHERE a.n IS NULL OR a.n<>h.page_count OR a.v<>h.version_count OR a.checked_html<>h.verified_snapshots
   OR a.successes<>h.success_count OR a.refs<>h.snapshot_refs;
-- qa.py also checks every category's five totals against the frozen manifest.
SELECT CASE WHEN COUNT(*)=6
    AND COUNT(DISTINCT CASE WHEN category IN ('movie','tv','non_movie','collection','other','pending') THEN category END)=6
    -- Q11 always counts ASIN observations. qa.check_scope reconciles v2's exact delta with its sealed manifest.
    AND (MAX(CASE WHEN category='movie' THEN dedup_reviews END)=(SELECT COUNT(*) FROM fact_review)
         OR ((SELECT version_id FROM dw_release) IN ('movies-v2','movies-v3')
             AND MAX(CASE WHEN category='movie' THEN dedup_reviews END)>(SELECT COUNT(*) FROM fact_review)))
    AND MAX(CASE WHEN category='movie' THEN product_count END)=(SELECT COUNT(*) FROM dim_edition)
    THEN 0 ELSE 1 END AS audit_count_error FROM scope_audit;
-- openGauss division may retain fractions. Apply FLOOR explicitly at each boundary.
-- March starts the adjusted year. 719469 is the ordinal of 1970-01-01 in that calendar.
WITH calendar AS (
    SELECT day_id, CAST(day_id AS VARCHAR(10)) AS ymd,
           calendar_year - CASE WHEN month_no<=2 THEN 1 ELSE 0 END AS y,
           (month_no+9)%12 AS m
    FROM dim_day
), utc_days AS (
    SELECT day_id, 365*y + FLOOR(y/4) - FLOOR(y/100) + FLOOR(y/400)
           + FLOOR((153*m+2)/5) + day_id%100 - 719469 AS epoch_day,
           substr(ymd,1,4)||'-'||substr(ymd,5,2)||'-'||substr(ymd,7,2) AS date_text
    FROM calendar
)
SELECT COUNT(*) AS invalid_review_utc
FROM fact_review r LEFT JOIN utc_days d ON r.day_id=d.day_id
WHERE d.day_id IS NULL OR FLOOR(r.time_unix/86400)<>d.epoch_day
   OR r.review_time_utc<>d.date_text||'T'||
      substr(CAST(100+CAST(FLOOR(r.time_unix/3600) AS BIGINT)%24 AS VARCHAR(3)),2,2)||':'||
      substr(CAST(100+CAST(FLOOR(r.time_unix/60) AS BIGINT)%60 AS VARCHAR(3)),2,2)||':'||
      substr(CAST(100+r.time_unix%60 AS VARCHAR(3)),2,2)||'Z';

