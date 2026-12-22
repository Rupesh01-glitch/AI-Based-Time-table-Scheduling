/**
 * Configuration, Feature Flags, Constraint Plugins, RBAC Matrix, and Audit Log viewer.
 */

import { api } from "../api.js";
import { can, esc, showToast } from "../utils.js";

export async function renderSettingsView(root, state, reloadAll) {
  const { meta } = state;
  const cfg = await api.getConfig();
  const canWriteConfig = can(meta, "config:write");
  const canAudit = can(meta, "audit:read");
  const auditEvents = canAudit ? (await api.getAudit(40)).events : [];

  const flagRows = Object.entries(cfg.feature_flags).map(([key, enabled]) => `
    <tr>
      <td><code>${esc(key)}</code></td>
      <td><input type="checkbox" data-flag="${esc(key)}" ${enabled ? "checked" : ""} ${canWriteConfig ? "" : "disabled"}></td>
    </tr>
  `).join("");

  const constraintRows = meta.constraints.map((c) => {
    const current = cfg.constraints[c.id] || {};
    const enabled = current.enabled !== undefined ? current.enabled : c.default_enabled;
    const weight = current.weight !== undefined ? current.weight : c.default_weight;
    return `<tr>
      <td><code>${esc(c.id)}</code></td>
      <td><span class="badge badge-${esc(c.kind)}">${esc(c.kind)}</span></td>
      <td>${esc(c.description)}</td>
      <td><input type="checkbox" data-c-enabled="${esc(c.id)}" ${enabled ? "checked" : ""} ${canWriteConfig ? "" : "disabled"}></td>
      <td>${c.kind === "soft" ? `<input type="number" step="0.5" min="0" class="ctrl" style="width:80px;" data-c-weight="${esc(c.id)}" value="${weight}" ${canWriteConfig ? "" : "disabled"}>` : "—"}</td>
    </tr>`;
  }).join("");

  const roleRows = meta.roles.map((r) => `
    <tr>
      <td><strong>${esc(r.label)}</strong><br><code>${esc(r.code)}</code></td>
      <td>${esc(r.description)}</td>
      <td>${r.permissions.map((p) => `<code style="margin:2px;display:inline-block;">${esc(p)}</code>`).join(" ")}</td>
    </tr>
  `).join("");

  const auditRows = auditEvents.map((ev) => `
    <tr>
      <td class="mono">${esc(ev.created_at.replace("T", " ").slice(0, 19))}</td>
      <td>${esc(ev.actor)} (<code>${esc(ev.role_code)}</code>)</td>
      <td><code>${esc(ev.action)}</code></td>
      <td>${esc(ev.resource_type)} #${esc(ev.resource_id)}</td>
      <td class="mono">${esc(JSON.stringify(ev.details))}</td>
    </tr>
  `).join("");

  root.innerHTML = `
    <div class="two-col">
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">Feature Flags</h2>
          ${canWriteConfig ? `<button class="btn btn-primary btn-sm" id="btn-save-flags">Save Flags</button>` : ""}
        </div>
        <table class="data-table"><thead><tr><th>Flag</th><th>Enabled</th></tr></thead><tbody>${flagRows}</tbody></table>
      </div>

      <div class="card">
        <div class="card-header"><h2 class="card-title">RBAC Permission Matrix</h2></div>
        <table class="data-table"><thead><tr><th>Role</th><th>Description</th><th>Permissions</th></tr></thead><tbody>${roleRows}</tbody></table>
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <h2 class="card-title">Registered Constraint Plugins (${meta.constraints.length})</h2>
        ${canWriteConfig ? `<button class="btn btn-primary btn-sm" id="btn-save-constraints">Save Constraints</button>` : ""}
      </div>
      <div class="grid-wrap">
        <table class="data-table">
          <thead><tr><th>ID</th><th>Kind</th><th>Description</th><th>Enabled</th><th>Weight</th></tr></thead>
          <tbody>${constraintRows}</tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><h2 class="card-title">Audit Log</h2></div>
      ${canAudit
        ? `<div class="grid-wrap"><table class="data-table"><thead><tr><th>Timestamp</th><th>Actor</th><th>Action</th><th>Resource</th><th>Details</th></tr></thead><tbody>${auditRows || `<tr><td colspan="5" class="muted">No audit events recorded yet.</td></tr>`}</tbody></table></div>`
        : `<p class="muted">Current role does not have <code>audit:read</code> permission.</p>`}
    </div>
  `;

  root.querySelector("#btn-save-flags")?.addEventListener("click", async () => {
    const feature_flags = {};
    root.querySelectorAll("[data-flag]").forEach((el) => {
      feature_flags[el.dataset.flag] = el.checked;
    });
    try {
      await api.updateConfig({ feature_flags });
      showToast("Feature flags saved", "success");
      await reloadAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  root.querySelector("#btn-save-constraints")?.addEventListener("click", async () => {
    const constraints = {};
    root.querySelectorAll("[data-c-enabled]").forEach((el) => {
      const id = el.dataset.cEnabled;
      constraints[id] = { enabled: el.checked };
    });
    root.querySelectorAll("[data-c-weight]").forEach((el) => {
      const id = el.dataset.cWeight;
      constraints[id] = { ...(constraints[id] || {}), weight: Number(el.value) };
    });
    try {
      await api.updateConfig({ constraints });
      showToast("Constraint settings saved", "success");
      await reloadAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });
}
