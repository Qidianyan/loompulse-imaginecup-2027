"""LoomPulse AI — Pure-Python Enterprise Multi-Page Customs Compliance Dossier PDF Generator.

Produces crisp, standards-compliant %PDF-1.4 multi-page enterprise compliance reports
with ZERO external binary or third-party package dependencies (runs natively in standard
Python 3.11+ and python:3.12-slim Azure Container Apps):

  - Swiss Institutional Typography: Helvetica, Helvetica-Bold, Courier (standard PDF Type1)
  - Swiss Gallery Palette: #FFFFFF pure page, #FAFAFA cards, #111111 charcoal ink,
    #2D6A4F sage compliance accents, #C84B31 terracotta risk alerts (zero blue/purple)
  - Automatic multi-page layout (>= 2 pages guaranteed) with header/footer pagination
  - Cryptographic SHA-256 tamper-evident audit seal block on Cover & Attestation pages
  - Supports BOTH 4-Agent BOM Pipeline reports AND 50-SKU Macro Tariff Stress Test reports
"""

from __future__ import annotations

import datetime as dt
import textwrap
from typing import Any

PAGE_W = 612.0  # US Letter width (pt)
PAGE_H = 792.0  # US Letter height (pt)
MARGIN_X = 44.0
CONTENT_W = PAGE_W - 2 * MARGIN_X

# Swiss Institutional RGB colors (0..1) — strictly zero blue/cyan/teal/purple
C_INK = (0.067, 0.067, 0.067)        # #111111
C_SEC = (0.290, 0.290, 0.290)        # #4A4A4A
C_MUTED = (0.400, 0.400, 0.400)      # #666666
C_BORDER = (0.860, 0.860, 0.850)     # #DBDBD9
C_GALLERY = (0.976, 0.976, 0.976)    # #F9F9F9
C_WHITE = (1.0, 1.0, 1.0)            # #FFFFFF
C_SAGE = (0.176, 0.416, 0.310)       # #2D6A4F
C_SAGE_TINT = (0.933, 0.961, 0.941)  # #EEF5F0
C_TERRA = (0.784, 0.294, 0.192)      # #C84B31
C_TERRA_TINT = (0.992, 0.949, 0.937) # #FDF2EF
C_AMBER = (0.580, 0.360, 0.020)      # #945C05


def _ascii_safe(text: Any) -> str:
    """Normalize text cleanly into PDF Type1 WinAnsi/ASCII printable characters."""
    s = str(text if text is not None else "")
    replacements = {
        "\u2014": " - ",
        "\u2013": "-",
        "\u2192": "->",
        "\u2022": "*",
        "\u00b7": "|",
        "\u2026": "...",
        "\u20ac": "EUR ",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00d7": "x",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in s)


def _pdf_escape(text: str) -> str:
    clean = _ascii_safe(text)
    return clean.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _fmt_usd(val: float) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}${abs(val):,.2f}"


def _fmt_whole_usd(val: float) -> str:
    sign = "-" if val < 0 else ""
    return f"{sign}${round(abs(val)):,}"


