// Pure SVG offline charts for EvalAI (zero CDN / zero external libraries)

import { esc } from "./utils.js";

const MODEL_COLORS = ["#2563eb", "#0d9488", "#7c3aed", "#ea580c", "#db2777", "#65a30d"];

export function renderGroupedBarChart(seriesList, categories = ["accuracy", "performance", "safety", "reliability"]) {
  if (!seriesList.length) return `<div class="empty-state">Select runs to plot comparison chart.</div>`;
  const W = 680;
  const H = 270;
  const padL = 44;
  const padR = 16;
  const padT = 22;
  const padB = 56;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const groupW = plotW / categories.length;
  const n = seriesList.length;
  const barW = Math.min(34, (groupW - 24) / Math.max(1, n));

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;height:auto;" role="img" aria-label="Category score comparison bar chart">`;
  // Horizontal grid lines
  [0, 25, 50, 75, 100].forEach((val) => {
    const y = padT + plotH * (1 - val / 100);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-width="1" />`;
    svg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--text-soft)">${val}</text>`;
  });

  categories.forEach((cat, gi) => {
    const gx = padL + gi * groupW;
    const totalBarsW = n * barW + (n - 1) * 4;
    const startX = gx + (groupW - totalBarsW) / 2;

    seriesList.forEach((s, si) => {
      const val = s.values[cat];
      const bx = startX + si * (barW + 4);
      const color = MODEL_COLORS[si % MODEL_COLORS.length];
      if (val === null || val === undefined) {
        svg += `<text x="${bx + barW / 2}" y="${padT + plotH - 6}" text-anchor="middle" font-size="9" fill="var(--text-soft)">N/A</text>`;
      } else {
        const clamped = Math.max(0, Math.min(100, Number(val)));
        const bh = (clamped / 100) * plotH;
        const by = padT + plotH - bh;
        svg += `<rect x="${bx}" y="${by}" width="${barW}" height="${bh}" rx="3" fill="${color}"><title>${esc(s.label)} — ${esc(cat)}: ${clamped.toFixed(1)}</title></rect>`;
        svg += `<text x="${bx + barW / 2}" y="${Math.max(padT + 10, by - 4)}" text-anchor="middle" font-size="9.5" font-weight="700" fill="var(--text)">${clamped.toFixed(0)}</text>`;
      }
    });
    svg += `<text x="${gx + groupW / 2}" y="${padT + plotH + 20}" text-anchor="middle" font-size="12" font-weight="600" fill="var(--text)">${esc(cat.charAt(0).toUpperCase() + cat.slice(1))}</text>`;
  });

  // Legend
  let lx = padL;
  seriesList.forEach((s, si) => {
    const color = MODEL_COLORS[si % MODEL_COLORS.length];
    const shortLbl = s.label.length > 22 ? s.label.slice(0, 21) + "…" : s.label;
    svg += `<rect x="${lx}" y="${H - 18}" width="10" height="10" rx="2" fill="${color}" />`;
    svg += `<text x="${lx + 14}" y="${H - 9}" font-size="11" fill="var(--text-muted)">${esc(shortLbl)}</text>`;
    lx += Math.min(170, 32 + shortLbl.length * 6.5);
  });

  svg += `</svg>`;
  return svg;
}

export function renderRadarChart(seriesList, axes = ["accuracy", "performance", "safety", "reliability"]) {
  if (!seriesList.length) return "";
  const W = 400;
  const H = 290;
  const cx = W / 2;
  const cy = H / 2 - 6;
  const R = 84;
  const count = axes.length;

  const pt = (idx, val) => {
    const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / count;
    const r = (Math.max(0, Math.min(100, Number(val || 0))) / 100) * R;
    return [cx + Math.cos(angle) * r, cy + Math.sin(angle) * r];
  };

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;height:auto;" role="img" aria-label="Category radar chart">`;
  [25, 50, 75, 100].forEach((ring) => {
    const pts = axes.map((_, i) => pt(i, ring).join(",")).join(" ");
    svg += `<polygon points="${pts}" fill="none" stroke="var(--border)" stroke-width="1" />`;
  });
  axes.forEach((ax, i) => {
    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / count;
    const [x, y] = pt(i, 100);
    const cosA = Math.cos(angle);
    const sinA = Math.sin(angle);
    const lx = cx + cosA * (R + 18);
    const ly = cy + sinA * (R + 18) + (sinA > 0.5 ? 6 : sinA < -0.5 ? -2 : 4);
    const anchor = cosA > 0.3 ? "start" : cosA < -0.3 ? "end" : "middle";
    svg += `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="var(--border)" stroke-width="1" />`;
    svg += `<text x="${lx}" y="${ly}" text-anchor="${anchor}" font-size="11.5" font-weight="600" fill="var(--text)">${esc(ax.charAt(0).toUpperCase() + ax.slice(1))}</text>`;
  });

  seriesList.forEach((s, si) => {
    const color = MODEL_COLORS[si % MODEL_COLORS.length];
    const pts = axes.map((ax, i) => pt(i, s.values[ax] ?? 0).join(",")).join(" ");
    svg += `<polygon points="${pts}" fill="${color}" fill-opacity="0.16" stroke="${color}" stroke-width="2.2" />`;
  });

  svg += `<text x="${cx}" y="${H - 8}" text-anchor="middle" font-size="10.5" fill="var(--text-soft)">Note: Missing categories plot at center (0) visually; see table for N/A status.</text>`;
  svg += `</svg>`;
  return svg;
}

