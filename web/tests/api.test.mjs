import test from "node:test";
import assert from "node:assert/strict";
import { makeApi } from "../api.js";

function fakeFetch(status = 200, body = { ok: 1 }) {
  const calls = [];
  const f = async (url, init) => {
    calls.push({ url, init });
    return { ok: status < 400, status, json: async () => body };
  };
  return { f, calls };
}

test("rpc call shape with publishable key", async () => {
  const { f, calls } = fakeFetch();
  const api = makeApi("https://p.supabase.co", "sb_publishable_x", f);
  assert.deepEqual(await api.entities("7d", ["LOC"]), { ok: 1 });
  assert.equal(calls[0].url, "https://p.supabase.co/rest/v1/rpc/graph_entities");
  assert.equal(calls[0].init.method, "POST");
  assert.equal(calls[0].init.headers.apikey, "sb_publishable_x");
  assert.equal(calls[0].init.headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(calls[0].init.body), { p_window: "7d", p_limit: 500, p_types: ["LOC"] });
});

test("legacy JWT anon key also sends Authorization", async () => {
  const { f, calls } = fakeFetch();
  await makeApi("https://p.supabase.co", "eyJhbGciOi", f).entities("24h", []);
  assert.equal(calls[0].init.headers.Authorization, "Bearer eyJhbGciOi");
  assert.deepEqual(JSON.parse(calls[0].init.body).p_types, null);
});

test("other endpoints", async () => {
  const { f, calls } = fakeFetch();
  const api = makeApi("https://p.supabase.co", "k", f);
  await api.articles("30d");
  await api.entityDetail(5, "24h");
  await api.articleDetail("u1");
  await api.trends();
  await api.highlight(9);
  await api.status();
  assert.deepEqual(calls.map((c) => c.url.split("/rpc/")[1]),
    ["graph_articles", "entity_detail", "article_detail", "trend_list", "keyword_highlight", "run_status"]);
  assert.deepEqual(JSON.parse(calls[1].init.body), { p_entity_id: 5, p_window: "24h" });
});

test("http error throws", async () => {
  const { f } = fakeFetch(500);
  await assert.rejects(makeApi("https://p.supabase.co", "k", f).trends(), /trend_list: HTTP 500/);
});
