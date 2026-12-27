-- Open reviews.sqlite read-only. IDs are strings, including ASINs with leading zeros.
SELECT * FROM review WHERE record_number IN (1,415,1106516,1106517);
SELECT * FROM review_reassembled WHERE record_number IN (1106516,1106517);
SELECT * FROM split_candidate ORDER BY head_number;
SELECT * FROM review_field_lineage WHERE record_number=1 AND target='review_time_utc';
SELECT record_number,source_review_id,logical_review_id,representative_record_number,asin
FROM review_mapping WHERE record_number=(SELECT min(record_number) FROM duplicate);
SELECT * FROM asin_stats WHERE asin='B003AI2VGA';
SELECT asin,count(*) AS reviews,avg(score) AS avg_score
FROM review_clean WHERE asin='B003AI2VGA' GROUP BY asin;
SELECT code,count(*) AS issue_rows FROM quality_issue GROUP BY code ORDER BY issue_rows DESC LIMIT 15;
SELECT * FROM etl_run ORDER BY run_id;
