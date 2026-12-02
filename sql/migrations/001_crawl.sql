CREATE TABLE keywords (
  id                   bigserial PRIMARY KEY,
  term                 text NOT NULL UNIQUE,
  depth                smallint NOT NULL DEFAULT 0 CHECK (depth BETWEEN 0 AND 2),
  parent_id            bigint REFERENCES keywords(id) ON DELETE SET NULL,
  origin               text NOT NULL CHECK (origin IN ('trend', 'manual', 'auto')),
  active               boolean NOT NULL DEFAULT true,
  pinned_manual        boolean NOT NULL DEFAULT false,
  trend_first_seen_at  timestamptz,
  trend_last_seen_at   timestamptz,
  last_called_at       timestamptz,
  last_new_article_at  timestamptz,
  created_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX keywords_parent_idx ON keywords(parent_id);
CREATE INDEX keywords_active_idx ON keywords(active);

CREATE TABLE trend_snapshots (
  keyword_id      bigint NOT NULL REFERENCES keywords(id) ON DELETE CASCADE,
  seen_at         timestamptz NOT NULL,
  approx_traffic  int NOT NULL,
  PRIMARY KEY (keyword_id, seen_at)
);

CREATE TABLE raw_articles (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  origin           text NOT NULL CHECK (origin IN ('news_rss', 'trends')),
  google_guid      text NOT NULL UNIQUE,
  google_url       text,
  keyword_id       bigint REFERENCES keywords(id) ON DELETE SET NULL,
  rss_title        text,
  rss_description  text,
  rss_published    text,
  rss_source_name  text,
  rss_source_url   text,
  resolved_url     text,
  raw_text         text,
  raw_meta         jsonb NOT NULL DEFAULT '{}'::jsonb,
  fetch_status     text NOT NULL DEFAULT 'pending'
                   CHECK (fetch_status IN ('pending', 'ok', 'unresolved', 'no_fulltext', 'failed')),
  attempts         smallint NOT NULL DEFAULT 0,
  fetched_at       timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX raw_articles_status_idx ON raw_articles(fetch_status, attempts);
CREATE INDEX raw_articles_keyword_idx ON raw_articles(keyword_id);

CREATE TABLE runs (
  id             bigserial PRIMARY KEY,
  started_at     timestamptz NOT NULL,
  finished_at    timestamptz,
  status         text NOT NULL CHECK (status IN ('running', 'ok', 'partial', 'blocked', 'failed')),
  stats          jsonb NOT NULL DEFAULT '{}'::jsonb,
  db_size_bytes  bigint,
  warnings       text[] NOT NULL DEFAULT '{}'
);

ALTER TABLE keywords ENABLE ROW LEVEL SECURITY;
ALTER TABLE trend_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE raw_articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs ENABLE ROW LEVEL SECURITY;