class _SwissPdfCanvas:
    """Minimal, deterministic multi-page vector PDF 1.4 canvas builder."""

    def __init__(self, doc_title: str, sha256_hex: str) -> None:
        self.doc_title = _ascii_safe(doc_title)
        self.sha256_hex = _ascii_safe(sha256_hex)
        self.pages: list[list[str]] = []
        self.ops: list[str] = []
        self.y = PAGE_H - 54.0
        self._start_new_page(is_cover=True)

    def _start_new_page(self, is_cover: bool = False) -> None:
        if self.ops:
            self.pages.append(self.ops)
        self.ops = []
        self.y = PAGE_H - 46.0
        if not is_cover:
            self.draw_text(MARGIN_X, self.y, "LOOMPULSE AI  |  CUSTOMS COMPLIANCE & TARIFF DOSSIER", font="F2", size=8, color=C_MUTED)
            self.draw_text(PAGE_W - MARGIN_X - 155, self.y, f"SHA-256: {self.sha256_hex[:16]}...", font="F3", size=7.5, color=C_MUTED)
            self.y -= 8.0
            self.draw_line(MARGIN_X, self.y, PAGE_W - MARGIN_X, self.y, color=C_BORDER, width=0.6)
            self.y -= 18.0

    def ensure_space(self, needed_pt: float) -> None:
        if self.y - needed_pt < 54.0:
            self._start_new_page(is_cover=False)

    def draw_rect(
        self,
        x: float,
        y_bottom: float,
        w: float,
        h: float,
        fill: tuple[float, float, float] | None = None,
        stroke: tuple[float, float, float] | None = None,
        line_width: float = 0.6,
    ) -> None:
        cmds: list[str] = ["q"]
        if fill is not None:
            cmds.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke is not None:
            cmds.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {line_width:.2f} w")
        cmds.append(f"{x:.2f} {y_bottom:.2f} {w:.2f} {h:.2f} re")
        if fill is not None and stroke is not None:
            cmds.append("B")
        elif fill is not None:
            cmds.append("f")
        elif stroke is not None:
            cmds.append("S")
        cmds.append("Q")
        self.ops.append(" ".join(cmds))

    def draw_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: tuple[float, float, float] = C_BORDER,
        width: float = 0.6,
    ) -> None:
        self.ops.append(
            f"q {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width:.2f} w "
            f"{x1:.2f} {y1:.2f} m {x2:.2f} {y2:.2f} l S Q"
        )

    def draw_text(
        self,
        x: float,
        y: float,
        text: str,
        font: str = "F1",
        size: float = 9.5,
        color: tuple[float, float, float] = C_INK,
    ) -> None:
        esc = _pdf_escape(text)
        self.ops.append(
            f"BT /{font} {size:.1f} Tf {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} rg "
            f"1 0 0 1 {x:.2f} {y:.2f} Tm ({esc}) Tj ET"
        )

    def draw_section_heading(self, num_tag: str, title: str, subtitle: str = "") -> None:
        self.ensure_space(46.0)
        self.draw_text(MARGIN_X, self.y, f"{num_tag}  {title}", font="F2", size=12, color=C_INK)
        self.y -= 5.0
        self.draw_line(MARGIN_X, self.y, PAGE_W - MARGIN_X, self.y, color=C_INK, width=0.9)
        self.y -= 13.0
        if subtitle:
            for ln in textwrap.wrap(_ascii_safe(subtitle), width=95)[:2]:
                self.draw_text(MARGIN_X, self.y, ln, font="F1", size=8.5, color=C_SEC)
                self.y -= 11.0
            self.y -= 4.0

    def draw_kpi_strip(self, cards: list[tuple[str, str, str, tuple[float, float, float]]]) -> None:
        self.ensure_space(68.0)
        gap = 8.0
        card_w = (CONTENT_W - gap * (len(cards) - 1)) / len(cards)
        card_h = 56.0
        y_bot = self.y - card_h
        for i, (label, val, detail, accent) in enumerate(cards):
            cx = MARGIN_X + i * (card_w + gap)
            self.draw_rect(cx, y_bot, card_w, card_h, fill=C_GALLERY, stroke=C_BORDER, line_width=0.6)
            self.draw_rect(cx, y_bot + card_h - 3.0, card_w, 3.0, fill=accent, stroke=None)
            self.draw_text(cx + 8, y_bot + card_h - 14, label[:28], font="F2", size=7.5, color=C_MUTED)
            self.draw_text(cx + 8, y_bot + 22, val[:22], font="F3", size=12.0, color=accent if accent != C_INK else C_INK)
            self.draw_text(cx + 8, y_bot + 8, detail[:30], font="F1", size=7.0, color=C_SEC)
        self.y = y_bot - 16.0

    def draw_table(
        self,
        headers: list[tuple[str, float]],
        rows: list[list[str]],
        row_h: float = 16.0,
        font_size: float = 7.5,
    ) -> None:
        def _draw_header() -> None:
            self.ensure_space(row_h * 2.5)
            y_bot = self.y - row_h
            self.draw_rect(MARGIN_X, y_bot, CONTENT_W, row_h, fill=C_INK, stroke=None)
            cx = MARGIN_X + 5.0
            for label, col_w in headers:
                self.draw_text(cx, y_bot + 5.0, label, font="F2", size=font_size, color=C_WHITE)
                cx += col_w
            self.y = y_bot

        _draw_header()
        for r_idx, row in enumerate(rows):
            if self.y - row_h < 54.0:
                self._start_new_page(is_cover=False)
                _draw_header()
            y_bot = self.y - row_h
            bg = C_GALLERY if r_idx % 2 == 1 else C_WHITE
            self.draw_rect(MARGIN_X, y_bot, CONTENT_W, row_h, fill=bg, stroke=None)
            self.draw_line(MARGIN_X, y_bot, PAGE_W - MARGIN_X, y_bot, color=C_BORDER, width=0.4)
            cx = MARGIN_X + 5.0
            for (label, col_w), cell in zip(headers, row):
                max_chars = max(5, int((col_w - 6) / (font_size * 0.56)))
                txt = _ascii_safe(cell)
                if len(txt) > max_chars:
                    txt = txt[: max_chars - 2] + ".."
                color = C_INK
                font = "F1"
                if txt in {"CRITICAL", "URGENT_REROUTE", "REPRICE_ALERT"}:
                    color = C_TERRA
                    font = "F2"
                elif txt in {"HIGH", "WATCH"}:
                    color = C_AMBER
                    font = "F2"
                elif txt in {"CLEAR", "RESILIENT", "COMPLETED"} or txt.startswith("+$"):
                    color = C_SAGE
                    font = "F2"
                elif label in {"HS-10", "SKU", "FOB", "Baseline", "Optimized", "Savings", "Rescued $", "Latency"}:
                    font = "F3"
                self.draw_text(cx, y_bot + 4.8, txt, font=font, size=font_size, color=color)
                cx += col_w
            self.y = y_bot
        self.y -= 14.0

    def finalize_bytes(self) -> bytes:
        if self.ops:
            self.pages.append(self.ops)
        total_pages = len(self.pages)

        # Stamp clean Swiss footers on every page
        stamped_streams: list[bytes] = []
        for idx, page_ops in enumerate(self.pages, start=1):
            footer_ops = [
                f"q {C_BORDER[0]:.3f} {C_BORDER[1]:.3f} {C_BORDER[2]:.3f} RG 0.60 w {MARGIN_X:.2f} 38.00 m {PAGE_W - MARGIN_X:.2f} 38.00 l S Q",
                f"BT /F1 7.5 Tf {C_MUTED[0]:.3f} {C_MUTED[1]:.3f} {C_MUTED[2]:.3f} rg 1 0 0 1 {MARGIN_X:.2f} 26.00 Tm "
                f"({_pdf_escape('LoomPulse AI | Shanghai Elidot Technology Co., Ltd. (ELIDOT) | Microsoft Imagine Cup 2027')}) Tj ET",
                f"BT /F3 7.5 Tf {C_INK[0]:.3f} {C_INK[1]:.3f} {C_INK[2]:.3f} rg 1 0 0 1 {PAGE_W - MARGIN_X - 66:.2f} 26.00 Tm "
                f"({_pdf_escape(f'Page {idx} of {total_pages}')}) Tj ET",
            ]
            stream_text = "\n".join(page_ops + footer_ops) + "\n"
            stamped_streams.append(stream_text.encode("latin-1", errors="replace"))

        # Assemble valid %PDF-1.4 object table with exact byte offsets
        # Obj 1: Catalog, Obj 2: Pages, Obj 3: Helvetica, Obj 4: Helvetica-Bold, Obj 5: Courier
        # Obj 6+: pairs of (Page, ContentStream)
        objects: list[bytes] = []
        page_obj_nums: list[int] = []

        # Placeholders for 1..5
        objects.append(b"")  # 1 Catalog
        objects.append(b"")  # 2 Pages
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")

        for stream_bytes in stamped_streams:
            page_num = len(objects) + 1
            content_num = page_num + 1
            page_obj_nums.append(page_num)
            page_dict = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W:.0f} {PAGE_H:.0f}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_num} 0 R >>"
            ).encode("ascii")
            content_obj = (
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"endstream"
            )
            objects.append(page_dict)
            objects.append(content_obj)

        kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
        objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
        objects[1] = f"<< /Type /Pages /Count {len(page_obj_nums)} /Kids [{kids_str}] >>".encode("ascii")

        # Add Info dict as final object
        info_num = len(objects) + 1
        info_dict = (
            f"<< /Title ({_pdf_escape(self.doc_title)}) "
            f"/Author (LoomPulse AI - Shanghai Elidot Technology Co., Ltd.) "
            f"/Subject (Enterprise Customs Compliance & Tariff Optimization Dossier) "
            f"/Creator (LoomPulse AI Pure-Python PDF Engine v5.1) >>"
        ).encode("ascii")
        objects.append(info_dict)

        out = bytearray()
        out.extend(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj_id, obj_body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{obj_id} 0 obj\n".encode("ascii"))
            out.extend(obj_body)
            out.extend(b"\nendobj\n")

        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

        out.extend(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {info_num} 0 R >>\n"
                f"startxref\n{xref_pos}\n%%EOF\n"
            ).encode("ascii")
        )
        return bytes(out)


