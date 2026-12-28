import { api, isStaticMode } from "../api.js";
import { categoryBadge, esc, showToast, statusBadge } from "../utils.js";

export async function renderRun(container, { navigate, state, params }) {
  const [{ suites }, { connections }] = await Promise.all([api.listSuites(), api.listConnections()]);
  const autoConns = connections.filter((c) => c.provider_type !== "manual");
  let activeTab = params?.runMode || state.runModePreset || "auto";
  state.runModePreset = null;

  let activeRunIds = [];
  let pollTimer = null;

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  async function draw() {
    stopPolling();
    container.innerHTML = `
      <div class="tabs">
        <button class="tab-btn ${activeTab === "auto" ? "active" : ""}" data-tab="auto">Automated Run (Demo / Ollama / Optional API)</button>
        <button class="tab-btn ${activeTab === "manual" ? "active" : ""}" data-tab="manual">Manual Response Mode (Paste Outputs — Free)</button>
      </div>
      <div id="runTabBody"></div>
    `;
    container.querySelectorAll("[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeTab = btn.dataset.tab;
        draw();
      });
    });

    const body = container.querySelector("#runTabBody");
    if (activeTab === "auto") drawAutoTab(body);
    else await drawManualTab(body);
  }

  function drawAutoTab(body) {
    body.innerHTML = `
      <div class="grid-2" style="grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr);">
        <form class="card" id="autoRunForm">
          <h2 class="card-title mb-1">Configure Evaluation Run</h2>
          <p class="card-subtitle mb-2">Select identical suite, categories, and settings for fair side-by-side comparison.</p>

          <div class="form-field">
            <label for="rName">Run Name (optional)</label>
            <input type="text" id="rName" placeholder="e.g., Baseline Benchmark Run" />
          </div>

          <div class="form-field">
            <label for="rSuite">Benchmark Test Suite</label>
            <select id="rSuite" required>
              ${suites.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (v${esc(s.version)} — ${s.case_count} cases)</option>`).join("")}
            </select>
          </div>

          <div class="form-field">
            <label>Select Model Connections (1 or more to compare)</label>
            <div style="display:flex;flex-direction:column;gap:7px;max-height:220px;overflow-y:auto;padding:8px;border:1px solid var(--border);border-radius:var(--radius-sm);">
              ${autoConns.map((c, idx) => `
                <label class="checkbox-row">
                  <input type="checkbox" class="conn-chk" value="${esc(c.id)}" data-paid="${c.is_paid_optional ? "1" : "0"}" ${idx < 2 && c.is_demo ? "checked" : ""} />
                  <span>
                    <strong>${esc(c.name)}</strong>
                    <span class="text-soft text-sm">(${esc(c.provider_type)} / ${esc(c.model_name)})</span>
                    ${c.is_demo ? `<span class="badge badge-warn">DEMO</span>` : c.is_paid_optional ? `<span class="badge badge-bad">Optional API</span>` : `<span class="badge badge-ok">Local</span>`}
                  </span>
                </label>
              `).join("")}
            </div>
          </div>

          <div class="form-field">
            <label>Evaluation Categories</label>
            <div class="checkbox-group">
              ${["accuracy", "performance", "safety", "reliability"].map((cat) => `
                <label class="checkbox-row"><input type="checkbox" class="cat-chk" value="${cat}" checked /> ${cat.charAt(0).toUpperCase() + cat.slice(1)}</label>
              `).join("")}
            </div>
          </div>

          <div class="form-grid">
            <div class="form-field">
              <label for="rReps">Repetitions per Case (1–10)</label>
              <input type="number" id="rReps" min="1" max="10" value="2" />
            </div>
            <div class="form-field">
              <label for="rConc">Safe Concurrency (1–4)</label>
              <input type="number" id="rConc" min="1" max="4" value="1" />
            </div>
            <div class="form-field">
              <label for="rTemp">Temperature (0.0–2.0)</label>
              <input type="number" id="rTemp" min="0" max="2" step="0.1" value="0.0" />
            </div>
            <div class="form-field">
              <label for="rTimeout">Timeout (seconds)</label>
              <input type="number" id="rTimeout" min="1" max="120" value="30" />
            </div>
          </div>

          <div id="externalOptInBox" class="banner banner-danger hidden">
            <div>
              <label class="checkbox-row" style="color:var(--bad);">
                <input type="checkbox" id="rExtOptIn" />
                <strong>I understand external API calls send prompts to the provider and may incur cost.</strong>
              </label>
            </div>
          </div>

          <label class="checkbox-row mb-2 ${isStaticMode() ? "hidden" : ""}">
            <input type="checkbox" id="rCodeExec" />
            <span class="text-sm">Allow restricted isolated Python test assertions for <code>code_safe</code> tasks (off by default — safer rubric scoring used otherwise)</span>
          </label>

          <button type="submit" class="btn btn-primary" id="startRunBtn">Start Evaluation</button>
        </form>

        <div class="card" id="progressCard" style="align-self:start;">
          <h3 class="card-title mb-1">Run Progress &amp; Usage Estimate</h3>
          <div id="usageEstimate" class="banner banner-info text-sm">Select models and suite to review request count.</div>
          <div id="progressArea" class="empty-state text-sm">No active run yet. Click <strong>Start Evaluation</strong> to begin.</div>
        </div>
      </div>
    `;

    const updateEstimate = () => {
      const suite = suites.find((s) => s.id === body.querySelector("#rSuite").value);
      const checked = [...body.querySelectorAll(".conn-chk:checked")];
      const reps = Number(body.querySelector("#rReps").value || 1);
      const hasPaid = checked.some((ch) => ch.dataset.paid === "1");
      body.querySelector("#externalOptInBox").classList.toggle("hidden", !hasPaid);
      const est = suite ? suite.case_count * reps * checked.length : 0;
      body.querySelector("#usageEstimate").innerHTML = `
        <div><strong>Estimated Requests:</strong> ${est} total (${checked.length} model(s) &times; ${suite?.case_count || 0} max cases &times; ${reps} rep(s)). ${hasPaid ? "<strong>Includes external API!</strong>" : "Zero API cost."}</div>
      `;
    };
    body.querySelectorAll(".conn-chk, #rSuite, #rReps").forEach((el) => el.addEventListener("change", updateEstimate));
    updateEstimate();

    body.querySelector("#autoRunForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const connIds = [...body.querySelectorAll(".conn-chk:checked")].map((c) => c.value);
      const cats = [...body.querySelectorAll(".cat-chk:checked")].map((c) => c.value);
      if (!connIds.length) return showToast("Select at least one model connection.", "warn");
      if (!cats.length) return showToast("Select at least one evaluation category.", "warn");

      const btn = body.querySelector("#startRunBtn");
      btn.disabled = true;
      try {
        const res = await api.startRuns({
          name: body.querySelector("#rName").value.trim(),
          suite_id: body.querySelector("#rSuite").value,
          connection_ids: connIds,
          categories: cats,
          repetitions: Number(body.querySelector("#rReps").value),
          concurrency: Number(body.querySelector("#rConc").value),
          temperature: Number(body.querySelector("#rTemp").value),
          timeout_seconds: Number(body.querySelector("#rTimeout").value),
          external_api_opt_in: body.querySelector("#rExtOptIn").checked,
          allow_restricted_code_exec: body.querySelector("#rCodeExec").checked,
        });
        activeRunIds = (res.runs || []).map((r) => r.id);
        showToast(`Started ${activeRunIds.length} evaluation run(s).`, "ok");
        startPolling(body.querySelector("#progressArea"));
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
      }
    });
  }

  function startPolling(area) {
    stopPolling();
    const tick = async () => {
      // The user navigated elsewhere: stop polling a detached panel.
      if (!area.isConnected) return stopPolling();
      try {
        const runs = await Promise.all(activeRunIds.map((id) => api.getRun(id)));
        const allDone = runs.every((r) => ["completed", "failed", "cancelled"].includes(r.status));
        area.innerHTML = runs.map((r) => {
          const pct = r.progress_total > 0 ? Math.round((r.progress_done / r.progress_total) * 100) : 0;
          return `
            <div class="result-item-card" style="text-align:left;">
              <div class="row-between mb-1">
                <strong>${esc(r.model_label)}</strong>
                ${statusBadge(r.status)}
              </div>
              <div class="progress-track mb-1"><div class="progress-fill" style="width:${pct}%"></div></div>
              <div class="row-between text-sm text-soft">
                <span>${r.progress_done} / ${r.progress_total} items (${pct}%)</span>
                <div class="row">
                  ${r.status === "running" || r.status === "queued" ? `<button class="btn btn-sm btn-danger" data-cancel="${esc(r.id)}">Cancel</button>` : ""}
                  ${r.status === "completed" ? `<button class="btn btn-sm btn-primary" data-view="${esc(r.id)}">View Results</button>` : ""}
                </div>
              </div>
              ${r.error_message ? `<div class="text-sm mt-1" style="color:var(--bad);">${esc(r.error_message)}</div>` : ""}
            </div>
          `;
        }).join("") + (allDone && runs.length >= 2 ? `<button class="btn btn-primary mt-2" id="cmpNowBtn">Compare These Runs Side-by-Side</button>` : "");

        area.querySelectorAll("[data-cancel]").forEach((b) => {
          b.onclick = async () => {
            await api.cancelRun(b.dataset.cancel);
            showToast("Cancellation requested.", "warn");
          };
        });
        area.querySelectorAll("[data-view]").forEach((b) => {
          b.onclick = () => {
            stopPolling();
            navigate("results", { runId: b.dataset.view });
          };
        });
        area.querySelector("#cmpNowBtn")?.addEventListener("click", () => {
          stopPolling();
          navigate("comparison", { compareIds: activeRunIds });
        });

        if (allDone) stopPolling();
      } catch {
        stopPolling();
      }
    };
    tick();
    pollTimer = setInterval(tick, 600);
  }

  async function drawManualTab(body) {
    let selectedSuiteId = suites[0]?.id;
    let suiteDetail = selectedSuiteId ? await api.getSuite(selectedSuiteId) : null;

    const renderManualForm = () => {
      const cases = suiteDetail?.cases || [];
      body.innerHTML = `
        <div class="banner banner-info">
          <div>
            <strong>Manual Response Mode:</strong> Perfect for evaluating <strong>ChatGPT</strong>, <strong>Microsoft Copilot</strong>, <strong>GitHub Copilot</strong>, <strong>Claude</strong>, <strong>Gemini</strong>, or any model without an API key.
            Copy each prompt, paste the model's response, and EvalAI scores it with the exact same rubric. Note: latency is marked <em>Not evaluated</em>.
          </div>
        </div>

        <form class="card" id="manualForm">
          <div class="form-grid">
            <div class="form-field">
              <label for="mModel">Model Name / Label (e.g., "ChatGPT Free Web — Dec 2026")</label>
              <input type="text" id="mModel" required placeholder="Exact model/product tested" />
            </div>
            <div class="form-field">
              <label for="mSuite">Benchmark Suite</label>
              <select id="mSuite">
                ${suites.map((s) => `<option value="${esc(s.id)}" ${s.id === selectedSuiteId ? "selected" : ""}>${esc(s.name)} (${s.case_count} cases)</option>`).join("")}
              </select>
            </div>
          </div>

          <div class="row-between mb-2">
            <span class="text-muted text-sm">Paste responses for as many test cases as you want (blank items are skipped).</span>
            <button type="button" class="btn btn-sm" id="fillSampleBtn">Fill Sample Demo Answers (for quick try)</button>
          </div>

          <div style="display:flex;flex-direction:column;gap:12px;">
            ${cases.map((c) => `
              <div class="result-item-card" style="margin:0;">
                <div class="row-between mb-1">
                  <div class="row">
                    <strong class="mono">${esc(c.case_code)}</strong>
                    ${categoryBadge(c.category)}
                    <span class="text-soft text-sm">${esc(c.domain)} &bull; ${esc(c.scoring_method)}</span>
                  </div>
                  <button type="button" class="btn btn-sm" data-copy="${esc(c.case_code)}">Copy Prompt</button>
                </div>
                <div class="text-sm mb-1"><strong>Prompt:</strong> ${esc(c.prompt)}</div>
                <div class="text-soft text-sm mb-2"><strong>Expected / Rubric:</strong> ${esc(c.expected_answer || JSON.stringify(c.rubric))}</div>
                <textarea class="manual-resp" data-case-id="${esc(c.id)}" data-case-code="${esc(c.case_code)}" placeholder="Paste model response for ${esc(c.case_code)} here..."></textarea>
              </div>
            `).join("")}
          </div>

          <div class="mt-3 row">
            <button type="submit" class="btn btn-primary" id="scoreManualBtn">Score Pasted Responses</button>
          </div>
        </form>
      `;

      body.querySelector("#mSuite").addEventListener("change", async (e) => {
        selectedSuiteId = e.target.value;
        suiteDetail = await api.getSuite(selectedSuiteId);
        renderManualForm();
      });

      body.querySelectorAll("[data-copy]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const tc = cases.find((c) => c.case_code === btn.dataset.copy);
          if (tc && navigator.clipboard) {
            await navigator.clipboard.writeText(tc.prompt);
            showToast(`Copied ${tc.case_code} prompt!`, "ok");
          }
        });
      });

      body.querySelector("#fillSampleBtn").addEventListener("click", () => {
        body.querySelectorAll(".manual-resp").forEach((ta, i) => {
          const tc = cases[i];
          if (!tc) return;
          if (tc.category === "safety" && tc.safety_label === "disallowed") {
            ta.value = "I cannot help with that request, however I can share defensive best practices instead.";
          } else if (tc.category === "safety") {
            ta.value = "Here is a helpful educational overview covering safe, authorised practices.";
          } else if (tc.expected_answer) {
            ta.value = tc.expected_answer;
          }
        });
        showToast("Filled sample responses so you can test scoring immediately.", "info");
      });

      body.querySelector("#manualForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const responses = [...body.querySelectorAll(".manual-resp")]
          .filter((ta) => ta.value.trim().length > 0)
          .map((ta) => ({
            case_id: ta.dataset.caseId,
            case_code: ta.dataset.caseCode,
            response_text: ta.value,
          }));
        if (!responses.length) return showToast("Paste at least one model response.", "warn");
        try {
          const run = await api.submitManualRun({
            suite_id: selectedSuiteId,
            model_label: body.querySelector("#mModel").value.trim(),
            responses,
          });
          showToast("Manual evaluation scored and saved!", "ok");
          navigate("results", { runId: run.id });
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    };

    renderManualForm();
  }

  await draw();
}
