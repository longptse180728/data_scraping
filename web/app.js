import Graph from "https://cdn.jsdelivr.net/npm/graphology@0.26.0/+esm";
import Sigma from "https://cdn.jsdelivr.net/npm/sigma@3.0.2/+esm";
import forceAtlas2 from "https://cdn.jsdelivr.net/npm/graphology-layout-forceatlas2@0.10.1/+esm";
import { SUPABASE_ANON_KEY, SUPABASE_URL } from "./config.js";
import { makeApi } from "./api.js";
import { escapeHtml, formatTime, formatTraffic } from "./format.js";
import { EDGE, buildGraph, normalizeArticles } from "./graph.js";

const api = makeApi(SUPABASE_URL, SUPABASE_ANON_KEY);
const $ = (id) => document.getElementById(id);
const state = { mode: "entities", window: "24h", layer: "press", search: "", highlight: null, keyword: null };
let renderer = null;
let graph = null;

// Màu canvas lấy từ token của trang (sigma vẽ trên canvas, không đọc được biến CSS).
const css = getComputedStyle(document.documentElement);
const tok = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
const C = {
  ink: tok("--p-ink", "#e9edf3"),
  surface: tok("--p-surface", "#131824"),
  action: tok("--p-action", "#5ab9fc"),
  dim: "#1f2533",
};
const FONT = '"Host Grotesk", system-ui, sans-serif';

const TYPE_LABEL = { PERSON: "Người", ORG: "Tổ chức", LOC: "Địa danh", EVENT: "Sự kiện", TOPIC: "Chủ đề", ARTICLE: "Bài báo" };
const ALERT_LABEL = { three_failed: "3 lượt liên tiếp thất bại", no_new_24h: "24 giờ không có bài mới", blocked_24h: "Bị Google chặn trong 24 giờ" };
const STATUS_LABEL = { ok: "ổn", partial: "có cảnh báo", blocked: "bị chặn", failed: "thất bại", running: "đang chạy" };

function selectedTypes() {
  return [...document.querySelectorAll("#types input:checked")].map((i) => i.value);
}

// Nhãn khi rê chuột: hộp tối, chữ sáng, vòng màu nhấn quanh nút.
function drawHover(ctx, data, settings) {
  const size = settings.labelSize;
  ctx.font = `${settings.labelWeight} ${size}px ${settings.labelFont}`;
  const label = data.label || "";
  const w = ctx.measureText(label).width + 16;
  const h = size + 12;
  const x = data.x + data.size + 6;
  const y = data.y - h / 2;
  ctx.beginPath();
  ctx.arc(data.x, data.y, data.size + 3, 0, Math.PI * 2);
  ctx.lineWidth = 2;
  ctx.strokeStyle = C.action;
  ctx.stroke();
  if (!label) return;
  ctx.fillStyle = C.surface;
  ctx.strokeStyle = EDGE;
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = C.ink;
  ctx.textBaseline = "middle";
  ctx.fillText(label, x + 8, data.y);
}

function nodeReducer(node, data) {
  const q = state.search.trim().toLowerCase();
  const dim = (state.highlight && !state.highlight.has(node)) || (q && !String(data.label).toLowerCase().includes(q));
  return dim ? { ...data, color: C.dim, label: "", zIndex: 0 } : { ...data, zIndex: 1 };
}

function edgeReducer(edge, data) {
  if (!state.highlight) return data;
  const [s, t] = graph.extremities(edge);
  return state.highlight.has(s) && state.highlight.has(t) ? data : { ...data, hidden: true };
}

async function render() {
  $("types-box").hidden = state.mode !== "entities";
  let data;
  try {
    const types = selectedTypes();
    data = state.mode === "entities"
      ? await api.entities(state.window, types.length === 5 ? [] : types)
      : normalizeArticles(await api.articles(state.window));
  } catch (e) {
    $("detail").innerHTML = `<p class="muted">Không tải được dữ liệu: ${escapeHtml(e.message)}</p>`;
    return;
  }
  graph = buildGraph(Graph, data, { layer: state.layer });
  $("empty").hidden = graph.order > 0;
  if (graph.order > 1) {
    forceAtlas2.assign(graph, { iterations: 150, settings: { ...forceAtlas2.inferSettings(graph), slowDown: 5 } });
  }
  if (renderer) renderer.kill();
  renderer = new Sigma(graph, $("graph"), {
    labelFont: FONT,
    labelWeight: "500",
    labelSize: 13,
    labelColor: { color: C.ink },
    labelRenderedSizeThreshold: 7,
    defaultEdgeColor: EDGE,
    defaultDrawNodeHover: drawHover,
    nodeReducer,
    edgeReducer,
  });
  renderer.on("clickNode", ({ node }) => showDetail(node));
  renderer.on("enterNode", () => { $("graph").style.cursor = "pointer"; });
  renderer.on("leaveNode", () => { $("graph").style.cursor = ""; });
  if (state.keyword) await applyHighlight(state.keyword);
}

