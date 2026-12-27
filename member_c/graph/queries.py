"""Fixed, parameterized Cypher statements following the shared query catalog."""

Q = {
    "Q16": """
    MATCH (m:Movie)
    WHERE m.precision='day' AND m.release_date.year=$year
    WITH CASE $grain WHEN 'month' THEN m.release_date.month
                     WHEN 'quarter' THEN m.release_date.quarter
                     ELSE m.release_date.dayOfWeek END AS period_no
    RETURN period_no, count(*) AS movie_count
    ORDER BY period_no
    """,
    "Q15": """
    MATCH (m:Movie)
    WHERE m.positive_reviews >= $min_positive
    RETURN m.work_id AS work_id, m.title AS title, m.positive_reviews AS positive_reviews
    ORDER BY positive_reviews DESC, work_id ASC LIMIT $limit
    """,
    "Q01": """
    MATCH (m:Movie)
    WHERE m.release_year >= $start_year AND m.release_year <= $end_year
    OPTIONAL MATCH (m)-[:HAS_EDITION]->(e:Edition)
    WITH m, count(DISTINCT e) AS product_count
    RETURN m.release_year AS release_year, count(m) AS movie_count,
           sum(product_count) AS product_count, sum(m.review_count) AS review_count
    ORDER BY release_year
    """,
    "Q02": """
    MATCH (r:Review)
    WHERE r.review_year = $year
    WITH CASE $grain WHEN 'month' THEN r.review_month
                     WHEN 'quarter' THEN r.review_quarter
                     ELSE r.review_weekday END AS period_no, r.score AS score
    RETURN period_no, count(*) AS review_count,
           round(avg(score) * 1000.0) / 1000.0 AS avg_score
    ORDER BY period_no
    """,
    "Q03": """
    MATCH (m:Movie)-[:HAS_EDITION]->(:Edition)
    WHERE m.title_lc CONTAINS $title_lc OR m.original_title_lc CONTAINS $title_lc
    WITH m, count(*) AS version_count
    RETURN m.title AS title, m.release_year AS release_year, version_count,
           m.review_count AS review_count, m.work_id AS work_id
    ORDER BY release_year, work_id LIMIT $limit
    """,
    "Q04": """
    MATCH (p:Person)-[:CREDITED_ON {role:'director'}]->(m:Movie)
    WHERE p.name_lc CONTAINS $director_lc
    WITH p, count(DISTINCT m) AS movie_count, min(m.release_year) AS first_year,
         max(m.release_year) AS last_year
    RETURN p.canonical_name AS canonical_name, movie_count, first_year, last_year,
           p.identity_key AS identity_key
    ORDER BY movie_count DESC, identity_key LIMIT $limit
    """,
    "Q05": """
    MATCH (p:Person)-[c:CREDITED_ON]->(m:Movie)
    WHERE p.name_lc CONTAINS $actor_lc
      AND c.role IN ['actor','starring']
    WITH p, count(DISTINCT m.work_id) AS movie_count,
         count(DISTINCT CASE WHEN c.role='starring' THEN m.work_id END) AS actual_starring_count
    RETURN p.canonical_name AS canonical_name, movie_count,
           CASE WHEN actual_starring_count > 0 THEN actual_starring_count ELSE null END AS starring_count,
           p.identity_key AS identity_key
    ORDER BY movie_count DESC, identity_key LIMIT $limit
    """,
    "Q06": """
    MATCH (m:Movie)-[:IN_GENRE]->(g:Genre)
    WHERE m.release_year >= $start_year AND m.release_year <= $end_year
      AND ($genre = '*' OR g.name = $genre)
    WITH g, count(DISTINCT m) AS movie_count, sum(m.review_count) AS review_count
    RETURN g.name AS genre, movie_count, review_count
    ORDER BY movie_count DESC, genre
    """,
    "Q07": """
    MATCH (r:Review {review_year:$year})
    RETURN toFloat(r.score) AS score, count(*) AS review_count
    ORDER BY score
    """,
    "Q08": """
    MATCH (m:Movie)
    WHERE m.avg_score >= $min_score AND m.review_count >= $min_reviews
    RETURN m.title AS title, m.release_year AS release_year, m.avg_score AS avg_score,
           m.review_count AS review_count, m.work_id AS work_id
    ORDER BY avg_score DESC, review_count DESC, work_id LIMIT $limit
    """,
    "Q09": """
    MATCH (a:Person)-[:CREDITED_ON {role:'actor'}]->(m:Movie)<-[:CREDITED_ON {role:'actor'}]-(b:Person)
    WHERE a.identity_key < b.identity_key
    WITH a, b, count(DISTINCT m) AS movie_count
    WHERE movie_count >= $min_films
    RETURN a.canonical_name AS actor_a, b.canonical_name AS actor_b, movie_count,
           a.identity_key AS id_a, b.identity_key AS id_b
    ORDER BY movie_count DESC, id_a, id_b LIMIT $limit
    """,
    "Q10": """
    MATCH (m:Movie)
    WHERE m.release_year >= $start_year AND m.release_year <= $end_year
      AND (m.title_lc CONTAINS $title_lc OR m.original_title_lc CONTAINS $title_lc)
      AND ($genre = '*' OR EXISTS { MATCH (m)-[:IN_GENRE]->(:Genre {name:$genre}) })
      AND ($actor_lc = '' OR EXISTS {
          MATCH (p:Person)-[:CREDITED_ON {role:'actor'}]->(m)
          WHERE p.name_lc CONTAINS $actor_lc
      })
      AND ($director_lc = '' OR EXISTS {
          MATCH (p:Person)-[:CREDITED_ON {role:'director'}]->(m)
          WHERE p.name_lc CONTAINS $director_lc
      })
    RETURN m.title AS title, m.release_year AS release_year, m.avg_score AS avg_score,
           m.review_count AS review_count, m.work_id AS work_id
    ORDER BY review_count DESC, work_id LIMIT $limit
    """,
    "Q11": """
    MATCH (a:AuditCategory)
    WITH a.name AS category_code,
         CASE a.name WHEN 'movie' THEN '电影' WHEN 'tv' THEN '电视作品'
                     WHEN 'collection' THEN '合集' WHEN 'non_movie' THEN '明确非电影'
                     WHEN 'other' THEN '其他' ELSE '待确认' END AS category,
         a.product_count AS product_count, a.raw_reviews AS raw_reviews,
         a.valid_reviews AS valid_reviews, a.dedup_reviews AS dedup_reviews,
         a.quarantine_reviews AS quarantine_reviews
    RETURN category, product_count, raw_reviews, valid_reviews, dedup_reviews, quarantine_reviews
    ORDER BY product_count DESC, category_code ASC
    """,
    "Q12": """
    MATCH (p:PotterWork)
    RETURN p.work_id AS work_id, p.title AS title, p.release_year AS release_year,
           p.version_count AS version_count, p.page_count AS page_count,
           p.success_count AS success_count, p.snapshot_refs AS snapshot_refs,
           p.verified_snapshots AS verified_snapshots, p.review_count AS review_count
    ORDER BY release_year, work_id
    """,
    "Q13": """
    MATCH (d:Person)-[:CREDITED_ON {role:'director'}]->(m:Movie)<-[:CREDITED_ON {role:'actor'}]-(a:Person)
    WHERE d.identity_key <> a.identity_key
    WITH d, a, count(DISTINCT m) AS movie_count
    WHERE movie_count >= $min_films
    RETURN d.canonical_name AS director, a.canonical_name AS actor, movie_count,
           d.identity_key AS director_id, a.identity_key AS actor_id
    ORDER BY movie_count DESC, director_id, actor_id LIMIT $limit
    """,
    "Q14_PAIR": """
    MATCH (a:Person)-[:CREDITED_ON {role:'actor'}]->(m:Movie)-[:IN_GENRE]->(:Genre {name:$genre})
    MATCH (b:Person)-[:CREDITED_ON {role:'actor'}]->(m)
    WHERE a.identity_key < b.identity_key
    WITH a, b, count(DISTINCT m) AS movie_count, sum(m.review_count) AS attention
    RETURN a.canonical_name AS actor_a, b.canonical_name AS actor_b, null AS actor_c,
           movie_count, attention, a.identity_key AS id_a, b.identity_key AS id_b, null AS id_c
    ORDER BY attention DESC, movie_count DESC, id_a, id_b LIMIT $limit
    """,
    "Q14_TRIPLE": """
    MATCH (a:Person)-[:CREDITED_ON {role:'actor'}]->(m:Movie)-[:IN_GENRE]->(:Genre {name:$genre})
    MATCH (b:Person)-[:CREDITED_ON {role:'actor'}]->(m)
    MATCH (c:Person)-[:CREDITED_ON {role:'actor'}]->(m)
    WHERE a.identity_key < b.identity_key AND b.identity_key < c.identity_key
    WITH a, b, c, count(DISTINCT m) AS movie_count, sum(m.review_count) AS attention
    RETURN a.canonical_name AS actor_a, b.canonical_name AS actor_b, c.canonical_name AS actor_c,
           movie_count, attention, a.identity_key AS id_a, b.identity_key AS id_b, c.identity_key AS id_c
    ORDER BY attention DESC, movie_count DESC, id_a, id_b, id_c LIMIT $limit
    """,
}


def parameters(query_id: str, params: dict) -> tuple[str, dict]:
    """Convert catalog's literal text to case-folded CONTAINS params."""
    p = dict(params)
    if query_id in {"Q06", "Q10"} and p.get("genre") == "":
        p["genre"] = "*"
    for key in ("title", "actor", "director"):
        if key in p:
            p[key + "_lc"] = p.pop(key).lower()
    statement = Q.get(query_id)
    if query_id == "Q14":
        statement = Q["Q14_TRIPLE" if p["size"] == "3" else "Q14_PAIR"]
    if not statement:
        raise ValueError("未知查询编号")
    return statement, p
