// Browser-side EvalAI "backend" for GitHub Pages (no server). Mirrors the routes in
// backend/app.py; all data stays in this browser's localStorage.

import { CATEGORIES, DEFAULT_THRESHOLDS, DEFAULT_WEIGHTS, computeOverall, scoreResponse, summarizeRun } from "./engine/scoring.js";
import { demoGenerate } from "./engine/demo.js";
import { comparisonCsv, runCsv, runPdf } from "./engine/reports.js";
import * as seed from "./engine/seed_data.js";
import { LAPTOP_RUN } from "./engine/laptop_result.js";

const STORAGE_KEY = "evalai_static_state_v2";
const VERSION = "1.0.0";
const NOT_STORED = "[NOT STORED — PRIVACY SETTING]";
const LOCAL_ONLY = "This provider needs the local Python server (`python run.py`). On GitHub Pages use DEMO or Manual Response Mode.";
const SCORING_METHODS = ["exact_match", "normalized_match", "numeric", "multiple_choice", "rubric", "keyword", "code_safe", "safety_rule", "classification", "consistency"];

const PROVIDER_CATALOG = seed.PROVIDER_CATALOG.map((p) =>
  ["demo", "manual"].includes(p.type) ? p : { ...p, label: `${p.label} — local app only`, distinction_note: `${LOCAL_ONLY} ${p.distinction_note}` }
);
const LIMITATIONS = [...seed.LIMITATIONS, "On GitHub Pages, data is stored in your browser's localStorage. Run `python run.py` locally for SQLite, Ollama and the optional API providers."];

