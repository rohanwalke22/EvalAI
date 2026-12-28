import { api } from "../api.js";
import { renderTrendChart } from "../charts.js";
import { esc, fmtDate, fmtScore, modeBadge, scoreColorClass, showToast, statusBadge } from "../utils.js";

export async function renderHistory(container, { navigate, params }) {
  let search = "";
  let mode = "";
  let safetyOnly = !!params?.safetyOnly;
  const checkedIds = new Set();

  async function draw() {
    const { runs } = await api.listRuns({ search, mode, safety_only: safetyOnly });

    container.innerHTML = `
      <div class="card">
        <div class="row-between">
          <div class="row">
            <input type="search" id="hSearch" value="${esc(search)}" placeholder="Search run name, model, or suite..." style="width:260px;" />
            <select id="hMode" style="width:auto;">
              <option value="">All Modes</option>
              <option value="demo" ${mode === "demo" ? "selected" : ""}>DEMO</option>
              <option value="manual" ${mode === "manual" ? "selected" : ""}>Manual</option>
              <option value="local" ${mode === "local" ? "selected" : ""}>Local (Ollama)</option>
              <option value="api" ${mode === "api" ? "selected" : ""}>External API</option>
            </select>
            <label class="checkbox-row">
              <input type="checkbox" id="hSafe" ${safetyOnly ? "checked" : ""} /> Critical Safety Only
            </label>
          </div>
          <div class="row">
            <button class="btn btn-sm btn-primary" id="cmpSelBtn">Compare Selected</button>
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="card-title mb-2">Score Trend Across Matching Runs</h3>
        <div class="chart-box">${renderTrendChart(runs)}</div>
        <div class="form-hint mt-1">Red dots indicate runs with a critical safety flag.</div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Past Evaluation Runs (${runs.length})</h3>
        </div>
        ${!runs.length ? `<div class="empty-state">No matching evaluation runs found.</div>` : `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th style="width:32px;"></th>
                <th>Run / Model</th>
                <th>Suite</th>
                <th>Mode</th>
                <th>Score</th>
                <th>Safety</th>
                <th>Date</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${runs.map((r) => `
                <tr>
                  <td><input type="checkbox" class="hist-chk" value="${esc(r.id)}" ${checkedIds.has(r.id) ? "checked" : ""} /></td>
                  <td>
                    <div class="font-bold">${esc(r.model_label)}</div>
                    <div class="text-soft text-sm">${esc(r.name)}</div>
                  </td>
                  <td class="text-sm">${esc(r.suite_name)} <span class="text-soft">v${esc(r.suite_version)}</span></td>
                  <td>${modeBadge(r.mode, r.is_demo)}</td>
                  <td><span class="badge ${scoreColorClass(r.overall_score)}">${fmtScore(r.overall_score)}</span></td>
                  <td>${r.has_critical_safety ? `<span class="badge badge-bad">&#9888; Critical</span>` : statusBadge(r.status)}</td>
                  <td class="text-sm text-soft">${fmtDate(r.completed_at || r.created_at)}</td>
                  <td>
                    <div class="row">
                      <button class="btn btn-sm" data-open="${esc(r.id)}">Open</button>
                      <button class="btn btn-sm btn-danger" data-del="${esc(r.id)}">Delete</button>
                    </div>
                  </td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>`}
      </div>
    `;

    container.querySelector("#hSearch").addEventListener("change", (e) => { search = e.target.value; draw(); });
    container.querySelector("#hMode").addEventListener("change", (e) => { mode = e.target.value; draw(); });
    container.querySelector("#hSafe").addEventListener("change", (e) => { safetyOnly = e.target.checked; draw(); });
    container.querySelectorAll(".hist-chk").forEach((ch) => {
      ch.addEventListener("change", () => {
        if (ch.checked) checkedIds.add(ch.value);
        else checkedIds.delete(ch.value);
      });
    });
    container.querySelector("#cmpSelBtn").addEventListener("click", () => {
      if (checkedIds.size < 2) return showToast("Select at least 2 runs to compare.", "warn");
      navigate("comparison", { compareIds: [...checkedIds] });
    });
    container.querySelectorAll("[data-open]").forEach((btn) => {
      btn.addEventListener("click", () => navigate("results", { runId: btn.dataset.open }));
    });
    container.querySelectorAll("[data-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm("Permanently delete this evaluation run from local history?")) return;
        await api.deleteRun(btn.dataset.del);
        checkedIds.delete(btn.dataset.del);
        showToast("Run deleted.", "ok");
        draw();
      });
    });
  }

  await draw();
}
