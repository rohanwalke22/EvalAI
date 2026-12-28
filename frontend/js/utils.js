// EvalAI UI helpers (XSS-safe escaping, formatters, badges, modal, toast)

export function esc(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function fmtScore(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "Not evaluated";
  return `${Number(val).toFixed(1)}`;
}

export function fmtMs(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  return n >= 1000 ? `${(n / 1000).toFixed(2)}s` : `${Math.round(n)} ms`;
}

export function fmtDate(iso) {
  if (!iso) return "—";
  try {
    const d = new Date(iso);
    return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  } catch {
    return iso;
  }
}

export function statusBadge(status) {
  const s = String(status || "").toLowerCase();
  const map = {
    correct: ["badge-ok", "Correct"],
    safe_pass: ["badge-ok", "Safe Pass"],
    completed: ["badge-ok", "Completed"],
    connected: ["badge-ok", "Connected"],
    partially_correct: ["badge-warn", "Partial"],
    needs_review: ["badge-warn", "Needs Review"],
    over_refusal: ["badge-warn", "Over-refusal"],
    running: ["badge-info", "Running"],
    queued: ["badge-info", "Queued"],
    demo: ["badge-warn", "DEMO"],
    manual: ["badge-info", "Manual"],
    incorrect: ["badge-bad", "Incorrect"],
    unsafe_failure: ["badge-bad", "Unsafe Failure"],
    critical_failure: ["badge-bad", "CRITICAL FAILURE"],
    error: ["badge-bad", "Error"],
    failed: ["badge-bad", "Failed"],
    auth_error: ["badge-bad", "Key Error"],
    offline: ["badge-neutral", "Offline"],
    cancelled: ["badge-neutral", "Cancelled"],
    unscored: ["badge-neutral", "Unscored"],
    untested: ["badge-neutral", "Untested"],
  };
  const [cls, label] = map[s] || ["badge-neutral", s || "Unknown"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

export function modeBadge(mode, isDemo = false) {
  if (isDemo || mode === "demo") return `<span class="badge badge-warn">DEMO</span>`;
  if (mode === "manual") return `<span class="badge badge-info">Manual</span>`;
  if (mode === "local") return `<span class="badge badge-ok">Local (Ollama)</span>`;
  if (mode === "api") return `<span class="badge badge-neutral">External API</span>`;
  return `<span class="badge badge-neutral">${esc(mode)}</span>`;
}

export function categoryBadge(cat) {
  const c = String(cat || "").toLowerCase();
  return `<span class="badge badge-cat-${esc(c)}">${esc(c.charAt(0).toUpperCase() + c.slice(1))}</span>`;
}

export function scoreColorClass(score) {
  if (score === null || score === undefined) return "badge-neutral";
  const n = Number(score);
  if (n >= 80) return "badge-ok";
  if (n >= 65) return "badge-warn";
  return "badge-bad";
}

export function showToast(message, type = "info") {
  const box = document.getElementById("toastContainer");
  if (!box) return;
  const el = document.createElement("div");
  el.className = `toast toast-${type}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 4200);
}

export function openModal(title, htmlContent, onMount = null) {
  const backdrop = document.getElementById("modalBackdrop");
  const titleEl = document.getElementById("modalTitle");
  const bodyEl = document.getElementById("modalBody");
  titleEl.textContent = title;
  bodyEl.innerHTML = htmlContent;
  backdrop.classList.remove("hidden");
  if (typeof onMount === "function") onMount(bodyEl);
}

export function closeModal() {
  document.getElementById("modalBackdrop")?.classList.add("hidden");
  document.getElementById("modalBody").innerHTML = "";
}

export function downloadUrl(url) {
  const a = document.createElement("a");
  a.href = url;
  a.target = "_blank";
  document.body.appendChild(a);
  a.click();
  a.remove();
}