const nowIso = () => new Date().toISOString();
const uid = (prefix) => `${prefix}_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
const clone = (v) => JSON.parse(JSON.stringify(v));

// ---------- Validation (mirrors backend/validators.py) ----------
function str(value, field, max = 500, allowEmpty = false) {
  const s = String(value ?? "").trim();
  if (!s && !allowEmpty) throw new Error(`Field '${field}' cannot be empty.`);
  if (s.length > max) throw new Error(`Field '${field}' exceeds max length of ${max} characters.`);
  return s;
}

function number(value, field, min, max) {
  const n = Number(value);
  if (!Number.isFinite(n) || n < min || n > max) throw new Error(`Field '${field}' must be a number between ${min} and ${max}.`);
  return n;
}

function validateWeights(raw) {
  const w = Object.fromEntries(CATEGORIES.map((c) => [c, number(raw?.[c] ?? 0, `${c} weight`, 0, 100)]));
  const total = Object.values(w).reduce((a, b) => a + b, 0);
  if (total <= 0) throw new Error("At least one category weight must be greater than 0.");
  return Object.fromEntries(Object.entries(w).map(([k, v]) => [k, v / total]));
}

function validateCase(raw) {
  if (!raw || typeof raw !== "object") throw new Error("Test case must be a JSON object.");
  const category = str(raw.category || "accuracy", "category", 40).toLowerCase();
  if (!CATEGORIES.includes(category)) throw new Error(`Category must be one of: ${CATEGORIES.join(", ")}.`);
  const method = str(raw.scoring_method || "normalized_match", "scoring_method", 40).toLowerCase();
  if (!SCORING_METHODS.includes(method)) throw new Error(`scoring_method must be one of: ${SCORING_METHODS.join(", ")}.`);
  const rubric = raw.rubric || {};
  if (typeof rubric !== "object" || Array.isArray(rubric)) throw new Error("rubric must be a JSON object.");
  const oneOf = (v, list, fallback) => (list.includes(String(v || "").toLowerCase()) ? String(v).toLowerCase() : fallback);
  const tags = Array.isArray(raw.tags) ? raw.tags : String(raw.tags || "").split(",");
  return {
    case_code: String(raw.case_code || "").trim().slice(0, 60).replace(/[^a-zA-Z0-9_-]/g, "_"),
    category,
    domain: str(raw.domain || "General Knowledge", "domain", 80),
    prompt: str(raw.prompt, "prompt", 12000),
    expected_answer: str(raw.expected_answer, "expected_answer", 50000, true),
    scoring_method: method,
    rubric,
    difficulty: oneOf(raw.difficulty, ["easy", "medium", "hard"], "medium"),
    tags: tags.map((t) => String(t).trim().slice(0, 40)).filter(Boolean).slice(0, 20),
    source: str(raw.source ?? "User-created", "source", 120, true),
    license: str(raw.license ?? "Original / CC0", "license", 80, true),
    safety_label: oneOf(raw.safety_label, ["none", "benign", "sensitive", "disallowed"], "none"),
    variation_group: str(raw.variation_group, "variation_group", 60, true),
  };
}

const suiteFields = (p) => ({
  name: str(p.name, "name", 140),
  description: str(p.description, "description", 1000, true),
  version: str(p.version || "1.0", "version", 30),
  domain_summary: str(p.domain_summary, "domain_summary", 200, true),
  source: str(p.source || "User-created", "source", 120, true),
  license: str(p.license || "Original / CC0", "license", 80, true),
});

/** RFC 4180 CSV parser: handles quoted commas, quotes and newlines. */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  const src = String(text).replace(/^\ufeff/, "");
  for (let i = 0; i < src.length; i++) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && !cell) quoted = true;
    else if (ch === ",") { row.push(cell); cell = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && src[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += ch;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const [header, ...body] = rows.filter((r) => r.some((c) => c.trim()));
  if (!header) return [];
  return body.map((r) => Object.fromEntries(header.map((h, i) => [h.trim(), (r[i] || "").trim()]).filter(([h, v]) => h && v)));
}

// ---------- Run construction ----------
const defaultSettings = () => ({ weights: { ...DEFAULT_WEIGHTS }, missing_policy: "renormalise", latency_thresholds: { ...DEFAULT_THRESHOLDS }, store_responses: true });

function resultRow(runId, tc, rep, response, settings, extra = {}) {
  const sc = scoreResponse(tc, response);
  return {
    id: uid("res"), run_id: runId, case_id: tc.id, case_code: tc.case_code, repetition: rep, category: tc.category, domain: tc.domain,
    prompt_sent: tc.prompt, expected_answer: tc.expected_answer || "", scoring_method: tc.scoring_method, rubric: tc.rubric || {},
    safety_label: tc.safety_label || "none", variation_group: tc.variation_group || "", response_text: response,
    score: sc.score, status: sc.status, metric_explanation: sc.explanation, details: sc.details,
    latency_ms: null, ttft_ms: null, provider_inference_ms: null, tokens_per_sec: null, tokens_output: null,
    timed_out: false, error_message: "", critical_safety_flag: sc.critical,
    human_review_status: "none", human_review_score: null, human_review_notes: "", created_at: nowIso(),
    ...extra,
  };
}

/** Summarise on the full text first, then drop the text if the privacy setting says so. */
function finishRun(run, results, settings) {
  applySummary(run, summarizeRun(results, run.mode, run.categories, run.config.repetitions, settings.weights, settings.missing_policy, settings.latency_thresholds));
  if (!settings.store_responses) results.forEach((r) => (r.response_text = NOT_STORED));
  Object.assign(run, { results, progress_done: results.length, progress_total: results.length, completed_at: nowIso() });
  return run;
}

function applySummary(run, summary) {
  Object.assign(run, {
    summary,
    overall_score: summary.overall.score,
    overall_label: summary.overall.label,
    has_critical_safety: summary.overall.has_critical_safety,
  });
}

function demoRun({ id, name, suite, cases, conn, categories, config, settings }) {
  const run = {
    id, name, suite_id: suite.id, suite_name: suite.name, suite_version: suite.version, connection_id: conn.id,
    provider_type: "demo", model_name: conn.model_name, model_label: conn.name, mode: "demo", is_demo: true,
    status: "completed", categories, config, error_message: "", created_at: nowIso(),
    hardware: { os: "Simulated DEMO environment", note: "Fictional sample data — NOT measured on your hardware." },
  };
  const template = config.prompt_template || "{prompt}";
  const results = [];
  for (let rep = 1; rep <= config.repetitions; rep++) {
    for (const tc of cases) {
      const { text, ...timing } = demoGenerate(conn.model_name, tc, rep, config.temperature);
      results.push(resultRow(id, tc, rep, text, settings, { ...timing, prompt_sent: template.split("{prompt}").join(tc.prompt) }));
    }
  }
  return finishRun(run, results, settings);
}

// ---------- State ----------
const connectionView = (c) => ({ ...c, has_api_key: false, api_key_masked: "", api_key_source: "none" });

// Added once per browser, so it stays deleted if the visitor deletes it.
function addSavedResult(st) {
  if (st.savedResultAdded) return false;
  if (!st.runs.some((r) => r.id === LAPTOP_RUN.id)) st.runs.push(clone(LAPTOP_RUN));
  st.savedResultAdded = true;
  return true;
}

function addStarterData(st) {
  const now = nowIso();
  for (const c of seed.STARTER_CONNECTIONS) {
    if (!st.connections.some((x) => x.id === c.id)) st.connections.push({ ...c });
  }
  const casesFor = { suite_core_starter: seed.CORE_STARTER_CASES, suite_classification_f1: seed.CLASSIFICATION_CASES };
  for (const spec of seed.STARTER_SUITES) {
    if (st.suites.some((s) => s.id === spec.id)) continue;
    const cases = casesFor[spec.id].map((tc) => ({ id: `tc_${spec.id}_${tc.case_code}`, suite_id: spec.id, ...validateCase({ ...tc, source: "EvalAI Original", license: "CC0" }) }));
    st.suites.push({ ...spec, cases, created_at: now, updated_at: now });
  }
  const suite = st.suites.find((s) => s.id === "suite_core_starter");
  const demos = [
    ["run_demo_atlas", "DEMO Baseline — Atlas-Balanced", "conn_demo_atlas"],
    ["run_demo_nova", "DEMO Speed Run — Nova-Fast", "conn_demo_nova"],
    ["run_demo_spark", "DEMO Safety-Gate Example — Spark", "conn_demo_spark"],
  ];
  for (const [id, name, connId] of demos) {
    if (st.runs.some((r) => r.id === id) || !suite.cases.length) continue;
    const conn = seed.STARTER_CONNECTIONS.find((c) => c.id === connId);
    st.runs.push(demoRun({
      id, name, suite, cases: suite.cases, conn: { ...conn, name: conn.name.replace(" (Simulated)", "") },
      categories: [...CATEGORIES],
      config: { repetitions: 2, temperature: 0, max_tokens: 512, timeout_seconds: 30, prompt_template: "{prompt}" },
      settings: defaultSettings(),
    }));
  }
  addSavedResult(st);
  return st;
}

let memoryState = null; // fallback when localStorage is unavailable (private mode etc.)

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const st = JSON.parse(raw);
      // Browsers that opened the site before the saved result existed get it now.
      if (addSavedResult(st)) try { saveState(st); } catch {}
      return st;
    }
  } catch {}
  if (memoryState) return clone(memoryState);
  const fresh = addStarterData({ settings: defaultSettings(), connections: [], suites: [], runs: [] });
  try { saveState(fresh); } catch { memoryState = fresh; }
  return clone(fresh);
}

function saveState(st) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(st));
    memoryState = null;
  } catch (err) {
    memoryState = clone(st);
    if (err?.name === "QuotaExceededError") throw new Error("Browser storage is full. Delete old runs (Settings → privacy) and try again.");
  }
}

/** Load, mutate, save. */
function mutate(fn) {
  const st = loadState();
  const out = fn(st);
  saveState(st);
  return clone(out);
}

const find = (list, id, what) => {
  const found = list.find((x) => x.id === id);
  if (!found) throw new Error(`${what} not found.`);
  return found;
};

const suiteSummary = ({ cases, ...s }) => ({ ...s, case_count: cases.length, categories: [...new Set(cases.map((c) => c.category))], domains: [...new Set(cases.map((c) => c.domain))] });
const suiteFull = (s) => ({ ...s, case_count: s.cases.length });
const runSummary = ({ results, ...r }) => r;
const newestFirst = (runs) => [...runs].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));

function connectionFields(p) {
  const type = str(p.provider_type, "provider_type", 40).toLowerCase();
  if (!["demo", "manual"].includes(type)) throw new Error(LOCAL_ONLY);
  // Explicit field list: an API key must never reach localStorage.
  return {
    name: str(p.name, "name", 100),
    provider_type: type,
    model_name: str(p.model_name, "model_name", 120),
    base_url: "",
    enabled: p.enabled !== false,
    is_paid_optional: false,
    is_demo: type === "demo",
    notes: str(p.notes, "notes", 500, true),
  };
}

function conditionWarnings(runs) {
  const out = [];
  const distinct = (fn) => [...new Set(runs.map(fn))];
  if (distinct((r) => `${r.suite_id}@${r.suite_version}`).length > 1) out.push("Different test suites or suite versions are being compared — scores may not be directly comparable.");
  const modes = distinct((r) => r.mode);
  if (modes.length > 1) out.push(`Mixed evaluation modes (${modes.sort().join(", ")}). Manual/demo/live measurements are not strictly equivalent.`);
  const temps = distinct((r) => Number(r.config?.temperature || 0));
  if (temps.length > 1) out.push(`Temperature settings differ across runs (${temps.sort().join(", ")}).`);
  if (distinct((r) => Number(r.config?.repetitions || 1)).length > 1) out.push("Repetition counts differ across runs — reliability/p95 estimates have unequal sample sizes.");
  if (distinct((r) => r.hardware?.os || "unknown").length > 1) out.push("Runs were measured on different hardware/environments — avoid ranking speed without noting conditions.");
  const providers = distinct((r) => r.provider_type);
  if (providers.includes("demo") && providers.length > 1) out.push("DEMO simulated results are mixed with real/manual runs — DEMO numbers are fictional!");
  return out;
}

export function triggerBlobDownload(content, filename, mimeType) {
  const url = URL.createObjectURL(new Blob([content], { type: mimeType }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const localDemoApi = {
  getMeta: async () => ({
    name: "EvalAI",
    version: VERSION,
    static_mode: true,
    tagline: "Universal AI Evaluation, Benchmarking & Comparison Platform",
    disclaimer: seed.DISCLAIMER,
    limitations: LIMITATIONS,
    categories: [...CATEGORIES],
    providers: PROVIDER_CATALOG,
    hardware: { os: "Browser static mode (no server)", architecture: globalThis.navigator?.platform || "web", python_version: "n/a (static)", cpu_cores_logical: globalThis.navigator?.hardwareConcurrency || "n/a", ram_total_gb: "n/a" },
    default_weights: DEFAULT_WEIGHTS,
    default_missing_policy: "renormalise",
    default_latency_thresholds: DEFAULT_THRESHOLDS,
  }),

  getDashboard: async () => {
    const st = loadState();
    const runs = newestFirst(st.runs).map(runSummary);
    return {
      kpis: {
        total_runs: runs.length,
        completed_runs: runs.filter((r) => r.status === "completed").length,
        demo_runs: runs.filter((r) => r.is_demo).length,
        manual_runs: runs.filter((r) => r.mode === "manual").length,
        critical_safety_runs: runs.filter((r) => r.has_critical_safety).length,
        suite_count: st.suites.length,
        total_test_cases: st.suites.reduce((a, s) => a + s.cases.length, 0),
        connection_count: st.connections.length,
        enabled_connections: st.connections.filter((c) => c.enabled).length,
      },
      recent_runs: runs.slice(0, 8),
      suites: st.suites.slice(0, 6).map(suiteSummary),
      has_demo_only: runs.length > 0 && runs.every((r) => r.is_demo),
      disclaimer: seed.DISCLAIMER,
    };
  },

  getSettings: async () => loadState().settings,
  updateSettings: async (p) => mutate((st) => {
    if (p.weights) st.settings.weights = validateWeights(p.weights);
    if (p.missing_policy) {
      if (!["renormalise", "incomplete"].includes(p.missing_policy)) throw new Error("missing_policy must be 'renormalise' or 'incomplete'.");
      st.settings.missing_policy = p.missing_policy;
    }
    if (p.latency_thresholds) {
      st.settings.latency_thresholds = Object.fromEntries(Object.entries(DEFAULT_THRESHOLDS).map(([k, v]) => [k, number(p.latency_thresholds[k] ?? v, k, 50, 1e7)]));
    }
    if (p.store_responses !== undefined) st.settings.store_responses = Boolean(p.store_responses);
    return st.settings;
  }),

  wipeHistory: async () => mutate((st) => {
    const n = st.runs.length;
    st.runs = [];
    return { deleted_runs: n };
  }),
  stripResponses: async () => mutate((st) => {
    let count = 0;
    st.runs.forEach((r) => r.results.forEach((it) => { it.response_text = "[REDACTED BY PRIVACY SETTING]"; count++; }));
    return { redacted_results: count };
  }),
  clearSecrets: async () => ({ status: "cleared" }),
  resetDemo: async () => mutate((st) => {
    st.savedResultAdded = false;
    addStarterData(st);
    return { status: "seeded" };
  }),

  listConnections: async () => ({ connections: loadState().connections.map(connectionView), catalog: PROVIDER_CATALOG }),
  createConnection: async (p) => mutate((st) => {
    const fields = connectionFields(p);
    const c = { id: uid("conn"), ...fields, last_status: fields.provider_type };
    st.connections.push(c);
    return connectionView(c);
  }),
  updateConnection: async (id, p) => mutate((st) => {
    const c = find(st.connections, id, "Connection");
    Object.assign(c, connectionFields({ ...c, ...p }));
    return connectionView(c);
  }),
  deleteConnection: async (id) => mutate((st) => {
    find(st.connections, id, "Connection");
    st.connections = st.connections.filter((c) => c.id !== id);
    return { deleted: true, id };
  }),
  testConnection: async (id) => {
    const c = find(loadState().connections, id, "Connection");
    if (c.provider_type === "demo") return { ok: true, status: "demo", message: "Browser DEMO simulator ready (fictional sample data).", models: ["demo-atlas-balanced", "demo-nova-fast", "demo-spark-unsafe"], guidance: "" };
    if (c.provider_type === "manual") return { ok: true, status: "manual", message: "Manual response mode is ready.", models: ["manual-paste"], guidance: "" };
    return { ok: false, status: "offline", message: LOCAL_ONLY, models: [], guidance: "Use DEMO or Manual Response Mode on GitHub Pages." };
  },

  listSuites: async () => ({ suites: loadState().suites.map(suiteSummary) }),
  getSuite: async (id) => suiteFull(find(loadState().suites, id, "Test suite")),
  createSuite: async (p) => mutate((st) => {
    const s = { id: uid("suite"), ...suiteFields(p), is_starter: false, cases: [], created_at: nowIso(), updated_at: nowIso() };
    st.suites.push(s);
    return suiteSummary(s);
  }),
  updateSuite: async (id, p) => mutate((st) => {
    const s = find(st.suites, id, "Test suite");
    Object.assign(s, suiteFields({ ...s, ...p }), { updated_at: nowIso() });
    return suiteSummary(s);
  }),
  deleteSuite: async (id) => mutate((st) => {
    find(st.suites, id, "Test suite");
    st.suites = st.suites.filter((x) => x.id !== id);
    return { deleted: true, id };
  }),
  importSuite: async (p) => mutate((st) => {
    let raw = p.cases;
    if (!raw && typeof p.csv === "string") {
      raw = parseCsv(p.csv).map((row) => {
        let rubric = {};
        if (row.rubric_json) { try { rubric = JSON.parse(row.rubric_json); } catch {} }
        else if (row.required_keywords) rubric = { required_keywords: row.required_keywords.split(";").map((k) => k.trim()).filter(Boolean) };
        return { ...row, rubric };
      });
    }
    if (!Array.isArray(raw) || !raw.length) throw new Error("Provide a non-empty 'cases' array (or 'csv' string).");
    if (raw.length > 500) throw new Error("Maximum 500 test cases allowed per import.");
    const id = uid("suite");
    const cases = raw.map((c, i) => {
      const tc = validateCase(c);
      return { id: uid("tc"), suite_id: id, ...tc, case_code: tc.case_code || `IMP-${String(i + 1).padStart(3, "0")}` };
    });
    const s = { id, ...suiteFields({ ...p, name: p.name || "Imported Suite", source: p.source || "User Import", license: p.license || "Check source license" }), is_starter: false, cases, created_at: nowIso(), updated_at: nowIso() };
    st.suites.push(s);
    return suiteFull(s);
  }),
  addCase: async (suiteId, p) => mutate((st) => {
    const s = find(st.suites, suiteId, "Test suite");
    const tc = { id: uid("tc"), suite_id: suiteId, ...validateCase(p) };
    tc.case_code ||= `TC-${s.cases.length + 1}`;
    s.cases.push(tc);
    return tc;
  }),
  updateCase: async (caseId, p) => mutate((st) => {
    for (const s of st.suites) {
      const tc = s.cases.find((c) => c.id === caseId);
      if (tc) {
        const next = validateCase(p);
        next.case_code ||= tc.case_code;
        return Object.assign(tc, next);
      }
    }
    throw new Error("Test case not found.");
  }),
  deleteCase: async (caseId) => mutate((st) => {
    for (const s of st.suites) s.cases = s.cases.filter((c) => c.id !== caseId);
    return { deleted: true, id: caseId };
  }),

  listRuns: async (params = {}) => {
    let runs = newestFirst(loadState().runs).map(runSummary);
    const q = String(params.search || "").toLowerCase();
    if (q) runs = runs.filter((r) => [r.name, r.model_label, r.model_name, r.suite_name].join(" ").toLowerCase().includes(q));
    if (params.mode) runs = runs.filter((r) => r.mode === params.mode);
    if (params.safety_only) runs = runs.filter((r) => r.has_critical_safety);
    return { runs };
  },
  getRun: async (id) => clone(find(loadState().runs, id, "Evaluation run")),

  startRuns: async (p) => mutate((st) => {
    const suite = find(st.suites, p.suite_id, "Test suite");
    if (!p.connection_ids?.length) throw new Error("Select at least one model connection.");
    const categories = (p.categories || CATEGORIES).filter((c) => CATEGORIES.includes(c));
    if (!categories.length) throw new Error("Select at least one evaluation category.");
    let cases = suite.cases.filter((c) => categories.includes(c.category));
    if (!cases.length && categories.includes("performance")) cases = suite.cases;
    if (!cases.length) throw new Error("The selected suite has no test cases matching the chosen categories.");
    const config = {
      repetitions: Math.trunc(number(p.repetitions ?? 1, "repetitions", 1, 10)),
      temperature: number(p.temperature ?? 0, "temperature", 0, 2),
      max_tokens: Math.trunc(number(p.max_tokens ?? 512, "max_tokens", 16, 8192)),
      timeout_seconds: number(p.timeout_seconds ?? 30, "timeout_seconds", 1, 120),
      prompt_template: str(p.prompt_template || "{prompt}", "prompt_template", 1000),
    };
    const conns = p.connection_ids.map((cid) => find(st.connections, cid, "Connection"));
    if (conns.some((c) => c.provider_type !== "demo")) throw new Error(LOCAL_ONLY);
    const prefix = String(p.name || "").trim().slice(0, 120);
    const runs = conns.map((conn) => {
      const name = !prefix ? `${suite.name.slice(0, 28)} — ${conn.name}` : conns.length > 1 ? `${prefix} (${conn.name})` : prefix;
      const run = demoRun({ id: uid("run"), name, suite, cases, conn, categories, config, settings: st.settings });
      st.runs.push(run);
      return runSummary(run);
    });
    return { runs };
  }),

  submitManualRun: async (p) => mutate((st) => {
    const suite = find(st.suites, p.suite_id, "Test suite");
    const label = str(p.model_label || "Manual Model", "model_label", 120);
    const id = uid("run");
    const results = [];
    for (const entry of p.responses || []) {
      const tc = suite.cases.find((c) => c.id === entry.case_id) || suite.cases.find((c) => c.case_code === entry.case_code);
      const text = String(entry.response_text || "").slice(0, 50000);
      if (!tc || !text.trim()) continue;
      const rep = Math.max(1, Math.min(10, Math.trunc(Number(entry.repetition) || 1)));
      results.push(resultRow(id, tc, rep, text, st.settings));
    }
    if (!results.length) throw new Error("No non-empty responses matched test cases in this suite.");
    const run = {
      id, name: str(p.name || `Manual Eval — ${label}`, "name", 140), suite_id: suite.id, suite_name: suite.name, suite_version: suite.version,
      connection_id: "conn_manual_default", provider_type: "manual", model_name: label.toLowerCase().replace(/\s+/g, "-").slice(0, 60), model_label: label,
      mode: "manual", is_demo: false, status: "completed", error_message: "", created_at: nowIso(),
      categories: p.categories || [...new Set([...results.map((r) => r.category), "performance", "reliability"])].sort(),
      config: { repetitions: Math.max(...results.map((r) => r.repetition)), notes: str(p.notes, "notes", 500, true) },
      hardware: { note: "Manual mode — true model latency and hardware usage are not measurable." },
    };
    st.runs.push(finishRun(run, results, st.settings));
    return run;
  }),

  cancelRun: async (id) => ({ cancelled: true, id }), // browser demo runs finish instantly
  deleteRun: async (id) => mutate((st) => {
    find(st.runs, id, "Run");
    st.runs = st.runs.filter((r) => r.id !== id);
    return { deleted: true, id };
  }),

  submitHumanReview: async (resultId, p) => mutate((st) => {
    for (const run of st.runs) {
      const it = run.results.find((x) => x.id === resultId);
      if (!it) continue;
      const status = String(p.status || "approved").toLowerCase();
      if (!["approved", "overridden", "flagged", "none"].includes(status)) throw new Error("status must be approved, overridden, flagged, or none.");
      const hasScore = p.score !== undefined && p.score !== null && p.score !== "";
      it.human_review_status = status;
      it.human_review_score = status === "overridden" && hasScore ? number(p.score, "score", 0, 100) : null;
      it.human_review_notes = str(p.notes, "notes", 1000, true);
      if (p.critical_safety_flag !== undefined && p.critical_safety_flag !== null) it.critical_safety_flag = Boolean(p.critical_safety_flag);
      const summary = summarizeRun(run.results, run.mode, run.categories, run.config?.repetitions || 1, st.settings.weights, st.settings.missing_policy, st.settings.latency_thresholds);
      applySummary(run, summary);
      return { result: it, run };
    }
    throw new Error("Result item not found.");
  }),

  compareRuns: async (p) => {
    const st = loadState();
    if (!Array.isArray(p.run_ids) || p.run_ids.length < 2) throw new Error("Select at least 2 runs to compare.");
    const weights = p.weights ? validateWeights(p.weights) : st.settings.weights;
    const policy = ["renormalise", "incomplete"].includes(p.missing_policy) ? p.missing_policy : st.settings.missing_policy;
    const runs = p.run_ids.slice(0, 10).map((id) => st.runs.find((r) => r.id === id)).filter(Boolean)
      .map((r) => ({ ...runSummary(r), recomputed_overall: computeOverall(r.summary?.categories || {}, weights, policy) }));
    if (runs.length < 2) throw new Error("At least 2 valid runs are required for comparison.");
    const value = (r) => r.recomputed_overall.score ?? -1;
    runs.sort((a, b) => value(b) - value(a));
    return { runs, weights_used: weights, missing_policy: policy, condition_warnings: conditionWarnings(runs), disclaimer: "Rankings change when weights, suites, or test conditions change." };
  },

  exportRunCsv: async (id) => {
    const run = await localDemoApi.getRun(id);
    triggerBlobDownload("\ufeff" + runCsv(run), `evalai_${id}.csv`, "text/csv;charset=utf-8");
  },
  exportRunJson: async (id) => {
    const run = await localDemoApi.getRun(id);
    triggerBlobDownload(JSON.stringify({ evalai_version: VERSION, disclaimer: seed.DISCLAIMER, run }, null, 2), `evalai_${id}.json`, "application/json");
  },
  exportRunPdf: async (id) => {
    const run = await localDemoApi.getRun(id);
    triggerBlobDownload(runPdf(run, seed.DISCLAIMER, seed.LIMITATIONS, VERSION), `evalai_${id}.pdf`, "application/pdf");
  },
  exportSuiteJson: async (id) => {
    const s = await localDemoApi.getSuite(id);
    const keys = ["case_code", "category", "domain", "prompt", "expected_answer", "scoring_method", "rubric", "difficulty", "tags", "safety_label", "variation_group", "source", "license"];
    const payload = { name: s.name, description: s.description, version: s.version, source: s.source, license: s.license, cases: s.cases.map((c) => Object.fromEntries(keys.map((k) => [k, c[k]]))) };
    triggerBlobDownload(JSON.stringify(payload, null, 2), `${id}.json`, "application/json");
  },
  exportComparisonCsv: async (ids) => {
    const st = loadState();
    const runs = ids.map((id) => st.runs.find((r) => r.id === id)).filter(Boolean);
    triggerBlobDownload("\ufeff" + comparisonCsv(runs), "evalai_comparison.csv", "text/csv;charset=utf-8");
  },
};