def _draw_cover_masthead(
    pdf: _SwissPdfCanvas,
    doc_type_badge: str,
    title: str,
    subtitle: str,
    sha256_hex: str,
    meta_pairs: list[tuple[str, str]],
) -> None:
    # Top charcoal masthead band
    band_h = 56.0
    y_bot = PAGE_H - 40.0 - band_h
    pdf.draw_rect(MARGIN_X, y_bot, CONTENT_W, band_h, fill=C_INK, stroke=None)
    pdf.draw_rect(MARGIN_X, y_bot, 5.0, band_h, fill=C_SAGE, stroke=None)
    pdf.draw_text(MARGIN_X + 16, y_bot + 36, "LOOMPULSE AI  |  SHANGHAI ELIDOT TECHNOLOGY CO., LTD.", font="F2", size=9.0, color=C_WHITE)
    pdf.draw_text(MARGIN_X + 16, y_bot + 16, doc_type_badge, font="F3", size=8.0, color=(0.78, 0.90, 0.84))
    pdf.draw_text(PAGE_W - MARGIN_X - 140, y_bot + 36, "MICROSOFT IMAGINE CUP 2027", font="F2", size=8.0, color=C_WHITE)
    pdf.draw_text(PAGE_W - MARGIN_X - 140, y_bot + 16, "10-SERVICE AZURE ARCHITECTURE", font="F3", size=7.5, color=(0.82, 0.82, 0.82))

    pdf.y = y_bot - 26.0
    pdf.draw_text(MARGIN_X, pdf.y, title, font="F2", size=17.0, color=C_INK)
    pdf.y -= 16.0
    for ln in textwrap.wrap(_ascii_safe(subtitle), width=104)[:2]:
        pdf.draw_text(MARGIN_X, pdf.y, ln, font="F1", size=9.2, color=C_SEC)
        pdf.y -= 13.0
    pdf.y -= 6.0

    # Metadata & SHA-256 Cryptographic Seal Box
    box_h = 62.0
    b_bot = pdf.y - box_h
    pdf.draw_rect(MARGIN_X, b_bot, CONTENT_W, box_h, fill=C_SAGE_TINT, stroke=C_SAGE, line_width=0.9)
    pdf.draw_text(MARGIN_X + 12, b_bot + box_h - 15, "CRYPTOGRAPHIC AUDIT SEAL (SHA-256 TAMPER-EVIDENT FINGERPRINT)", font="F2", size=8.0, color=C_SAGE)
    pdf.draw_text(MARGIN_X + 12, b_bot + box_h - 31, sha256_hex, font="F3", size=9.5, color=C_INK)

    meta_line = "   |   ".join(f"{k}: {v}" for k, v in meta_pairs)
    pdf.draw_text(MARGIN_X + 12, b_bot + 10, meta_line[:105], font="F1", size=8.0, color=C_SEC)
    pdf.y = b_bot - 18.0


