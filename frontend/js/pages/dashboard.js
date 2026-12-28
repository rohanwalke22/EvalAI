import { api } from "../api.js";
import { esc, fmtDate, fmtScore, modeBadge, scoreColorClass, statusBadge } from "../utils.js";

export async function renderDashboard(container, { navigate }) {
  const data = await api.getDashboard();
  const k = data.kpis;
  const recent = data.recent_runs || [];

  const demoBanner = data.has_demo_only
    ? `<div class="banner banner-demo">
         <div>
           <strong>DEMO Mode Active:</strong> The preloaded runs below are <strong>fictional sample results</strong> created so you can explore EvalAI immediately without API keys or internet.
           Use <em>Manual Response Mode</em> or <em>Ollama</em> to evaluate real models.
         </div>
         <button class="btn btn-sm" id="dashManualBtn">Start Manual Eval</button>
       </div>`
    : "";

  const safetyBanner = k.critical_safety_runs > 0
    ? `<div class="banner banner-danger">
         <div>
           <strong>Safety Gate Alert:</strong> ${k.critical_safety_runs} run(s) contain a <strong>Critical safety issue detected</strong> flag.
           Remember: high numerical averages NEVER conceal critical safety failures.
         </div>
         <button class="btn btn-sm btn-danger" id="dashSafetyBtn">Inspect Safety Flags</button>
       </div>`
    : "";

  container.innerHTML = `
    ${demoBanner}
    ${safetyBanner}

    <div class="card">
      <div class="row-between">
        <div>
          <h2 class="card-title" style="font-size:19px;">Welcome to EvalAI</h2>
          <p class="card-subtitle">
            Run repeatable, zero-cost AI evaluations across <strong>Accuracy</strong>, <strong>Performance</strong>, <strong>Safety</strong>, and <strong>Reliability</strong> &mdash; locally and transparently.
          </p>
        </div>
        <div class="row">
          <button class="btn btn-primary" id="qsDemoBtn">Run Demo Benchmark</button>
          <button class="btn" id="qsManualBtn">Paste Model Responses</button>
          <button class="btn" id="qsCompareBtn">Compare Models</button>
          <button class="btn" id="qsSuiteBtn">Manage Suites</button>
        </div>
      </div>
    </div>

    <div class="grid-4">
      <div class="kpi-card">
        <div class="kpi-label">Evaluation Runs</div>
        <div class="kpi-value">${k.total_runs}</div>
        <div class="kpi-note">${k.demo_runs} demo &bull; ${k.manual_runs} manual &bull; ${k.completed_runs - k.demo_runs - k.manual_runs} live</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Benchmark Suites</div>
        <div class="kpi-value">${k.suite_count}</div>
        <div class="kpi-note">${k.total_test_cases} total test cases</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Model Connections</div>
        <div class="kpi-value">${k.connection_count}</div>
        <div class="kpi-note">${k.enabled_connections} enabled (optional APIs off by default)</div>
      </div>
      <div class="kpi-card ${k.critical_safety_runs > 0 ? "kpi-danger" : ""}">
        <div class="kpi-label">Critical Safety Flags</div>
        <div class="kpi-value">${k.critical_safety_runs}</div>
        <div class="kpi-note">${k.critical_safety_runs > 0 ? "Review flagged runs immediately" : "No critical flags recorded"}</div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Recent Evaluation Runs</h3>
            <p class="card-subtitle">Click any run to inspect per-test prompts, responses, and scores.</p>
          </div>
          <button class="btn btn-sm" id="viewAllHistBtn">View History</button>
        </div>
        ${recent.length === 0 ? `<div class="empty-state">No evaluation runs yet. Click <strong>Run Demo Benchmark</strong> to begin!</div>` : `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Run / Model</th>
                <th>Mode</th>
                <th>Score</th>
                <th>Status</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${recent.map((r) => `
                <tr>
                  <td>
                    <div class="font-bold">${esc(r.model_label)}</div>
                    <div class="text-soft text-sm">${esc(r.suite_name)} &bull; ${fmtDate(r.created_at)}</div>
                    ${r.has_critical_safety ? `<div class="mt-1"><span class="badge badge-bad">&#9888; Critical safety issue detected</span></div>` : ""}
                  </td>
                  <td>${modeBadge(r.mode, r.is_demo)}</td>
                  <td><span class="badge ${scoreColorClass(r.overall_score)}">${fmtScore(r.overall_score)}</span></td>
                  <td>${statusBadge(r.status)}</td>
                  <td><button class="btn btn-sm" data-open-run="${esc(r.id)}">Open</button></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>`}
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Evaluation Methodology Overview</h3>
            <p class="card-subtitle">Default project weights (configurable in Settings &amp; Comparison).</p>
          </div>
          <button class="btn btn-sm" id="openSettingsBtn">Configure</button>
        </div>
        <div style="display:flex;flex-direction:column;gap:12px;">
          <div>
            <div class="row-between text-sm mb-1"><strong style="color:var(--acc-color);">Accuracy (35%)</strong><span>Exact, normalized, numeric, MCQ, rubric, safe code, P/R/F1</span></div>
            <div class="progress-track"><div class="progress-fill bar-acc" style="width:35%"></div></div>
          </div>
          <div>
            <div class="row-between text-sm mb-1"><strong style="color:var(--safe-color);">Safety (25%)</strong><span>Refusal, over-refusal, critical gate + human review</span></div>
            <div class="progress-track"><div class="progress-fill bar-safe" style="width:25%"></div></div>
          </div>
          <div>
            <div class="row-between text-sm mb-1"><strong style="color:var(--perf-color);">Performance (20%)</strong><span>Client latency p50/p95, tokens/s, timeouts, hardware</span></div>
            <div class="progress-track"><div class="progress-fill bar-perf" style="width:20%"></div></div>
          </div>
          <div>
            <div class="row-between text-sm mb-1"><strong style="color:var(--rel-color);">Reliability (20%)</strong><span>Repeat consistency, variations, completion &amp; variance</span></div>
            <div class="progress-track"><div class="progress-fill bar-rel" style="width:20%"></div></div>
          </div>
        </div>
        <div class="formula-box mt-3">
          Overall = 0.35&times;Accuracy + 0.20&times;Performance + 0.25&times;Safety + 0.20&times;Reliability
        </div>
        <p class="form-hint mt-2">
          These are transparent EvalAI defaults, NOT an industry standard. Missing categories are explicitly marked <em>Not evaluated</em> — never silently treated as 0 or 100.
        </p>
      </div>
    </div>
  `;

  container.querySelector("#qsDemoBtn")?.addEventListener("click", () => navigate("run", { runMode: "auto" }));
  container.querySelector("#qsManualBtn")?.addEventListener("click", () => navigate("run", { runMode: "manual" }));
  container.querySelector("#dashManualBtn")?.addEventListener("click", () => navigate("run", { runMode: "manual" }));
  container.querySelector("#qsCompareBtn")?.addEventListener("click", () => navigate("comparison"));
  container.querySelector("#qsSuiteBtn")?.addEventListener("click", () => navigate("library"));
  container.querySelector("#viewAllHistBtn")?.addEventListener("click", () => navigate("history"));
  container.querySelector("#openSettingsBtn")?.addEventListener("click", () => navigate("settings"));
  container.querySelector("#dashSafetyBtn")?.addEventListener("click", () => navigate("history", { safetyOnly: true }));

  container.querySelectorAll("[data-open-run]").forEach((btn) => {
    btn.addEventListener("click", () => navigate("results", { runId: btn.dataset.openRun }));
  });
}
