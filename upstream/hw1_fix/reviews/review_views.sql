BEGIN;
CREATE TABLE IF NOT EXISTS split_candidate(
  head_number INTEGER PRIMARY KEY,tail_number INTEGER UNIQUE NOT NULL,
  start_line INTEGER NOT NULL,end_line INTEGER NOT NULL,byte_start INTEGER NOT NULL,byte_end INTEGER NOT NULL,
  gap_bytes INTEGER NOT NULL,reason TEXT NOT NULL,status TEXT NOT NULL,
  CHECK(tail_number=head_number+1), CHECK(gap_bytes=1), CHECK(status='quarantine_candidate')
);
CREATE TABLE IF NOT EXISTS field_rule(
  target TEXT PRIMARY KEY,source_key TEXT NOT NULL,package_key TEXT NOT NULL,rule TEXT NOT NULL
) WITHOUT ROWID;
INSERT OR REPLACE INTO field_rule VALUES
 ('source_review_id','source hash, record position','record_number','task1/1.0.0 源文件 SHA-256 与十进制解析序号以冒号连接'),
 ('logical_review_id','all eight raw fields','audit/exact_duplicates.csv','task8/1.0.0 仅八项原始值均相同且来源可用才合并，隔离记录不并'),
 ('asin','product/productId','asin','保留原始商品编号，包括前导零'),
 ('reviewer_id','review/userId','user_id','使用来源用户编号，未按显示名合并'),
 ('profile_name','review/profileName','profile_name','保留显示名，解码异常留在隔离区'),
 ('helpfulness','review/helpfulness','helpfulness','保留原始票数字符串'),
 ('helpful_votes','review/helpfulness','helpful_votes','解析斜线前整数，非法票数单列质量问题'),
 ('total_votes','review/helpfulness','total_votes','解析斜线后整数，分母为零不计算比例'),
 ('helpfulness_ratio','review/helpfulness','helpful_votes,total_votes','仅分母大于零且分子合法时计算比值'),
 ('score','review/score','score','以数值存储，限 1 至 5 分'),
 ('review_time_unix','review/time','time_unix','保留 Unix 秒值'),
 ('review_time_utc','review/time','time_unix','以 UTC 转换为 ISO 8601 字符串，Z 表示 UTC'),
 ('summary','review/summary','summary','保留原文，另提供统一换行和首尾空白处理后的展示值'),
 ('review_text','review/text','text','原文完整保留，清洗值只统一换行');
DROP VIEW IF EXISTS review;
CREATE VIEW review AS
 SELECT r.record_number, (SELECT value FROM metadata WHERE key='source_sha256')||':'||r.record_number AS source_review_id,
 CASE WHEN r.strict_key IS NULL THEN 'L:'||(SELECT value FROM metadata WHERE key='source_sha256')||':'||r.record_number
 ELSE 'L:'||lower(hex(r.strict_key)) END AS logical_review_id,
 COALESCE(d.keep_number,r.record_number) AS representative_record_number,
 CASE WHEN r.quarantined=1 THEN 'quarantine_preserved' WHEN d.keep_number IS NULL THEN 'retained' ELSE 'exact_duplicate' END AS status,
 s.kind,r.asin,r.reviewer_id,r.helpful_votes,r.total_votes,
 CASE WHEN r.total_votes>0 AND r.helpful_votes BETWEEN 0 AND r.total_votes THEN 1.0*r.helpful_votes/r.total_votes END AS helpfulness_ratio,
 r.score,r.review_time_unix,strftime('%Y-%m-%dT%H:%M:%SZ',r.review_time_unix,'unixepoch') AS review_time_utc,
 s.part_path, s.sha256 AS part_sha256,
 r.batch_line+CASE WHEN r.quarantined=1 THEN b.quarantine_offset ELSE b.valid_offset END AS part_line,
 CASE WHEN r.quarantined=1 THEN b.quarantine_path ELSE b.valid_path END AS task1_path,
 CASE WHEN r.quarantined=1 THEN b.quarantine_sha256 ELSE b.valid_sha256 END AS task1_sha256,
 CASE WHEN b.valid_path IS NOT NULL THEN r.batch_line END AS task1_line,lower(hex(r.raw_sha)) AS raw_record_sha256
 FROM review_base r JOIN batch b USING(batch_id)
 JOIN shard s ON s.part=b.part AND s.kind=CASE WHEN r.quarantined=1 THEN 'quarantine' ELSE 'valid' END
 LEFT JOIN duplicate d ON d.record_number=r.record_number;
DROP VIEW IF EXISTS review_clean;
CREATE VIEW review_clean AS SELECT * FROM review WHERE status='retained';
DROP VIEW IF EXISTS review_mapping;
CREATE VIEW review_mapping AS SELECT record_number,source_review_id,logical_review_id,representative_record_number,
 status,kind,asin FROM review;
DROP VIEW IF EXISTS review_reassembled;
CREATE VIEW review_reassembled AS
 SELECT r.record_number,r.source_review_id,c.tail_number,
 (SELECT value FROM metadata WHERE key='source_sha256')||':'||t.record_number AS second_fragment_source_id,
 r.asin,r.reviewer_id,COALESCE(t.score,r.score) AS score,
 COALESCE(t.review_time_unix,r.review_time_unix) AS review_time_unix,
 COALESCE(strftime('%Y-%m-%dT%H:%M:%SZ',t.review_time_unix,'unixepoch'),r.review_time_utc) AS review_time_utc,
 COALESCE(t.helpful_votes,r.helpful_votes) AS helpful_votes,
 COALESCE(t.total_votes,r.total_votes) AS total_votes,
 CASE WHEN t.record_number IS NULL THEN r.helpfulness_ratio
      WHEN t.total_votes>0 AND t.helpful_votes BETWEEN 0 AND t.total_votes THEN 1.0*t.helpful_votes/t.total_votes END AS helpfulness_ratio,
 COALESCE(c.status,r.status) AS status
 FROM review r LEFT JOIN split_candidate c ON r.record_number=c.head_number
 LEFT JOIN review_base t ON c.tail_number=t.record_number
 WHERE NOT EXISTS(SELECT 1 FROM split_candidate x WHERE x.tail_number=r.record_number);
DROP VIEW IF EXISTS review_field_lineage;
CREATE VIEW review_field_lineage AS
 SELECT r.record_number,r.source_review_id,r.logical_review_id,f.target,f.source_key,
 CASE WHEN r.kind='valid' THEN f.package_key ELSE 'raw_fields.'||f.source_key END AS package_key,
 f.rule, r.status,r.part_path,r.part_line,r.part_sha256,r.raw_record_sha256,
 r.task1_path,r.task1_line,r.task1_sha256,
 (SELECT value FROM metadata WHERE key='rule_version') AS rule_version
 FROM review r CROSS JOIN field_rule f;
DROP VIEW IF EXISTS reviewer;
CREATE VIEW reviewer AS SELECT reviewer_id,count(*) AS source_rows,
 sum(quarantined=0) AS valid_rows FROM review_base
 WHERE reviewer_id IS NOT NULL AND reviewer_id!='' GROUP BY reviewer_id;
COMMIT;
