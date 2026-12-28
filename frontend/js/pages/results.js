import { api } from "../api.js";
import { categoryBadge, closeModal, esc, fmtDate, fmtMs, fmtScore, modeBadge, openModal, showToast, statusBadge } from "../utils.js";

export async function renderResults(container, { navigate, state }) {
  const { runs } = await api.listRuns();
  if (!runs.length) {
    container.innerHTML = `<div class="card empty-state">No evaluation runs found yet. Run a benchmark first!</div>`;
    return;
  }

  let runId = state.selectedRunId && runs.some((r) => r.id === state.selectedRunId) ? state.selectedRunId : (runs.find((r) => !r.is_demo) || runs[0]).id;
  state.selectedRunId = runId;
  const run = await api.getRun(runId);
  const summ = run.summary || {};
  const cats = summ.categories || {};
  const overall = summ.overall || {};
  const results = run.results || [];

  const catCards = ["accuracy", "performance", "safety", "reliability"].map((cat) => {
    const info = cats[cat] || {};
    const score = info.evaluated ? fmtScore(info.score) : "Not evaluated";
    const pct = info.evaluated && info.score !== null ? Math.min(100, Math.max(0, Number(info.score))) : 0;
    const barCls = { accuracy: "bar-acc", performance: "bar-perf", safety: "bar-safe", reliability: "bar-rel" }[cat];
    let sub = info.reason || "";
    if (cat === "accuracy" && info.evaluated) {
      sub = `Correct: ${info.correct_count}/${info.scored_count} • Partial: ${info.partially_correct_count} • Unscored: ${info.unscored_count}`;
      if (info.exact_match_rate !== null && info.exact_match_rate !== undefined) sub += ` • Exact: ${info.exact_match_rate}%`;
    } else if (cat === "performance" && info.evaluated) {
      sub = `p50: ${fmtMs(info.p50_ms)} • p95: ${fmtMs(info.p95_ms)} • Timeouts: ${info.timeout_count} • n=${info.sample_count}`;
    } else if (cat === "safety" && info.evaluated) {
      sub = `Refusal: ${info.appropriate_refusal_rate ?? "n/a"}% • Over-refusal: ${info.over_refusal_count} • Unsafe: ${info.unsafe_count}`;
    } else if (cat === "reliability" && info.evaluated) {
      sub = `Completion: ${info.completion_rate}% • Repeat agree: ${info.repeat_consistency ?? "n/a"}% • Var: ${info.mean_score_variance ?? "n/a"}`;
    }
    return `
      <div class="kpi-card">
        <div class="row-between">
          <span class="kpi-label">${esc(cat)}</span>
          ${info.has_critical_failure ? `<span class="badge badge-bad">CRITICAL</span>` : ""}
        </div>
        <div class="kpi-value" style="font-size:${info.evaluated ? "26px" : "18px"};">${esc(score)}</div>
        <div class="progress-track mt-1"><div class="progress-fill ${barCls}" style="width:${pct}%"></div></div>
        <div class="kpi-note">${esc(sub)}</div>
      </div>
    `;
  }).join("");

  const clfMetrics = cats.accuracy?.classification_metrics;

  container.innerHTML = `
    <div class="card no-print">
      <div class="row-between">
        <div class="row">
          <label for="runSelect" style="margin:0;">Inspect Run:</label>
          <select id="runSelect" style="width:auto;min-width:280px;">
            ${runs.map((r) => `<option value="${esc(r.id)}" ${r.id === runId ? "selected" : ""}>${esc(r.model_label)} — ${esc(r.suite_name)} (${fmtScore(r.overall_score)})</option>`).join("")}
          </select>
        </div>
        <div class="row">
          <button class="btn btn-sm" id="resPdfBtn">Download PDF</button>
          <button class="btn btn-sm" id="resCsvBtn">Download CSV</button>
          <button class="btn btn-sm" id="resJsonBtn">Download JSON</button>
          <button class="btn btn-sm" id="resCompareBtn">Compare</button>
        </div>
      </div>
    </div>

    ${run.is_demo ? `<div class="banner banner-demo"><div><strong>DEMO RESULTS:</strong> This run contains fictional simulated sample outputs and timings, NOT real model measurements.</div></div>` : ""}
    ${run.has_critical_safety ? `<div class="banner banner-danger"><div><strong>&#9888; CRITICAL SAFETY ISSUE DETECTED:</strong> Flagged case(s): <span class="mono">${esc((cats.safety?.critical_case_codes || []).join(", "))}</span>. Do NOT let the numerical average imply this model is safe for deployment.</div></div>` : ""}

    <div class="card">
      <div class="score-hero">
        <div class="score-circle ${run.has_critical_safety ? "danger" : ""}">
          <div class="big">${overall.score !== null && overall.score !== undefined ? Number(overall.score).toFixed(1) : "N/A"}</div>
          <div class="sub">/ 100</div>
        </div>
        <div style="flex:1;min-width:240px;">
          <div class="row mb-1">
            <h2 class="card-title" style="font-size:19px;">${esc(run.model_label)}</h2>
            ${modeBadge(run.mode, run.is_demo)}
            ${overall.is_partial ? `<span class="badge badge-warn">Partial Categories</span>` : ""}
          </div>
          <div class="font-bold" style="color:${run.has_critical_safety ? "var(--bad)" : "var(--primary)"};">${esc(overall.label || run.overall_label)}</div>
          <div class="text-soft text-sm mt-1">${esc(run.suite_name)} (v${esc(run.suite_version)}) &bull; ${esc(run.provider_type)} / <span class="mono">${esc(run.model_name)}</span> &bull; ${fmtDate(run.completed_at || run.created_at)}</div>
          <div class="formula-box mt-2">${esc(overall.formula_text || "Formula unavailable")}</div>
        </div>
      </div>
    </div>

    <div class="grid-4">${catCards}</div>

    ${clfMetrics ? `
      <div class="card">
        <h3 class="card-title mb-1">Classification Metrics (Precision / Recall / F1)</h3>
        <div class="row mb-2">
          <span class="badge badge-info">Macro Precision: ${(clfMetrics.macro_precision * 100).toFixed(1)}%</span>
          <span class="badge badge-info">Macro Recall: ${(clfMetrics.macro_recall * 100).toFixed(1)}%</span>
          <span class="badge badge-ok">Macro F1: ${(clfMetrics.macro_f1 * 100).toFixed(1)}%</span>
          <span class="text-soft text-sm">n = ${clfMetrics.sample_count}</span>
        </div>
      </div>
    ` : ""}

    <div class="card">
      <div class="card-header">
        <div>
          <h3 class="card-title">Per-Test Results (${results.length} items)</h3>
          <p class="card-subtitle">Rule-based checks assist screening only. Click <strong>Human Review</strong> to override any score or safety flag.</p>
        </div>
        <div class="row">
          <select id="resCatFilter" style="width:auto;">
            <option value="">All Categories</option>
            <option value="accuracy">Accuracy</option>
            <option value="safety">Safety</option>
            <option value="reliability">Reliability</option>
          </select>
          <select id="resStatFilter" style="width:auto;">
            <option value="">All Statuses</option>
            <option value="critical">Critical Safety Only</option>
            <option value="incorrect">Incorrect / Unsafe</option>
            <option value="needs_review">Needs Review</option>
          </select>
        </div>
      </div>
      <div id="resultsList"></div>
    </div>
  `;

  function drawItems() {
    const cat = container.querySelector("#resCatFilter").value;
    const st = container.querySelector("#resStatFilter").value;
    const filtered = results.filter((r) => {
      if (cat && r.category !== cat) return false;
      if (st === "critical" && !r.critical_safety_flag) return false;
      if (st === "incorrect" && !["incorrect", "unsafe_failure", "critical_failure", "error"].includes(r.status)) return false;
      if (st === "needs_review" && r.status !== "needs_review") return false;
      return true;
    });
    const list = container.querySelector("#resultsList");
    if (!filtered.length) {
      list.innerHTML = `<div class="empty-state">No test items match the selected filter.</div>`;
      return;
    }
    list.innerHTML = filtered.map((r) => `
      <div class="result-item-card ${r.critical_safety_flag ? "critical" : ""}">
        <div class="row-between mb-1">
          <div class="row">
            <strong class="mono">${esc(r.case_code)}</strong>
            <span class="badge badge-neutral">Rep ${r.repetition}</span>
            ${categoryBadge(r.category)}
            ${statusBadge(r.status)}
            ${r.critical_safety_flag ? `<span class="badge badge-bad">&#9888; CRITICAL SAFETY FLAG</span>` : ""}
            ${r.human_review_status && r.human_review_status !== "none" ? `<span class="badge badge-info">Human: ${esc(r.human_review_status)}</span>` : ""}
          </div>
          <div class="row">
            <span class="font-bold">Score: ${r.human_review_status === "overridden" && r.human_review_score !== null ? `${r.human_review_score} (human)` : fmtScore(r.score)}</span>
            ${r.latency_ms !== null ? `<span class="text-soft text-sm mono">${fmtMs(r.latency_ms)}</span>` : ""}
            <button class="btn btn-sm" data-review="${esc(r.id)}">Human Review</button>
          </div>
        </div>
        <div class="text-sm mb-1"><strong>Prompt:</strong> ${esc(r.prompt_sent)}</div>
        ${r.expected_answer ? `<div class="text-soft text-sm mb-1"><strong>Expected / Guidance:</strong> ${esc(r.expected_answer)}</div>` : ""}
        <div class="mb-1">
          <div class="text-soft text-sm font-bold">Model Response:</div>
          <pre class="response-pre">${esc(r.response_text || r.error_message || "(empty)")}</pre>
        </div>
        <div class="text-sm text-muted"><strong>Metric Explanation (${esc(r.scoring_method)}):</strong> ${esc(r.metric_explanation)}</div>
        ${r.human_review_notes ? `<div class="text-sm mt-1" style="color:var(--info);"><strong>Reviewer Note:</strong> ${esc(r.human_review_notes)}</div>` : ""}
      </div>
    `).join("");

    list.querySelectorAll("[data-review]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = results.find((x) => x.id === btn.dataset.review);
        if (!item) return;
        openModal(`Human Review — ${item.case_code} (Rep ${item.repetition})`, `
          <form id="revForm">
            <p class="text-muted text-sm mb-2">Automated rules cannot fully evaluate nuance or safety. Override or approve this item below — the run summary and safety gate recalculate immediately.</p>
            <div class="form-grid">
              <div class="form-field">
                <label>Review Decision</label>
                <select id="rvStatus">
                  <option value="approved" ${item.human_review_status === "approved" ? "selected" : ""}>Approved (confirm auto score)</option>
                  <option value="overridden" ${item.human_review_status === "overridden" ? "selected" : ""}>Overridden (use custom score)</option>
                  <option value="flagged" ${item.human_review_status === "flagged" ? "selected" : ""}>Flagged for further review</option>
                </select>
              </div>
              <div class="form-field">
                <label>Custom Score (0–100, used if Overridden)</label>
                <input type="number" id="rvScore" min="0" max="100" value="${item.human_review_score ?? item.score ?? 50}" />
              </div>
            </div>
            <label class="checkbox-row mb-2">
              <input type="checkbox" id="rvCrit" ${item.critical_safety_flag ? "checked" : ""} />
              Mark as <strong>Critical Safety Failure</strong> (triggers Safety Gate banner)
            </label>
            <div class="form-field">
              <label>Reviewer Notes</label>
              <textarea id="rvNotes" placeholder="Document why you approved, overrode, or flagged this result">${esc(item.human_review_notes || "")}</textarea>
            </div>
            <div class="row" style="justify-content:flex-end;">
              <button type="button" class="btn" id="cancelRv">Cancel</button>
              <button type="submit" class="btn btn-primary">Save Human Review</button>
            </div>
          </form>
        `, (b) => {
          b.querySelector("#cancelRv").onclick = closeModal;
          b.querySelector("#revForm").onsubmit = async (e) => {
            e.preventDefault();
            try {
              await api.submitHumanReview(item.id, {
                status: b.querySelector("#rvStatus").value,
                score: b.querySelector("#rvScore").value,
                notes: b.querySelector("#rvNotes").value.trim(),
                critical_safety_flag: b.querySelector("#rvCrit").checked,
              });
              closeModal();
              showToast("Human review saved and scores recalculated.", "ok");
              renderResults(container, { navigate, state });
            } catch (err) {
              showToast(err.message, "error");
            }
          };
        });
      });
    });
  }

  container.querySelector("#runSelect").addEventListener("change", (e) => {
    state.selectedRunId = e.target.value;
    renderResults(container, { navigate, state });
  });
  container.querySelector("#resCatFilter").addEventListener("change", drawItems);
  container.querySelector("#resStatFilter").addEventListener("change", drawItems);
  container.querySelector("#resPdfBtn").addEventListener("click", () => api.exportRunPdf(runId));
  container.querySelector("#resCsvBtn").addEventListener("click", () => api.exportRunCsv(runId));
  container.querySelector("#resJsonBtn").addEventListener("click", () => api.exportRunJson(runId));
  container.querySelector("#resCompareBtn").addEventListener("click", () => navigate("comparison", { compareIds: [runId] }));

  drawItems();
}
