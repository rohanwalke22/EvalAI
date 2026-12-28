// EvalAI SPA Router & Shared App State

import { api } from "./api.js";
import { closeModal, esc, showToast } from "./utils.js";
import { renderDashboard } from "./pages/dashboard.js";
import { renderConnections } from "./pages/connections.js";
import { renderLibrary } from "./pages/library.js";
import { renderRun } from "./pages/run.js";
import { renderResults } from "./pages/results.js";
import { renderComparison } from "./pages/comparison.js";
import { renderReports } from "./pages/reports.js";
import { renderHistory } from "./pages/history.js";
import { renderSettings } from "./pages/settings.js";

const PAGE_TITLES = {
  dashboard: "Dashboard",
  connections: "Model Connections",
  library: "Benchmark Library",
  run: "Run Evaluation",
  results: "Results",
  comparison: "Comparison",
  reports: "Reports",
  history: "History",
  settings: "Settings / About",
};

const RENDERERS = {
  dashboard: renderDashboard,
  connections: renderConnections,
  library: renderLibrary,
  run: renderRun,
  results: renderResults,
  comparison: renderComparison,
  reports: renderReports,
  history: renderHistory,
  settings: renderSettings,
};

export const appState = {
  currentPage: "dashboard",
  selectedRunId: null,
  compareRunIds: [],
  runModePreset: null,
  meta: null,
  settings: null,
};

export async function navigate(page, params = {}) {
  if (!RENDERERS[page]) page = "dashboard";
  if (params.runId !== undefined) appState.selectedRunId = params.runId;
  if (params.compareIds) appState.compareRunIds = params.compareIds;
  if (params.runMode) appState.runModePreset = params.runMode;

  appState.currentPage = page;
  document.title = `${PAGE_TITLES[page]} — EvalAI`;
  document.getElementById("pageTitle").textContent = PAGE_TITLES[page];

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.page === page);
  });

  // Close mobile sidebar
  document.getElementById("sidebar")?.classList.remove("open");

  const container = document.getElementById("pageContainer");
  container.innerHTML = `<div class="loading-state">Loading ${PAGE_TITLES[page]}...</div>`;

  try {
    await RENDERERS[page](container, { navigate, state: appState, params });
    container.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  } catch (err) {
    container.innerHTML = `
      <div class="banner banner-danger">
        <div><strong>Failed to load page:</strong> ${esc(err.message || err)}</div>
        <button class="btn btn-sm" id="retryPageBtn">Retry</button>
      </div>`;
    document.getElementById("retryPageBtn")?.addEventListener("click", () => navigate(page, params));
    showToast(err.message || "Error loading page", "error");
  }
}

async function init() {
  // Restore saved theme
  const savedTheme = localStorage.getItem("evalai_theme") || "light";
  document.documentElement.dataset.theme = savedTheme;
  const themeBtn = document.getElementById("themeToggle");
  if (themeBtn) themeBtn.textContent = savedTheme === "dark" ? "Light Mode" : "Dark Mode";

  themeBtn?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("evalai_theme", next);
    themeBtn.textContent = next === "dark" ? "Light Mode" : "Dark Mode";
  });

  document.getElementById("quickRunBtn")?.addEventListener("click", () => navigate("run"));
  document.getElementById("navList")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".nav-item");
    if (btn) navigate(btn.dataset.page);
  });

  document.getElementById("sidebarToggle")?.addEventListener("click", () => {
    document.getElementById("sidebar")?.classList.add("open");
  });
  document.getElementById("sidebarClose")?.addEventListener("click", () => {
    document.getElementById("sidebar")?.classList.remove("open");
  });

  document.getElementById("modalCloseBtn")?.addEventListener("click", closeModal);
  document.getElementById("modalBackdrop")?.addEventListener("click", (e) => {
    if (e.target.id === "modalBackdrop") closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });

  try {
    const [meta, settings] = await Promise.all([api.getMeta(), api.getSettings()]);
    appState.meta = meta;
    appState.settings = settings;
    const verEl = document.getElementById("sidebarVersion");
    if (verEl) verEl.textContent = meta.static_mode ? `v${meta.version} (Static)` : `v${meta.version}`;
    const demoBadge = document.getElementById("globalDemoBadge");
    if (demoBadge && meta.static_mode) {
      demoBadge.textContent = "STATIC DEMO / MANUAL MODE";
      demoBadge.title = "Running client-side on GitHub Pages (localStorage). Run python run.py locally for SQLite, Ollama, and optional APIs.";
    }
  } catch (err) {
    showToast(`Could not initialize EvalAI: ${err.message}`, "error");
  }

  navigate("dashboard");
}

window.addEventListener("DOMContentLoaded", init);