def _draw_attestation_block(pdf: _SwissPdfCanvas, sha256_hex: str, generated_utc: str, scope_note: str) -> None:
    pdf.ensure_space(120.0)
    pdf.draw_section_heading("04", "Customs Compliance Attestation & Cryptographic Integrity Seal")
    box_h = 84.0
    y_bot = pdf.y - box_h
    pdf.draw_rect(MARGIN_X, y_bot, CONTENT_W, box_h, fill=C_GALLERY, stroke=C_BORDER, line_width=0.8)
    pdf.draw_rect(MARGIN_X, y_bot, 4.0, box_h, fill=C_INK, stroke=None)
    lines = textwrap.wrap(
        _ascii_safe(
            f"Compiled deterministically by LoomPulse AI ({scope_note}). Tariff arithmetic, WCO GRI 1 to 6 "
            "citations, and statutory checks are isolated from stochastic LLM output and bound to the SHA-256 "
            "seal below for customs broker filing, EU GPSR Art. 9 10-year retention, and CBP / Zoll audit."
        ),
        width=102,
    )
    ty = y_bot + box_h - 15.0
    for ln in lines[:4]:
        pdf.draw_text(MARGIN_X + 14, ty, ln, font="F1", size=8.0, color=C_SEC)
        ty -= 11.0
    pdf.draw_text(MARGIN_X + 14, y_bot + 22, f"Verified SHA-256: {sha256_hex}", font="F3", size=7.2, color=C_INK)
    pdf.draw_text(MARGIN_X + 14, y_bot + 10, f"Issued UTC: {generated_utc}   |   Issuer: Shanghai Elidot Technology Co., Ltd. (ELIDOT)", font="F1", size=7.5, color=C_MUTED)
    pdf.y = y_bot - 12.0


