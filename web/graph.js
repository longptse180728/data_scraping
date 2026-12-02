// Nền tối (#0a0d14): nút càng nóng càng sáng — nâu trầm → cam → hổ phách → vàng nhạt. Không dùng tím.
export const HEAT_STOPS = [[92, 64, 51], [205, 92, 42], [245, 166, 35], [255, 236, 170]];
export const NEUTRAL = "#4b5363"; // nút không có dữ liệu ở lớp đang xem
export const EDGE = "#2a3140";

export function clamp01(t) {
  return Number.isFinite(t) ? Math.min(1, Math.max(0, t)) : 0;
}

export function heatColor(t) {
  const x = clamp01(t) * (HEAT_STOPS.length - 1);
  const i = Math.min(Math.floor(x), HEAT_STOPS.length - 2);
  const f = x - i;
  const [a, b] = [HEAT_STOPS[i], HEAT_STOPS[i + 1]];
  const c = a.map((v, k) => Math.round(v + (b[k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}

export function nodeSize(t) {
  return 3 + 12 * clamp01(t);
}

export function normalizeArticles(data) {
  const maxDeg = Math.max(1, ...data.nodes.map((n) => n.degree ?? 0));
  return {
    nodes: data.nodes.map((n) => ({ ...n, type: "ARTICLE", hot: (n.degree ?? 0) / maxDeg, search: null })),
    edges: data.edges,
  };
}

// Nút không có liên kết bị bố cục đẩy ra thành một vòng lớn che các cụm: chỉ giữ maxIsolated nút nóng nhất.
export function keepNodes(data, maxIsolated) {
  const ids = new Set(data.nodes.map((n) => String(n.id)));
  const linked = new Set();
  for (const e of data.edges) {
    const s = String(e.source);
    const t = String(e.target);
    if (s !== t && ids.has(s) && ids.has(t)) { linked.add(s); linked.add(t); }
  }
  const isolated = data.nodes.filter((n) => !linked.has(String(n.id)))
    .sort((a, b) => (b.hot ?? 0) - (a.hot ?? 0))
    .slice(0, maxIsolated)
    .map((n) => String(n.id));
  const keep = new Set([...linked, ...isolated]);
  return data.nodes.filter((n) => keep.has(String(n.id)));
}

export function buildGraph(Graph, data, { layer = "press", rand = Math.random, maxIsolated = 40 } = {}) {
  const g = new Graph({ type: "undirected", multi: false });
  for (const n of keepNodes(data, maxIsolated)) {
    const t = layer === "search" ? n.search : n.hot;
    g.addNode(String(n.id), {
      label: n.label,
      x: rand(),
      y: rand(),
      size: nodeSize(t ?? 0),
      color: t == null ? NEUTRAL : heatColor(t),
      kind: n.type,
      raw: n,
    });
  }
  const maxW = Math.max(1, ...data.edges.map((e) => e.weight ?? 1));
  for (const e of data.edges) {
    const s = String(e.source);
    const t = String(e.target);
    if (s === t || !g.hasNode(s) || !g.hasNode(t) || g.hasEdge(s, t)) continue;
    g.addEdge(s, t, { size: 0.5 + 3 * ((e.weight ?? 1) / maxW), color: EDGE });
  }
  return g;
}
