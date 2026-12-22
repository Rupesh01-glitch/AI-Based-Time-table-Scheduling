/**
 * Small shared client utilities: escaping, permission checks, deterministic colors, toasts.
 */

export function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function can(meta, permission) {
  return Boolean(meta && meta.actor && meta.actor.permissions.includes(permission));
}

const PALETTE = [
  ["#eef2ff", "#4f46e5"],
  ["#ecfdf5", "#059669"],
  ["#fffbeb", "#d97706"],
  ["#fdf2f8", "#db2777"],
  ["#ecfeff", "#0891b2"],
  ["#f5f3ff", "#7c3aed"],
];

export function colorForKey(key) {
  const s = String(key || "default");
  let hash = 0;
  for (let i = 0; i < s.length; i++) {
    hash = (hash * 31 + s.charCodeAt(i)) >>> 0;
  }
  return PALETTE[hash % PALETTE.length];
}

export function showToast(message, kind = "info") {
  const root = document.getElementById("toast-root");
  if (!root) return;
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = message;
  root.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

export function statusBadge(meta, status) {
  const label = (meta && meta.ui && meta.ui.status_labels && meta.ui.status_labels[status]) || status;
  return `<span class="badge badge-${esc(status)}">${esc(label)}</span>`;
}
