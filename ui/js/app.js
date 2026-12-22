/**
 * Application bootstrapper driving navigation and views from /api/meta.
 */

import { api, getActorRole, setActorContext } from "./api.js";
import { renderEntitiesView } from "./components/entities_panel.js";
import { renderRunsView } from "./components/runs_panel.js";
import { renderSettingsView } from "./components/settings_panel.js";
import { renderTimetableView } from "./components/timetable_grid.js";
import { can, esc, showToast } from "./utils.js";

const VIEW_RENDERERS = {
  timetable: renderTimetableView,
  runs: renderRunsView,
  entities: renderEntitiesView,
  settings: renderSettingsView,
};

const state = {
  meta: null,
  runs: [],
  activeView: null,
  selectedRunId: null,
  selectedSessionId: null,
  pendingMove: null,
  entityTab: "subjects",
  gridFilterMode: "all",
  gridFilterId: "",
};

async function reloadAll() {
  try {
    state.meta = await api.getMeta();
    const runsRes = await api.listRuns();
    state.runs = runsRes.runs || [];

    document.getElementById("app-title").textContent = state.meta.app_name;
    document.getElementById("config-version-pill").textContent = `config v${state.meta.config_version}`;

    const roleSelect = document.getElementById("role-select");
    const activeRole = getActorRole();
    roleSelect.innerHTML = state.meta.roles
      .map((r) => `<option value="${esc(r.code)}" ${r.code === activeRole ? "selected" : ""}>${esc(r.label)}</option>`)
      .join("");

    const allowedViews = state.meta.ui.views.filter((v) => can(state.meta, v.permission));
    if (!state.activeView || !allowedViews.some((v) => v.key === state.activeView)) {
      state.activeView = state.meta.ui.default_view;
      if (!allowedViews.some((v) => v.key === state.activeView) && allowedViews.length) {
        state.activeView = allowedViews[0].key;
      }
    }

    const nav = document.getElementById("nav-tabs");
    nav.innerHTML = allowedViews
      .map((v) => `<button class="nav-tab ${v.key === state.activeView ? "active" : ""}" data-view="${esc(v.key)}">${esc(v.label)}</button>`)
      .join("");
    nav.querySelectorAll("[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.activeView = btn.dataset.view;
        reloadAll();
      });
    });

    const viewRoot = document.getElementById("view-root");
    const renderer = VIEW_RENDERERS[state.activeView];
    if (renderer) {
      await renderer(viewRoot, state, reloadAll);
    } else {
      viewRoot.innerHTML = `<div class="card"><p class="muted">View '${esc(state.activeView)}' is not registered in the UI.</p></div>`;
    }
  } catch (err) {
    document.getElementById("banner-area").innerHTML = `<div class="alert alert-error">${esc(err.message)}</div>`;
    showToast(err.message, "error");
  }
}

document.getElementById("role-select").addEventListener("change", (e) => {
  const newRole = e.target.value;
  setActorContext(newRole, `demo_${newRole}`);
  state.pendingMove = null;
  state.selectedSessionId = null;
  showToast(`Switched active role to ${newRole}`, "info");
  reloadAll();
});

reloadAll();
