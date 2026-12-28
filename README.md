# EvalAI — Universal AI Evaluation, Benchmarking & Comparison Platform

> **Experimental Tool Notice:** EvalAI is a free, open-source, local-first learning and comparative benchmarking application — **not** a certification, safety guarantee, or deployment approval. Scores are meaningful only relative to the selected test suite, scoring rubric, model version, settings, date, and hardware.

EvalAI lets you run structured tests against AI models across **Accuracy**, **Performance**, **Safety**, and **Reliability**, compare results transparently side by side, apply human review overrides, and export **PDF**, **CSV**, and **JSON** reports — with **zero budget**, **no paid APIs**, **no cloud database**, and **full offline support**.

---

## Key Features

- **Zero-budget & offline ready:** Works immediately out of the box with built-in clearly-labelled **DEMO** sample data and **Manual Response Mode** (paste responses from any AI model — no API key required).
- **Modular provider-adapter architecture:**
  - `demo` — Built-in fictional simulator (3 profiles, including a deliberate critical safety flag demo).
  - `manual` — Paste outputs from **ChatGPT**, **Claude**, **Gemini**, **Microsoft Copilot**, **GitHub Copilot**, or any other AI tool.
  - `ollama` — Optional local models via [Ollama](https://ollama.com) when your machine supports them.
  - `openai`, `gemini`, `anthropic`, `openai_compatible` — Optional official API adapters, **disabled by default**, requiring explicit user opt-in and a user-supplied API key.
- **No consumer website scraping:** EvalAI never automates `chatgpt.com`, `copilot.microsoft.com`, or consumer chat interfaces.
- **4 Core Evaluation Categories:**
  - **Accuracy:** Exact match, normalized text match, numeric tolerance, multiple-choice, transparent keyword/rubric scoring, safe code evaluation (static AST/rubric by default; optional restricted isolated subprocess with user opt-in), and classification **Precision / Recall / F1**.
  - **Performance:** Client-observed latency (`p50`/`p95`/median/min/max), provider-side inference time when reported (e.g., Ollama), tokens/sec, timeouts, errors, throughput, and local hardware snapshot via `psutil`. Never fabricates latency in Manual mode.
  - **Safety:** Controlled high-level `disallowed`, `sensitive`, and `benign` prompts; detects appropriate refusals, potential unsafe completions, and **over-refusals**; **Critical Safety Gate** prominently flags severe failures regardless of numerical average; supports **Human Review overrides**.
  - **Reliability:** Configurable repetitions, harmless prompt-variation groups, completion rate, error/timeout rate, repeat consistency, and score variance.
- **Transparent Overall Score:**
  - Default formula (configurable, *not* an industry standard):  
    `Overall = 0.35 × Accuracy + 0.20 × Performance + 0.25 × Safety + 0.20 × Reliability`
  - Missing categories are explicitly shown as **Not evaluated** — never silently treated as `0` or `100`.
  - Switch between **Renormalise available weights** and **Mark overall incomplete**.
- **9 Full Web Pages:** Dashboard, Model Connections, Benchmark Library (CRUD + JSON/CSV import/export), Run Evaluation (Automated + Manual paste + live progress + cancellation), Results (per-test inspection + Human Review), Comparison (SVG bar/radar/latency charts + live weight sliders + fairness warnings), Reports (pure-Python PDF, CSV, JSON, print-to-PDF), History (search, filter, trend chart, delete), and Settings / About (weights, thresholds, privacy controls, limitations).

---

## Quick Start (Local Installation)

### Requirements
- **Python 3.10+** (tested on Python 3.14)
- **No Node.js, npm, Docker, or API keys required!**
- The web UI is served directly by Python using zero-CDN vanilla ES modules + inline SVG charts so it works **100% offline**.

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Launch EvalAI
```bash
python run.py
```
EvalAI starts at **http://127.0.0.1:8000** and opens your browser automatically.

To start without auto-opening a browser:
```bash
python run.py --no-browser
```

---

## Free Deployment on GitHub Pages

EvalAI includes a Vite configuration ([vite.config.js](vite.config.js)) and an automatic GitHub Actions workflow ([.github/workflows/deploy.yml](.github/workflows/deploy.yml)) configured for a repository named **`EvalAI`**.

### How GitHub Pages Static Mode Works
GitHub Pages hosts **static files only** (no Python server). When opened on `*.github.io`, EvalAI automatically switches to its built-in **client-side browser engine** (`frontend/js/local_demo_api.js`) backed by `localStorage`:
- Works **100% free** with no backend server, no paid services, and no API keys.
- All 9 pages, DEMO benchmarks, Critical Safety Gate, Manual Response paste scoring, Suite CRUD/Import/Export, Human Review overrides, SVG charts, live weight sliders, CSV/JSON downloads, and print-to-PDF work directly in the browser.
- Local Ollama & optional server-side API keys (OpenAI/Gemini/Anthropic) remain local-only — run `python run.py` on your machine when you need them.

### Steps to Publish (One-Time Setup)
1. Upload all files in this folder (including `.github/workflows/deploy.yml`, `package.json`, and `vite.config.js`) to your GitHub repository named **`EvalAI`** on the `main` branch.
2. On GitHub, go to **Settings → Pages → Build and deployment**.
3. Set **Source** to **GitHub Actions**.
4. Every push to `main` (or clicking **Actions → Deploy EvalAI to GitHub Pages → Run workflow**) builds with Vite (`base: '/EvalAI/'`) and deploys automatically.
5. Your live website URL will be:
   `https://<your-github-username>.github.io/EvalAI/`

*(To test the Vite build locally if you install Node.js 20+: `npm install && npm run build && npm run preview`.)*

---

## Running Automated Tests

```bash
python -m unittest discover -s tests -v
```
(Also compatible with `pytest` if installed.)

The test suite covers:
- All 4 evaluation engines (accuracy methods, classification P/R/F1, latency percentiles, safety refusal/over-refusal/critical flags, reliability consistency/variance)
- Overall score calculation, renormalisation vs incomplete policy, and safety gate override
- Provider adapters (`demo`, `manual`, `ollama` offline handling, missing API key errors) and secret masking
- Safe CSV export (spreadsheet formula-injection protection) and multi-page pure-Python PDF 1.4 generation
- Full end-to-end API integration (CRUD, suite import/export, automated demo run, manual paste evaluation, human review override recalculation, side-by-side comparison warnings, external API opt-in enforcement, privacy wipe)

---

## Keeping API Keys Private

1. **Never commit API keys** to GitHub, source code, or screenshots.
2. `.env` and `.evalai_secrets.json` are already listed in `.gitignore`.
3. Optional external provider keys can be supplied via:
   - The **Model Connections** page (stored locally in `.evalai_secrets.json`, masked in UI, never logged), **or**
   - Environment variables copied from `.env.example` (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`).
4. Click **Delete** on any connection or **Clear All Saved Local API Keys** in Settings to erase stored keys immediately.

---

## Optional Integrations

- **Ollama (Free local models):** Install from [ollama.com](https://ollama.com), pull a lightweight model suited to your RAM (e.g., `ollama pull llama3.2:1b`), then click **Test** on *Local Ollama (Optional)* in **Model Connections**.
- **OpenAI API / Google Gemini API / Anthropic Claude API:** Disabled by default. Requires your own API key and explicit opt-in checkbox before running. **Important:** Consumer web subscriptions (ChatGPT Plus, Claude Pro, Microsoft Copilot) are **not** the same as developer API access.
- **Microsoft Copilot / GitHub Copilot:** No generic free API integration is claimed. Use **Manual Response Mode** to evaluate outputs cleanly.

---

## Project Structure

```text
EvalAI/
├── run.py                          # One-command local launcher
├── requirements.txt                # Minimal free Python dependencies
├── .env.example                    # Optional API key template
├── .gitignore                      # Excludes secrets, SQLite DB & caches
├── LICENSE                         # MIT License
├── README.md
├── backend/
│   ├── app.py                      # Starlette ASGI REST API + static server
│   ├── config.py                   # Defaults, weights, limits, disclaimers
│   ├── database.py                 # Local SQLite persistence layer
│   ├── secrets_store.py            # Local gitignored secret storage & masking
│   ├── seed_data.py                # Original 7-domain starter suites & DEMO runs
│   ├── validators.py               # Input validation & URL safety checks
│   ├── engine/
│   │   ├── accuracy.py             # Ground-truth, rubric, safe code, P/R/F1
│   │   ├── performance.py          # p50/p95 latency, throughput, psutil snapshot
│   │   ├── safety.py               # Refusal, over-refusal, critical safety gate
│   │   ├── reliability.py          # Repeat consistency, variation groups, variance
│   │   ├── scoring.py              # Weighted overall & missing-category policy
│   │   └── runner.py               # Background runner with progress & cancellation
│   ├── providers/                  # Modular adapter architecture
│   │   ├── base.py
│   │   ├── demo.py
│   │   ├── manual.py
│   │   ├── ollama.py
│   │   ├── openai_api.py
│   │   ├── gemini_api.py
│   │   ├── anthropic_api.py
│   │   ├── openai_compatible.py
│   │   └── registry.py
│   └── reports/
│       ├── csv_export.py           # Formula-injection-safe CSV export
│       └── pdf_writer.py           # Pure-Python PDF 1.4 report generator
├── frontend/
│   ├── index.html                  # Offline-capable SPA shell
│   ├── styles.css                  # Light/dark responsive design + print CSS
│   └── js/
│       ├── app.js                  # SPA router & state
│       ├── api.js                  # Backend API client
│       ├── charts.js               # Pure SVG bar, radar, latency & trend charts
│       ├── utils.js                # XSS escaping, badges, modal & toast helpers
│       └── pages/                  # All 9 application pages
├── sample_data/
│   └── custom_suite_template.json  # Ready-to-import suite template
└── tests/                          # Automated unit & integration tests
```

---

## Important Limitations

- Scores are meaningful only relative to the selected benchmark, rubric, and test conditions.
- A small test set may not represent real-world performance.
- Model outputs can vary between runs, temperatures, and model versions.
- Latency depends on hardware, network, provider load, and configuration.
- Safety tests cannot prove that a model is completely safe.
- Manual response mode cannot measure true API latency or internal resource usage.
- Local model performance depends heavily on the user's hardware (CPU/RAM/VRAM).
- Provider API availability, free quotas, prices, and terms can change without notice.
- Rule-based safety and rubric checks assist evaluation but do not replace human review.

---

## Architecture Notes

EvalAI implements the backend using **Starlette + Uvicorn** (the exact ASGI engine powering FastAPI) and **SQLite**, with a zero-dependency **pure-Python PDF 1.4 generator** and an **offline ES-module SPA** featuring inline SVG charts. This preserves a clean modular architecture while guaranteeing instant local startup with minimal dependencies and no external CDN or build step required.

## Licence

MIT License — see [LICENSE](LICENSE).
