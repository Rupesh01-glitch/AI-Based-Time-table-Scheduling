/**
 * Dynamic Timetable Grid & Drag/Swap Editor.
 * Days, slots, breaks, holidays, room types, and permissions all come strictly from API payloads.
 */

import { api, downloadExport } from "../api.js";
import { can, colorForKey, esc, showToast, statusBadge } from "../utils.js";

export async function renderTimetableView(root, state, reloadAll) {
  const { meta, runs } = state;
  if (!runs.length) {
    root.innerHTML = `<div class="card"><p class="muted">No schedule runs exist yet. Open <strong>Runs & Diagnostics</strong> to generate your first timetable.</p></div>`;
    return;
  }

  if (!state.selectedRunId || !runs.some((r) => r.id === state.selectedRunId)) {
    const published = runs.find((r) => r.status === "published");
    state.selectedRunId = (published || runs[0]).id;
  }

  const run = await api.getRun(state.selectedRunId);
  state.currentRun = run;

  const days = [...run.time_grid.days].sort((a, b) => a.order - b.order);
  const slots = [...run.time_grid.slots].sort((a, b) => a.index - b.index);
  const canSwap = can(meta, "override:validate") && meta.feature_flags.enable_manual_swap;
  const canSaveOverride = can(meta, "override:save") && meta.feature_flags.enable_manual_swap;

  const filterMode = state.gridFilterMode || "all";
  const filterId = state.gridFilterId || "";

  let visibleAssignments = run.assignments;
  if (filterMode === "batch" && filterId) {
    visibleAssignments = visibleAssignments.filter((a) => String(a.batch_id) === String(filterId));
  } else if (filterMode === "faculty" && filterId) {
    visibleAssignments = visibleAssignments.filter((a) => String(a.faculty_id) === String(filterId));
  } else if (filterMode === "room" && filterId) {
    visibleAssignments = visibleAssignments.filter((a) => String(a.room_id) === String(filterId));
  }

  const cellMap = new Map();
  for (const asgn of visibleAssignments) {
    for (const slotIdx of asgn.slot_indices) {
      const k = `${asgn.day_key}:${slotIdx}`;
      if (!cellMap.has(k)) cellMap.set(k, []);
      cellMap.get(k).push(asgn);
    }
  }

  const holidayMap = new Map();
  for (const h of run.holidays || []) {
    if (!h.day_key) continue;
    const blocked = h.blocked_slots && h.blocked_slots.length ? h.blocked_slots : slots.map((s) => s.index);
    for (const idx of blocked) {
      holidayMap.set(`${h.day_key}:${idx}`, h.name);
    }
  }

  const runOptions = runs
    .map((r) => `<option value="${r.id}" ${r.id === run.id ? "selected" : ""}>#${r.id} — ${esc(r.label)} (${esc(r.status)})</option>`)
    .join("");

  let entityOptions = "";
  if (filterMode === "batch") {
    entityOptions = run.batches.map((b) => `<option value="${b.id}" ${String(b.id) === String(filterId) ? "selected" : ""}>${esc(b.code)} — ${esc(b.name)}</option>`).join("");
  } else if (filterMode === "faculty") {
    entityOptions = run.faculty.map((f) => `<option value="${f.id}" ${String(f.id) === String(filterId) ? "selected" : ""}>${esc(f.name)}</option>`).join("");
  } else if (filterMode === "room") {
    entityOptions = run.rooms.map((r) => `<option value="${r.id}" ${String(r.id) === String(filterId) ? "selected" : ""}>${esc(r.code)} (${esc(r.room_type)})</option>`).join("");
  }

  const exportButtons = can(meta, "export:run")
    ? meta.exporters.map((exp) => `<button class="btn btn-sm" data-export="${esc(exp.format_id)}">${esc(exp.label)}</button>`).join("")
    : "";

  const headerCells = days.map((d) => `<th>${esc(d.label)}</th>`).join("");
  const rowsHtml = slots.map((slot) => {
    if (slot.is_break) {
      return `<tr class="break-row"><td class="slot-header"><strong>${esc(slot.label)}</strong><small>${esc(slot.start_time)}–${esc(slot.end_time)}</small></td><td colspan="${days.length}">${esc(slot.label)} (${slot.duration_minutes}m)</td></tr>`;
    }
    const tds = days.map((day) => {
      const k = `${day.key}:${slot.index}`;
      const holidayName = holidayMap.get(k);
      const items = cellMap.get(k) || [];
      const cardsHtml = items.map((item) => {
        const [bg, accent] = colorForKey(item.room_type);
        const isSelected = state.selectedSessionId === item.session_id;
        return `<div class="session-card ${isSelected ? "selected" : ""} ${item.is_manual_override ? "override-mark" : ""}"
          draggable="${canSwap ? "true" : "false"}"
          data-session="${esc(item.session_id)}"
          data-day="${esc(day.key)}"
          data-slot="${slot.index}"
          data-room="${item.room_id}"
          data-span="${item.consecutive_slots}"
          style="background:${bg};border-left-color:${accent};">
          <div class="session-title">
            <span>${esc(item.subject_code)}</span>
            <span class="muted">${esc(item.batch_code)}</span>
          </div>
          <div class="session-meta">${esc(item.faculty_name)}</div>
          <div class="session-meta">${esc(item.room_code)} · ${esc(item.room_type)}${item.is_manual_override ? " · edited" : ""}</div>
        </div>`;
      }).join("");

      const hTag = holidayName ? `<div class="holiday-tag">Blocked: ${esc(holidayName)}</div>` : "";
      return `<td class="tt-cell ${holidayName ? "holiday-cell" : ""}" data-cell-day="${esc(day.key)}" data-cell-slot="${slot.index}">${hTag}${cardsHtml}</td>`;
    }).join("");
    return `<tr><td class="slot-header"><strong>${esc(slot.label)}</strong><small>${esc(slot.start_time)}–${esc(slot.end_time)}</small></td>${tds}</tr>`;
  }).join("");

  const pendingHtml = renderPendingMove(state.pendingMove, canSaveOverride);

  root.innerHTML = `
    <div class="stats-row">
      <div class="stat-box"><div class="stat-label">Run Status</div><div class="stat-val">${statusBadge(meta, run.status)}</div></div>
      <div class="stat-box"><div class="stat-label">Placed Sessions</div><div class="stat-val">${run.stats.placed_sessions} / ${run.stats.total_sessions}</div></div>
      <div class="stat-box"><div class="stat-label">Unassigned</div><div class="stat-val" style="color:${run.stats.unassigned_sessions ? "var(--danger)" : "var(--success)"}">${run.stats.unassigned_sessions}</div></div>
      <div class="stat-box"><div class="stat-label">Soft Score</div><div class="stat-val">${Number(run.objective_score).toFixed(1)}</div></div>
      <div class="stat-box"><div class="stat-label">Input Hash</div><div class="stat-val mono" style="font-size:15px;">${esc(run.input_hash.slice(0, 12))}</div></div>
    </div>

    <div class="card">
      <div class="card-header">
        <div class="toolbar">
          <select id="run-select" class="ctrl">${runOptions}</select>
          <select id="filter-mode" class="ctrl">
            <option value="all" ${filterMode === "all" ? "selected" : ""}>All Entities</option>
            <option value="batch" ${filterMode === "batch" ? "selected" : ""}>By Batch</option>
            <option value="faculty" ${filterMode === "faculty" ? "selected" : ""}>By Faculty</option>
            <option value="room" ${filterMode === "room" ? "selected" : ""}>By Room</option>
          </select>
          ${filterMode !== "all" ? `<select id="filter-entity" class="ctrl"><option value="">— Select —</option>${entityOptions}</select>` : ""}
        </div>
        <div class="toolbar">${exportButtons}</div>
      </div>

      ${canSwap ? `<p class="muted" style="margin:0 0 10px;">Tip: Drag any session onto another cell/session (or click one session then click a target) to run real-time conflict validation before saving as a new immutable draft revision.</p>` : ""}
      <div id="pending-move-box">${pendingHtml}</div>

      <div class="grid-wrap">
        <table class="tt-grid">
          <thead><tr><th class="slot-col">Period</th>${headerCells}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;

  root.querySelector("#run-select")?.addEventListener("change", (e) => {
    state.selectedRunId = Number(e.target.value);
    state.pendingMove = null;
    state.selectedSessionId = null;
    renderTimetableView(root, state, reloadAll);
  });

  root.querySelector("#filter-mode")?.addEventListener("change", (e) => {
    state.gridFilterMode = e.target.value;
    state.gridFilterId = "";
    renderTimetableView(root, state, reloadAll);
  });

  root.querySelector("#filter-entity")?.addEventListener("change", (e) => {
    state.gridFilterId = e.target.value;
    renderTimetableView(root, state, reloadAll);
  });

  root.querySelectorAll("[data-export]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await downloadExport(run.id, btn.dataset.export);
        showToast(`Exported ${btn.dataset.export}`, "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  root.querySelector("#btn-cancel-move")?.addEventListener("click", () => {
    state.pendingMove = null;
    state.selectedSessionId = null;
    renderTimetableView(root, state, reloadAll);
  });

  root.querySelector("#btn-save-move")?.addEventListener("click", async () => {
    const pm = state.pendingMove;
    if (!pm) return;
    try {
      const res = await api.saveOverride(run.id, pm.payload);
      if (res.saved && res.run) {
        state.selectedRunId = res.run.id;
        state.pendingMove = null;
        state.selectedSessionId = null;
        showToast(`Saved new draft revision #${res.run.id}`, "success");
        await reloadAll();
      } else {
        showToast("Move has hard conflicts and cannot be saved.", "error");
      }
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  if (!canSwap) return;

  async function proposeMove(sessionId, targetDay, targetSlot, swapWithSessionId = null, targetRoomId = null) {
    const source = run.assignments.find((a) => a.session_id === sessionId);
    if (!source) return;
    if (swapWithSessionId === sessionId) return;
    const span = source.consecutive_slots || source.slot_indices.length;
    const targetSlots = [];
    for (let i = 0; i < span; i++) targetSlots.push(Number(targetSlot) + i);

    const payload = {
      session_id: sessionId,
      target_day_key: targetDay,
      target_slot_indices: targetSlots,
      target_room_id: targetRoomId ?? source.room_id,
      swap_with_session_id: swapWithSessionId || null,
    };

    try {
      const validation = await api.validateMove(run.id, payload);
      state.pendingMove = { payload, validation, source, swapWithSessionId };
      state.selectedSessionId = null;
      renderTimetableView(root, state, reloadAll);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  let draggedSession = null;
  root.querySelectorAll(".session-card").forEach((card) => {
    card.addEventListener("dragstart", (e) => {
      draggedSession = card.dataset.session;
      e.dataTransfer.setData("text/plain", draggedSession);
    });
    card.addEventListener("dragover", (e) => {
      e.preventDefault();
    });
    card.addEventListener("drop", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const src = draggedSession || e.dataTransfer.getData("text/plain");
      if (src && src !== card.dataset.session) {
        proposeMove(
          src,
          card.dataset.day,
          Number(card.dataset.slot),
          card.dataset.session,
          Number(card.dataset.room)
        );
      }
    });
    card.addEventListener("click", (e) => {
      e.stopPropagation();
      const clicked = card.dataset.session;
      if (!state.selectedSessionId) {
        state.selectedSessionId = clicked;
        renderTimetableView(root, state, reloadAll);
      } else if (state.selectedSessionId === clicked) {
        state.selectedSessionId = null;
        renderTimetableView(root, state, reloadAll);
      } else {
        proposeMove(
          state.selectedSessionId,
          card.dataset.day,
          Number(card.dataset.slot),
          clicked,
          Number(card.dataset.room)
        );
      }
    });
  });

  root.querySelectorAll("td.tt-cell").forEach((cell) => {
    cell.addEventListener("dragover", (e) => {
      e.preventDefault();
      cell.classList.add("drop-hover");
    });
    cell.addEventListener("dragleave", () => cell.classList.remove("drop-hover"));
    cell.addEventListener("drop", (e) => {
      e.preventDefault();
      cell.classList.remove("drop-hover");
      const src = draggedSession || e.dataTransfer.getData("text/plain");
      if (src) {
        proposeMove(src, cell.dataset.cellDay, Number(cell.dataset.cellSlot), null, null);
      }
    });
    cell.addEventListener("click", () => {
      if (state.selectedSessionId) {
        proposeMove(state.selectedSessionId, cell.dataset.cellDay, Number(cell.dataset.cellSlot), null, null);
      }
    });
  });
}

