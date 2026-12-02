CREATE FUNCTION graph_entities(p_window text DEFAULT '24h', p_limit int DEFAULT 500, p_types text[] DEFAULT NULL)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH top AS (
    SELECT e.id, e.name, e.type, h.n_articles, h.n_sources, h.score, h.score_norm,
           sh.search_norm, sh.max_traffic
    FROM hotness h
    JOIN entities e ON e.id = h.entity_id
    LEFT JOIN LATERAL (
      SELECT max(s.score_norm) AS search_norm, max(s.max_traffic) AS max_traffic
      FROM search_hotness s WHERE s.entity_id = e.id AND s.time_window = p_window
    ) sh ON true
    WHERE h.time_window = p_window AND (p_types IS NULL OR e.type = ANY (p_types))
    ORDER BY h.score DESC, e.id
    LIMIT least(greatest(p_limit, 1), 2000)
  )
  SELECT jsonb_build_object(
    'nodes', coalesce((SELECT jsonb_agg(jsonb_build_object(
               'id', id, 'label', name, 'type', type, 'n_articles', n_articles, 'n_sources', n_sources,
               'hot', score_norm, 'search', search_norm, 'traffic', max_traffic) ORDER BY score DESC) FROM top), '[]'::jsonb),
    'edges', coalesce((SELECT jsonb_agg(jsonb_build_object('source', l.a_id, 'target', l.b_id, 'weight', l.co_articles))
               FROM entity_links l
               WHERE l.a_id IN (SELECT id FROM top) AND l.b_id IN (SELECT id FROM top)), '[]'::jsonb)
  )
$$;

CREATE FUNCTION graph_articles(p_window text DEFAULT '24h', p_limit int DEFAULT 500)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH top AS (
    SELECT a.id, a.title, a.source_name, a.published_at FROM articles a
    WHERE a.duplicate_of IS NULL
      AND a.published_at >= now() - CASE p_window WHEN '24h' THEN interval '24 hours'
                                                  WHEN '7d' THEN interval '7 days'
                                                  ELSE interval '30 days' END
    ORDER BY a.published_at DESC
    LIMIT least(greatest(p_limit, 1), 2000)
  ),
  e AS (
    SELECT l.a_id, l.b_id, l.strength FROM article_links l
    WHERE l.a_id IN (SELECT id FROM top) AND l.b_id IN (SELECT id FROM top)
  ),
  deg AS (
    SELECT id, count(*) AS d FROM (SELECT a_id AS id FROM e UNION ALL SELECT b_id FROM e) z GROUP BY id
  )
  SELECT jsonb_build_object(
    'nodes', coalesce((SELECT jsonb_agg(jsonb_build_object('id', t.id, 'label', t.title, 'source', t.source_name,
               'published_at', t.published_at, 'degree', coalesce(deg.d, 0)))
               FROM top t LEFT JOIN deg ON deg.id = t.id), '[]'::jsonb),
    'edges', coalesce((SELECT jsonb_agg(jsonb_build_object('source', a_id, 'target', b_id, 'weight', strength)) FROM e),
               '[]'::jsonb)
  )
$$;

CREATE FUNCTION entity_detail(p_entity_id bigint, p_window text DEFAULT '24h')
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'entity', (SELECT jsonb_build_object('id', e.id, 'name', e.name, 'type', e.type) FROM entities e WHERE e.id = p_entity_id),
    'hot', (SELECT jsonb_build_object('n_articles', n_articles, 'n_sources', n_sources, 'score_norm', score_norm)
            FROM hotness WHERE entity_id = p_entity_id AND time_window = p_window),
    'articles', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT a.id, a.title, a.url, a.source_name, a.published_at
                  FROM mentions m JOIN articles a ON a.id = m.article_id AND a.duplicate_of IS NULL
                  WHERE m.entity_id = p_entity_id ORDER BY a.published_at DESC LIMIT 30) x), '[]'::jsonb)
  )
$$;

