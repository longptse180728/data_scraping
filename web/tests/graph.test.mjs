import test from "node:test";
import assert from "node:assert/strict";
import { EDGE, NEUTRAL, buildGraph, heatColor, nodeSize, normalizeArticles } from "../graph.js";

class FakeGraph {
  constructor() { this.nodes = new Map(); this.edges = new Map(); }
  addNode(k, a) { this.nodes.set(k, a); }
  hasNode(k) { return this.nodes.has(k); }
  addEdge(s, t, a) { this.edges.set(`${s}|${t}`, a); }
  hasEdge(s, t) { return this.edges.has(`${s}|${t}`) || this.edges.has(`${t}|${s}`); }
  get order() { return this.nodes.size; }
  get size() { return this.edges.size; }
}

test("heatColor: nền tối, càng nóng càng sáng", () => {
  assert.equal(heatColor(0), "rgb(92,64,51)");
  assert.equal(heatColor(1), "rgb(255,236,170)");
  assert.equal(heatColor(0.5), "rgb(225,129,39)");
  assert.equal(heatColor(7), "rgb(255,236,170)");
  assert.equal(heatColor(NaN), "rgb(92,64,51)");
});

test("NEUTRAL và màu cạnh hợp nền tối", () => {
  assert.equal(NEUTRAL, "#4b5363");
  assert.equal(EDGE, "#2a3140");
});

test("nodeSize", () => {
  assert.equal(nodeSize(0), 3);
  assert.equal(nodeSize(1), 15);
});

const DATA = {
  nodes: [
    { id: 1, label: "SJC", type: "ORG", hot: 1, search: null },
    { id: 2, label: "Hà Nội", type: "LOC", hot: 0, search: 0.5 },
  ],
  edges: [
    { source: 1, target: 2, weight: 2 },
    { source: 1, target: 3, weight: 1 },
    { source: 2, target: 1, weight: 1 },
  ],
};

test("buildGraph press layer", () => {
  const g = buildGraph(FakeGraph, DATA, { rand: () => 0.5 });
  assert.equal(g.order, 2);
  assert.equal(g.size, 1);
  const n1 = g.nodes.get("1");
  assert.equal(n1.color, heatColor(1));
  assert.equal(n1.size, 15);
  assert.equal(n1.label, "SJC");
  assert.equal(n1.x, 0.5);
  assert.equal(g.edges.get("1|2").size, 3.5);
});

test("buildGraph search layer uses neutral when missing", () => {
  const g = buildGraph(FakeGraph, DATA, { layer: "search", rand: () => 0 });
  assert.equal(g.nodes.get("1").color, NEUTRAL);
  assert.equal(g.nodes.get("2").color, heatColor(0.5));
});

test("normalizeArticles", () => {
  const d = normalizeArticles({ nodes: [{ id: "u1", label: "A", degree: 4 }, { id: "u2", label: "B", degree: 1 }], edges: [] });
  assert.deepEqual(d.nodes.map((n) => [n.hot, n.type, n.search]), [[1, "ARTICLE", null], [0.25, "ARTICLE", null]]);
});

test("buildGraph giữ mọi nút có liên kết, chỉ giữ maxIsolated nút đứng riêng nóng nhất", () => {
  const data = {
    nodes: [
      { id: 1, label: "A", hot: 0.1 }, { id: 2, label: "B", hot: 0.2 },
      { id: 3, label: "C", hot: 0.9 }, { id: 4, label: "D", hot: 0.5 }, { id: 5, label: "E", hot: 0.3 },
    ],
    edges: [{ source: 1, target: 2, weight: 1 }, { source: 4, target: 99, weight: 1 }],
  };
  const g = buildGraph(FakeGraph, data, { rand: () => 0, maxIsolated: 2 });
  assert.deepEqual([...g.nodes.keys()].sort(), ["1", "2", "3", "4"]);
  assert.equal(g.size, 1);
});