export function renderLatencyChart(items) {
  // items: [{label, p50, p95}]
  const measured = items.filter((i) => i.p50 !== null && i.p50 !== undefined);
  if (!measured.length) {
    return `<div class="empty-state text-sm">No measured latency data (Manual mode does not record API latency).</div>`;
  }
  const maxVal = Math.max(100, ...measured.map((i) => Math.max(i.p50 || 0, i.p95 || 0)));
  let html = `<div style="display:flex;flex-direction:column;gap:12px;">`;
  measured.forEach((i) => {
    const p50w = Math.max(2, (i.p50 / maxVal) * 100);
    const p95w = i.p95 ? Math.max(2, (i.p95 / maxVal) * 100) : p50w;
    html += `
      <div>
        <div class="row-between text-sm mb-1">
          <strong>${esc(i.label)}</strong>
          <span class="mono">p50: ${Math.round(i.p50)} ms &nbsp;|&nbsp; p95: ${i.p95 ? Math.round(i.p95) + " ms" : "n/a"}</span>
        </div>
        <div style="position:relative;height:14px;background:var(--surface-2);border-radius:999px;border:1px solid var(--border);overflow:hidden;">
          <div style="position:absolute;inset:0 auto 0 0;width:${p95w}%;background:rgba(13,148,136,0.30);" title="p95 latency"></div>
          <div style="position:absolute;inset:0 auto 0 0;width:${p50w}%;background:#0d9488;" title="p50 median latency"></div>
        </div>
      </div>`;
  });
  html += `<div class="text-soft text-sm">Dark bar = p50 (median) &bull; Light bar = p95 (tail latency)</div></div>`;
  return html;
}

export function renderTrendChart(runs) {
  const ptsData = [...runs]
    .filter((r) => r.overall_score !== null && r.overall_score !== undefined)
    .reverse();
  if (ptsData.length < 2) {
    return `<div class="empty-state text-sm">Run at least 2 scored evaluations to see the trend chart.</div>`;
  }
  const W = 680;
  const H = 190;
  const padL = 38;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const pw = W - padL - padR;
  const ph = H - padT - padB;
  const stepX = pw / Math.max(1, ptsData.length - 1);

  let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;max-width:${W}px;height:auto;" role="img" aria-label="Historical overall score trend chart">`;
  [0, 50, 100].forEach((v) => {
    const y = padT + ph * (1 - v / 100);
    svg += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="var(--border)" stroke-width="1" />`;
    svg += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" font-size="10.5" fill="var(--text-soft)">${v}</text>`;
  });
  const coords = ptsData.map((r, i) => [padL + i * stepX, padT + ph * (1 - Number(r.overall_score) / 100)]);
  svg += `<polyline fill="none" stroke="var(--primary)" stroke-width="2.5" points="${coords.map((c) => c.join(",")).join(" ")}" />`;
  coords.forEach(([x, y], i) => {
    const r = ptsData[i];
    const dotColor = r.has_critical_safety ? "#dc2626" : "#2563eb";
    svg += `<circle cx="${x}" cy="${y}" r="5" fill="${dotColor}" stroke="var(--surface)" stroke-width="2"><title>${esc(r.name)}: ${Number(r.overall_score).toFixed(1)}</title></circle>`;
    const short = r.model_label.length > 12 ? r.model_label.slice(0, 11) + "…" : r.model_label;
    svg += `<text x="${x}" y="${H - 12}" text-anchor="middle" font-size="10" fill="var(--text-soft)">${esc(short)}</text>`;
  });
  svg += `</svg>`;
  return svg;
}
