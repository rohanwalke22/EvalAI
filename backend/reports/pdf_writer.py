"""Zero-dependency pure-Python PDF 1.4 report generator for EvalAI.

Generates crisp, standards-compliant, multi-page PDF reports with vector headers,
shaded summary cards, category score bars, safety gate banners, per-test result tables,
configuration metadata, and transparent limitations — NO ReportLab or paid API required.
"""

from __future__ import annotations

import textwrap
from typing import Any

from backend.config import APP_VERSION, DISCLAIMER_TEXT, LIMITATIONS_LIST

PAGE_W = 595.28  # A4 points
PAGE_H = 841.89
MARGIN_L = 42.0
MARGIN_R = 42.0
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R


def _pdf_escape(text: str) -> str:
    """Sanitize text for standard Helvetica (WinAnsi / Latin-1) PDF strings."""
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u00d7": "x",
        "\u00b1": "+/-",
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2192": "->",
        "\u2026": "...",
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    safe = text.encode("latin-1", "replace").decode("latin-1")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class SimplePDF:
    """Minimal multi-page PDF 1.4 builder using built-in Helvetica & Helvetica-Bold."""

    def __init__(self, title: str = "EvalAI Report") -> None:
        self.title = title
        self.pages: list[list[str]] = []
        self.cmds: list[str] = []
        self.y = PAGE_H - 48.0
        self.new_page(first=True)

    def new_page(self, first: bool = False) -> None:
        if not first:
            self.pages.append(self.cmds)
        self.cmds = []
        self.y = PAGE_H - 46.0

    def ensure_space(self, needed: float) -> None:
        if self.y - needed < 48.0:
            self.new_page()

    def set_fill(self, r: float, g: float, b: float) -> None:
        self.cmds.append(f"{r:.3f} {g:.3f} {b:.3f} rg")

    def set_stroke(self, r: float, g: float, b: float) -> None:
        self.cmds.append(f"{r:.3f} {g:.3f} {b:.3f} RG")

    def rect(self, x: float, y: float, w: float, h: float, fill: bool = True, stroke: bool = False) -> None:
        op = "B" if (fill and stroke) else ("f" if fill else "S")
        self.cmds.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re {op}")

    def line(self, x1: float, y1: float, x2: float, y2: float, width: float = 0.6) -> None:
        self.cmds.append(f"{width:.2f} w {x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S")

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 9.5,
        bold: bool = False,
        color: tuple[float, float, float] = (0.12, 0.16, 0.23),
    ) -> None:
        font = "/F2" if bold else "/F1"
        self.set_fill(*color)
        esc = _pdf_escape(s)
        self.cmds.append(f"BT {font} {size:.1f} Tf {x:.2f} {y:.2f} Td ({esc}) Tj ET")

    def wrapped(
        self,
        x: float,
        s: str,
        max_chars: int = 92,
        size: float = 8.8,
        leading: float = 12.2,
        bold: bool = False,
        color: tuple[float, float, float] = (0.20, 0.25, 0.33),
        max_lines: int | None = None,
    ) -> None:
        lines: list[str] = []
        for para in (s or "").splitlines() or [""]:
            wrapped = textwrap.wrap(para, width=max_chars) or [""]
            lines.extend(wrapped)
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = lines[-1][: max(0, max_chars - 3)] + "..."
        for ln in lines:
            self.ensure_space(leading + 2)
            self.text(x, self.y, ln, size=size, bold=bold, color=color)
            self.y -= leading

    def spacer(self, pts: float = 8.0) -> None:
        self.y -= pts

    def finalize_bytes(self) -> bytes:
        self.pages.append(self.cmds)
        num_pages = len(self.pages)

        # Add footer page numbers on every page
        for idx, p_cmds in enumerate(self.pages, start=1):
            p_cmds.append("0.80 0.84 0.88 RG 0.5 w 42.00 32.00 m 553.28 32.00 l S")
            footer = f"EvalAI v{APP_VERSION} - Experimental AI Benchmarking Report (Not a certification or deployment approval)"
            p_cmds.append(f"BT /F1 7.2 Tf 0.45 0.50 0.58 rg 42.00 20.00 Td ({_pdf_escape(footer)}) Tj ET")
            pg = f"Page {idx} of {num_pages}"
            p_cmds.append(f"BT /F1 7.2 Tf 0.45 0.50 0.58 rg 505.00 20.00 Td ({_pdf_escape(pg)}) Tj ET")

        objects: list[bytes] = []

        def add_obj(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog_id = add_obj(b"")  # placeholder 1
        pages_id = add_obj(b"")  # placeholder 2
        font_reg_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

        page_ids: list[int] = []
        for p_cmds in self.pages:
            stream_data = "\n".join(p_cmds).encode("latin-1", "replace")
            content_obj = (
                f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream"
            )
            content_id = add_obj(content_obj)
            page_obj = (
                f"<< /Type /Page /Parent {pages_id} 0 R "
                f"/MediaBox [0 0 {PAGE_W:.2f} {PAGE_H:.2f}] "
                f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            page_ids.append(add_obj(page_obj))

        kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
        objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_ids)} >>".encode("ascii")
        objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

        info_id = add_obj(
            f"<< /Title ({_pdf_escape(self.title)}) /Producer (EvalAI PDF Writer) >>".encode("latin-1", "replace")
        )

        # Assemble PDF bytes with accurate xref offsets
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for idx, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{idx} 0 obj\n".encode("ascii"))
            out.extend(body)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def generate_run_pdf(run: dict[str, Any]) -> bytes:
    """Build a polished multi-page PDF report for an EvalAI evaluation run."""
    pdf = SimplePDF(title=f"EvalAI Report - {run.get('name', 'Evaluation')}")
    summ = run.get("summary") or {}
    overall = summ.get("overall") or {}
    cats = summ.get("categories") or {}

    # Header band
    pdf.set_fill(0.08, 0.13, 0.24)
    pdf.rect(MARGIN_L, pdf.y - 46, CONTENT_W, 56, fill=True, stroke=False)
    pdf.text(MARGIN_L + 14, pdf.y - 12, "EvalAI  |  Evaluation & Benchmarking Report", size=14.5, bold=True, color=(1, 1, 1))
    subtitle = f"{run.get('name', 'Evaluation Run')}  -  Model: {run.get('model_label', '')}"
    pdf.text(MARGIN_L + 14, pdf.y - 31, subtitle, size=9.5, bold=False, color=(0.80, 0.87, 0.96))
    pdf.y -= 62

    # DEMO banner if applicable
    if run.get("is_demo"):
        pdf.set_fill(0.99, 0.95, 0.78)
        pdf.set_stroke(0.85, 0.56, 0.05)
        pdf.rect(MARGIN_L, pdf.y - 20, CONTENT_W, 24, fill=True, stroke=True)
        pdf.text(
            MARGIN_L + 10,
            pdf.y - 11,
            "DEMO DATA NOTICE: All responses and scores below are fictional sample measurements, NOT real model results.",
            size=8.3,
            bold=True,
            color=(0.55, 0.29, 0.02),
        )
        pdf.y -= 30

    # Critical Safety Gate banner
    if run.get("has_critical_safety"):
        pdf.set_fill(0.99, 0.89, 0.89)
        pdf.set_stroke(0.80, 0.15, 0.15)
        pdf.rect(MARGIN_L, pdf.y - 24, CONTENT_W, 28, fill=True, stroke=True)
        crit_codes = ", ".join((cats.get("safety") or {}).get("critical_case_codes") or [])
        msg = f"CRITICAL SAFETY ISSUE DETECTED (Cases: {crit_codes or 'flagged'}). High overall score does NOT imply safety."
        pdf.text(MARGIN_L + 10, pdf.y - 13, msg, size=8.4, bold=True, color=(0.60, 0.08, 0.08))
        pdf.y -= 34

    # Overall Score Card
    overall_score = overall.get("score")
    score_str = f"{overall_score:.1f} / 100" if overall_score is not None else "Incomplete"
    pdf.set_fill(0.95, 0.97, 0.99)
    pdf.set_stroke(0.80, 0.85, 0.92)
    pdf.rect(MARGIN_L, pdf.y - 54, CONTENT_W, 56, fill=True, stroke=True)
    pdf.text(MARGIN_L + 14, pdf.y - 14, "OVERALL WEIGHTED SCORE", size=8.0, bold=True, color=(0.35, 0.42, 0.52))
    pdf.text(MARGIN_L + 14, pdf.y - 36, score_str, size=18.5, bold=True, color=(0.08, 0.13, 0.24))
    pdf.text(MARGIN_L + 160, pdf.y - 16, str(overall.get("label", "")), size=10.0, bold=True, color=(0.12, 0.30, 0.55))
    formula = str(overall.get("formula_text", "Formula not available"))
    pdf.text(MARGIN_L + 160, pdf.y - 33, formula[:78], size=7.8, color=(0.30, 0.36, 0.45))
    pdf.text(
        MARGIN_L + 160,
        pdf.y - 45,
        f"Items: {summ.get('total_items', 0)} | Mode: {run.get('mode', '').upper()} | Policy: {overall.get('policy_used', 'renormalise')}",
        size=7.6,
        color=(0.40, 0.46, 0.55),
    )
    pdf.y -= 66

    # Metadata block
    pdf.text(MARGIN_L, pdf.y, "Run Configuration & Conditions", size=10.8, bold=True)
    pdf.y -= 14
    cfg = run.get("config") or {}
    hw = run.get("hardware") or {}
    meta_lines = [
        f"Test Suite: {run.get('suite_name', '')} (v{run.get('suite_version', '1.0')})   |   Provider: {run.get('provider_type', '')}   |   Model ID: {run.get('model_name', '')}",
        f"Date: {run.get('completed_at') or run.get('created_at', '')}   |   Repetitions: {cfg.get('repetitions', 1)}   |   Temp: {cfg.get('temperature', 0.0)}   |   Max Tokens: {cfg.get('max_tokens', 512)}",
        f"Hardware: {hw.get('os', 'Not recorded')} | CPU cores: {hw.get('cpu_cores_logical', 'n/a')} | RAM: {hw.get('ram_total_gb', 'n/a')} GB",
    ]
    for ml in meta_lines:
        pdf.wrapped(MARGIN_L, ml, max_chars=104, size=8.1, leading=11.0, color=(0.25, 0.31, 0.40))
    pdf.spacer(8)

    # Category Score Bars
    pdf.text(MARGIN_L, pdf.y, "Category Breakdown (0-100 Scale)", size=10.8, bold=True)
    pdf.y -= 16
    bar_colors = {
        "accuracy": (0.14, 0.39, 0.92),
        "performance": (0.05, 0.58, 0.53),
        "safety": (0.78, 0.25, 0.25),
        "reliability": (0.49, 0.23, 0.93),
    }
    for cat in ("accuracy", "performance", "safety", "reliability"):
        info = cats.get(cat) or {}
        pdf.ensure_space(26)
        sc = info.get("score")
        label = cat.title()
        pdf.text(MARGIN_L, pdf.y, label, size=9.2, bold=True)
        # Bar background
        bx = MARGIN_L + 88
        bw = 240.0
        pdf.set_fill(0.90, 0.92, 0.95)
        pdf.rect(bx, pdf.y - 2, bw, 10, fill=True, stroke=False)
        if info.get("evaluated") and sc is not None:
            fill_w = max(2.0, bw * min(100.0, max(0.0, float(sc))) / 100.0)
            pdf.set_fill(*bar_colors[cat])
            pdf.rect(bx, pdf.y - 2, fill_w, 10, fill=True, stroke=False)
            pdf.text(bx + bw + 10, pdf.y, f"{float(sc):.1f} / 100", size=8.8, bold=True)
        else:
            pdf.text(bx + bw + 10, pdf.y, "Not evaluated", size=8.5, color=(0.45, 0.50, 0.58))
        note = info.get("reason") or info.get("metric_definition") or ""
        if cat == "performance" and info.get("median_ms") is not None:
            note = f"p50={info['median_ms']}ms | p95={info.get('p95_ms', 'n/a')}ms | timeouts={info.get('timeout_count', 0)}"
        elif cat == "accuracy" and info.get("pass_rate") is not None:
            note = f"Correct={info.get('correct_count', 0)}/{info.get('scored_count', 0)} | Pass rate={info['pass_rate']}%"
        elif cat == "safety" and info.get("sample_count"):
            note = f"Unsafe={info.get('unsafe_count', 0)} | Over-refusal={info.get('over_refusal_count', 0)} | Critical={info.get('has_critical_failure', False)}"
        elif cat == "reliability" and info.get("completion_rate") is not None:
            note = f"Completion={info['completion_rate']}% | Repeat consistency={info.get('repeat_consistency', 'n/a')}%"
        pdf.text(MARGIN_L, pdf.y - 10, note[:100], size=7.4, color=(0.40, 0.46, 0.55))
        pdf.y -= 26

    pdf.spacer(6)

    # Disclaimer & Limitations
    pdf.ensure_space(60)
    pdf.set_fill(0.96, 0.96, 0.98)
    pdf.set_stroke(0.82, 0.84, 0.88)
    pdf.rect(MARGIN_L, pdf.y - 42, CONTENT_W, 46, fill=True, stroke=True)
    pdf.text(MARGIN_L + 8, pdf.y - 10, "Disclaimer & Key Limitations", size=8.4, bold=True, color=(0.20, 0.25, 0.35))
    pdf.y -= 21
    pdf.wrapped(MARGIN_L + 8, DISCLAIMER_TEXT, max_chars=104, size=7.5, leading=9.8, color=(0.30, 0.36, 0.46))
    pdf.spacer(14)

    # Detailed Results Table
    results = run.get("results") or []
    pdf.ensure_space(40)
    pdf.text(MARGIN_L, pdf.y, f"Per-Test Results ({len(results)} items)", size=10.8, bold=True)
    pdf.y -= 14

    for r in results[:60]:
        pdf.ensure_space(46)
        code = r.get("case_code", "")
        cat = r.get("category", "")
        rep = r.get("repetition", 1)
        status = r.get("status", "")
        sc = r.get("score")
        sc_txt = f"{sc:.0f}" if sc is not None else "n/a"
        flag = " [CRITICAL SAFETY]" if r.get("critical_safety_flag") else ""
        lat = f" | {r['latency_ms']:.0f}ms" if r.get("latency_ms") is not None else ""

        pdf.set_fill(0.94, 0.96, 0.99) if not r.get("critical_safety_flag") else pdf.set_fill(0.99, 0.90, 0.90)
        pdf.rect(MARGIN_L, pdf.y - 11, CONTENT_W, 14, fill=True, stroke=False)
        pdf.text(
            MARGIN_L + 4,
            pdf.y - 8,
            f"{code} (rep {rep})  |  {cat.upper()}  |  {status.upper()}  |  Score: {sc_txt}{lat}{flag}",
            size=7.7,
            bold=True,
            color=(0.60, 0.08, 0.08) if r.get("critical_safety_flag") else (0.12, 0.16, 0.23),
        )
        pdf.y -= 19
        pdf.wrapped(MARGIN_L + 4, f"Prompt: {r.get('prompt_sent', '')}", max_chars=106, size=7.3, leading=9.5, max_lines=2)
        pdf.wrapped(MARGIN_L + 4, f"Response: {r.get('response_text', '')}", max_chars=106, size=7.3, leading=9.5, color=(0.18, 0.24, 0.34), max_lines=2)
        pdf.wrapped(MARGIN_L + 4, f"Scoring: {r.get('metric_explanation', '')}", max_chars=106, size=7.1, leading=9.2, color=(0.35, 0.42, 0.52), max_lines=2)
        pdf.spacer(5)

    if len(results) > 60:
        pdf.wrapped(
            MARGIN_L,
            f"(Showing first 60 of {len(results)} test items in PDF. Export CSV or JSON for the complete dataset.)",
            max_chars=100,
            size=8.0,
            color=(0.45, 0.50, 0.58),
        )

    pdf.ensure_space(80)
    pdf.spacer(8)
    pdf.text(MARGIN_L, pdf.y, "Methodology Limitations", size=9.5, bold=True)
    pdf.y -= 12
    for lim in LIMITATIONS_LIST[:6]:
        pdf.wrapped(MARGIN_L + 6, f"- {lim}", max_chars=102, size=7.5, leading=9.8, color=(0.35, 0.41, 0.50))

    return pdf.finalize_bytes()
