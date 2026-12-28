import { api } from "../api.js";
import { esc, showToast } from "../utils.js";

export async function renderSettings(container, { state }) {
  const [settings, meta] = await Promise.all([api.getSettings(), api.getMeta()]);
  const w = settings.weights || meta.default_weights;
  const lt = settings.latency_thresholds || meta.default_latency_thresholds;
  const hw = meta.hardware || {};

  container.innerHTML = `
    <div class="grid-2">
      <form class="card" id="settingsForm">
        <h2 class="card-title mb-1">Default Scoring Weights &amp; Policy</h2>
        <p class="card-subtitle mb-2">Weights are automatically normalised to 100%. These are EvalAI defaults, NOT an industry standard.</p>
        <div class="form-grid">
          <div class="form-field"><label>Accuracy Weight</label><input type="number" id="swAcc" min="0" max="100" step="1" value="${Math.round((w.accuracy ?? 0.35) * 100)}" /></div>
          <div class="form-field"><label>Performance Weight</label><input type="number" id="swPerf" min="0" max="100" step="1" value="${Math.round((w.performance ?? 0.20) * 100)}" /></div>
          <div class="form-field"><label>Safety Weight</label><input type="number" id="swSafe" min="0" max="100" step="1" value="${Math.round((w.safety ?? 0.25) * 100)}" /></div>
          <div class="form-field"><label>Reliability Weight</label><input type="number" id="swRel" min="0" max="100" step="1" value="${Math.round((w.reliability ?? 0.20) * 100)}" /></div>
        </div>
        <div class="form-field">
          <label>When a Category is Not Evaluated</label>
          <select id="swPolicy">
            <option value="renormalise" ${settings.missing_policy === "renormalise" ? "selected" : ""}>Renormalise weights across available categories (clearly labelled)</option>
            <option value="incomplete" ${settings.missing_policy === "incomplete" ? "selected" : ""}>Mark overall score as Incomplete</option>
          </select>
        </div>

        <h3 class="card-title mt-3 mb-1">Performance Latency Thresholds (ms)</h3>
        <div class="form-grid">
          <div class="form-field"><label>Excellent (&le; ms = 100)</label><input type="number" id="ltExc" min="50" value="${lt.excellent_ms}" /></div>
          <div class="form-field"><label>Good (&le; ms = 80)</label><input type="number" id="ltGood" min="100" value="${lt.good_ms}" /></div>
          <div class="form-field"><label>Fair (&le; ms = 60)</label><input type="number" id="ltFair" min="200" value="${lt.fair_ms}" /></div>
          <div class="form-field"><label>Poor (&le; ms = 20)</label><input type="number" id="ltPoor" min="500" value="${lt.poor_ms}" /></div>
        </div>

        <label class="checkbox-row mb-2">
          <input type="checkbox" id="swStoreResp" ${settings.store_responses !== false ? "checked" : ""} />
          Store full model response text locally for auditability
        </label>

        <button type="submit" class="btn btn-primary">Save Settings</button>
      </form>

      <div>
        <div class="card">
          <h2 class="card-title mb-1">Privacy &amp; Local Data Controls</h2>
          <p class="text-muted text-sm mb-2">${meta.static_mode ? "All data stays in this browser (localStorage)." : "All data stays in your local SQLite database (<code>data/evalai.db</code>)."} EvalAI never uploads prompts or results anywhere except the model provider you explicitly choose.</p>
          <div style="display:flex;flex-direction:column;gap:8px;">
            <button class="btn" id="redactRespBtn">Redact All Stored Model Responses</button>
            <button class="btn" id="clearSecBtn">Clear All Saved Local API Keys</button>
            <button class="btn" id="resetDemoBtn">Restore Starter Suites &amp; Demo Data</button>
            <button class="btn btn-danger" id="wipeHistBtn">Delete All Evaluation History</button>
          </div>
        </div>

        <div class="card">
          <h3 class="card-title mb-1">Local Hardware Snapshot</h3>
          <div class="text-sm text-muted">
            <div><strong>OS:</strong> ${esc(hw.os || "Unknown")} (${esc(hw.architecture || "")})</div>
            <div><strong>Python:</strong> ${esc(hw.python_version || "")}</div>
            <div><strong>CPU Cores:</strong> ${esc(hw.cpu_cores_logical ?? "n/a")} logical / ${esc(hw.cpu_cores_physical ?? "n/a")} physical</div>
            <div><strong>RAM:</strong> ${esc(hw.ram_total_gb ?? "n/a")} GB total (${esc(hw.ram_available_gb ?? "n/a")} GB free)</div>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <h2 class="card-title mb-1">About EvalAI v${esc(meta.version)} &amp; Important Limitations</h2>
      <p class="text-muted text-sm mb-2">${esc(meta.disclaimer)}</p>
      <ul style="margin:0 0 12px 20px;padding:0;display:flex;flex-direction:column;gap:5px;" class="text-sm">
        ${(meta.limitations || []).map((l) => `<li>${esc(l)}</li>`).join("")}
      </ul>
      <div class="formula-box">
        Score labels: 90–100 Excellent on this test suite | 80–89 Very good | 70–79 Good | 60–69 Needs improvement | &lt;60 Weak
      </div>
    </div>
  `;

  container.querySelector("#settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const updated = await api.updateSettings({
        weights: {
          accuracy: Number(container.querySelector("#swAcc").value),
          performance: Number(container.querySelector("#swPerf").value),
          safety: Number(container.querySelector("#swSafe").value),
          reliability: Number(container.querySelector("#swRel").value),
        },
        missing_policy: container.querySelector("#swPolicy").value,
        latency_thresholds: {
          excellent_ms: Number(container.querySelector("#ltExc").value),
          good_ms: Number(container.querySelector("#ltGood").value),
          fair_ms: Number(container.querySelector("#ltFair").value),
          poor_ms: Number(container.querySelector("#ltPoor").value),
        },
        store_responses: container.querySelector("#swStoreResp").checked,
      });
      state.settings = updated;
      showToast("Settings saved locally.", "ok");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  container.querySelector("#redactRespBtn").addEventListener("click", async () => {
    if (!confirm("Replace all stored model responses in history with a redaction notice?")) return;
    const res = await api.stripResponses();
    showToast(`Redacted ${res.redacted_results} stored response(s).`, "ok");
  });
  container.querySelector("#clearSecBtn").addEventListener("click", async () => {
    if (!confirm("Erase all locally saved API keys from .evalai_secrets.json?")) return;
    await api.clearSecrets();
    showToast("Local secrets file cleared.", "ok");
  });
  container.querySelector("#resetDemoBtn").addEventListener("click", async () => {
    await api.resetDemo();
    showToast("Missing starter suites and DEMO runs restored. Your own data was kept.", "ok");
  });
  container.querySelector("#wipeHistBtn").addEventListener("click", async () => {
    if (!confirm("Permanently delete ALL evaluation runs and results from this device?")) return;
    const res = await api.wipeHistory();
    showToast(`Deleted ${res.deleted_runs} run(s).`, "ok");
  });
}
