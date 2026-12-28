// EvalAI API Client
// Automatically uses the local Python FastAPI/Starlette backend when available,
// and seamlessly falls back to the built-in browser engine on GitHub Pages (static mode).

import { localDemoApi } from "./local_demo_api.js";
import { downloadUrl } from "./utils.js";

let _staticMode = null;

export function isStaticMode() {
  return _staticMode === true;
}

async function detectBackend() {
  if (_staticMode !== null) return !_staticMode;
  // GitHub Pages never hosts a Python backend — skip 404 probe immediately
  if (typeof window !== "undefined" && window.location.hostname.endsWith(".github.io")) {
    _staticMode = true;
    return false;
  }
  try {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 1200);
    const resp = await fetch("/api/meta", { signal: ctrl.signal });
    clearTimeout(timer);
    if (resp.ok && (resp.headers.get("content-type") || "").includes("application/json")) {
      _staticMode = false;
      return true;
    }
  } catch {}
  _staticMode = true;
  return false;
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  let body = options.body;
  if (body && typeof body === "object" && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const resp = await fetch(path, { ...options, headers, body });
  const contentType = resp.headers.get("content-type") || "";
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    if (contentType.includes("application/json")) {
      const err = await resp.json().catch(() => ({}));
      msg = err.error || err.detail || msg;
    } else {
      const txt = await resp.text().catch(() => "");
      if (txt) msg = txt.slice(0, 200);
    }
    throw new Error(msg);
  }
  if (contentType.includes("application/json")) return resp.json();
  return resp.text();
}

async function call(staticFn, path, options) {
  const live = await detectBackend();
  if (!live) return staticFn();
  return request(path, options);
}

export const api = {
  detectBackend,
  isStaticMode,

  getMeta: () => call(() => localDemoApi.getMeta(), "/api/meta"),
  getDashboard: () => call(() => localDemoApi.getDashboard(), "/api/dashboard"),
  getSettings: () => call(() => localDemoApi.getSettings(), "/api/settings"),
  updateSettings: (payload) => call(() => localDemoApi.updateSettings(payload), "/api/settings", { method: "PUT", body: payload }),

  wipeHistory: () => call(() => localDemoApi.wipeHistory(), "/api/privacy/wipe-history", { method: "POST" }),
  stripResponses: () => call(() => localDemoApi.stripResponses(), "/api/privacy/strip-responses", { method: "POST" }),
  clearSecrets: () => call(() => localDemoApi.clearSecrets(), "/api/privacy/clear-secrets", { method: "POST" }),
  resetDemo: () => call(() => localDemoApi.resetDemo(), "/api/privacy/reset-demo", { method: "POST" }),

  listConnections: () => call(() => localDemoApi.listConnections(), "/api/connections"),
  createConnection: (payload) => call(() => localDemoApi.createConnection(payload), "/api/connections", { method: "POST", body: payload }),
  updateConnection: (id, payload) => call(() => localDemoApi.updateConnection(id, payload), `/api/connections/${id}`, { method: "PUT", body: payload }),
  deleteConnection: (id) => call(() => localDemoApi.deleteConnection(id), `/api/connections/${id}`, { method: "DELETE" }),
  testConnection: (id) => call(() => localDemoApi.testConnection(id), `/api/connections/${id}/test`, { method: "POST" }),

  listSuites: () => call(() => localDemoApi.listSuites(), "/api/suites"),
  getSuite: (id) => call(() => localDemoApi.getSuite(id), `/api/suites/${id}`),
  createSuite: (payload) => call(() => localDemoApi.createSuite(payload), "/api/suites", { method: "POST", body: payload }),
  updateSuite: (id, payload) => call(() => localDemoApi.updateSuite(id, payload), `/api/suites/${id}`, { method: "PUT", body: payload }),
  deleteSuite: (id) => call(() => localDemoApi.deleteSuite(id), `/api/suites/${id}`, { method: "DELETE" }),
  importSuite: (payload) => call(() => localDemoApi.importSuite(payload), "/api/suites/import", { method: "POST", body: payload }),
  addCase: (suiteId, payload) => call(() => localDemoApi.addCase(suiteId, payload), `/api/suites/${suiteId}/cases`, { method: "POST", body: payload }),
  updateCase: (caseId, payload) => call(() => localDemoApi.updateCase(caseId, payload), `/api/cases/${caseId}`, { method: "PUT", body: payload }),
  deleteCase: (caseId) => call(() => localDemoApi.deleteCase(caseId), `/api/cases/${caseId}`, { method: "DELETE" }),

  listRuns: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set("search", params.search);
    if (params.mode) qs.set("mode", params.mode);
    if (params.safety_only) qs.set("safety_only", "1");
    const q = qs.toString();
    return call(() => localDemoApi.listRuns(params), `/api/runs${q ? "?" + q : ""}`);
  },
  getRun: (id) => call(() => localDemoApi.getRun(id), `/api/runs/${id}`),
  startRuns: (payload) => call(() => localDemoApi.startRuns(payload), "/api/runs", { method: "POST", body: payload }),
  submitManualRun: (payload) => call(() => localDemoApi.submitManualRun(payload), "/api/runs/manual", { method: "POST", body: payload }),
  cancelRun: (id) => call(() => localDemoApi.cancelRun(id), `/api/runs/${id}/cancel`, { method: "POST" }),
  deleteRun: (id) => call(() => localDemoApi.deleteRun(id), `/api/runs/${id}`, { method: "DELETE" }),

  submitHumanReview: (resultId, payload) =>
    call(() => localDemoApi.submitHumanReview(resultId, payload), `/api/results/${resultId}/review`, { method: "POST", body: payload }),

  compareRuns: (payload) => call(() => localDemoApi.compareRuns(payload), "/api/compare", { method: "POST", body: payload }),

  // Export helpers that work seamlessly on BOTH local Python server & GitHub Pages
  exportRunPdf: async (id) => {
    if (await detectBackend()) downloadUrl(`/api/runs/${id}/export/pdf`);
    else await localDemoApi.exportRunPdf(id);
  },
  exportRunCsv: async (id) => {
    if (await detectBackend()) downloadUrl(`/api/runs/${id}/export/csv`);
    else await localDemoApi.exportRunCsv(id);
  },
  exportRunJson: async (id) => {
    if (await detectBackend()) downloadUrl(`/api/runs/${id}/export/json`);
    else await localDemoApi.exportRunJson(id);
  },
  exportSuiteJson: async (id) => {
    if (await detectBackend()) downloadUrl(`/api/suites/${id}/export`);
    else await localDemoApi.exportSuiteJson(id);
  },
  exportComparisonCsv: async (ids) => {
    if (await detectBackend()) downloadUrl(`/api/compare/export/csv?run_ids=${encodeURIComponent(ids.join(","))}`);
    else await localDemoApi.exportComparisonCsv(ids);
  },
};
