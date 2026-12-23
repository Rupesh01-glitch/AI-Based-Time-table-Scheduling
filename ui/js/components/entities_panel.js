/**
 * Config-driven Entity CRUD Manager (Departments, Batches, Rooms, Faculty, Subjects, Grids, Holidays).
 */

import { api } from "../api.js";
import { can, esc, showToast } from "../utils.js";

const ENTITY_TABS = [
  { key: "departments", label: "Departments" },
  { key: "batches", label: "Batches" },
  { key: "rooms", label: "Rooms / Labs" },
  { key: "faculty", label: "Faculty" },
  { key: "subjects", label: "Subjects" },
  { key: "time_grids", label: "Time Grids" },
  { key: "holidays", label: "Holidays" },
];

export async function renderEntitiesView(root, state, reloadAll) {
  const { meta } = state;
  const activeTab = state.entityTab || "subjects";
  const canWrite = can(meta, "entity:write");

  const [itemsRes, deptsRes, batchesRes, facRes, gridsRes] = await Promise.all([
    api.listEntities(activeTab),
    api.listEntities("departments"),
    api.listEntities("batches"),
    api.listEntities("faculty"),
    api.listEntities("time_grids"),
  ]);

  const items = itemsRes.items;
  const depts = deptsRes.items;
  const batches = batchesRes.items;
  const faculty = facRes.items;
  const grids = gridsRes.items;

  const tabsHtml = ENTITY_TABS.map(
    (t) => `<button class="sub-tab ${t.key === activeTab ? "active" : ""}" data-tab="${t.key}">${esc(t.label)}</button>`
  ).join("");

  const tableHtml = renderEntityTable(activeTab, items, canWrite);
  const formHtml = canWrite ? renderCreateForm(activeTab, meta, depts, batches, faculty, grids) : `<p class="muted">Read-only view (current role lacks <code>entity:write</code>).</p>`;

  let blocksDrawerHtml = "";
  let blockData = null;
  if (activeTab === "rooms" && state.selectedBlockRoomId) {
    try {
      blockData = await api.listRoomBlocks(state.selectedBlockRoomId, true);
      blocksDrawerHtml = renderRoomBlocksDrawer(blockData, meta, grids);
    } catch (err) {
      blocksDrawerHtml = `<div class="alert alert-error">${esc(err.message)}</div>`;
    }
  }

  root.innerHTML = `
    <div class="card">
      <div class="sub-tabs">${tabsHtml}</div>
      ${formHtml}
    </div>
    ${blocksDrawerHtml}
    <div class="card">
      <div class="card-header">
        <h2 class="card-title">${esc(ENTITY_TABS.find((t) => t.key === activeTab)?.label || activeTab)} (${items.length})</h2>
      </div>
      <div class="grid-wrap">${tableHtml}</div>
    </div>
  `;

  root.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.entityTab = btn.dataset.tab;
      renderEntitiesView(root, state, reloadAll);
    });
  });

  root.querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm(`Delete ${activeTab} #${btn.dataset.del}?`)) return;
      try {
        await api.deleteEntity(activeTab, Number(btn.dataset.del));
        showToast(`Deleted #${btn.dataset.del}`, "success");
        await renderEntitiesView(root, state, reloadAll);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  root.querySelector("#entity-create-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = buildPayloadFromForm(activeTab, new FormData(e.target));
    try {
      await api.createEntity(activeTab, payload);
      showToast(`Created ${activeTab} record`, "success");
      await renderEntitiesView(root, state, reloadAll);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  // Room Maintenance / Blocks drawer handlers
  root.querySelectorAll("[data-open-blocks]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedBlockRoomId = Number(btn.dataset.openBlocks);
      state.lastBlockWarning = null;
      renderEntitiesView(root, state, reloadAll);
    });
  });

  root.querySelector("#btn-close-blocks")?.addEventListener("click", () => {
    state.selectedBlockRoomId = null;
    state.lastBlockWarning = null;
    renderEntitiesView(root, state, reloadAll);
  });

  root.querySelector("#rb-all-day")?.addEventListener("change", (e) => {
    const startEl = root.querySelector("#rb-period-start");
    const endEl = root.querySelector("#rb-period-end");
    if (startEl) startEl.disabled = e.target.checked;
    if (endEl) endEl.disabled = e.target.checked;
  });

  root.querySelector("#room-block-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const allDay = fd.get("all_day") === "on";
    const payload = {
      reason_code: fd.get("reason_code"),
      day_key: fd.get("day_key") || null,
      date_start: fd.get("date_start") || null,
      date_end: fd.get("date_end") || null,
      all_day: allDay,
      notes: fd.get("notes") || "",
    };
    if (!allDay) {
      payload.period_start = Number(fd.get("period_start"));
      payload.period_end = Number(fd.get("period_end"));
    }
    try {
      const res = await api.createRoomBlock(state.selectedBlockRoomId, payload);
      if (res.has_conflicts) {
        showToast(res.warning, "error");
      } else {
        showToast("Room maintenance block added (no published conflicts)", "success");
      }
      await renderEntitiesView(root, state, reloadAll);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  root.querySelectorAll("[data-deactivate-block]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api.deleteRoomBlock(Number(btn.dataset.deactivateBlock));
        showToast("Block deactivated — room available on next run", "success");
        await renderEntitiesView(root, state, reloadAll);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });

  root.querySelectorAll("[data-restore-block]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api.updateRoomBlock(Number(btn.dataset.restoreBlock), { is_active: true });
        showToast(res.has_conflicts ? res.warning : "Block reactivated", res.has_conflicts ? "error" : "success");
        await renderEntitiesView(root, state, reloadAll);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}

function renderEntityTable(type, items, canWrite) {
  if (!items.length) return `<p class="muted">No records yet.</p>`;
  const skipCols = new Set(["created_at", "updated_at", "metadata"]);
  const cols = Object.keys(items[0]).filter((k) => !skipCols.has(k));
  const showActions = canWrite || type === "rooms";
  const ths = cols.map((c) => `<th>${esc(c)}</th>`).join("") + (showActions ? `<th>Actions</th>` : "");
  const rows = items.map((row) => {
    const tds = cols.map((c) => {
      const val = row[c];
      const text = typeof val === "object" && val !== null ? JSON.stringify(val) : String(val ?? "");
      return `<td>${text.length > 90 ? `<code>${esc(text.slice(0, 87))}...</code>` : esc(text)}</td>`;
    }).join("");
    const btns = [];
    if (type === "rooms") {
      btns.push(`<button class="btn btn-sm" data-open-blocks="${row.id}">Maintenance / Blocks</button>`);
    }
    if (canWrite) {
      btns.push(`<button class="btn btn-danger btn-sm" data-del="${row.id}">Delete</button>`);
    }
    const act = showActions ? `<td><div class="toolbar">${btns.join("")}</div></td>` : "";
    return `<tr>${tds}${act}</tr>`;
  }).join("");
  return `<table class="data-table"><thead><tr>${ths}</tr></thead><tbody>${rows}</tbody></table>`;
}

function renderRoomBlocksDrawer(blockData, meta, grids) {
  const { room, blocks, total_published_conflicts } = blockData;
  const canManage = can(meta, "campus:manage_rooms");
  const reasons = meta.room_block_reasons || [];
  const defaultGrid = grids.find((g) => g.is_default) || grids[0];
  const gridDays = defaultGrid ? [...defaultGrid.days].sort((a, b) => a.order - b.order) : [];
  const gridSlots = defaultGrid ? [...defaultGrid.slots].sort((a, b) => a.index - b.index) : [];

  const reasonOpts = reasons.map((r) => `<option value="${esc(r.key)}">${esc(r.label)} (${esc(r.key)})</option>`).join("");
  const dayOpts = `<option value="">Any / Date Range</option>` + gridDays.map((d) => `<option value="${esc(d.key)}">${esc(d.label)}</option>`).join("");
  const slotOpts = gridSlots.map((s) => `<option value="${s.index}">${esc(s.label)} (${esc(s.start_time)}–${esc(s.end_time)})</option>`).join("");

  const previewBadge = total_published_conflicts > 0
    ? `<span class="badge badge-hard">${total_published_conflicts} Published Conflict(s)</span>`
    : `<span class="badge badge-published">No Published Conflicts</span>`;

  const formHtml = canManage ? `
    <form id="room-block-form" class="mt-8">
      <div class="form-grid">
        <label class="field">Reason<select name="reason_code" required>${reasonOpts}</select></label>
        <label class="field">Day of Week<select name="day_key">${dayOpts}</select></label>
        <label class="field">Date Start<input name="date_start" type="date"></label>
        <label class="field">Date End<input name="date_end" type="date"></label>
        <label class="field">Period Start<select id="rb-period-start" name="period_start">${slotOpts}</select></label>
        <label class="field">Period End<select id="rb-period-end" name="period_end">${slotOpts}</select></label>
        <label class="field" style="justify-content:flex-end;"><span><input id="rb-all-day" name="all_day" type="checkbox"> All Day Block</span></label>
        <label class="field">Notes<input name="notes" placeholder="e.g. Projector replacement"></label>
      </div>
      <button type="submit" class="btn btn-primary btn-sm">+ Add Maintenance Block</button>
    </form>
  ` : `<p class="muted mt-8">Read-only view — requires <code>campus:manage_rooms</code> permission to modify room blocks.</p>`;

  const rowsHtml = blocks.length ? blocks.map((b) => {
    const windowStr = b.all_day ? "All Day" : `Slot ${b.period_start}–${b.period_end}`;
    const scopeStr = [b.day_key || "All Days", (b.date_start || b.date_end) ? `${b.date_start || ""}→${b.date_end || ""}` : ""].filter(Boolean).join(" · ");
    const statusHtml = b.is_active ? `<span class="badge badge-draft">Active</span>` : `<span class="badge badge-archived">Inactive</span>`;
    const conflictHtml = b.is_active
      ? (b.conflict_count > 0
        ? `<span class="badge badge-hard">${b.conflict_count} conflict(s)</span><div class="muted" style="font-size:11px;margin-top:3px;">${b.published_conflicts.map((c) => `${esc(c.subject_code)} (${esc(c.batch_code)}, ${esc(c.faculty_name)})`).join("; ")}</div>`
        : `<span class="badge badge-published">Clear</span>`)
      : `<span class="muted">—</span>`;
    const actionBtn = canManage
      ? (b.is_active
        ? `<button class="btn btn-danger btn-sm" data-deactivate-block="${b.id}">Deactivate</button>`
        : `<button class="btn btn-sm" data-restore-block="${b.id}">Restore</button>`)
      : "";
    return `<tr>
      <td><strong>${esc(b.reason_label)}</strong><br><code>${esc(b.reason_code)}</code></td>
      <td>${esc(scopeStr)}</td>
      <td>${esc(windowStr)}</td>
      <td>${esc(b.notes || "—")}</td>
      <td>${statusHtml}</td>
      <td>${conflictHtml}</td>
      ${canManage ? `<td>${actionBtn}</td>` : ""}
    </tr>`;
  }).join("") : `<tr><td colspan="${canManage ? 7 : 6}" class="muted">No maintenance or reservation blocks for this room.</td></tr>`;

  return `
    <div class="card" style="border-left:4px solid var(--primary);">
      <div class="card-header">
        <div class="toolbar">
          <h2 class="card-title">Maintenance / Blocks — ${esc(room.code)} (${esc(room.name)})</h2>
          ${previewBadge}
        </div>
        <button class="btn btn-sm" id="btn-close-blocks">Close</button>
      </div>
      ${formHtml}
      <div class="grid-wrap mt-12">
        <table class="data-table">
          <thead><tr><th>Reason</th><th>Day / Dates</th><th>Window</th><th>Notes</th><th>Status</th><th>Conflict Preview</th>${canManage ? "<th>Action</th>" : ""}</tr></thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;
}

function renderCreateForm(type, meta, depts, batches, faculty, grids) {
  const deptOpts = depts.map((d) => `<option value="${d.id}">${esc(d.code)} — ${esc(d.name)}</option>`).join("");
  const batchOpts = batches.map((b) => `<option value="${b.id}">${esc(b.code)} — ${esc(b.name)}</option>`).join("");
  const facOpts = faculty.map((f) => `<option value="${f.id}">${esc(f.name)}</option>`).join("");
  const gridOpts = grids.map((g) => `<option value="${g.id}">${esc(g.code)}</option>`).join("");
  const roomTypeOpts = meta.room_types.map((rt) => `<option value="${esc(rt.key)}">${esc(rt.label)}</option>`).join("");

  let fields = "";
  if (type === "departments") {
    fields = `<label class="field">Code<input name="code" required></label><label class="field">Name<input name="name" required></label>`;
  } else if (type === "batches") {
    fields = `
      <label class="field">Department<select name="department_id" required>${deptOpts}</select></label>
      <label class="field">Code<input name="code" required></label>
      <label class="field">Name<input name="name" required></label>
      <label class="field">Program<input name="program" required></label>
      <label class="field">Semester<input name="semester" required></label>
      <label class="field">Students<input name="student_count" type="number" min="1" value="40" required></label>
      <label class="field">Time Grid<select name="time_grid_id">${gridOpts}</select></label>`;
  } else if (type === "rooms") {
    fields = `
      <label class="field">Code<input name="code" required></label>
      <label class="field">Name<input name="name" required></label>
      <label class="field">Building<input name="building" required></label>
      <label class="field">Floor<input name="floor" value="1"></label>
      <label class="field">Room Type<select name="room_type">${roomTypeOpts}</select></label>
      <label class="field">Capacity<input name="capacity" type="number" min="1" value="60" required></label>`;
  } else if (type === "faculty") {
    fields = `
      <label class="field">Code<input name="code" required></label>
      <label class="field">Name<input name="name" required></label>
      <label class="field">Email<input name="email" type="email"></label>
      <label class="field">Department<select name="department_id" required>${deptOpts}</select></label>
      <label class="field">Max Daily Slots<input name="max_daily_slots" type="number" min="1" value="4"></label>
      <label class="field">Max Weekly Slots<input name="max_weekly_slots" type="number" min="1" value="16"></label>`;
  } else if (type === "subjects") {
    fields = `
      <label class="field">Code<input name="code" required></label>
      <label class="field">Name<input name="name" required></label>
      <label class="field">Department<select name="department_id" required>${deptOpts}</select></label>
      <label class="field">Batch<select name="batch_id" required>${batchOpts}</select></label>
      <label class="field">Faculty<select name="faculty_id" required>${facOpts}</select></label>
      <label class="field">Credits<input name="credits" type="number" step="0.5" value="3"></label>
      <label class="field">Weekly Sessions<input name="weekly_sessions" type="number" min="1" value="3"></label>
      <label class="field">Consecutive Slots<input name="consecutive_slots" type="number" min="1" value="1"></label>
      <label class="field">Allowed Room Type<select name="allowed_room_type">${roomTypeOpts}</select></label>`;
  } else if (type === "holidays") {
    fields = `
      <label class="field">Name<input name="name" required></label>
      <label class="field">Day Key (from grid)<input name="day_key" placeholder="e.g. fri"></label>
      <label class="field">Blocked Slots (comma sep)<input name="blocked_slots" placeholder="blank = all day"></label>
      <label class="field">Time Grid<select name="time_grid_id">${gridOpts}</select></label>`;
  } else if (type === "time_grids") {
    fields = `
      <label class="field">Code<input name="code" required></label>
      <label class="field">Name<input name="name" required></label>
      <label class="field" style="grid-column:span 2;">Days JSON<textarea name="days_json">[{"key":"mon","label":"Monday","order":0},{"key":"tue","label":"Tuesday","order":1}]</textarea></label>
      <label class="field" style="grid-column:span 2;">Slots JSON<textarea name="slots_json">[{"index":0,"label":"P1","start_time":"09:00","end_time":"10:00","duration_minutes":60,"is_break":false,"kind":"teaching"}]</textarea></label>`;
  }

  return `<form id="entity-create-form"><div class="form-grid">${fields}</div><button type="submit" class="btn btn-primary btn-sm">+ Add ${esc(type.slice(0, -1))}</button></form>`;
}

function buildPayloadFromForm(type, fd) {
  const raw = Object.fromEntries(fd.entries());
  const numFields = ["department_id", "batch_id", "faculty_id", "time_grid_id", "student_count", "capacity", "max_daily_slots", "max_weekly_slots", "weekly_sessions", "consecutive_slots"];
  for (const k of numFields) {
    if (raw[k] !== undefined && raw[k] !== "") raw[k] = Number(raw[k]);
  }
  if (raw.credits !== undefined && raw.credits !== "") raw.credits = Number(raw.credits);
  if (type === "subjects" && raw.allowed_room_type) {
    raw.allowed_room_types = [raw.allowed_room_type];
    delete raw.allowed_room_type;
  }
  if (type === "holidays") {
    const txt = (raw.blocked_slots || "").trim();
    raw.blocked_slots = txt ? txt.split(",").map((s) => Number(s.trim())).filter((n) => !Number.isNaN(n)) : [];
    if (!raw.day_key) delete raw.day_key;
  }
  if (type === "time_grids") {
    raw.days = JSON.parse(raw.days_json);
    raw.slots = JSON.parse(raw.slots_json);
    delete raw.days_json;
    delete raw.slots_json;
  }
  return raw;
}
