import test from "node:test";
import assert from "node:assert/strict";
import { NEUTRAL, heatColor } from "../graph.js";
import { to3dData } from "../graph3d.js";

const DATA = {
  nodes: [
    { id: 1, label: "Hà Nội", type: "LOC", hot: 1, search: null },
    { id: 2, label: "UEFA", type: "ORG", hot: 0.5, search: 0.8 },
    { id: 3, label: "Bóng đá", type: "TOPIC", hot: 0.2, search: null },
    { id: 4, label: "Đứng riêng nóng", type: "LOC", hot: 0.9, search: null },
    { id: 5, label: "Đứng riêng nguội", type: "LOC", hot: 0.1, search: null },
  ],
  edges: [
    { source: 1, target: 2, weight: 4 },
    { source: 2, target: 3, weight: 1 },
    { source: 3, target: 2, weight: 1 },
    { source: 1, target: 99, weight: 1 },
  ],
};

test("to3dData: nút, màu, kích thước và liên kết", () => {
  const d = to3dData(DATA, { maxIsolated: 1, topLabels: 2 });
  assert.deepEqual(d.nodes.map((n) => n.id), ["1", "2", "3", "4"]);
  const n1 = d.nodes[0];
  assert.equal(n1.color, heatColor(1));
  assert.equal(n1.kind, "LOC");
  assert.equal(n1.raw, DATA.nodes[0]);
  assert.ok(n1.val > d.nodes[2].val); // nóng hơn thì to hơn
  assert.equal(d.links.length, 2); // bỏ cạnh trùng chiều ngược và cạnh tới nút không có
  assert.deepEqual(d.links[0], { source: "1", target: "2", width: 2.5 });
});

test("to3dData: chỉ topLabels nút nóng nhất hiện nhãn cố định", () => {
  const d = to3dData(DATA, { maxIsolated: 1, topLabels: 2 });
  assert.deepEqual(d.nodes.filter((n) => n.showLabel).map((n) => n.label), ["Hà Nội", "Đứng riêng nóng"]);
});

test("to3dData: lớp tìm kiếm dùng màu trung tính khi thiếu dữ liệu", () => {
  const d = to3dData(DATA, { layer: "search", maxIsolated: 1, topLabels: 0 });
  assert.equal(d.nodes[0].color, NEUTRAL);
  assert.equal(d.nodes[1].color, heatColor(0.8));
});

test("to3dData: đánh dấu nút có liên kết để camera chỉ căn khung theo chúng", () => {
  const d = to3dData(DATA, { maxIsolated: 1, topLabels: 0 });
  assert.deepEqual(d.nodes.filter((n) => n.linked).map((n) => n.id), ["1", "2", "3"]);
});
