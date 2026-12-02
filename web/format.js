const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(s) {
  return s == null ? "" : String(s).replace(/[&<>"']/g, (c) => ESC[c]);
}

export function formatTraffic(n) {
  if (n == null) return "—";
  const short = (v) => String(Number(v.toFixed(1)));
  if (n >= 1e6) return `${short(n / 1e6)}M+`;
  if (n >= 1e3) return `${short(n / 1e3)}K+`;
  return `${n}+`;
}

export function formatTime(iso, now = new Date()) {
  if (!iso) return "";
  const minutes = Math.round((now - new Date(iso)) / 60000);
  if (minutes < 60) return `${Math.max(minutes, 0)} phút trước`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} giờ trước`;
  return `${Math.round(hours / 24)} ngày trước`;
}