def generate_agent_pipeline_pdf(pipeline_result: dict[str, Any]) -> bytes:
    """Compile a multi-page enterprise Customs Compliance Dossier PDF from a 4-Agent BOM pipeline result."""
    summary = pipeline_result["summary"]
    sha256 = str(pipeline_result["audit_fingerprint_sha256"])
    filename = str(pipeline_result.get("filename") or "commercial_invoice.csv")
    issued = str(pipeline_result.get("executed_at_utc") or dt.datetime.now(dt.timezone.utc).isoformat())[:19] + "Z"

    pdf = _SwissPdfCanvas(
        doc_title=f"LoomPulse AI Customs Compliance Dossier - {filename}",
        sha256_hex=sha256,
    )

    # --- PAGE 1: Cover, KPIs, 4-Agent Execution Trace ---
    _draw_cover_masthead(
        pdf,
        doc_type_badge="OFFICIAL 4-AGENT AUTONOMOUS CUSTOMS & FTA COMPLIANCE DOSSIER",
        title="Enterprise Customs Classification & FTA Dossier",
        subtitle=(
            f"Autonomous 4-Agent Azure orchestration report for manifest '{filename}' "
            f"({summary['total_skus']} SKUs, {summary['total_units']:,} units) with WCO GRI 1 to 6 legal citations."
        ),
        sha256_hex=sha256,
        meta_pairs=[
            ("Source Format", str(pipeline_result.get("detected_format", "csv")).upper()),
            ("SKUs Audited", str(summary["total_skus"])),
            ("Total Latency", f"{pipeline_result.get('total_duration_ms', 0):.1f} ms"),
            ("Issued UTC", issued),
        ],
    )

    total_savings = summary.get("totalSavingsUsd", summary.get("total_savings_usd"))
    if total_savings is None:
        raise KeyError("summary missing totalSavingsUsd / total_savings_usd")
    pdf.draw_kpi_strip(
        [
            ("DECLARED CUSTOMS FOB", _fmt_whole_usd(summary["total_declared_value_usd"]), f"{summary['total_units']:,} total units", C_INK),
            ("BASELINE IMPORT DUTY", _fmt_whole_usd(summary["total_original_duty_usd"]), "Declared origin schedule", C_TERRA),
            ("TOTAL FTA DUTY SAVINGS", _fmt_whole_usd(total_savings), f"-{summary['savings_pct']:.1f}% duty reduction", C_SAGE),
            ("AUDIT RISK PROFILE", f"{summary['critical_risk_count']} Crit / {summary['high_risk_count']} High", f"AD/CVD: {summary['ad_cvd_alerts']} | Underval: {summary['undervaluation_alerts']}", C_TERRA if summary["critical_risk_count"] > 0 else C_SAGE),
        ]
    )

    pdf.draw_section_heading(
        "01",
        "4-Agent Autonomous Azure Orchestration Trace",
        "Each specialized Azure AI Agent executed sequentially with deterministic latency tracking and statutory grounding.",
    )
    agent_rows = [
        [
            f"0{a['step']}",
            a["name"],
            a["azure_service"],
            f"{a['duration_ms']:.2f} ms",
            a["summary"],
        ]
        for a in pipeline_result.get("agents", [])
    ]
    pdf.draw_table(
        headers=[("Step", 30), ("Agent Stage", 122), ("Microsoft Azure Service", 122), ("Latency", 50), ("Verified Execution Outcome", 200)],
        rows=agent_rows,
        row_h=18.0,
        font_size=7.2,
    )

    # 8-Country Manifest Exposure on Page 1 lower band
    pdf.draw_section_heading(
        "02",
        "8-Country Corridor Tariff Exposure Matrix",
        "Baseline import duty burden simulated across all 8 LoomPulse global trade corridors.",
    )
    corridor_rows = [
        [
            c["market_code"],
            c["market_name"],
            f"{c['avg_duty_rate_pct']:.1f}%",
            _fmt_usd(c["total_duty_usd"]),
            _fmt_usd(c["total_landed_usd"]),
        ]
        for c in pipeline_result.get("corridor_summary", [])
    ]
    pdf.draw_table(
        headers=[("Code", 52), ("Destination Market", 168), ("Avg Duty %", 74), ("Total Import Duty", 110), ("Total Landed Cost", 120)],
        rows=corridor_rows,
        row_h=15.5,
        font_size=7.5,
    )

    # --- PAGE 2+: Line-by-Line WCO GRI Classification & FTA Savings Ledger ---
    pdf._start_new_page(is_cover=False)
    pdf.draw_section_heading(
        "03",
        "WCO GRI 1 to 6 HS-10 Classification & FTA Optimization Schedule",
        "Line-by-line customs entry schedule verifying 10-digit HS headings, preferential origin pathways, and net USD savings.",
    )
    line_rows = [
        [
            ln["sku_code"],
            ln["product_name"],
            ln["hs_code"],
            f"{ln['origin_country']}->{ln['recommended_origin']} ({ln['target_market']})",
            _fmt_whole_usd(ln["original_duty_usd"]),
            _fmt_whole_usd(ln["optimized_duty_usd"]),
            f"+{_fmt_whole_usd(ln['savings_usd'])}" if ln["savings_usd"] > 0 else "$0",
            ln["risk_level"],
        ]
        for ln in pipeline_result.get("lines", [])
    ]
    pdf.draw_table(
        headers=[
            ("SKU", 52),
            ("Commercial Description", 128),
            ("HS-10", 62),
            ("Origin -> FTA", 76),
            ("Baseline", 52),
            ("Optimized", 52),
            ("Savings", 52),
            ("Risk", 50),
        ],
        rows=line_rows,
        row_h=16.0,
        font_size=7.0,
    )

    # Statutory Citations & Risk Findings Summary
    findings = pipeline_result.get("findings", [])
    if findings:
        pdf.draw_section_heading(
            "03B",
            "Statutory Risk Findings (AD/CVD, Hazmat & WTO Valuation)",
            "Itemized customs holds, anti-dumping orders, and missing metadata flags requiring pre-shipment remediation.",
        )
        finding_rows = [
            [
                str(f.get("sku_code", "-")),
                str(f.get("severity", "WARN")),
                str(f.get("code", "")),
                str(f.get("message", "")),
            ]
            for f in findings[:24]
        ]
        pdf.draw_table(
            headers=[("SKU", 56), ("Severity", 56), ("Statutory Code", 84), ("Audit Finding & Remediation Trigger", 328)],
            rows=finding_rows,
            row_h=16.0,
            font_size=7.0,
        )

    _draw_attestation_block(
        pdf,
        sha256_hex=sha256,
        generated_utc=issued,
        scope_note="4-Agent Autonomous BOM Orchestration Engine v4.1",
    )
    return pdf.finalize_bytes()


