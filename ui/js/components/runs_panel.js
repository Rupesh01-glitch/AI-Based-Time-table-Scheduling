/**
 * Runs, diagnostics (unassigned explanations), lifecycle transitions, and run-to-run diff viewer.
 */

import { api } from "../api.js";
import { can, esc, showToast, statusBadge } from "../utils.js";

export async function renderRunsView(root, state, reloadAll) {
  const { meta, runs } = state;
  const canGenerate = can(meta, "run:generate");
  const canPublish = can(meta, "run:publish");
  const canArchive = can(meta, "run:archive");
  const canDiff = can(meta, "run:diff") && meta.feature_flags.enable_run_diff;

  const activeRunId = state.selectedRunId || (runs[0] && runs[0].id);
  const activeRun = activeRunId ? await api.getRun(activeRunId) : null;
  const grids = (await api.listEntities("time_grids")).items;

  const gridOptions = grids.map((g) => `<option value="${g.id}">${esc(g.name)} (${esc(g.code)})</option>`).join("");
  const runOptions = runs.map((r) => `<option value="${r.id}">#${r.id} — ${esc(r.label)}</option>`).join("");

  const runCards = runs.map((r) => {
    const isAct = activeRun && r.id === activeRun.id;
    return `<div class="run-item ${isAct ? "active-run" : ""}">
      <div>
        <div><strong>#${r.id} ${esc(r.label)}</strong> ${statusBadge(meta, r.status)} ${r.is_partial ? `<span class="badge badge-hard">Partial</span>` : ""}</div>
        <div class="muted mt-8">
          Placed: ${r.stats.placed_sessions}/${r.stats.total_sessions} ·
          Unassigned: ${r.stats.unassigned_sessions} ·
          Config v${esc(r.config_version)} ·
          Hash <code>${esc(r.input_hash.slice(0, 10))}</code>
          ${r.parent_run_id ? ` · Forked from #${r.parent_run_id}` : ""}
        </div>
      </div>
      <div class="toolbar">
        <button class="btn btn-sm" data-open-run="${r.id}">View Grid</button>
        ${canPublish && r.status !== "published" ? `<button class="btn btn-success btn-sm" data-status-run="${r.id}" data-target="published">Publish</button>` : ""}
        ${canArchive && r.status !== "archived" ? `<button class="btn btn-sm" data-status-run="${r.id}" data-target="archived">Archive</button>` : ""}
        ${canGenerate && r.status !== "draft" ? `<button class="btn btn-sm" data-status-run="${r.id}" data-target="draft">Mark Draft</button>` : ""}
      </div>
    </div>`;
  }).join("");

  const diagHtml = activeRun && activeRun.diagnostics && activeRun.diagnostics.length
    ? activeRun.diagnostics.map((d) => {
      const counts = Object.entries(d.blocking_constraints || {})
        .map(([k, v]) => `<span class="badge badge-hard">${esc(k)}: ${v}</span>`)
        .join(" ");
      const samples = (d.sample_conflicts || [])
        .map((c) => `<li><code>${esc(c.constraint_id)}</code> — ${esc(c.message)}</li>`)
        .join("");
      return `<div class="alert alert-warn" style="display:block;">
        <div><strong>${esc(d.session_id)}</strong> (${esc(d.subject_code)} · ${esc(d.subject_name)})</div>
        <div class="mt-8">${esc(d.reason_summary)}</div>
        <div class="mt-8" style="display:flex;flex-wrap:wrap;gap:6px;">${counts}</div>
        ${samples ? `<ul style="margin:8px 0 0 18px;padding:0;font-size:12px;">${samples}</ul>` : ""}
      </div>`;
    }).join("")
    : `<p class="muted">No unassigned sessions in run #${activeRun ? activeRun.id : "—"} — complete conflict-free solution.</p>`;

  root.innerHTML = `
    <div class="card">
      <div class="card-header"><h2 class="card-title">Generate New Schedule Run</h2></div>
      ${canGenerate ? `
        <form id="generate-form" class="toolbar">
          <input name="label" class="ctrl" style="min-width:240px;" placeholder="Run label (e.g. Fall Draft v2)">
          <select name="time_grid_id" class="ctrl">${gridOptions}</select>
          <button type="submit" class="btn btn-primary">Generate Timetable</button>
        </form>
      ` : `<p class="muted">Your current role does not hold <code>run:generate</code> permission.</p>`}
    </div>

    <div class="two-col">
      <div class="card">
        <div class="card-header"><h2 class="card-title">Immutable Run History (${runs.length})</h2></div>
        <div class="run-list">${runCards || `<p class="muted">No runs generated yet.</p>`}</div>
      </div>

      <div>
        <div class="card">
          <div class="card-header"><h2 class="card-title">Diagnostics & Unassigned Explanations ${activeRun ? `(Run #${activeRun.id})` : ""}</h2></div>
          ${diagHtml}
        </div>

        ${canDiff && runs.length >= 2 ? `
          <div class="card">
            <div class="card-header"><h2 class="card-title">Compare Snapshots (Diff)</h2></div>
            <div class="toolbar">
              <select id="diff-base" class="ctrl">${runOptions}</select>
              <span>→</span>
              <select id="diff-target" class="ctrl">${runOptions}</select>
              <button class="btn btn-sm btn-primary" id="btn-run-diff">Compare</button>
            </div>
            <div id="diff-result" class="mt-12"></div>
          </div>
        ` : ""}
      </div>
    </div>
  `;

  root.querySelector("#generate-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const created = await api.generateRun({
        label: fd.get("label") || undefined,
        time_grid_id: fd.get("time_grid_id") ? Number(fd.get("time_grid_id")) : undefined,
      });
      state.selectedRunId = created.id;
      showToast(`Generated run #${created.id} (${created.stats.placed_sessions}/${created.stats.total_sessions} placed)`, created.is_partial ? "info" : "success");
      await reloadAll();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  root.querySelectorAll("[data-open-run]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedRunId = Number(btn.dataset.openRun);
      state.activeView = "timetable";
      reloadAll();
    });
  });

  root.querySelectorAll("[data-status-run]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.setRunStatus(Number(btn.dataset.statusRun), btn.dataset.target);
        showToast(`Run #${btn.dataset.statusRun} → ${btn.dataset.target}`, "success");
        await reloadAll();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  const diffTarget = root.querySelector("#diff-target");
  if (diffTarget && runs.length >= 2) diffTarget.value = String(runs[1].id);

  root.querySelector("#btn-run-diff")?.addEventListener("click", async () => {
    const baseId = Number(root.querySelector("#diff-base").value);
    const targetId = Number(root.querySelector("#diff-target").value);
    const out = root.querySelector("#diff-result");
    try {
      const diff = await api.diffRuns(baseId, targetId);
      const movedRows = diff.moved.map((m) => `<tr>
        <td><code>${esc(m.session_id)}</code></td>
        <td>${esc(m.before.day_key)} [${m.before.slot_indices.join(",")}] room#${m.before.room_id}</td>
        <td>${esc(m.after.day_key)} [${m.after.slot_indices.join(",")}] room#${m.after.room_id}</td>
      </tr>`).join("");
      out.innerHTML = `
        <p class="muted">Added: <strong>${diff.summary.added}</strong> · Removed: <strong>${diff.summary.removed}</strong> · Moved: <strong>${diff.summary.moved}</strong> · Unchanged: <strong>${diff.summary.unchanged}</strong></p>
        <p class="muted">Input hash changed: <strong>${diff.input_hash_changed ? "Yes" : "No"}</strong> · Config changed: <strong>${diff.config_version_changed ? "Yes" : "No"}</strong></p>
        ${movedRows ? `<table class="data-table mt-8"><thead><tr><th>Session</th><th>Before</th><th>After</th></tr></thead><tbody>${movedRows}</tbody></table>` : ""}
      `;
    } catch (err) {
      out.innerHTML = `<div class="alert alert-error">${esc(err.message)}</div>`;
    }
  });
}
