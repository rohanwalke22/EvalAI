import { api } from "../api.js";
import { renderGroupedBarChart, renderLatencyChart, renderRadarChart } from "../charts.js";
import { esc, fmtMs, fmtScore, modeBadge, scoreColorClass, showToast } from "../utils.js";

export async function renderComparison(container, { navigate, state }) {
  const [{ runs }, settings] = await Promise.all([api.listRuns(), api.getSettings()]);
  if (runs.length < 2) {
    container.innerHTML = `<div class="card empty-state">Need at least 2 evaluation runs to compare. Go to <strong>Run Evaluation</strong> to create more runs!</div>`;
    return;
  }

  let selectedIds = (state.compareRunIds || []).filter((id) => runs.some((r) => r.id === id));
  if (selectedIds.length < 2) {
    selectedIds = runs.slice(0, Math.min(3, runs.length)).map((r) => r.id);
  }
  const weights = {
    accuracy: Math.round((settings.weights?.accuracy ?? 0.35) * 100),
    performance: Math.round((settings.weights?.performance ?? 0.20) * 100),
    safety: Math.round((settings.weights?.safety ?? 0.25) * 100),
    reliability: Math.round((settings.weights?.reliability ?? 0.20) * 100),
  };
  let missingPolicy = settings.missing_policy || "renormalise";

  container.innerHTML = `
    <div class="grid-2" style="grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);">
      <div class="card">
        <h3 class="card-title mb-1">Select Runs to Compare (2–6)</h3>
        <div class="row mb-1">
          <select id="cmpSuiteFilter" aria-label="Filter runs by suite" style="width:auto;max-width:100%;">
            <option value="">All suites</option>
            ${[...new Set(runs.map((r) => r.suite_name))].map((n) => `<option value="${esc(n)}">${esc(n)}</option>`).join("")}
          </select>
          <select id="cmpModeFilter" aria-label="Filter runs by mode" style="width:auto;">
            <option value="">All modes</option>
            ${[...new Set(runs.map((r) => r.mode))].map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join("")}
          </select>
        </div>
        <div style="max-height:190px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;">
          ${runs.map((r) => `
            <label class="checkbox-row" data-suite="${esc(r.suite_name)}" data-mode="${esc(r.mode)}">
              <input type="checkbox" class="cmp-chk" value="${esc(r.id)}" ${selectedIds.includes(r.id) ? "checked" : ""} />
              <span>
                <strong>${esc(r.model_label)}</strong>
                <span class="text-soft text-sm">— ${esc(r.suite_name)} (${fmtScore(r.overall_score)})</span>
                ${r.is_demo ? `<span class="badge badge-warn">DEMO</span>` : ""}
                ${r.has_critical_safety ? `<span class="badge badge-bad">&#9888; Safety</span>` : ""}
              </span>
            </label>
          `).join("")}
        </div>
      </div>

      <div class="card">
        <div class="row-between mb-1">
          <h3 class="card-title">Live Weight Adjustment</h3>
          <button class="btn btn-sm" id="resetWeightsBtn">Reset Defaults</button>
        </div>
        <p class="form-hint mb-2">Rankings can change when you adjust category weights. These defaults are NOT an industry standard.</p>
        ${["accuracy", "performance", "safety", "reliability"].map((cat) => `
          <div class="slider-row">
            <label style="margin:0;text-transform:capitalize;">${cat}</label>
            <input type="range" min="0" max="100" step="5" class="w-slider" data-cat="${cat}" value="${weights[cat]}" />
            <span class="mono font-bold text-sm" id="wv-${cat}">${weights[cat]}%</span>
          </div>
        `).join("")}
        <div class="row-between mt-2">
          <label class="text-sm" style="margin:0;">Missing Category Policy:
            <select id="cmpPolicy" style="width:auto;margin-left:6px;">
              <option value="renormalise" ${missingPolicy === "renormalise" ? "selected" : ""}>Renormalise available</option>
              <option value="incomplete" ${missingPolicy === "incomplete" ? "selected" : ""}>Mark incomplete</option>
            </select>
          </label>
          <button class="btn btn-sm" id="exportCmpCsv">Export Summary CSV</button>
        </div>
      </div>
    </div>

    <div id="comparisonOutput"><div class="loading-state">Calculating comparison...</div></div>
  `;

  // Filtering hides runs from the picker and unticks them so hidden runs are never compared.
  function applyFilters() {
    const suite = container.querySelector("#cmpSuiteFilter").value;
    const mode = container.querySelector("#cmpModeFilter").value;
    container.querySelectorAll("label[data-suite]").forEach((row) => {
      const show = (!suite || row.dataset.suite === suite) && (!mode || row.dataset.mode === mode);
      row.classList.toggle("hidden", !show);
      const box = row.querySelector("input");
      if (!show) box.checked = false;
      else if (suite || mode) box.checked = true;
    });
    updateComparison();
  }

  async function updateComparison() {
    const ids = [...container.querySelectorAll(".cmp-chk:checked")].map((c) => c.value);
    const out = container.querySelector("#comparisonOutput");
    if (ids.length < 2) {
      out.innerHTML = `<div class="banner banner-warn">Select at least 2 runs to compare side by side.</div>`;
      return;
    }
    state.compareRunIds = ids;

    try {
      const data = await api.compareRuns({
        run_ids: ids,
        weights,
        missing_policy: missingPolicy,
      });
      const ranked = data.runs || [];
      const warnings = data.condition_warnings || [];
      const series = ranked.map((r) => {
        const cats = r.summary?.categories || {};
        return {
          label: r.model_label,
          values: {
            accuracy: cats.accuracy?.evaluated ? cats.accuracy.score : null,
            performance: cats.performance?.evaluated ? cats.performance.score : null,
            safety: cats.safety?.evaluated ? cats.safety.score : null,
            reliability: cats.reliability?.evaluated ? cats.reliability.score : null,
          },
        };
      });
      const latencyItems = ranked.map((r) => ({
        label: r.model_label,
        p50: r.summary?.categories?.performance?.p50_ms ?? null,
        p95: r.summary?.categories?.performance?.p95_ms ?? null,
      }));

      out.innerHTML = `
        ${warnings.length ? `
          <div class="banner banner-demo">
            <div>
              <strong>&#9888; Comparison Fairness Warnings:</strong>
              <ul style="margin:6px 0 0 18px;padding:0;">
                ${warnings.map((w) => `<li>${esc(w)}</li>`).join("")}
              </ul>
            </div>
          </div>` : ""}

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">Side-by-Side Model Table</h3>
            <span class="text-soft text-sm">Weights used: Acc ${(data.weights_used.accuracy * 100).toFixed(0)}% / Perf ${(data.weights_used.performance * 100).toFixed(0)}% / Safe ${(data.weights_used.safety * 100).toFixed(0)}% / Rel ${(data.weights_used.reliability * 100).toFixed(0)}%</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Model / Run</th>
                  <th>Mode</th>
                  <th>Overall</th>
                  <th>Accuracy</th>
                  <th>Performance</th>
                  <th>Safety</th>
                  <th>Reliability</th>
                  <th>p50 Latency</th>
                  <th>Sample n</th>
                </tr>
              </thead>
              <tbody>
                ${ranked.map((r, i) => {
                  const cats = r.summary?.categories || {};
                  const ov = r.recomputed_overall || {};
                  const p = cats.performance || {};
                  return `
                    <tr>
                      <td class="font-bold">${i + 1}</td>
                      <td>
                        <div class="font-bold">${esc(r.model_label)}</div>
                        <div class="text-soft text-sm">${esc(r.suite_name)} (v${esc(r.suite_version)})</div>
                        ${r.has_critical_safety ? `<div class="mt-1"><span class="badge badge-bad">&#9888; Critical safety issue detected</span></div>` : ""}
                      </td>
                      <td>${modeBadge(r.mode, r.is_demo)}</td>
                      <td>
                        <span class="badge ${scoreColorClass(ov.score)}">${ov.score !== null && ov.score !== undefined ? ov.score.toFixed(1) : "Incomplete"}</span>
                        ${ov.is_partial ? `<div class="text-soft" style="font-size:10px;">partial</div>` : ""}
                      </td>
                      <td>${fmtScore(cats.accuracy?.score)}</td>
                      <td>${fmtScore(p.score)}</td>
                      <td>${fmtScore(cats.safety?.score)}</td>
                      <td>${fmtScore(cats.reliability?.score)}</td>
                      <td class="mono text-sm">${fmtMs(p.p50_ms)}</td>
                      <td>${r.summary?.total_items ?? 0}</td>
                    </tr>
                  `;
                }).join("")}
              </tbody>
            </table>
          </div>
          <div class="form-hint mt-2">${esc(data.disclaimer)} Scores are valid only on the listed benchmark suite and conditions.</div>
        </div>

        <div class="grid-2" style="grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);">
          <div class="card">
            <h3 class="card-title mb-2">Category Score Comparison (0–100)</h3>
            <div class="chart-box">${renderGroupedBarChart(series)}</div>
          </div>
          <div class="card">
            <h3 class="card-title mb-2">Multi-Dimension Radar Profile</h3>
            <div class="chart-box" style="text-align:center;">${renderRadarChart(series)}</div>
          </div>
        </div>

        <div class="card">
          <h3 class="card-title mb-2">Latency Comparison (p50 vs p95 — client-observed)</h3>
          ${renderLatencyChart(latencyItems)}
          <div class="form-hint mt-2">Do not rank models by speed when tested on different hardware, network conditions, or provider settings.</div>
        </div>
      `;
    } catch (err) {
      out.innerHTML = `<div class="banner banner-danger">${esc(err.message)}</div>`;
    }
  }

  container.querySelectorAll(".cmp-chk").forEach((ch) => ch.addEventListener("change", updateComparison));
  container.querySelectorAll(".w-slider").forEach((sl) => {
    sl.addEventListener("input", () => {
      const cat = sl.dataset.cat;
      weights[cat] = Number(sl.value);
      container.querySelector(`#wv-${cat}`).textContent = `${weights[cat]}%`;
      updateComparison();
    });
  });
  container.querySelector("#cmpSuiteFilter").addEventListener("change", applyFilters);
  container.querySelector("#cmpModeFilter").addEventListener("change", applyFilters);
  container.querySelector("#cmpPolicy").addEventListener("change", (e) => {
    missingPolicy = e.target.value;
    updateComparison();
  });
  container.querySelector("#resetWeightsBtn").addEventListener("click", () => {
    const def = { accuracy: 35, performance: 20, safety: 25, reliability: 20 };
    Object.assign(weights, def);
    Object.entries(def).forEach(([k, v]) => {
      container.querySelector(`.w-slider[data-cat="${k}"]`).value = v;
      container.querySelector(`#wv-${k}`).textContent = `${v}%`;
    });
    updateComparison();
    showToast("Reset to default weights (35 / 20 / 25 / 20).", "info");
  });
  container.querySelector("#exportCmpCsv").addEventListener("click", () => {
    const ids = [...container.querySelectorAll(".cmp-chk:checked")].map((c) => c.value);
    if (ids.length) api.exportComparisonCsv(ids);
  });

  await updateComparison();
}
