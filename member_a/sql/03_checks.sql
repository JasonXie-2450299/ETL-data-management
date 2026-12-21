-- Expected 0 for every statement. These also run in qa.py.
SELECT COUNT(*) AS invalid_release FROM dim_movie WHERE release_date IS NOT NULL OR date_precision<>'year' OR release_year>2012;
SELECT COUNT(*) AS orphaned_edition FROM dim_edition e LEFT JOIN dim_movie m ON e.work_id=m.work_id WHERE m.work_id IS NULL;
SELECT COUNT(*) AS missing_page FROM dim_edition e LEFT JOIN product_page p ON e.asin=p.asin AND e.work_id=p.work_id WHERE p.asin IS NULL OR p.fetch_status<>'success' OR p.http_status<>200 OR length(p.content_sha256)<>64;
SELECT COUNT(*) AS bad_credit FROM work_credit c LEFT JOIN dim_person p ON p.identity_key=c.identity_key LEFT JOIN dim_movie m ON m.work_id=c.work_id WHERE p.identity_key IS NULL OR m.work_id IS NULL;
SELECT COUNT(*) AS invalid_fact FROM fact_review r LEFT JOIN dim_edition e ON e.asin=r.asin AND e.work_id=r.work_id LEFT JOIN dim_day d ON d.day_id=r.day_id WHERE e.asin IS NULL OR d.day_id IS NULL OR r.score NOT BETWEEN 1 AND 5 OR r.helpful_votes>r.total_votes OR r.helpful_votes<0 OR (r.total_votes=0 AND r.helpfulness_ratio IS NOT NULL) OR (r.total_votes>0 AND abs(r.helpfulness_ratio-1.0*r.helpful_votes/r.total_votes)>0.000001);
SELECT COUNT(*) AS missing_body FROM fact_review r LEFT JOIN review_text t ON r.record_number=t.record_number WHERE t.record_number IS NULL;
SELECT COUNT(*) AS wrong_movie_rating FROM dim_movie m LEFT JOIN (SELECT work_id,COUNT(*) cnt,AVG(score) rating FROM fact_review GROUP BY work_id) r ON r.work_id=m.work_id WHERE COALESCE(r.cnt,0)<>m.review_count OR ABS(m.avg_score-r.rating)>0.00000051;
SELECT COUNT(*) AS wrong_product_count FROM dim_movie m JOIN (SELECT work_id,count(*) cnt FROM dim_edition GROUP BY work_id) e ON e.work_id=m.work_id WHERE e.cnt<>m.product_count;
SELECT COUNT(*) AS wrong_edition_rating FROM dim_edition e LEFT JOIN (SELECT asin,COUNT(*) cnt,AVG(score) rating FROM fact_review GROUP BY asin) r ON r.asin=e.asin WHERE COALESCE(r.cnt,0)<>e.dedup_valid_count OR ABS(e.dedup_avg_score-r.rating)>0.000001;
SELECT COUNT(*) AS hp_conflict FROM hp_work h LEFT JOIN (SELECT work_id,COUNT(DISTINCT asin) n,COUNT(DISTINCT edition_id) v,SUM(snapshot_verified) checked_html FROM hp_evidence WHERE category='movie' GROUP BY work_id) a ON a.work_id=h.work_id WHERE a.n IS NULL OR a.n<>h.page_count OR a.v<>h.version_count OR a.checked_html<>h.verified_snapshots;
SELECT COUNT(*) AS audit_count_error FROM scope_audit WHERE category='movie' AND (dedup_reviews<>(SELECT COUNT(*) FROM fact_review) OR product_count<>(SELECT COUNT(*) FROM dim_edition));
SELECT COUNT(*) AS invalid_review_utc FROM fact_review WHERE substr(review_time_utc,1,10)<>substr(CAST(day_id AS VARCHAR(10)),1,4)||'-'||substr(CAST(day_id AS VARCHAR(10)),5,2)||'-'||substr(CAST(day_id AS VARCHAR(10)),7,2);

