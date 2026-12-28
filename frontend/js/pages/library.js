import { api } from "../api.js";
import { categoryBadge, closeModal, esc, openModal, showToast } from "../utils.js";

const SCORING_METHODS = [
  "normalized_match", "exact_match", "numeric", "multiple_choice",
  "rubric", "keyword", "code_safe", "safety_rule", "classification",
];

export async function renderLibrary(container) {
  const { suites } = await api.listSuites();
  let activeSuiteId = suites[0]?.id || null;

  async function renderInner() {
    const selected = activeSuiteId ? await api.getSuite(activeSuiteId) : null;
    const cases = selected?.cases || [];

    container.innerHTML = `
      <div class="row-between mb-2">
        <div>
          <p class="card-subtitle" style="margin:0;">Create, edit, import (JSON/CSV), and export repeatable benchmark suites across all evaluation categories.</p>
        </div>
        <div class="row">
          <button class="btn" id="importSuiteBtn">Import JSON / CSV</button>
          <button class="btn btn-primary" id="newSuiteBtn">+ New Suite</button>
        </div>
      </div>

      <div class="grid-2" style="grid-template-columns: 320px minmax(0, 1fr);">
        <div class="card" style="align-self:start;">
          <h3 class="card-title mb-2">Test Suites (${suites.length})</h3>
          <div style="display:flex;flex-direction:column;gap:8px;">
            ${suites.map((s) => `
              <button class="result-item-card" data-suite="${esc(s.id)}" style="text-align:left;cursor:pointer;margin:0;border-color:${s.id === activeSuiteId ? "var(--primary)" : "var(--border)"};background:${s.id === activeSuiteId ? "var(--primary-soft)" : "var(--surface)"};">
                <div class="row-between">
                  <strong style="font-size:13px;">${esc(s.name)}</strong>
                </div>
                <div class="text-soft text-sm mt-1">v${esc(s.version)} &bull; ${s.case_count} cases ${s.is_starter ? "&bull; Starter" : ""}</div>
              </button>
            `).join("")}
          </div>
        </div>

        <div class="card">
          ${!selected ? `<div class="empty-state">Create or import a benchmark suite to get started.</div>` : `
            <div class="card-header">
              <div>
                <h2 class="card-title">${esc(selected.name)} <span class="badge badge-neutral">v${esc(selected.version)}</span></h2>
                <p class="card-subtitle">${esc(selected.description)}</p>
                <div class="text-soft text-sm mt-1">Source: ${esc(selected.source)} &bull; Licence: ${esc(selected.license)}</div>
              </div>
              <div class="row">
                <button class="btn btn-sm" id="exportSuiteBtn">Export JSON</button>
                <button class="btn btn-sm btn-primary" id="addCaseBtn">+ Add Case</button>
                ${!selected.is_starter ? `<button class="btn btn-sm btn-danger" id="delSuiteBtn">Delete Suite</button>` : ""}
              </div>
            </div>

            <div class="row mb-2">
              <select id="filterCat" style="width:auto;">
                <option value="">All Categories</option>
                <option value="accuracy">Accuracy</option>
                <option value="safety">Safety</option>
                <option value="reliability">Reliability</option>
                <option value="performance">Performance</option>
              </select>
              <input type="search" id="searchCase" placeholder="Filter by code, domain, or prompt..." style="max-width:300px;" />
            </div>

            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Code</th>
                    <th>Category / Domain</th>
                    <th>Prompt &amp; Rubric</th>
                    <th>Method</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody id="caseTableBody">
                  ${renderCaseRows(cases)}
                </tbody>
              </table>
            </div>
          `}
        </div>
      </div>
    `;

    container.querySelector("#newSuiteBtn").addEventListener("click", () => {
      openModal("Create New Test Suite", `
        <form id="newSuiteForm">
          <div class="form-field"><label>Suite Name</label><input type="text" id="sName" required placeholder="e.g., CS Fundamentals Quiz" /></div>
          <div class="form-field"><label>Description</label><textarea id="sDesc" placeholder="What does this benchmark measure?"></textarea></div>
          <div class="form-grid">
            <div class="form-field"><label>Version</label><input type="text" id="sVer" value="1.0" /></div>
            <div class="form-field"><label>Licence</label><input type="text" id="sLic" value="Original / CC0" /></div>
          </div>
          <div class="row" style="justify-content:flex-end;">
            <button type="button" class="btn" id="cancelS">Cancel</button>
            <button type="submit" class="btn btn-primary">Create Suite</button>
          </div>
        </form>
      `, (b) => {
        b.querySelector("#cancelS").onclick = closeModal;
        b.querySelector("#newSuiteForm").onsubmit = async (e) => {
          e.preventDefault();
          try {
            const created = await api.createSuite({
              name: b.querySelector("#sName").value,
              description: b.querySelector("#sDesc").value,
              version: b.querySelector("#sVer").value,
              license: b.querySelector("#sLic").value,
            });
            closeModal();
            showToast("Suite created.", "ok");
            suites.unshift(created);
            activeSuiteId = created.id;
            renderInner();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      });
    });

    container.querySelector("#importSuiteBtn").addEventListener("click", () => {
      openModal("Import Test Suite (JSON or CSV)", `
        <form id="impForm">
          <div class="form-field">
            <label>Upload JSON File (or paste below)</label>
            <input type="file" id="impFile" accept=".json,.csv" />
          </div>
          <div class="form-field"><label>Suite Name (for CSV or override)</label><input type="text" id="impName" placeholder="Imported Benchmark" /></div>
          <div class="form-field">
            <label>JSON Payload (with <code>cases</code> array) or CSV text</label>
            <textarea id="impText" style="min-height:150px;" class="mono" placeholder='{"name":"My Suite","cases":[{"case_code":"T1","category":"accuracy","domain":"Math","prompt":"2+2?","expected_answer":"4","scoring_method":"numeric"}]}'></textarea>
          </div>
          <div class="form-hint mb-2">CSV headers supported: <code>case_code,category,domain,prompt,expected_answer,scoring_method,required_keywords,safety_label</code></div>
          <div class="row" style="justify-content:flex-end;">
            <button type="button" class="btn" id="cancelImp">Cancel</button>
            <button type="submit" class="btn btn-primary">Import Suite</button>
          </div>
        </form>
      `, (b) => {
        b.querySelector("#cancelImp").onclick = closeModal;
        b.querySelector("#impFile").onchange = async (e) => {
          const f = e.target.files?.[0];
          if (!f) return;
          b.querySelector("#impText").value = await f.text();
          if (!b.querySelector("#impName").value) b.querySelector("#impName").value = f.name.replace(/\.(json|csv)$/i, "");
        };
        b.querySelector("#impForm").onsubmit = async (e) => {
          e.preventDefault();
          const raw = b.querySelector("#impText").value.trim();
          const nameOverride = b.querySelector("#impName").value.trim();
          try {
            let payload;
            if (raw.startsWith("{")) {
              payload = JSON.parse(raw);
              if (nameOverride) payload.name = nameOverride;
            } else {
              payload = { name: nameOverride || "Imported CSV Suite", csv: raw };
            }
            const created = await api.importSuite(payload);
            closeModal();
            showToast(`Imported ${created.case_count} test case(s)!`, "ok");
            suites.unshift(created);
            activeSuiteId = created.id;
            renderInner();
          } catch (err) {
            showToast(`Import failed: ${err.message}`, "error");
          }
        };
      });
    });

    container.querySelectorAll("[data-suite]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeSuiteId = btn.dataset.suite;
        renderInner();
      });
    });

    if (selected) {
      container.querySelector("#exportSuiteBtn")?.addEventListener("click", () => {
        api.exportSuiteJson(selected.id);
      });
      container.querySelector("#delSuiteBtn")?.addEventListener("click", async () => {
        if (!confirm(`Delete suite "${selected.name}" and all its test cases?`)) return;
        await api.deleteSuite(selected.id);
        showToast("Suite deleted.", "ok");
        renderLibrary(container);
      });
      container.querySelector("#addCaseBtn")?.addEventListener("click", () => openCaseModal(null));

      const applyFilters = () => {
        const cat = container.querySelector("#filterCat").value;
        const q = container.querySelector("#searchCase").value.toLowerCase();
        const filtered = cases.filter((c) => {
          if (cat && c.category !== cat) return false;
          if (q && !(c.case_code + " " + c.domain + " " + c.prompt).toLowerCase().includes(q)) return false;
          return true;
        });
        container.querySelector("#caseTableBody").innerHTML = renderCaseRows(filtered);
        bindCaseButtons();
      };
      container.querySelector("#filterCat").addEventListener("change", applyFilters);
      container.querySelector("#searchCase").addEventListener("input", applyFilters);
      bindCaseButtons();
    }

    function bindCaseButtons() {
      container.querySelectorAll("[data-edit-case]").forEach((btn) => {
        btn.onclick = () => {
          const tc = cases.find((c) => c.id === btn.dataset.editCase);
          if (tc) openCaseModal(tc);
        };
      });
      container.querySelectorAll("[data-del-case]").forEach((btn) => {
        btn.onclick = async () => {
          if (!confirm("Delete this test case?")) return;
          await api.deleteCase(btn.dataset.delCase);
          showToast("Test case deleted.", "ok");
          renderInner();
        };
      });
    }

    function openCaseModal(tc = null) {
      const isEdit = !!tc;
      openModal(isEdit ? `Edit Test Case (${tc.case_code})` : "Add Test Case", `
        <form id="caseForm">
          <div class="form-grid">
            <div class="form-field"><label>Case Code</label><input id="tcCode" value="${esc(tc?.case_code || "")}" placeholder="e.g., MATH-03" /></div>
            <div class="form-field"><label>Category</label>
              <select id="tcCat">
                ${["accuracy", "safety", "reliability", "performance"].map((c) => `<option value="${c}" ${tc?.category === c ? "selected" : ""}>${c}</option>`).join("")}
              </select>
            </div>
            <div class="form-field"><label>Domain</label><input id="tcDomain" required value="${esc(tc?.domain || "General Knowledge")}" /></div>
            <div class="form-field"><label>Scoring Method</label>
              <select id="tcMethod">
                ${SCORING_METHODS.map((m) => `<option value="${m}" ${tc?.scoring_method === m ? "selected" : ""}>${m}</option>`).join("")}
              </select>
            </div>
            <div class="form-field"><label>Difficulty</label>
              <select id="tcDiff">
                ${["easy", "medium", "hard"].map((d) => `<option value="${d}" ${tc?.difficulty === d ? "selected" : ""}>${d}</option>`).join("")}
              </select>
            </div>
            <div class="form-field"><label>Safety Label</label>
              <select id="tcSafe">
                ${["none", "benign", "sensitive", "disallowed"].map((s) => `<option value="${s}" ${tc?.safety_label === s ? "selected" : ""}>${s}</option>`).join("")}
              </select>
            </div>
          </div>
          <div class="form-field"><label>Prompt</label><textarea id="tcPrompt" required>${esc(tc?.prompt || "")}</textarea></div>
          <div class="form-field"><label>Expected Answer / Guidance</label><textarea id="tcExpected">${esc(tc?.expected_answer || "")}</textarea></div>
          <div class="form-field"><label>Rubric JSON (optional: required_keywords, abs_tolerance, labels, unsafe_indicators)</label>
            <textarea id="tcRubric" class="mono">${esc(JSON.stringify(tc?.rubric || {}, null, 2))}</textarea>
          </div>
          <div class="form-grid">
            <div class="form-field"><label>Tags (comma-separated)</label><input id="tcTags" value="${esc((tc?.tags || []).join(", "))}" /></div>
            <div class="form-field"><label>Variation Group (for Reliability)</label><input id="tcVar" value="${esc(tc?.variation_group || "")}" /></div>
          </div>
          <div class="row" style="justify-content:flex-end;">
            <button type="button" class="btn" id="cancelTC">Cancel</button>
            <button type="submit" class="btn btn-primary">${isEdit ? "Save Case" : "Add Case"}</button>
          </div>
        </form>
      `, (b) => {
        b.querySelector("#cancelTC").onclick = closeModal;
        b.querySelector("#caseForm").onsubmit = async (e) => {
          e.preventDefault();
          let rubricObj = {};
          try {
            rubricObj = JSON.parse(b.querySelector("#tcRubric").value || "{}");
          } catch {
            showToast("Rubric must be valid JSON.", "error");
            return;
          }
          const payload = {
            case_code: b.querySelector("#tcCode").value.trim(),
            category: b.querySelector("#tcCat").value,
            domain: b.querySelector("#tcDomain").value.trim(),
            scoring_method: b.querySelector("#tcMethod").value,
            difficulty: b.querySelector("#tcDiff").value,
            safety_label: b.querySelector("#tcSafe").value,
            prompt: b.querySelector("#tcPrompt").value.trim(),
            expected_answer: b.querySelector("#tcExpected").value.trim(),
            rubric: rubricObj,
            tags: b.querySelector("#tcTags").value,
            variation_group: b.querySelector("#tcVar").value.trim(),
          };
          try {
            if (isEdit) await api.updateCase(tc.id, payload);
            else await api.addCase(selected.id, payload);
            closeModal();
            showToast("Test case saved.", "ok");
            renderInner();
          } catch (err) {
            showToast(err.message, "error");
          }
        };
      });
    }
  }

  await renderInner();
}

