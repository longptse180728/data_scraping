import Graph from "https://cdn.jsdelivr.net/npm/graphology@0.26.0/+esm";
import Sigma from "https://cdn.jsdelivr.net/npm/sigma@3.0.2/+esm";
import forceAtlas2 from "https://cdn.jsdelivr.net/npm/graphology-layout-forceatlas2@0.10.1/+esm";
import { SUPABASE_ANON_KEY, SUPABASE_URL } from "./config.js";
import { makeApi } from "./api.js";
import { escapeHtml, formatTime, formatTraffic } from "./format.js";
import { EDGE, buildGraph, normalizeArticles } from "./graph.js";
import { to3dData } from "./graph3d.js";

const api = makeApi(SUPABASE_URL, SUPABASE_ANON_KEY);
const $ = (id) => document.getElementById(id);
const state = { mode: "entities", view: "2d", spin: false, window: "24h", layer: "press", search: "", highlight: null, keyword: null };
let renderer = null; // sigma (2D)
let graph = null;
let fg = null; // 3d-force-graph (3D)
let fgResize = null;
let lib3d = null;
let autoFitPending = false; // căn khung một lần khi bố cục dừng, trừ khi người dùng đã tự điều khiển camera
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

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

function isDim(id, label) {
  const q = state.search.trim().toLowerCase();
  return Boolean((state.highlight && !state.highlight.has(id)) || (q && !String(label).toLowerCase().includes(q)));
}

function nodeReducer(node, data) {
  return isDim(node, data.label) ? { ...data, color: C.dim, label: "", zIndex: 0 } : { ...data, zIndex: 1 };
}

function edgeReducer(edge, data) {
  if (!state.highlight) return data;
  const [s, t] = graph.extremities(edge);
  return state.highlight.has(s) && state.highlight.has(t) ? data : { ...data, hidden: true };
}

function kill2d() {
  if (renderer) renderer.kill();
  renderer = null;
  graph = null;
}

function kill3d() {
  if (!fg) return;
  fgResize?.disconnect();
  fg.pauseAnimation();
  fg._destructor();
  $("graph").innerHTML = "";
  fg = null;
}

function render2d(data) {
  kill3d();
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
    // ô lưới nhãn lớn hơn, mật độ thấp hơn: tránh nhãn hai nút nóng sát nhau chồng lên nhau
    labelGridCellSize: 160,
    labelDensity: 0.6,
    defaultEdgeColor: EDGE,
    defaultDrawNodeHover: drawHover,
    nodeReducer,
    edgeReducer,
  });
  renderer.on("clickNode", ({ node }) => showDetail(node, graph.getNodeAttributes(node)));
  renderer.on("enterNode", () => { $("graph").style.cursor = "pointer"; });
  renderer.on("leaveNode", () => { $("graph").style.cursor = ""; });
}

// ---------- 3D (3d-force-graph trên three.js; chỉ tải khi chọn 3D)
async function load3d() {
  if (!lib3d) {
    const [mod, THREE] = await Promise.all([
      import("https://cdn.jsdelivr.net/npm/3d-force-graph@1.80.2/+esm"),
      // cùng URL three mà 3d-force-graph@1.80.2 dùng: một bản three duy nhất trên trang
      import("https://cdn.jsdelivr.net/npm/three@0.187.0/+esm"),
    ]);
    lib3d = { ForceGraph3D: mod.default, THREE };
  }
  return lib3d;
}

// Nhãn chữ nổi cho các nút nóng nhất: canvas → sprite, luôn quay về phía camera.
function textSprite(THREE, text) {
  const fontPx = 44;
  const font = `500 ${fontPx}px ${FONT}`;
  const c = document.createElement("canvas");
  const ctx = c.getContext("2d");
  ctx.font = font;
  c.width = Math.ceil(ctx.measureText(text).width) + 28;
  c.height = fontPx + 22;
  ctx.font = font;
  ctx.fillStyle = "rgba(10, 13, 20, 0.78)";
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.fillStyle = C.ink;
  ctx.textBaseline = "middle";
  ctx.fillText(text, 14, c.height / 2 + 2);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  const h = 26; // chiều cao nhãn theo đơn vị của khối 3D (khối rộng khoảng 400 đơn vị)
  sprite.scale.set((h * c.width) / c.height, h, 1);
  sprite.center.set(-0.12, 0.5); // đặt nhãn bên phải nút
  return sprite;
}

const linkEnd = (x) => (typeof x === "object" ? x.id : x);

function focusNode(n) {
  autoFitPending = false;
  showDetail(n.id, { kind: n.kind, raw: n.raw });
  const len = Math.hypot(n.x, n.y, n.z) || 1;
  const k = 1 + 160 / len;
  fg.cameraPosition({ x: n.x * k, y: n.y * k, z: n.z * k }, n, reducedMotion ? 0 : 900);
}

