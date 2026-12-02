CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

ALTER TABLE articles ADD COLUMN embedding vector(1024);
ALTER TABLE keywords ADD COLUMN embedding vector(1024);
CREATE INDEX articles_embedding_hnsw ON articles USING hnsw (embedding vector_cosine_ops);

CREATE TABLE entities (
  id                bigserial PRIMARY KEY,
  name              text NOT NULL,
  type              text NOT NULL CHECK (type IN ('PERSON', 'ORG', 'LOC', 'EVENT', 'TOPIC')),
  canonical_status  text NOT NULL DEFAULT 'pending' CHECK (canonical_status IN ('pending', 'done')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (name, type)
);

CREATE TABLE entity_aliases (
  alias_norm  text PRIMARY KEY,
  entity_id   bigint NOT NULL REFERENCES entities(id) ON DELETE CASCADE
);
CREATE INDEX entity_aliases_entity_idx ON entity_aliases(entity_id);

CREATE TABLE mentions (
  article_id  uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  entity_id   bigint NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  count       smallint NOT NULL DEFAULT 1,
  source      text NOT NULL CHECK (source IN ('ner', 'llm')),
  confidence  real NOT NULL,
  PRIMARY KEY (article_id, entity_id)
);
CREATE INDEX mentions_entity_idx ON mentions(entity_id);

CREATE TABLE article_links (
  a_id            uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  b_id            uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  entity_score    real NOT NULL,
  semantic_score  real NOT NULL,
  strength        real NOT NULL,
  PRIMARY KEY (a_id, b_id),
  CHECK (a_id < b_id)
);
CREATE INDEX article_links_b_idx ON article_links(b_id);

CREATE TABLE ai_calls_daily (
  day    date PRIMARY KEY,
  calls  int NOT NULL DEFAULT 0
);

CREATE MATERIALIZED VIEW entity_links AS
SELECT m1.entity_id AS a_id, m2.entity_id AS b_id, count(*)::int AS co_articles
FROM mentions m1
JOIN mentions m2 ON m2.article_id = m1.article_id AND m1.entity_id < m2.entity_id
JOIN articles a ON a.id = m1.article_id AND a.duplicate_of IS NULL
GROUP BY m1.entity_id, m2.entity_id
HAVING count(*) >= 2;
CREATE UNIQUE INDEX entity_links_pk ON entity_links(a_id, b_id);

CREATE MATERIALIZED VIEW hotness AS
WITH w(time_window, span) AS (
  VALUES ('24h', interval '24 hours'), ('7d', interval '7 days'), ('30d', interval '30 days')
),
base AS (
  SELECT w.time_window, m.entity_id,
         count(DISTINCT a.id) AS n_articles,
         count(DISTINCT a.source_domain) AS n_sources
  FROM w
  JOIN articles a ON a.published_at >= now() - w.span AND a.duplicate_of IS NULL
  JOIN mentions m ON m.article_id = a.id
  GROUP BY w.time_window, m.entity_id
),
scored AS (
  SELECT *, n_articles * (1 + ln(greatest(n_sources, 1))) AS score FROM base
)
SELECT entity_id, time_window, n_articles::int, n_sources::int, score::real,
       (score / nullif(max(score) OVER (PARTITION BY time_window), 0))::real AS score_norm
FROM scored;
CREATE UNIQUE INDEX hotness_pk ON hotness(entity_id, time_window);

CREATE MATERIALIZED VIEW search_hotness AS
WITH w(time_window, span) AS (
  VALUES ('24h', interval '24 hours'), ('7d', interval '7 days'), ('30d', interval '30 days')
),
base AS (
  SELECT w.time_window, s.keyword_id, max(s.approx_traffic) AS max_traffic
  FROM w JOIN trend_snapshots s ON s.seen_at >= now() - w.span
  GROUP BY w.time_window, s.keyword_id
)
SELECT b.keyword_id, ea.entity_id, b.time_window, b.max_traffic::int,
       (b.max_traffic::real / nullif(max(b.max_traffic) OVER (PARTITION BY b.time_window), 0))::real AS score_norm
FROM base b
JOIN keywords k ON k.id = b.keyword_id
LEFT JOIN entity_aliases ea ON ea.alias_norm = replace(k.term, '.', '');
CREATE UNIQUE INDEX search_hotness_pk ON search_hotness(keyword_id, time_window);

ALTER TABLE entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE entity_aliases ENABLE ROW LEVEL SECURITY;
ALTER TABLE mentions ENABLE ROW LEVEL SECURITY;
ALTER TABLE article_links ENABLE ROW LEVEL SECURITY;
ALTER TABLE ai_calls_daily ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON entity_links, hotness, search_hotness FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    REVOKE ALL ON entity_links, hotness, search_hotness FROM anon, authenticated;
  END IF;
END $$;
