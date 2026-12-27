-- Spark SQL with Hive catalog. The loader creates a new database for each attempt.
-- ods_* views read the verified release. Reviews use the explicit JSON schema in warehouse.py.
CREATE TABLE dim_movie USING PARQUET AS
SELECT work_id, imdb_id, title, original_title, int(release_year) release_year,
       to_date(nullif(release_date,'')) release_date, precision, region, release_type, int(cluster_count) cluster_count,
       bigint(product_count) product_count, bigint(review_count) review_count,
       cast(avg_score AS decimal(9,6)) avg_score
FROM ods_movies;

CREATE TABLE dim_edition USING PARQUET AS
SELECT work_id, movie_id, asin, edition_id, title, medium, format, language, subtitles,
       region_code, cut, publisher, product_release_date, bigint(source_line) source_line,
       url, fetched_at, source_sha256, bigint(dedup_valid_count) dedup_valid_count,
       cast(dedup_avg_score AS decimal(16,12)) dedup_avg_score
FROM ods_product_edition;

CREATE TABLE product_page USING PARQUET AS
SELECT asin, work_id, original_url, final_url, status, int(http_status) http_status,
       int(attempts) attempts, fetched_at, content_sha256, source_snapshot,
       bigint(source_line) source_line, int(snapshot_verified) snapshot_verified FROM ods_product_page;

CREATE TABLE dim_person USING PARQUET AS SELECT identity_key, canonical_name, status FROM ods_identity;
CREATE TABLE work_credit USING PARQUET AS
SELECT work_id, identity_key, role credit_role, int(local_person_count) local_person_count FROM ods_work_credit;
CREATE TABLE movie_genre USING PARQUET AS SELECT work_id, genre FROM ods_movie_genre;

CREATE TABLE scope_audit USING PARQUET AS
SELECT category, bigint(product_count) product_count, bigint(raw_reviews) raw_reviews,
       bigint(valid_reviews) valid_reviews, bigint(dedup_reviews) dedup_reviews,
       bigint(quarantine_reviews) quarantine_reviews FROM ods_audit;

CREATE TABLE product_audit USING PARQUET AS
SELECT asin, initial_category, category, reason, status, local_movie_id, work_id,
       bigint(raw_reviews) raw_reviews, bigint(valid_reviews) valid_reviews,
       bigint(dedup_reviews) dedup_reviews, bigint(quarantine_reviews) quarantine_reviews
FROM ods_product_audit;

CREATE TABLE hp_work USING PARQUET AS
SELECT work_id, title, int(release_year) release_year, bigint(version_count) version_count,
       bigint(page_count) page_count, bigint(success_count) success_count, bigint(snapshot_refs) snapshot_refs,
       bigint(verified_snapshots) verified_snapshots, bigint(review_count) review_count
FROM ods_harry_potter;

CREATE TABLE hp_evidence USING PARQUET AS SELECT * FROM ods_harry_potter_evidence;

CREATE TABLE fact_review USING PARQUET PARTITIONED BY (review_year) AS
SELECT *, to_date(review_ts) AS review_date, year(review_ts) AS review_year FROM
 (SELECT *, to_timestamp(review_time_utc) AS review_ts FROM ods_reviews)
DISTRIBUTE BY review_year;

CREATE TABLE dws_score_day USING PARQUET AS
SELECT review_year, review_date, score, count(*) AS n
FROM fact_review GROUP BY review_year, review_date, score;

CREATE TABLE ads_release_year USING PARQUET AS
SELECT release_year, count(*) movie_count, sum(product_count) product_count, sum(review_count) review_count
FROM dim_movie GROUP BY release_year;

CREATE TABLE review_sentiment USING PARQUET AS
WITH tokens AS (
 SELECT logical_review_id, split(trim(regexp_replace(lower(coalesce(text,'')), '[^a-z]+',' ')), ' +') words,
        text IS NULL OR trim(text)='' AS empty_body
 FROM fact_review
), tally AS (
 SELECT logical_review_id, empty_body,
   size(filter(words, x -> x IN ('excellent','great','amazing','wonderful','love','loved','brilliant','perfect','fantastic','superb','enjoyed','favorite'))) pos,
   size(filter(words, x -> x IN ('terrible','awful','bad','worst','hate','hated','boring','poor','disappointing','disappointed','waste','horrible'))) neg
 FROM tokens
)
SELECT logical_review_id, CASE WHEN empty_body OR pos+neg=0 THEN 'unknown'
 WHEN pos>neg THEN 'positive' WHEN neg>pos THEN 'negative' ELSE 'neutral' END label,
 'en-body-count-v1' method_version FROM tally;

CREATE VIEW ads_positive AS
SELECT m.work_id, m.title, count(*) AS positive_reviews
FROM fact_review r JOIN review_sentiment s USING(logical_review_id)
JOIN dim_movie m ON r.work_id=m.work_id WHERE s.label='positive'
GROUP BY m.work_id,m.title;
