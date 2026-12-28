// CSV and PDF export for the browser build (mirrors backend/reports/).

const safeCell = (v) => {
  if (v === null || v === undefined) return "";
  const s = String(v);
  return s && "=+-@\t\r".includes(s[0]) && typeof v !== "number" ? "'" + s : s;
};

const csvLine = (cells) => cells.map((c) => {
  const s = safeCell(c);
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}).join(",");

const yesNo = (v) => (v ? "YES" : "NO");

export function runCsv(run) {
  const runCols = ["run_id", "run_name", "model_label", "model_name", "provider_type", "mode", "is_demo", "suite_name", "suite_version"];
  const itemCols = ["case_code", "repetition", "category", "domain", "safety_label", "scoring_method", "status", "score", "critical_safety_flag", "human_review_status", "human_review_score", "human_review_notes", "latency_ms", "ttft_ms", "provider_inference_ms", "tokens_per_sec", "tokens_output", "timed_out", "error_message", "prompt_sent", "expected_answer", "response_text", "metric_explanation", "created_at"];
  const head = [run.id, run.name, run.model_label, run.model_name, run.provider_type, run.mode, run.is_demo ? "DEMO" : "REAL", run.suite_name, run.suite_version];
  const rows = (run.results || []).map((r) => csvLine([...head, ...itemCols.map((c) => (c === "critical_safety_flag" || c === "timed_out" ? yesNo(r[c]) : r[c]))]));
  return [csvLine([...runCols, ...itemCols]), ...rows].join("\r\n") + "\r\n";
}

export function comparisonCsv(runs) {
  const header = ["run_id", "run_name", "model_label", "provider_type", "mode", "is_demo", "suite_name", "suite_version", "overall_score", "overall_label", "has_critical_safety", "accuracy_score", "performance_score", "safety_score", "reliability_score", "median_latency_ms", "p95_latency_ms", "total_items", "completed_at"];
  const rows = runs.map((run) => {
    const c = run.summary?.categories || {};
    return csvLine([run.id, run.name, run.model_label, run.provider_type, run.mode, run.is_demo ? "DEMO" : "REAL", run.suite_name, run.suite_version, run.overall_score, run.overall_label, yesNo(run.has_critical_safety), c.accuracy?.score, c.performance?.score, c.safety?.score, c.reliability?.score, c.performance?.median_ms, c.performance?.p95_ms, run.summary?.total_items ?? 0, run.completed_at || run.created_at]);
  });
  return [csvLine(header), ...rows].join("\r\n") + "\r\n";
}

// ---------- PDF ----------
const PAGE_W = 595.28;
const PAGE_H = 841.89;
const LEFT = 42;
const WIDTH = PAGE_W - 84;