function renderPendingMove(pm, canSaveOverride) {
  if (!pm) return "";
  const { payload, validation, swapWithSessionId } = pm;
  const actionDesc = swapWithSessionId
    ? `Swap <strong>${esc(payload.session_id)}</strong> ↔ <strong>${esc(swapWithSessionId)}</strong>`
    : `Move <strong>${esc(payload.session_id)}</strong> → <strong>${esc(payload.target_day_key)}</strong> slots [${payload.target_slot_indices.join(", ")}]`;

  if (validation.valid) {
    return `<div class="alert alert-ok">
      <div>${actionDesc} — <strong>Conflict-free!</strong> Ready to save as a new immutable draft revision.</div>
      <div class="toolbar">
        ${canSaveOverride ? `<button class="btn btn-success btn-sm" id="btn-save-move">Save Draft Revision</button>` : `<span class="muted">Read-only role</span>`}
        <button class="btn btn-sm" id="btn-cancel-move">Cancel</button>
      </div>
    </div>`;
  }

  const list = validation.conflicts
    .map((c) => `<li><strong>${esc(c.constraint_id)}:</strong> ${esc(c.message)}</li>`)
    .join("");
  return `<div class="alert alert-error">
    <div>${actionDesc} — <strong>${validation.conflicts.length} conflict(s) detected:</strong><ul style="margin:6px 0 0 18px;padding:0;">${list}</ul></div>
    <button class="btn btn-sm" id="btn-cancel-move">Dismiss</button>
  </div>`;
}