CREATE FUNCTION article_detail(p_article_id uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'article', (SELECT jsonb_build_object('id', id, 'title', title, 'url', url, 'source_name', source_name,
                                          'published_at', published_at, 'has_fulltext', has_fulltext)
                FROM articles WHERE id = p_article_id),
    'entities', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT e.id, e.name, e.type FROM mentions m JOIN entities e ON e.id = m.entity_id
                  WHERE m.article_id = p_article_id ORDER BY m.count DESC, e.name LIMIT 30) x), '[]'::jsonb),
    'related', coalesce((SELECT jsonb_agg(x) FROM (
                  SELECT a.id, a.title, a.url, a.source_name, l.strength
                  FROM article_links l
                  JOIN articles a ON a.id = CASE WHEN l.a_id = p_article_id THEN l.b_id ELSE l.a_id END
                  WHERE l.a_id = p_article_id OR l.b_id = p_article_id
                  ORDER BY l.strength DESC LIMIT 15) x), '[]'::jsonb)
  )
$$;

CREATE FUNCTION trend_list()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY x.pinned DESC, x.traffic DESC NULLS LAST, x.term), '[]'::jsonb)
  FROM (
    SELECT k.id, k.term, k.origin, k.pinned_manual AS pinned,
           (SELECT s.approx_traffic FROM trend_snapshots s WHERE s.keyword_id = k.id ORDER BY s.seen_at DESC LIMIT 1) AS traffic,
           (SELECT count(*) FROM raw_articles r WHERE r.keyword_id = k.id) AS n_articles
    FROM keywords k WHERE k.active AND k.depth = 0
  ) x
$$;

CREATE FUNCTION keyword_highlight(p_keyword_id bigint)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  WITH RECURSIVE sub AS (
    SELECT id, 0 AS hops FROM keywords WHERE id = p_keyword_id
    UNION ALL
    SELECT k.id, sub.hops + 1 FROM keywords k JOIN sub ON k.parent_id = sub.id WHERE sub.hops < 5
  ),
  arts AS (
    SELECT a.id FROM articles a JOIN raw_articles r ON r.id = a.raw_id
    WHERE r.keyword_id IN (SELECT id FROM sub) AND a.duplicate_of IS NULL
  )
  SELECT jsonb_build_object(
    'articles', coalesce((SELECT jsonb_agg(id) FROM arts), '[]'::jsonb),
    'entities', coalesce((SELECT jsonb_agg(DISTINCT m.entity_id) FROM mentions m WHERE m.article_id IN (SELECT id FROM arts)),
                         '[]'::jsonb)
  )
$$;

CREATE FUNCTION run_status()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path FROM CURRENT AS $$
  SELECT jsonb_build_object(
    'last', (SELECT jsonb_build_object('id', id, 'started_at', started_at, 'finished_at', finished_at,
                                       'status', status, 'stats', stats, 'warnings', warnings)
             FROM runs ORDER BY id DESC LIMIT 1),
    'alerts', to_jsonb(array_remove(ARRAY[
      CASE WHEN (SELECT count(*) FROM (SELECT status FROM runs WHERE status <> 'running' ORDER BY id DESC LIMIT 3) r
                 WHERE r.status = 'failed') = 3 THEN 'three_failed' END,
      CASE WHEN NOT EXISTS (SELECT 1 FROM articles WHERE created_at >= now() - interval '24 hours') THEN 'no_new_24h' END,
      CASE WHEN EXISTS (SELECT 1 FROM runs WHERE status = 'blocked' AND started_at >= now() - interval '24 hours')
           THEN 'blocked_24h' END
    ], NULL))
  )
$$;

REVOKE ALL ON FUNCTION graph_entities(text, int, text[]), graph_articles(text, int), entity_detail(bigint, text),
  article_detail(uuid), trend_list(), keyword_highlight(bigint), run_status() FROM PUBLIC;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    GRANT EXECUTE ON FUNCTION graph_entities(text, int, text[]), graph_articles(text, int), entity_detail(bigint, text),
      article_detail(uuid), trend_list(), keyword_highlight(bigint), run_status() TO anon, authenticated;
  END IF;
END $$;