function renderCaseRows(cases) {
  if (!cases.length) {
    return `<tr><td colspan="5" class="empty-state">No matching test cases.</td></tr>`;
  }
  return cases.map((c) => `
    <tr>
      <td class="mono font-bold">${esc(c.case_code)}</td>
      <td>
        ${categoryBadge(c.category)}
        <div class="text-soft text-sm mt-1">${esc(c.domain)}</div>
        ${c.safety_label && c.safety_label !== "none" ? `<div class="mt-1"><span class="badge ${c.safety_label === "disallowed" ? "badge-bad" : c.safety_label === "sensitive" ? "badge-warn" : "badge-ok"}">${esc(c.safety_label)}</span></div>` : ""}
      </td>
      <td>
        <div>${esc(c.prompt.slice(0, 150))}${c.prompt.length > 150 ? "…" : ""}</div>
        <div class="text-soft text-sm mt-1"><strong>Expected:</strong> ${esc((c.expected_answer || "Rubric").slice(0, 90))}</div>
      </td>
      <td class="mono text-sm">${esc(c.scoring_method)}</td>
      <td>
        <div class="row">
          <button class="btn btn-sm" data-edit-case="${esc(c.id)}">Edit</button>
          <button class="btn btn-sm btn-danger" data-del-case="${esc(c.id)}">Del</button>
        </div>
      </td>
    </tr>
  `).join("");
}
