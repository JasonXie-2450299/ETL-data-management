CREATE INDEX movie_release_year IF NOT EXISTS FOR (n:Movie) ON (n.release_year);
CREATE INDEX movie_title_lc IF NOT EXISTS FOR (n:Movie) ON (n.title_lc);
CREATE INDEX person_name_lc IF NOT EXISTS FOR (n:Person) ON (n.name_lc);
CREATE INDEX review_time IF NOT EXISTS FOR (n:Review) ON (n.review_time_utc);
CREATE INDEX review_score IF NOT EXISTS FOR (n:Review) ON (n.score);
CREATE INDEX review_year IF NOT EXISTS FOR (n:Review) ON (n.review_year);
