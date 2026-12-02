ALTER TABLE raw_articles ADD COLUMN cleaned_at timestamptz;
CREATE INDEX raw_articles_clean_idx ON raw_articles(cleaned_at);

CREATE TABLE articles (
  id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  raw_id          uuid NOT NULL UNIQUE REFERENCES raw_articles(id) ON DELETE CASCADE,
  url             text NOT NULL UNIQUE,
  url_is_google   boolean NOT NULL DEFAULT false,
  title           text NOT NULL,
  body            text NOT NULL,
  description     text,
  source_domain   text,
  source_name     text,
  author          text,
  image_url       text,
  published_at    timestamptz NOT NULL,
  content_hash    text NOT NULL,
  duplicate_of    uuid REFERENCES articles(id) ON DELETE SET NULL,
  near_dup_score  real,
  has_fulltext    boolean NOT NULL,
  status          text NOT NULL DEFAULT 'cleaned' CHECK (status IN ('cleaned', 'enriched', 'linked')),
  ai_status       text NOT NULL DEFAULT 'none' CHECK (ai_status IN ('none', 'queued', 'done', 'skipped')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX articles_hash_idx ON articles(content_hash);
CREATE INDEX articles_published_idx ON articles(published_at);
CREATE INDEX articles_status_idx ON articles(status);
CREATE INDEX articles_dup_idx ON articles(duplicate_of);

CREATE TABLE quarantine (
  id          bigserial PRIMARY KEY,
  raw_id      uuid REFERENCES raw_articles(id) ON DELETE CASCADE,
  stage       text NOT NULL,
  reason      text NOT NULL,
  detail      text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE quantities (
  id          bigserial PRIMARY KEY,
  article_id  uuid NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
  raw_text    text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('money', 'measure', 'percent', 'number')),
  value       numeric NOT NULL,
  unit        text,
  currency    char(3)
);
CREATE INDEX quantities_article_idx ON quantities(article_id);

ALTER TABLE articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE quarantine ENABLE ROW LEVEL SECURITY;
ALTER TABLE quantities ENABLE ROW LEVEL SECURITY;
