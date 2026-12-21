-- One transaction at a frozen release. No concurrent writers or changes to the raw facts.
CREATE INDEX idx_movie_year ON dim_movie(release_year,work_id);
CREATE INDEX idx_movie_rating ON dim_movie(avg_score DESC,review_count DESC,work_id);
CREATE INDEX idx_edition_work ON dim_edition(work_id,asin);
CREATE INDEX idx_person_credit ON work_credit(identity_key,credit_role,work_id);
CREATE INDEX idx_credit_role ON work_credit(credit_role,work_id,identity_key);
CREATE INDEX idx_genre_work ON movie_genre(genre,work_id);
CREATE INDEX idx_review_work ON fact_review(work_id,asin);
CREATE INDEX idx_review_day_score ON fact_review(day_id,score);
CREATE INDEX idx_hp_by_work ON hp_evidence(work_id,category);
CREATE TABLE agg_day_score (
 day_id INTEGER REFERENCES dim_day(day_id),score NUMERIC(3,1) NOT NULL CHECK(score BETWEEN 1 AND 5),
 review_count INTEGER NOT NULL CHECK(review_count>0),PRIMARY KEY(day_id,score)
);
INSERT INTO agg_day_score SELECT day_id,score,COUNT(*) FROM fact_review GROUP BY day_id,score;
CREATE TABLE agg_release_year (
 release_year INTEGER PRIMARY KEY, movie_count INTEGER NOT NULL,product_count INTEGER NOT NULL,review_count BIGINT NOT NULL
);
INSERT INTO agg_release_year SELECT release_year,COUNT(*),SUM(product_count),SUM(review_count) FROM dim_movie GROUP BY release_year;
UPDATE dw_release SET stage='optimized' WHERE stage='baseline';

