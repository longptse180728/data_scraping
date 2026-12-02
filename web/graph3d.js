// Dữ liệu cho chế độ 3D (3d-force-graph). Hàm thuần: dùng chung thang màu, kích thước và
// quy tắc bỏ bớt nút đứng riêng với chế độ 2D (graph.js).
import { NEUTRAL, heatColor, keepNodes, nodeSize } from "./graph.js";

export function to3dData(data, { layer = "press", maxIsolated = 40, topLabels = 15 } = {}) {
  const kept = keepNodes(data, maxIsolated);
  const labelIds = new Set(
    [...kept].sort((a, b) => (b.hot ?? 0) - (a.hot ?? 0)).slice(0, topLabels).map((n) => String(n.id)),
  );
  const keptIds = new Set(kept.map((n) => String(n.id)));
  const linkedIds = new Set();
  for (const e of data.edges) {
    const s = String(e.source);
    const t = String(e.target);
    if (s !== t && keptIds.has(s) && keptIds.has(t)) { linkedIds.add(s); linkedIds.add(t); }
  }
  const nodes = kept.map((n) => {
    const t = layer === "search" ? n.search : n.hot;
    const r = nodeSize(t ?? 0) / 3; // bán kính tương đối 1..5; 3d-force-graph lấy căn bậc ba của val
    return {
      id: String(n.id),
      label: n.label,
      kind: n.type,
      raw: n,
      color: t == null ? NEUTRAL : heatColor(t),
      val: r * r * r,
      showLabel: labelIds.has(String(n.id)),
      linked: linkedIds.has(String(n.id)),
    };
  });
  const ids = new Set(nodes.map((n) => n.id));
  const maxW = Math.max(1, ...data.edges.map((e) => e.weight ?? 1));
  const seen = new Set();
  const links = [];
  for (const e of data.edges) {
    const s = String(e.source);
    const t = String(e.target);
    const key = s < t ? `${s}|${t}` : `${t}|${s}`;
    if (s === t || !ids.has(s) || !ids.has(t) || seen.has(key)) continue;
    seen.add(key);
    links.push({ source: s, target: t, width: 0.5 + 2 * ((e.weight ?? 1) / maxW) });
  }
  return { nodes, links };
}
