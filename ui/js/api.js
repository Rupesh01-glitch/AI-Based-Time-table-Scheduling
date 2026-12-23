/**
 * Typed-style API client attaching active actor headers to every request.
 */

let currentRole = "admin";
let currentUsername = "ui_admin";

export function setActorContext(roleCode, username) {
  currentRole = roleCode;
  currentUsername = username || `${roleCode}_user`;
}

export function getActorRole() {
  return currentRole;
}

async function request(method, url, body = undefined) {
  const headers = {
    "X-Actor-Role": currentRole,
    "X-Actor-Name": currentUsername,
  };
  const opts = { method, headers };
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch(url, opts);
  const contentType = resp.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await resp.json()
    : await resp.text();
  if (!resp.ok) {
    const msg = (data && data.error) ? data.error : `HTTP ${resp.status}`;
    throw new Error(msg);
  }
  return data;
}

export const api = {
  getMeta: () => request("GET", "/api/meta"),
  getConfig: () => request("GET", "/api/config"),
  updateConfig: (overrides) => request("PUT", "/api/config", overrides),
  getRoles: () => request("GET", "/api/roles"),
  getAudit: (limit = 80) => request("GET", `/api/audit?limit=${limit}`),

  listEntities: (type) => request("GET", `/api/entities/${type}`),
  createEntity: (type, payload) => request("POST", `/api/entities/${type}`, payload),
  updateEntity: (type, id, payload) => request("PUT", `/api/entities/${type}/${id}`, payload),
  deleteEntity: (type, id) => request("DELETE", `/api/entities/${type}/${id}`),
  importEntities: (type, payload) => request("POST", `/api/entities/${type}/import`, payload),

  listRoomBlocks: (roomId, includeInactive = false) =>
    request("GET", `/api/rooms/${roomId}/blocks${includeInactive ? "?include_inactive=true" : ""}`),
  createRoomBlock: (roomId, payload) => request("POST", `/api/rooms/${roomId}/blocks`, payload),
  updateRoomBlock: (blockId, payload) => request("PATCH", `/api/rooms/blocks/${blockId}`, payload),
  deleteRoomBlock: (blockId) => request("DELETE", `/api/rooms/blocks/${blockId}`),

  listRuns: (status = "") => request("GET", status ? `/api/runs?status=${encodeURIComponent(status)}` : "/api/runs"),
  getRun: (id) => request("GET", `/api/runs/${id}`),
  generateRun: (payload) => request("POST", "/api/runs/generate", payload),
  setRunStatus: (id, status) => request("PATCH", `/api/runs/${id}/status`, { status }),
  validateMove: (id, payload) => request("POST", `/api/runs/${id}/validate-move`, payload),
  saveOverride: (id, payload) => request("POST", `/api/runs/${id}/override`, payload),
  diffRuns: (baseId, targetId) => request("GET", `/api/runs/diff?base=${baseId}&target=${targetId}`),
  exportUrl: (id, formatId) => `/api/runs/${id}/export/${encodeURIComponent(formatId)}`,
};

export async function downloadExport(runId, formatId) {
  const resp = await fetch(api.exportUrl(runId, formatId), {
    headers: {
      "X-Actor-Role": currentRole,
      "X-Actor-Name": currentUsername,
    },
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
    throw new Error(err.error || `Export failed (${resp.status})`);
  }
  const blob = await resp.blob();
  const cd = resp.headers.get("content-disposition") || "";
  const match = cd.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : `timetable-${runId}.${formatId}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
