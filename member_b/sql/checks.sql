-- Every statement must return zero violations.
SELECT count(*) AS bad_review FROM fact_review
WHERE logical_review_id IS NULL OR trim(logical_review_id)='' OR source_review_id IS NULL
 OR record_number IS NULL OR record_number<=0 OR source_review_id NOT LIKE concat('%:',string(record_number))
 OR score IS NULL OR score NOT BETWEEN 1 AND 5
 OR helpful_votes IS NULL OR total_votes IS NULL OR helpful_votes<0 OR helpful_votes>total_votes
 OR (total_votes=0 AND helpfulness_ratio IS NOT NULL)
 OR (total_votes>0 AND (helpfulness_ratio IS NULL OR abs(helpfulness_ratio-helpful_votes/total_votes)>1e-12))
 OR review_ts IS NULL OR time_unix IS NULL OR review_ts<>timestamp_seconds(time_unix)
 OR review_year NOT BETWEEN 1997 AND 2012 OR text IS NULL OR summary IS NULL;

SELECT count(*)-count(DISTINCT logical_review_id) AS duplicate_logical,
       count(*)-count(DISTINCT source_review_id) AS duplicate_source,
       count(*)-count(DISTINCT record_number) AS duplicate_record FROM fact_review;

SELECT count(*) orphan_review FROM fact_review LEFT ANTI JOIN dim_edition
 USING(work_id,asin,edition_id,movie_id);

SELECT count(*) bad_movie_rollup FROM dim_movie m FULL JOIN
 (SELECT work_id,count(*) n,avg(cast(score AS decimal(16,10))) a FROM fact_review GROUP BY work_id) r ON r.work_id=m.work_id
WHERE m.work_id IS NULL OR m.review_count<>coalesce(r.n,0) OR (m.avg_score IS NULL)<>(r.a IS NULL)
 OR abs(m.avg_score-r.a)>0.00000051 OR m.release_year IS NULL
 OR m.precision IS NULL OR m.precision NOT IN ('year','day')
 OR (m.precision='day')<>(m.release_date IS NOT NULL);

SELECT count(*) bad_edition_rollup FROM dim_edition e LEFT JOIN
 (SELECT asin,count(*) n,avg(cast(score AS decimal(16,10))) a FROM fact_review GROUP BY asin) r USING(asin)
WHERE e.dedup_valid_count<>coalesce(r.n,0) OR (e.dedup_avg_score IS NULL)<>(r.a IS NULL)
 OR abs(e.dedup_avg_score-r.a)>0.00000051;

SELECT count(*) bad_products FROM dim_movie m FULL JOIN
 (SELECT work_id,count(*) n FROM dim_edition GROUP BY work_id) e ON m.work_id=e.work_id
 WHERE m.work_id IS NULL OR e.n IS NULL OR e.n<>m.product_count;

SELECT count(*) bad_pages FROM dim_edition e FULL JOIN product_page p ON e.asin=p.asin AND e.work_id=p.work_id
 WHERE e.asin IS NULL OR p.asin IS NULL OR e.source_sha256<>p.content_sha256;

SELECT count(*) bad_credits FROM work_credit c LEFT JOIN dim_person p USING(identity_key)
 LEFT JOIN dim_movie m ON c.work_id=m.work_id
 LEFT JOIN work_credit a ON c.credit_role='starring' AND a.credit_role='actor'
                         AND c.work_id=a.work_id AND c.identity_key=a.identity_key
 WHERE p.identity_key IS NULL OR m.work_id IS NULL OR c.credit_role IS NULL
    OR c.credit_role NOT IN ('actor','director','starring')
    OR (c.credit_role='starring' AND a.identity_key IS NULL);

SELECT count(*) bad_genres FROM movie_genre g LEFT ANTI JOIN dim_movie m USING(work_id);

SELECT count(*) bad_audit FROM scope_audit s FULL JOIN
 (SELECT category,count(*) products,sum(raw_reviews) raw_n,sum(dedup_reviews) dedup_n,
  sum(valid_reviews) valid_n,sum(quarantine_reviews) quarantine_n FROM product_audit GROUP BY category) a
 ON s.category=a.category WHERE s.category IS NULL OR s.product_count<>coalesce(a.products,0)
 OR s.raw_reviews<>coalesce(a.raw_n,0) OR s.dedup_reviews<>coalesce(a.dedup_n,0)
 OR s.valid_reviews<>coalesce(a.valid_n,0) OR s.quarantine_reviews<>coalesce(a.quarantine_n,0);

SELECT count(*) bad_hp FROM hp_work h LEFT JOIN (
 SELECT work_id,count(DISTINCT asin) n FROM hp_evidence WHERE category='movie' GROUP BY work_id
) e USING(work_id) WHERE e.n IS NULL OR h.page_count<>e.n;

SELECT abs((SELECT count(*) FROM fact_review)-(SELECT sum(n) FROM dws_score_day)) bad_dws;