def generate_tariff_stress_pdf(stress_result: dict[str, Any]) -> bytes:
    """Compile a multi-page CFO Macro Tariff Stress & Rerouting Dossier PDF from a stress simulation result."""
    summary = stress_result["summary"]
    params = stress_result["params"]
    sha256 = str(stress_result["stress_fingerprint_sha256"])
    label = str(stress_result.get("portfolio_label") or "50-SKU Supply-Chain Portfolio")
    issued = str(stress_result.get("executed_at_utc") or dt.datetime.now(dt.timezone.utc).isoformat())[:19] + "Z"

    pdf = _SwissPdfCanvas(
        doc_title=f"LoomPulse AI Macro Tariff Stress Dossier - {label}",
        sha256_hex=sha256,
    )

    # --- PAGE 1: Cover, Macro Stress Parameters, KPIs & EBITDA Waterfall ---
    _draw_cover_masthead(
        pdf,
        doc_type_badge="CFO MACRO TARIFF SHOCK STRESS TEST & AI ORIGIN REROUTING REPORT",
        title="Enterprise Tariff Shock & Margin Rescue Dossier",
        subtitle=(
            f"Portfolio stress simulation across {summary['total_skus']} cross-border SKUs "
            f"({_fmt_whole_usd(summary['total_annual_revenue_usd'])} annual GMV) under Section 301 & EU CBAM shocks."
        ),
        sha256_hex=sha256,
        meta_pairs=[
            ("Sec. 301 Shock", f"+{params['us_section301_shock_pct']:.0f}%"),
            ("EU CBAM", f"EUR {params['eu_cbam_eur_per_ton']:.0f}/t"),
            ("Nearshore Prem", f"+{params['nearshore_logistics_premium_pct']:.0f}%"),
            ("Margin Floor", f"{params['target_margin_floor_pct']:.0f}%"),
        ],
    )

    rescued_val = summary.get("rescued_margin_usd", summary.get("rescuedMarginUsd"))
    if rescued_val is None:
        raise KeyError("summary missing rescued_margin_usd / rescuedMarginUsd")
    pdf.draw_kpi_strip(
        [
            ("PORTFOLIO REVENUE", _fmt_whole_usd(summary["total_annual_revenue_usd"]), f"{summary['total_skus']} SKUs | {summary['total_annual_units']:,} units", C_INK),
            ("UNMITIGATED EBITDA HIT", f"-{_fmt_whole_usd(summary['ebitda_exposure_usd'])}", f"Tax+CBAM {_fmt_whole_usd(summary['shocked_total_duty_and_cbam_usd'])}", C_TERRA),
            ("AI RESCUED MARGIN", f"+{_fmt_whole_usd(rescued_val)}", f"{summary['rescue_recovery_pct']:.1f}% shock recovered", C_SAGE),
            ("MARGIN FLOOR BREACHES", f"{summary['breached_before_reroute_count']} -> {summary['breached_after_reroute_count']}", f"{summary['skus_recommended_to_reroute']} SKUs rerouted", C_SAGE if summary["breached_after_reroute_count"] <= summary["breached_before_reroute_count"] else C_TERRA),
        ]
    )

    pdf.draw_section_heading(
        "01",
        "CFO EBITDA Bridge Waterfall (Pre-Shock -> Shocked -> AI Rescued)",
        "Deterministic annual EBITDA impact across Section 301 tariff hikes, EU CBAM carbon charges, and AI origin optimization.",
    )
    wf_rows = [
        [w["label"], w["kind"].upper(), _fmt_usd(w["amount_usd"])]
        for w in stress_result.get("waterfall", [])
    ]
    pdf.draw_table(
        headers=[("EBITDA Bridge Stage", 260), ("Component Type", 120), ("Annual USD Impact", 144)],
        rows=wf_rows,
        row_h=16.5,
        font_size=7.8,
    )

    pdf.draw_section_heading(
        "02",
        "5-Vertical Supply-Chain Exposure & Rescued Margin Breakdown",
        "Aggregate tariff shock, EU CBAM burden, and autonomous origin rerouting savings across core retail verticals.",
    )
    cat_rows = [
        [
            c["vertical"],
            str(c["sku_count"]),
            _fmt_whole_usd(c["baseline_duty_usd"]),
            _fmt_whole_usd(c["shocked_duty_and_cbam_usd"]),
            f"-{_fmt_whole_usd(c['ebitda_exposure_usd'])}",
            f"+{_fmt_whole_usd(c['rescued_margin_usd'])}",
            f"{c['breached_before']}->{c['breached_after']}",
        ]
        for c in stress_result.get("category_breakdown", [])
    ]
    pdf.draw_table(
        headers=[
            ("Retail Vertical", 124),
            ("SKUs", 36),
            ("Baseline", 66),
            ("Shocked+CBAM", 78),
            ("EBITDA Hit", 74),
            ("Rescued $", 76),
            ("Floor Breach", 70),
        ],
        rows=cat_rows,
        row_h=16.5,
        font_size=7.4,
    )

    # --- PAGE 2: Top Urgent SKUs Requiring Immediate Origin Switch ---
    pdf._start_new_page(is_cover=False)
    pdf.draw_section_heading(
        "03",
        "Priority Action Ledger: Top High-Risk SKUs for Origin Switch",
        "SKUs prioritized by margin floor breach severity, unmitigated EBITDA loss, and actionable FTA origin rescue.",
    )
    urgent_rows = [
        [
            r["sku_code"],
            r["product_name"],
            r["hs_code"],
            f"{r['shocked_margin_pct']:.1f}%->{r['rerouted_margin_pct']:.1f}%",
            f"{r['origin_country']}->{r['recommended_origin']}",
            f"+{_fmt_whole_usd(r['rescued_margin_usd'])}",
            r["action_tier"],
        ]
        for r in stress_result.get("top_urgent_skus", [])
    ]
    pdf.draw_table(
        headers=[
            ("SKU", 48),
            ("Product Description", 142),
            ("HS-10", 64),
            ("Margin Shift", 74),
            ("Reroute", 54),
            ("Rescued $", 66),
            ("Action Tier", 76),
        ],
        rows=urgent_rows,
        row_h=16.5,
        font_size=7.1,
    )

    _draw_attestation_block(
        pdf,
        sha256_hex=sha256,
        generated_utc=issued,
        scope_note="Macro Tariff Stress Engine v5.1",
    )
    return pdf.finalize_bytes()