async function render3d(data) {
  kill2d();
  const el = $("graph");
  let lib;
  try {
    lib = await load3d();
  } catch (e) {
    $("detail").innerHTML = `<p class="muted">Không tải được thư viện 3D: ${escapeHtml(e.message)}</p>`;
    return;
  }
  const { ForceGraph3D, THREE } = lib;
  const d = to3dData(data, { layer: state.layer });
  $("empty").hidden = d.nodes.length > 0;
  if (!fg) {
    fg = new ForceGraph3D(el, { controlType: "orbit" })
      .backgroundColor(tok("--p-bg", "#0a0d14"))
      .showNavInfo(false)
      .nodeRelSize(5)
      // Tính trước bố cục (chưa vẽ) rồi dừng theo số bước, không theo thời gian: máy chậm hay tab chạy nền
      // vẫn ra cùng một bố cục đã giãn đều, không bị dồn cục.
      .warmupTicks(150)
      .cooldownTicks(80)
      .nodeOpacity(0.95)
      .nodeResolution(12)
      .linkOpacity(0.45)
      .linkWidth(0)
      .nodeThreeObjectExtend(true)
      .onNodeClick(focusNode)
      .onNodeHover((n) => { el.style.cursor = n ? "pointer" : ""; });
    fg.controls().autoRotateSpeed = 0.8;
    if (new URLSearchParams(location.search).has("debug")) window.__trinhsat3d = fg; // chỉ để kiểm tra (?debug=1)
    fg.controls().addEventListener("start", () => { autoFitPending = false; }); // người dùng kéo/cuộn
    fgResize = new ResizeObserver(() => fg?.width(el.clientWidth).height(el.clientHeight));
    fgResize.observe(el);
  }
  autoFitPending = true;
  fg.width(el.clientWidth).height(el.clientHeight)
    .nodeLabel((n) => `<span class="tip3d">${escapeHtml(n.label)}</span>`)
    .nodeVal("val")
    .nodeColor((n) => (isDim(n.id, n.label) ? C.dim : n.color))
    .linkColor(() => "#3a4356")
    .linkVisibility((l) => !state.highlight
      || (state.highlight.has(linkEnd(l.source)) && state.highlight.has(linkEnd(l.target))))
    .nodeThreeObject((n) => (n.showLabel ? textSprite(THREE, n.label) : null))
    .onEngineStop(() => { if (autoFitPending) { autoFitPending = false; fit3d(); } })
    .graphData({ nodes: d.nodes, links: d.links });
  setSpin(state.spin && !reducedMotion);
}

// Căn khung theo các nút có liên kết: vài nút đứng riêng bị đẩy rất xa sẽ làm khối chính nhỏ lại.
function fit3d() {
  fg?.zoomToFit(reducedMotion ? 0 : 600, 30, (n) => n.linked);
}

function setSpin(on) {
  state.spin = on;
  $("spin").setAttribute("aria-pressed", String(on));
  if (fg) fg.controls().autoRotate = on;
}

// Vẽ lại phần mờ/sáng (làm nổi bật theo từ khóa, ô tìm) cho chế độ đang hiện.
function refreshView() {
  if (fg) {
    fg.nodeColor(fg.nodeColor());
    fg.linkVisibility(fg.linkVisibility());
  } else {
    renderer?.refresh();
  }
}

async function render() {
  $("types-box").hidden = state.mode !== "entities";
  $("tools3d").hidden = state.view !== "3d";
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
  if (state.view === "3d") await render3d(data);
  else render2d(data);
  if (state.keyword) await applyHighlight(state.keyword);
}

const articleItem = (a, extra = "") => `<li><a class="link" href="${escapeHtml(a.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(a.title)}</a>
  <span class="meta">${escapeHtml(a.source_name)}${extra}</span></li>`;

async function showDetail(node, attrs) {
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
  refreshView();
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
bindSeg("view", "view");
$("spin").addEventListener("click", () => setSpin(!state.spin));
$("fit3d").addEventListener("click", fit3d);
if (reducedMotion) {
  $("spin").disabled = true;
  $("spin").title = "Tắt vì máy đang bật chế độ giảm chuyển động";
}
$("types").addEventListener("change", render);
$("search").addEventListener("input", (e) => { state.search = e.target.value; refreshView(); });

// ?view=3d mở thẳng chế độ 3D (chia sẻ link, chụp kiểm tra)
if (new URLSearchParams(location.search).get("view") === "3d") {
  state.view = "3d";
  $("view").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === "3d")));
}

await Promise.all([loadStatus(), loadTrends(), render()]);
