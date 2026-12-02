import test from "node:test";
import assert from "node:assert/strict";
import { escapeHtml, formatTime, formatTraffic } from "../format.js";

test("escapeHtml", () => {
  assert.equal(escapeHtml('<a href="x">Tôm & Cá\'s</a>'), "&lt;a href=&quot;x&quot;&gt;Tôm &amp; Cá&#39;s&lt;/a&gt;");
  assert.equal(escapeHtml(null), "");
});

test("formatTraffic", () => {
  assert.equal(formatTraffic(500), "500+");
  assert.equal(formatTraffic(2000), "2K+");
  assert.equal(formatTraffic(1500), "1.5K+");
  assert.equal(formatTraffic(2000000), "2M+");
  assert.equal(formatTraffic(null), "—");
});

test("formatTime", () => {
  const now = new Date("2026-12-02T10:00:00Z");
  assert.equal(formatTime("2026-12-02T09:30:00Z", now), "30 phút trước");
  assert.equal(formatTime("2026-12-02T07:00:00Z", now), "3 giờ trước");
  assert.equal(formatTime("2026-11-29T10:00:00Z", now), "3 ngày trước");
  assert.equal(formatTime(null, now), "");
});
