export function makeApi(url, key, fetchImpl = fetch) {
  const headers = { apikey: key, "Content-Type": "application/json" };
  if (key.startsWith("eyJ")) headers.Authorization = `Bearer ${key}`; // anon key kiểu JWT (cũ)

  async function rpc(name, args = {}) {
    const res = await fetchImpl(`${url}/rest/v1/rpc/${name}`, { method: "POST", headers, body: JSON.stringify(args) });
    if (!res.ok) throw new Error(`${name}: HTTP ${res.status}`);
    return res.json();
  }

  return {
    entities: (window, types) => rpc("graph_entities", { p_window: window, p_limit: 500, p_types: types?.length ? types : null }),
    articles: (window) => rpc("graph_articles", { p_window: window, p_limit: 500 }),
    entityDetail: (id, window) => rpc("entity_detail", { p_entity_id: id, p_window: window }),
    articleDetail: (id) => rpc("article_detail", { p_article_id: id }),
    trends: () => rpc("trend_list"),
    highlight: (keywordId) => rpc("keyword_highlight", { p_keyword_id: keywordId }),
    status: () => rpc("run_status"),
  };
}
