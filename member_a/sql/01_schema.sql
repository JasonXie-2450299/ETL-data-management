-- movies-v1. A new dedicated schema in openGauss (PG compatibility, UTF8).
-- The loader runs this same logical schema for the local SQLite test edition.
CREATE TABLE dw_release (version_id VARCHAR(48) PRIMARY KEY, source_hash VARCHAR(64) NOT NULL, loaded_at VARCHAR(35) NOT NULL, stage VARCHAR(24) NOT NULL);
CREATE TABLE dim_movie (
 work_id VARCHAR(32) PRIMARY KEY, imdb_id VARCHAR(20) NOT NULL UNIQUE,
 title TEXT NOT NULL, original_title TEXT, release_year INTEGER NOT NULL CHECK(release_year BETWEEN 1880 AND 2100),
 release_date DATE, date_precision VARCHAR(12) NOT NULL, region TEXT, release_type TEXT,
 cluster_count INTEGER NOT NULL CHECK(cluster_count>=1), product_count INTEGER NOT NULL CHECK(product_count>=1),
 review_count INTEGER NOT NULL CHECK(review_count>=0), avg_score NUMERIC(9,6),
 CHECK((review_count=0 AND avg_score IS NULL) OR (review_count>0 AND avg_score IS NOT NULL AND avg_score BETWEEN 1 AND 5)),
 CHECK(date_precision<>'year' OR release_date IS NULL)
);
CREATE TABLE dim_edition (
 work_id VARCHAR(32) NOT NULL REFERENCES dim_movie(work_id), movie_id VARCHAR(40) NOT NULL,
 asin VARCHAR(10) PRIMARY KEY CHECK(length(asin)=10), edition_id VARCHAR(24) NOT NULL UNIQUE,
 title TEXT NOT NULL, medium TEXT, format_tags TEXT, language_tags TEXT, subtitles TEXT, region_code TEXT, cut_label TEXT, publisher TEXT,
 product_release_date TEXT, source_line INTEGER NOT NULL, url TEXT, fetched_at VARCHAR(48), source_sha256 VARCHAR(64),
 dedup_valid_count INTEGER NOT NULL CHECK(dedup_valid_count>=0), dedup_avg_score NUMERIC(16,12),
 UNIQUE(asin,work_id)
);
CREATE TABLE dim_person(identity_key VARCHAR(48) PRIMARY KEY,canonical_name TEXT NOT NULL,identity_status VARCHAR(48) NOT NULL);
CREATE TABLE dim_genre(genre VARCHAR(80) PRIMARY KEY);
CREATE TABLE movie_genre(work_id VARCHAR(32) REFERENCES dim_movie(work_id),genre VARCHAR(80) REFERENCES dim_genre(genre),PRIMARY KEY(work_id,genre));
CREATE TABLE work_credit(
 work_id VARCHAR(32) REFERENCES dim_movie(work_id),identity_key VARCHAR(48) REFERENCES dim_person(identity_key),
 credit_role VARCHAR(12) NOT NULL CHECK (credit_role IN ('actor','director','starring')), local_person_count INTEGER NOT NULL CHECK(local_person_count>0),
 PRIMARY KEY(work_id,identity_key,credit_role)
);
CREATE TABLE dim_day(
 day_id INTEGER PRIMARY KEY, full_date DATE NOT NULL UNIQUE, calendar_year INTEGER NOT NULL, month_no INTEGER NOT NULL CHECK(month_no BETWEEN 1 AND 12),
 quarter_no INTEGER NOT NULL CHECK(quarter_no BETWEEN 1 AND 4), iso_weekday INTEGER NOT NULL CHECK(iso_weekday BETWEEN 1 AND 7)
);
CREATE TABLE fact_review(
 record_number INTEGER PRIMARY KEY, logical_review_id VARCHAR(96) NOT NULL UNIQUE, source_review_id VARCHAR(96) NOT NULL UNIQUE,
 work_id VARCHAR(32) NOT NULL, asin VARCHAR(10) NOT NULL, user_id VARCHAR(100) NOT NULL, profile_name TEXT, helpfulness VARCHAR(64) NOT NULL,
 helpful_votes INTEGER NOT NULL, total_votes INTEGER NOT NULL, helpfulness_ratio NUMERIC(14,12),
 score NUMERIC(3,1) NOT NULL CHECK(score>=1 AND score<=5), time_unix BIGINT NOT NULL, review_time_utc VARCHAR(35) NOT NULL,
 day_id INTEGER NOT NULL REFERENCES dim_day(day_id), source_part INTEGER NOT NULL, source_line INTEGER NOT NULL,
 FOREIGN KEY(asin,work_id) REFERENCES dim_edition(asin,work_id),
 CHECK (helpful_votes>=0 AND total_votes>=helpful_votes),
 CHECK ((total_votes=0 AND helpfulness_ratio IS NULL) OR (total_votes>0 AND helpfulness_ratio IS NOT NULL AND helpfulness_ratio BETWEEN 0 AND 1))
);
CREATE TABLE review_text (
 record_number INTEGER PRIMARY KEY REFERENCES fact_review(record_number),summary TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE review_sentiment (
 logical_review_id VARCHAR(96) PRIMARY KEY REFERENCES fact_review(logical_review_id), label VARCHAR(12) NOT NULL CHECK(label IN ('positive','negative','neutral','unknown')), method_version VARCHAR(80) NOT NULL
);
CREATE TABLE product_page(
 asin VARCHAR(10) PRIMARY KEY, work_id VARCHAR(32) NOT NULL,original_url TEXT,final_url TEXT,fetch_status VARCHAR(36),http_status INTEGER,
 attempts INTEGER,fetched_at VARCHAR(48),content_sha256 VARCHAR(64),source_snapshot TEXT, source_line INTEGER, snapshot_verified INTEGER NOT NULL CHECK(snapshot_verified IN(0,1)),
 FOREIGN KEY(asin,work_id) REFERENCES dim_edition(asin,work_id)
);
CREATE TABLE scope_audit(
 category VARCHAR(20) PRIMARY KEY, product_count INTEGER NOT NULL,raw_reviews INTEGER NOT NULL,valid_reviews INTEGER NOT NULL,
 dedup_reviews INTEGER NOT NULL,quarantine_reviews INTEGER NOT NULL,
 CHECK(raw_reviews=valid_reviews+quarantine_reviews AND valid_reviews>=dedup_reviews AND dedup_reviews>=0)
);
CREATE TABLE hp_work(
 work_id VARCHAR(32) PRIMARY KEY REFERENCES dim_movie(work_id),title TEXT NOT NULL,release_year INTEGER NOT NULL,version_count INTEGER NOT NULL,
 page_count INTEGER NOT NULL,success_count INTEGER NOT NULL,snapshot_refs INTEGER NOT NULL,verified_snapshots INTEGER NOT NULL,
 review_count INTEGER NOT NULL,CHECK(page_count>=success_count AND snapshot_refs>=verified_snapshots)
);
CREATE TABLE hp_evidence(
 asin VARCHAR(10) PRIMARY KEY,title TEXT,category VARCHAR(32),work_id VARCHAR(32),movie_id VARCHAR(40),edition_id VARCHAR(24),fetch_status VARCHAR(36),
 http_status INTEGER,original_url TEXT,final_url TEXT,fetched_at VARCHAR(48),content_sha256 VARCHAR(64),source_snapshot TEXT,source_line INTEGER,
 snapshot_verified INTEGER NOT NULL CHECK(snapshot_verified IN (0,1)),match_reason TEXT,match_evidence TEXT
);
CREATE TABLE load_progress (part_name VARCHAR(128) PRIMARY KEY,source_hash VARCHAR(64) NOT NULL,loaded_rows INTEGER NOT NULL,finished_at VARCHAR(35) NOT NULL);

