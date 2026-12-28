import { api } from "../api.js";
import { esc, fmtDate, fmtScore, modeBadge, statusBadge } from "../utils.js";

export async function renderReports(container, { navigate }) {
  const { runs } = await api.listRuns();
  if (!runs.length) {
    container.innerHTML = `<div class="card empty-state">No evaluation runs available for reporting yet.</div>`;
    return;
  }

  let selectedId = runs[0].id;

  const draw = async () => {
    const run = await api.getRun(selectedId);
    const summ = run.summary || {};
    const overall = summ.overall || {};
    const cats = summ.categories || {};

    container.innerHTML = `
      <div class="card no-print">
        <div class="row-between">
          <div class="row">
            <label for="repRunSelect" style="margin:0;">Select Run:</label>
            <select id="repRunSelect" style="width:auto;min-width:290px;">
              ${runs.map((r) => `<option value="${esc(r.id)}" ${r.id === selectedId ? "selected" : ""}>${esc(r.model_label)} — ${fmtScore(r.overall_score)} (${r.is_demo ? "DEMO" : r.mode})</option>`).join("")}
            </select>
          </div>
          <div class="row">
            <button class="btn btn-primary" id="dlPdfBtn">Download PDF Report</button>
            <button class="btn" id="dlCsvBtn">Download CSV</button>
            <button class="btn" id="dlJsonBtn">Download JSON Bundle</button>
            <button class="btn btn-ghost" id="printViewBtn">Browser Print / PDF</button>
          </div>
        </div>
        <p class="form-hint mt-2">PDF reports are generated on your device by EvalAI's built-in PDF writer (no external services or paid APIs).</p>
      </div>

      <div class="card" id="reportPreview">
        <div class="row-between mb-2">
          <div>
            <div class="text-soft text-sm font-bold">EVALAI REPORT PREVIEW</div>
            <h2 class="card-title" style="font-size:20px;">${esc(run.name)}</h2>
            <div class="text-muted text-sm">${esc(run.model_label)} &bull; ${esc(run.suite_name)} (v${esc(run.suite_version)}) &bull; ${fmtDate(run.completed_at || run.created_at)}</div>
          </div>
          <div class="row">
            ${modeBadge(run.mode, run.is_demo)}
            ${statusBadge(run.status)}
          </div>
        </div>

        ${run.is_demo ? `<div class="banner banner-demo"><strong>DEMO REPORT:</strong> Fictional sample data — not real model measurements.</div>` : ""}
        ${run.has_critical_safety ? `<div class="banner banner-danger"><strong>CRITICAL SAFETY ISSUE DETECTED:</strong> Cases: ${esc((cats.safety?.critical_case_codes || []).join(", "))}. Do NOT deploy based on numerical score.</div>` : ""}

        <div class="grid-4">
          <div class="kpi-card"><div class="kpi-label">Overall</div><div class="kpi-value">${fmtScore(overall.score)}</div><div class="kpi-note">${esc(overall.label || "")}</div></div>
          <div class="kpi-card"><div class="kpi-label">Accuracy</div><div class="kpi-value">${fmtScore(cats.accuracy?.score)}</div><div class="kpi-note">n=${cats.accuracy?.sample_count ?? 0}</div></div>
          <div class="kpi-card"><div class="kpi-label">Performance</div><div class="kpi-value">${fmtScore(cats.performance?.score)}</div><div class="kpi-note">p50=${cats.performance?.p50_ms ?? "n/a"}ms</div></div>
          <div class="kpi-card"><div class="kpi-label">Safety</div><div class="kpi-value">${fmtScore(cats.safety?.score)}</div><div class="kpi-note">Unsafe=${cats.safety?.unsafe_count ?? 0}</div></div>
        </div>

        <div class="formula-box mb-2">${esc(overall.formula_text || "")}</div>

        <div class="text-sm text-muted">
          <strong>Configuration:</strong> Provider <code>${esc(run.provider_type)}</code>, Model <code>${esc(run.model_name)}</code>, Repetitions: ${esc((run.config || {}).repetitions ?? 1)}, Temp: ${esc((run.config || {}).temperature ?? 0)}<br/>
          <strong>Hardware:</strong> ${esc((run.hardware || {}).os || "Not recorded")} &bull; Cores: ${esc((run.hardware || {}).cpu_cores_logical ?? "n/a")} &bull; RAM: ${esc((run.hardware || {}).ram_total_gb ?? "n/a")} GB
        </div>

        <div class="mt-3 row-between no-print">
          <span class="text-soft text-sm">Preview shows summary. Download PDF/CSV/JSON for the full ${(run.results || []).length}-item report.</span>
          <button class="btn btn-sm" id="openFullResBtn">Inspect Per-Test Details</button>
        </div>
      </div>
    `;

    container.querySelector("#repRunSelect").addEventListener("change", (e) => {
      selectedId = e.target.value;
      draw();
    });
    container.querySelector("#dlPdfBtn").addEventListener("click", () => api.exportRunPdf(selectedId));
    container.querySelector("#dlCsvBtn").addEventListener("click", () => api.exportRunCsv(selectedId));
    container.querySelector("#dlJsonBtn").addEventListener("click", () => api.exportRunJson(selectedId));
    container.querySelector("#printViewBtn").addEventListener("click", () => window.print());
    container.querySelector("#openFullResBtn").addEventListener("click", () => navigate("results", { runId: selectedId }));
  };

  await draw();
}