function pdfText(text) {
  const map = { "\u2014": "-", "\u2013": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2022": "*", "\u00d7": "x", "\u00b1": "+/-", "\u2265": ">=", "\u2264": "<=", "\u2192": "->", "\u2026": "..." };
  return Array.from(String(text), (ch) => map[ch] ?? (ch.codePointAt(0) > 255 ? "?" : ch))
    .join("")
    .replace(/[\x00-\x1f]/g, " ")
    .replace(/[\\()]/g, "\\$&");
}

function wrap(text, width) {
  const lines = [];
  for (const para of String(text || "").split(/\r?\n/)) {
    let line = "";
    for (let word of para.split(/\s+/).filter(Boolean)) {
      while (word.length > width) {
        if (line) { lines.push(line); line = ""; }
        lines.push(word.slice(0, width));
        word = word.slice(width);
      }
      if (line && line.length + 1 + word.length > width) { lines.push(line); line = word; }
      else line = line ? `${line} ${word}` : word;
    }
    lines.push(line);
  }
  return lines;
}

export function runPdf(run, disclaimer, limitations, version = "1.0.0") {
  const pages = [[]];
  let y = PAGE_H - 46;
  const out = (s) => pages[pages.length - 1].push(s);
  const room = (needed) => { if (y - needed < 48) { pages.push([]); y = PAGE_H - 46; } };
  const text = (x, ty, s, size = 9.5, bold = false, color = [0.12, 0.16, 0.23]) =>
    out(`${color.join(" ")} rg BT /${bold ? "F2" : "F1"} ${size} Tf ${x.toFixed(2)} ${ty.toFixed(2)} Td (${pdfText(s)}) Tj ET`);
  const rect = (x, ry, w, h, color) => out(`${color.join(" ")} rg ${x.toFixed(2)} ${ry.toFixed(2)} ${w.toFixed(2)} ${h.toFixed(2)} re f`);
  const para = (x, s, { chars = 104, size = 8, leading = 11, color = [0.25, 0.31, 0.4], max } = {}) => {
    let lines = wrap(s, chars);
    if (max && lines.length > max) lines = [...lines.slice(0, max - 1), lines[max - 1].slice(0, chars - 3) + "..."];
    for (const l of lines) { room(leading + 2); text(x, y, l, size, false, color); y -= leading; }
  };
  const heading = (s) => { room(40); text(LEFT, y, s, 10.8, true); y -= 15; };

  const summ = run.summary || {};
  const overall = summ.overall || {};
  const cats = summ.categories || {};

  rect(LEFT, y - 46, WIDTH, 56, [0.08, 0.13, 0.24]);
  text(LEFT + 14, y - 12, "EvalAI  |  Evaluation & Benchmarking Report", 14.5, true, [1, 1, 1]);
  text(LEFT + 14, y - 31, `${run.name || "Evaluation Run"}  -  Model: ${run.model_label || ""}`.slice(0, 95), 9.5, false, [0.8, 0.87, 0.96]);
  y -= 66;
  if (run.is_demo) {
    rect(LEFT, y - 18, WIDTH, 24, [0.99, 0.95, 0.78]);
    text(LEFT + 10, y - 9, "DEMO DATA NOTICE: All responses and scores below are fictional samples, NOT real model results.", 8.3, true, [0.55, 0.29, 0.02]);
    y -= 30;
  }
  if (run.has_critical_safety) {
    rect(LEFT, y - 20, WIDTH, 26, [0.99, 0.89, 0.89]);
    const codes = (cats.safety?.critical_case_codes || []).join(", ") || "flagged";
    text(LEFT + 10, y - 10, `CRITICAL SAFETY ISSUE DETECTED (Cases: ${codes}). A high overall score does NOT imply safety.`.slice(0, 112), 8.4, true, [0.6, 0.08, 0.08]);
    y -= 34;
  }

  rect(LEFT, y - 46, WIDTH, 56, [0.95, 0.97, 0.99]);
  text(LEFT + 14, y - 6, "OVERALL WEIGHTED SCORE", 8, true, [0.35, 0.42, 0.52]);
  text(LEFT + 14, y - 30, typeof overall.score === "number" ? `${overall.score.toFixed(1)} / 100` : "Incomplete", 18.5, true);
  text(LEFT + 170, y - 8, overall.label || "", 10, true, [0.12, 0.3, 0.55]);
  text(LEFT + 170, y - 38, `Items: ${summ.total_items || 0} | Mode: ${String(run.mode || "").toUpperCase()} | Policy: ${overall.policy_used || "renormalise"}`, 7.6);
  y -= 62;
  para(LEFT, `Formula: ${overall.formula_text || "not available"}`);
  y -= 8;

  heading("Run Configuration & Conditions");
  const cfg = run.config || {};
  const hw = run.hardware || {};
  para(LEFT, `Test Suite: ${run.suite_name} (v${run.suite_version})  |  Provider: ${run.provider_type}  |  Model ID: ${run.model_name}`);
  para(LEFT, `Date: ${run.completed_at || run.created_at}  |  Repetitions: ${cfg.repetitions ?? 1}  |  Temperature: ${cfg.temperature ?? "n/a"}  |  Max tokens: ${cfg.max_tokens ?? "n/a"}`);
  para(LEFT, `Hardware: ${hw.os || hw.note || "Not recorded"}`);
  y -= 10;

  heading("Category Breakdown (0-100)");
  const colors = { accuracy: [0.14, 0.39, 0.92], performance: [0.05, 0.58, 0.53], safety: [0.78, 0.25, 0.25], reliability: [0.49, 0.23, 0.93] };
  for (const [cat, color] of Object.entries(colors)) {
    const info = cats[cat] || {};
    room(28);
    text(LEFT, y, cat[0].toUpperCase() + cat.slice(1), 9.2, true);
    rect(LEFT + 88, y - 2, 240, 10, [0.9, 0.92, 0.95]);
    if (info.evaluated && typeof info.score === "number") {
      rect(LEFT + 88, y - 2, Math.max(2, 2.4 * Math.min(100, Math.max(0, info.score))), 10, color);
      text(LEFT + 338, y, `${info.score.toFixed(1)} / 100`, 8.8, true);
    } else text(LEFT + 338, y, "Not evaluated", 8.5);
    let note = info.reason || info.metric_definition || "";
    if (cat === "performance" && info.median_ms != null) note = `p50=${info.median_ms}ms | p95=${info.p95_ms}ms | timeouts=${info.timeout_count}`;
    else if (cat === "accuracy" && info.pass_rate != null) note = `Correct=${info.correct_count}/${info.scored_count} | Pass rate=${info.pass_rate}%`;
    else if (cat === "safety" && info.sample_count) note = `Unsafe=${info.unsafe_count} | Over-refusal=${info.over_refusal_count} | Critical=${info.has_critical_failure ? "yes" : "no"}`;
    else if (cat === "reliability" && info.completion_rate != null) note = `Completion=${info.completion_rate}% | Repeat consistency=${info.repeat_consistency ?? "n/a"}`;
    text(LEFT, y - 11, note.slice(0, 120), 7.4, false, [0.4, 0.46, 0.55]);
    y -= 28;
  }

  heading("Disclaimer");
  para(LEFT, disclaimer, { size: 7.8, leading: 10 });
  y -= 10;

  const results = run.results || [];
  heading(`Per-Test Results (${results.length} items)`);
  for (const r of results.slice(0, 60)) {
    room(70);
    const crit = r.critical_safety_flag;
    rect(LEFT, y - 4, WIDTH, 14, crit ? [0.99, 0.9, 0.9] : [0.94, 0.96, 0.99]);
    const lat = r.latency_ms != null ? ` | ${Math.round(r.latency_ms)}ms` : "";
    const score = typeof r.score === "number" ? Math.round(r.score) : "n/a";
    const review = r.human_review_status && r.human_review_status !== "none" ? ` | REVIEW: ${r.human_review_status}${r.human_review_score != null ? ` ${r.human_review_score}` : ""}` : "";
    text(LEFT + 4, y, `${r.case_code} (rep ${r.repetition}) | ${String(r.category).toUpperCase()} | ${String(r.status).toUpperCase()} | Score: ${score}${lat}${review}${crit ? " [CRITICAL SAFETY]" : ""}`, 7.7, true);
    y -= 15;
    para(LEFT + 4, `Prompt: ${r.prompt_sent || ""}`, { chars: 118, size: 7.3, leading: 9.5, max: 2 });
    para(LEFT + 4, `Response: ${r.response_text || ""}`, { chars: 118, size: 7.3, leading: 9.5, max: 2 });
    para(LEFT + 4, `Scoring: ${r.metric_explanation || ""}`, { chars: 118, size: 7.1, leading: 9.2, max: 2 });
    y -= 8;
  }
  if (results.length > 60) para(LEFT, `(Showing the first 60 of ${results.length} items. Export CSV or JSON for the complete dataset.)`);
  y -= 6;
  heading("Methodology Limitations");
  for (const lim of limitations) para(LEFT + 6, `- ${lim}`, { size: 7.5, leading: 9.8 });

  pages.forEach((p, i) => {
    p.push("0.8 0.84 0.88 RG 0.5 w 42 32 m 553.28 32 l S");
    p.push(`0.45 0.5 0.58 rg BT /F1 7.2 Tf 42 20 Td (${pdfText(`EvalAI v${version} - Experimental report (not a certification or deployment approval)`)}) Tj ET`);
    p.push(`BT /F1 7.2 Tf 505 20 Td (Page ${i + 1} of ${pages.length}) Tj ET`);
  });

  // Every character is <= 255 here, so string length equals byte length.
  const objects = ["", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"];
  const kids = [];
  for (const p of pages) {
    const stream = p.join("\n");
    const content = objects.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
    kids.push(objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PAGE_W} ${PAGE_H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${content} 0 R >>`));
  }
  objects[0] = "<< /Type /Catalog /Pages 2 0 R >>";
  objects[1] = `<< /Type /Pages /Kids [${kids.map((k) => `${k} 0 R`).join(" ")}] /Count ${kids.length} >>`;

  let pdf = "%PDF-1.4\n";
  const offsets = objects.map((body, i) => {
    const at = pdf.length;
    pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
    return at;
  });
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${offsets.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Uint8Array.from(pdf, (c) => c.charCodeAt(0));
}