const articleItem = (a, extra = "") => `<li><a class="link" href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title)}</a>
  <span class="meta">${escapeHtml(a.source_name)}${extra}</span></li>`;

async function showDetail(node) {
  const attrs = graph.getNodeAttributes(node);
  const box = $("detail");
  box.innerHTML = `<p class="muted">Đang tải…</p>`;
  try {
    if (attrs.kind === "ARTICLE") {
      const d = await api.articleDetail(node);
      const a = d.article;
      box.innerHTML = `<div class="detail">
        <p class="kind">Bài báo · ${escapeHtml(a.source_name)} · ${escapeHtml(formatTime(a.published_at))}</p>
        <h3><a class="link" href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title)}</a></h3>
        <h4>Thực thể</h4>
        <div class="tags">${d.entities.map((e) => `<span class="tag">${escapeHtml(e.name)}</span>`).join("") || '<span class="muted">Chưa có</span>'}</div>
        <h4>Bài liên quan</h4>
        <ul>${d.related.map((r) => articleItem(r, ` · liên quan ${(r.strength * 100).toFixed(0)}%`)).join("") || '<li class="muted">Chưa có</li>'}</ul>
      </div>`;
    } else {
      const d = await api.entityDetail(Number(node), state.window);
      const h = d.hot || {};
      const traffic = attrs.raw.traffic != null ? `<p class="kind">${escapeHtml(formatTraffic(attrs.raw.traffic))} lượt tìm trên Google</p>` : "";
      box.innerHTML = `<div class="detail">
        <p class="kind">${escapeHtml(TYPE_LABEL[d.entity.type] || d.entity.type)}</p>
        <h3>${escapeHtml(d.entity.name)}</h3>
        <dl class="stats">
          <div><dt>Độ nóng</dt><dd>${((h.score_norm ?? 0) * 100).toFixed(0)}</dd></div>
          <div><dt>Bài</dt><dd>${h.n_articles ?? 0}</dd></div>
          <div><dt>Nguồn</dt><dd>${h.n_sources ?? 0}</dd></div>
        </dl>
        ${traffic}
        <h4>Bài báo</h4>
        <ul>${d.articles.map((a) => articleItem(a, ` · ${escapeHtml(formatTime(a.published_at))}`)).join("") || '<li class="muted">Chưa có</li>'}</ul>
      </div>`;
    }
  } catch (e) {
    box.innerHTML = `<p class="muted">Lỗi: ${escapeHtml(e.message)}</p>`;
  }
}

async function applyHighlight(keywordId) {
  if (!keywordId) {
    state.highlight = null;
  } else {
    const h = await api.highlight(keywordId);
    const ids = state.mode === "entities" ? h.entities : h.articles;
    state.highlight = new Set(ids.map(String));
  }
  renderer?.refresh();
}

async function loadTrends() {
  let list = [];
  try {
    list = await api.trends();
  } catch (e) {
    $("trends").innerHTML = `<li class="empty-row">Không tải được: ${escapeHtml(e.message)}</li>`;
    return;
  }
  $("trends").innerHTML = list.map((k) => `<li><button type="button" data-id="${k.id}" aria-pressed="false">
      <span>${k.pinned ? "Tự nhập · " : ""}${escapeHtml(k.term)}</span>
      <span class="n">${escapeHtml(formatTraffic(k.traffic))} · ${k.n_articles} bài</span></button></li>`).join("")
    || '<li class="empty-row">Chưa có từ khóa.</li>';
  $("trends").querySelectorAll("button").forEach((b) => b.addEventListener("click", async () => {
    const id = Number(b.dataset.id);
    state.keyword = state.keyword === id ? null : id;
    $("trends").querySelectorAll("button").forEach((x) =>
      x.setAttribute("aria-pressed", String(Number(x.dataset.id) === state.keyword)));
    await applyHighlight(state.keyword);
  }));
}

async function loadStatus() {
  try {
    const s = await api.status();
    const last = s.last;
    const alerts = s.alerts.map((a) => `<span class="alert">⚠ ${escapeHtml(ALERT_LABEL[a] || a)}</span>`).join("");
    $("status").innerHTML = last
      ? `Lượt gần nhất: <b>${escapeHtml(STATUS_LABEL[last.status] || last.status)}</b> · ${escapeHtml(formatTime(last.started_at))} · <span class="num">${last.stats.articles_new ?? 0}</span> bài mới${alerts}`
      : `Chưa có lượt chạy nào${alerts}`;
  } catch (e) {
    $("status").textContent = `Không đọc được trạng thái: ${e.message}`;
  }
}

function bindSeg(id, key) {
  $(id).querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
    $(id).querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    state[key] = b.dataset.v;
    render();
  }));
}

bindSeg("mode", "mode");
bindSeg("window", "window");
bindSeg("layer", "layer");
$("types").addEventListener("change", render);
$("search").addEventListener("input", (e) => { state.search = e.target.value; renderer?.refresh(); });

await Promise.all([loadStatus(), loadTrends(), render()]);
