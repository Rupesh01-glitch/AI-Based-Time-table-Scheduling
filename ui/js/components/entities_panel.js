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

  root.innerHTML = `
    <div class="card">
      <div class="sub-tabs">${tabsHtml}</div>
      ${formHtml}
    </div>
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
}

function renderEntityTable(type, items, canWrite) {
  if (!items.length) return `<p class="muted">No records yet.</p>`;
  const skipCols = new Set(["created_at", "updated_at", "metadata"]);
  const cols = Object.keys(items[0]).filter((k) => !skipCols.has(k));
  const ths = cols.map((c) => `<th>${esc(c)}</th>`).join("") + (canWrite ? `<th>Actions</th>` : "");
  const rows = items.map((row) => {
    const tds = cols.map((c) => {
      const val = row[c];
      const text = typeof val === "object" && val !== null ? JSON.stringify(val) : String(val ?? "");
      return `<td>${text.length > 90 ? `<code>${esc(text.slice(0, 87))}...</code>` : esc(text)}</td>`;
    }).join("");
    const act = canWrite ? `<td><button class="btn btn-danger btn-sm" data-del="${row.id}">Delete</button></td>` : "";
    return `<tr>${tds}${act}</tr>`;
  }).join("");
  return `<table class="data-table"><thead><tr>${ths}</tr></thead><tbody>${rows}</tbody></table>`;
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
