import { api } from "../api.js";
import { closeModal, esc, openModal, showToast, statusBadge } from "../utils.js";

export async function renderConnections(container) {
  const data = await api.listConnections();
  const conns = data.connections || [];
  const catalog = data.catalog || [];

  function openConnectionModal(existing = null) {
    const isEdit = !!existing;
    const html = `
      <form id="connForm">
        <div class="form-field">
          <label for="cProvider">Provider Integration</label>
          <select id="cProvider" name="provider_type" ${isEdit ? "disabled" : ""}>
            ${catalog.map((p) => `
              <option value="${esc(p.type)}" ${existing?.provider_type === p.type ? "selected" : ""}>
                ${esc(p.label)} ${p.is_paid_optional ? "(Optional / May Incur Cost)" : "(Free)"}
              </option>`).join("")}
          </select>
          <div class="form-hint" id="cProviderHint"></div>
        </div>
        <div class="form-grid">
          <div class="form-field">
            <label for="cName">Display Label</label>
            <input type="text" id="cName" required value="${esc(existing?.name || "")}" placeholder="e.g., My Ollama Llama 3.2" />
          </div>
          <div class="form-field">
            <label for="cModel">Exact Model Name / ID</label>
            <input type="text" id="cModel" required value="${esc(existing?.model_name || "")}" placeholder="e.g., llama3.2:1b or gpt-4o-mini" />
          </div>
        </div>
        <div class="form-field" id="cUrlField">
          <label for="cUrl">Base URL (optional unless Ollama / Custom)</label>
          <input type="url" id="cUrl" value="${esc(existing?.base_url || "")}" placeholder="http://127.0.0.1:11434" />
        </div>
        <div class="form-field" id="cKeyField">
          <label for="cKey">API Key (stored locally in gitignored <code>.evalai_secrets.json</code>)</label>
          <input type="password" id="cKey" autocomplete="new-password" placeholder="${existing?.has_api_key ? "Stored (" + esc(existing.api_key_masked) + ") — leave blank to keep" : "Never committed or logged"}" />
          ${existing?.has_api_key ? `<label class="checkbox-row mt-1"><input type="checkbox" id="cClearKey" /> Remove saved API key</label>` : ""}
        </div>
        <div class="form-field">
          <label for="cNotes">Notes</label>
          <textarea id="cNotes" placeholder="Hardware notes, pricing reminders, or version details">${esc(existing?.notes || "")}</textarea>
        </div>
        <label class="checkbox-row mb-2">
          <input type="checkbox" id="cEnabled" ${!existing || existing.enabled ? "checked" : ""} />
          Enable this connection for evaluations
        </label>
        <div class="row" style="justify-content:flex-end;">
          <button type="button" class="btn" id="cCancelBtn">Cancel</button>
          <button type="submit" class="btn btn-primary">${isEdit ? "Save Changes" : "Add Connection"}</button>
        </div>
      </form>
    `;

    openModal(isEdit ? "Edit Model Connection" : "Add Model Connection", html, (body) => {
      const sel = body.querySelector("#cProvider");
      const hint = body.querySelector("#cProviderHint");
      const keyField = body.querySelector("#cKeyField");
      const urlField = body.querySelector("#cUrlField");
      const urlInput = body.querySelector("#cUrl");

      function syncProviderUi() {
        const info = catalog.find((p) => p.type === sel.value);
        if (!info) return;
        hint.innerHTML = `${esc(info.description)} <strong>${esc(info.distinction_note)}</strong>`;
        keyField.classList.toggle("hidden", info.type === "demo" || info.type === "manual" || info.type === "ollama");
        urlField.classList.toggle("hidden", info.type === "demo" || info.type === "manual");
        if (!isEdit && info.default_url && !urlInput.value) urlInput.value = info.default_url;
      }
      syncProviderUi();
      sel.addEventListener("change", syncProviderUi);
      body.querySelector("#cCancelBtn").addEventListener("click", closeModal);

      body.querySelector("#connForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const payload = {
          provider_type: sel.value,
          name: body.querySelector("#cName").value.trim(),
          model_name: body.querySelector("#cModel").value.trim(),
          base_url: urlInput.value.trim(),
          notes: body.querySelector("#cNotes").value.trim(),
          enabled: body.querySelector("#cEnabled").checked,
          api_key: body.querySelector("#cKey")?.value.trim() || "",
          clear_api_key: body.querySelector("#cClearKey")?.checked || false,
        };
        try {
          if (isEdit) {
            await api.updateConnection(existing.id, payload);
            showToast("Connection updated.", "ok");
          } else {
            await api.createConnection(payload);
            showToast("Connection added.", "ok");
          }
          closeModal();
          renderConnections(container);
        } catch (err) {
          showToast(err.message, "error");
        }
      });
    });
  }

  container.innerHTML = `
    <div class="banner banner-info">
      <div>
        <strong>Important Product Distinction:</strong>
        <strong>ChatGPT</strong> (consumer web app) &ne; <strong>OpenAI API</strong>.
        <strong>Microsoft Copilot</strong> &ne; <strong>GitHub Copilot</strong>.
        EvalAI never scrapes consumer chat sites. To test any product without an official free API, use <strong>Manual Response Mode</strong>.
        Optional external API integrations are clearly marked and require your explicit opt-in before any call.
      </div>
    </div>

    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Configured Model Connections</h2>
          <p class="card-subtitle">API keys are masked and stored only in local gitignored storage (or environment variables).</p>
        </div>
        <button class="btn btn-primary" id="addConnBtn">+ Add Connection</button>
      </div>

      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Connection</th>
              <th>Provider / Model ID</th>
              <th>Cost / Type</th>
              <th>Secret</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            ${conns.map((c) => `
              <tr>
                <td>
                  <div class="font-bold">${esc(c.name)}</div>
                  <div class="text-soft text-sm">${esc(c.notes)}</div>
                </td>
                <td>
                  <div class="mono text-sm">${esc(c.provider_type)}</div>
                  <div class="text-soft text-sm">${esc(c.model_name)}${c.base_url ? ` &bull; ${esc(c.base_url)}` : ""}</div>
                </td>
                <td>
                  ${c.is_demo ? `<span class="badge badge-warn">DEMO (Free)</span>` :
                    c.is_paid_optional ? `<span class="badge badge-bad">Optional API (Cost Risk)</span>` :
                    `<span class="badge badge-ok">Free / Local</span>`}
                </td>
                <td class="mono text-sm">
                  ${c.has_api_key ? `${esc(c.api_key_masked)}<div class="text-soft" style="font-size:10px;">${esc(c.api_key_source)}</div>` : `<span class="text-soft">None</span>`}
                </td>
                <td id="status-${esc(c.id)}">${statusBadge(c.last_status)}</td>
                <td>
                  <div class="row">
                    <button class="btn btn-sm" data-test="${esc(c.id)}">Test</button>
                    <button class="btn btn-sm" data-edit="${esc(c.id)}">Edit</button>
                    ${!c.is_demo && c.id !== "conn_manual_default" ? `<button class="btn btn-sm btn-danger" data-del="${esc(c.id)}">Delete</button>` : ""}
                  </div>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h3 class="card-title mb-1">Optional Local Models via Ollama (Free)</h3>
      <p class="text-muted text-sm">Ollama is completely optional and NOT assumed to be installed on your computer. If your machine has enough RAM/VRAM:</p>
      <div class="formula-box">
        1. Install Ollama from https://ollama.com<br/>
        2. Run a small model suited to your hardware: <strong>ollama pull llama3.2:1b</strong> (or <strong>qwen2.5:1.5b</strong>)<br/>
        3. Click <strong>Test</strong> on "Local Ollama (Optional)" above to auto-detect running models.
      </div>
    </div>
  `;

  container.querySelector("#addConnBtn").addEventListener("click", () => openConnectionModal(null));

  container.querySelectorAll("[data-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const conn = conns.find((c) => c.id === btn.dataset.edit);
      if (conn) openConnectionModal(conn);
    });
  });

  container.querySelectorAll("[data-test]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const id = btn.dataset.test;
      btn.disabled = true;
      btn.textContent = "Testing...";
      try {
        const res = await api.testConnection(id);
        const cell = container.querySelector(`#status-${id}`);
        if (cell) cell.innerHTML = statusBadge(res.status);
        openModal("Connection Test Result", `
          <div class="banner ${res.ok ? "banner-ok" : "banner-warn"}">
            <div><strong>${esc(res.status.toUpperCase())}:</strong> ${esc(res.message)}</div>
          </div>
          ${res.guidance ? `<p class="text-muted text-sm">${esc(res.guidance)}</p>` : ""}
          ${res.models?.length ? `<div class="mt-2"><strong class="text-sm">Detected Models:</strong><div class="formula-box mt-1">${esc(res.models.join(", "))}</div></div>` : ""}
        `);
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Test";
      }
    });
  });

  container.querySelectorAll("[data-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!confirm("Delete this connection and erase any locally stored API key for it?")) return;
      try {
        await api.deleteConnection(btn.dataset.del);
        showToast("Connection and secret deleted.", "ok");
        renderConnections(container);
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  });
}
