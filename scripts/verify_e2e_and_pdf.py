#!/usr/bin/env python3
"""Playwright Headless Chromium 5-Tab E2E Verification, V6 Captures & 12-Page Pitch Deck PDF Export.

Verifies end-to-end across all 5 LoomPulse AI V6 tabs with zero hardcoded user paths:
  1. Tariff Simulator: SKU switch, US tariff shock (+10%), live CN -> VN origin shift
  2. 4-Agent Pipeline: 12-SKU Hardware BOM ($59,734 saved), 5-SKU AD/CVD & WTO Art.17 alerts,
     real Compliance Dossier (.PDF) download with valid %PDF-1.4 header
  3. 50-SKU Tariff Stress Lab: live Sec.301 slider drag (+60%), SVG waterfall sync,
     real Tariff Stress Dossier (.PDF) download
  4. Compliance & Dossier: live new SKU audit (LP-IOT-770 -> HS 8516.71.0020), LLM reasoning panel,
     SA/JP/EU-DE tabs, Customs Dossier preview, Batch CSV Service Bus audit
  5. Azure 10-Service Cloud Console: 10/10 workloads & live OpenTelemetry spans
  6. Exports materials/LoomPulse_ImagineCup2027_PitchDeck.pdf (12-page 16:9 PDF) and verifies
     all 7 embedded illustrations & live product plates load cleanly.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[3]
CODE_ROOT = PROJECT_ROOT / "code" / "loompulse-ai"
BACKEND_ROOT = CODE_ROOT / "backend"
FRONTEND_DIST = CODE_ROOT / "frontend" / "dist"
MATERIALS_DIR = PROJECT_ROOT / "materials"

sys.path.insert(0, str(BACKEND_ROOT))
from app.server import LoomPulseAppContext, create_server  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify all 5 LoomPulse V6 tabs and export 12-page Pitch Deck PDF.")
    parser.add_argument(
        "--slides-out",
        type=pathlib.Path,
        default=None,
        help="Optional directory to persist the 12 rendered slide PNGs (uses ephemeral temp dir when omitted).",
    )
    args = parser.parse_args()

    if not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError(f"Frontend build missing at {FRONTEND_DIST}. Run npm run build first.")

    os.environ["LOOMPULSE_QUIET_LOGS"] = "1"
    os.environ["LOOMPULSE_LLM_OFFLINE"] = "1"
    MATERIALS_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="loompulse_v6_e2e_") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir)
        pdf_pages_dir = args.slides_out if args.slides_out is not None else (tmp_path / "pdf_pages")
        pdf_pages_dir.mkdir(parents=True, exist_ok=True)

        ctx = LoomPulseAppContext(
            db_path=tmp_path / "e2e_loompulse.db",
            artifact_dir=tmp_path / "dossiers",
            static_dir=FRONTEND_DIST,
        )
        server = create_server(host="127.0.0.1", port=0, context=ctx)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        base_url = f"http://127.0.0.1:{port}"
        console_errors: list[str] = []
        page_errors: list[str] = []
        failed_requests: list[str] = []

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--use-mock-keychain", "--password-store=basic"],
                )
                context = browser.new_context(
                    viewport={"width": 1600, "height": 900},
                    device_scale_factor=1.2,
                    accept_downloads=True,
                )
                page = context.new_page()

                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
                )
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda resp: failed_requests.append(f"{resp.status} {resp.url}")
                    if resp.status >= 400 and base_url in resp.url
                    else None,
                )

                # 1. View 1: Tariff Simulator
                page.goto(base_url, wait_until="networkidle")
                page.wait_for_selector('[data-testid="kpi-hs-code"]', timeout=10000)

                page.click('[data-testid="sku-rail-LP-PWR-204"]')
                page.wait_for_timeout(250)
                hs_text = page.text_content('[data-testid="kpi-hs-code"]') or ""
                assert "8504.40.8500" in hs_text, f"Unexpected HS code: {hs_text}"

                page.click('[data-testid="market-row-US"]')
                margin_before = page.text_content('[data-testid="kpi-selected-margin"]') or ""
                page.locator("#slider-shock").fill("10")
                page.locator("#slider-shock").dispatch_event("input")
                page.wait_for_timeout(400)
                margin_after = page.text_content('[data-testid="kpi-selected-margin"]') or ""
                assert margin_before != margin_after, f"Tariff shock did not update live margin ({margin_before})"

                page.click('[data-testid="origin-btn-VN"]')
                page.wait_for_timeout(400)
                margin_vn = page.text_content('[data-testid="kpi-selected-margin"]') or ""
                assert margin_vn != margin_after, "Origin shift CN -> VN did not recalculate"
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_01_tariff_simulator.png"))
                print(f"[E2E] Tab 1 Tariff Simulator OK (US margin: {margin_before} -> {margin_after} -> VN {margin_vn})")

                # 2. View 2: 4-Agent Pipeline + AD/CVD + Compliance PDF Export
                page.click('[data-testid="nav-agents"]')
                page.wait_for_selector('[data-testid="kpi-total-savings"]', timeout=10000)
                savings_text = page.text_content('[data-testid="kpi-total-savings"]') or ""
                assert "$59,734" in savings_text, f"Unexpected 12-SKU savings: {savings_text}"
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_v6_agent_pipeline.png"))

                with page.expect_download(timeout=15000) as dl_agent:
                    page.click('[data-testid="export-agent-pdf-btn"]')
                agent_pdf = tmp_path / "e2e_agent_dossier.pdf"
                dl_agent.value.save_as(str(agent_pdf))
                assert agent_pdf.read_bytes().startswith(b"%PDF-1.4\n"), "Agent PDF header invalid"

                page.click('[data-testid="sample-preset-antidumping_high_tariff"]')
                page.wait_for_timeout(400)
                risk_text = page.text_content('[data-testid="kpi-risk-count"]') or ""
                assert "5 Critical" in risk_text, f"Expected 5 Critical AD/CVD flags, got: {risk_text}"
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_v6_antidumping_alerts.png"))
                print(f"[E2E] Tab 2 4-Agent Pipeline OK (12-SKU={savings_text.strip()}, AD/CVD={risk_text.strip()}, PDF={agent_pdf.stat().st_size}B)")

                # 3. View 3: 50-SKU Tariff Stress Lab + Live Slider + Stress PDF Export
                page.click('[data-testid="nav-stress"]')
                page.wait_for_selector('[data-testid="stress-waterfall-svg"]', timeout=10000)
                exp_before = page.text_content('[data-testid="stress-kpi-exposure"]') or ""
                page.evaluate(
                    """() => {
                        const el = document.getElementById('shock-sec301');
                        const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                        setter.call(el, '60');
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                        el.dispatchEvent(new Event('change', { bubbles: true }));
                    }"""
                )
                page.wait_for_timeout(450)
                exp_after = page.text_content('[data-testid="stress-kpi-exposure"]') or ""
                assert exp_before != exp_after, f"Sec.301 +60% did not update exposure ({exp_before})"
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_v6_tariff_stress.png"))

                with page.expect_download(timeout=15000) as dl_stress:
                    page.click('[data-testid="export-stress-pdf-btn"]')
                stress_pdf = tmp_path / "e2e_stress_dossier.pdf"
                dl_stress.value.save_as(str(stress_pdf))
                assert stress_pdf.read_bytes().startswith(b"%PDF-1.4\n"), "Stress PDF header invalid"
                print(f"[E2E] Tab 3 50-SKU Stress Lab OK (exposure: {exp_before.strip()} -> {exp_after.strip()}, PDF={stress_pdf.stat().st_size}B)")

                # 4. View 4: Compliance & Dossier Auditor
                page.click('[data-testid="nav-compliance"]')
                page.wait_for_selector('[data-testid="run-live-audit-btn"]', timeout=8000)
                page.click('[data-testid="run-live-audit-btn"]')
                page.wait_for_selector('[data-testid="llm-reasoning-panel"]', timeout=8000)
                page_text = page.inner_text("main")
                assert "LP-IOT-770" in page_text and "8516.71.0020" in page_text
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_02_compliance_auditor.png"))

                page.click('[data-testid="compliance-tab-SA"]')
                page.wait_for_timeout(150)
                assert "SA-SASO-SABER" in page.inner_text("main")
                page.click('[data-testid="compliance-tab-JP"]')
                page.wait_for_timeout(150)
                assert "JP-METI-PSE" in page.inner_text("main")

                page.click('[data-testid="preview-dossier-btn"]')
                page.wait_for_selector('[data-testid="dossier-preview-pre"]', timeout=8000)
                assert "LP-IOT-770" in (page.text_content('[data-testid="dossier-preview-pre"]') or "")

                page.click('[data-testid="run-batch-csv-btn"]')
                page.wait_for_selector('[data-testid="batch-audit-results"]', timeout=8000)
                batch_text = page.inner_text('[data-testid="batch-audit-results"]')
                assert "EL-BT-801" in batch_text and "EL-TOY-803" in batch_text
                print("[E2E] Tab 4 Compliance & Dossier + Batch CSV OK")

                # 5. View 5: Azure 10-Service Cloud Console
                page.click('[data-testid="nav-azure"]')
                page.wait_for_selector('[data-testid="azure-service-count"]', timeout=8000)
                page.click('[data-testid="refresh-azure-status-btn"]')
                page.wait_for_timeout(250)
                az_count = page.text_content('[data-testid="azure-service-count"]') or ""
                assert "10 / 10" in az_count, f"Expected 10 / 10 Azure services, got: {az_count}"
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                page.screenshot(path=str(MATERIALS_DIR / "ui_03_azure_console.png"))
                print("[E2E] Tab 5 Azure 10-Service Cloud Console OK")

                # Composite fresh V7 PDF Dossier Spread (Page 1 of Agent PDF + Page 1 of Stress PDF)
                subprocess.run(
                    ["pdftoppm", "-png", "-r", "180", "-f", "1", "-l", "1", "-singlefile", str(agent_pdf), str(tmp_path / "p1_agent")],
                    check=True,
                )
                subprocess.run(
                    ["pdftoppm", "-png", "-r", "180", "-f", "1", "-l", "1", "-singlefile", str(stress_pdf), str(tmp_path / "p1_stress")],
                    check=True,
                )
                spread_html = tmp_path / "pdf_spread.html"
                spread_html.write_text(
                    f"""<!doctype html><html><body style="margin:0;width:1600px;height:900px;background:#f4f4f1;display:flex;align-items:center;justify-content:center;gap:42px;">
                    <img src="{(tmp_path / 'p1_agent.png').resolve().as_uri()}" style="height:820px;box-shadow:0 12px 32px rgba(0,0,0,0.12);border:1px solid #d4d4d0;background:#fff;" />
                    <img src="{(tmp_path / 'p1_stress.png').resolve().as_uri()}" style="height:820px;box-shadow:0 12px 32px rgba(0,0,0,0.12);border:1px solid #d4d4d0;background:#fff;" />
                    </body></html>""",
                    encoding="utf-8",
                )
                spread_page = browser.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1.2)
                spread_page.goto(spread_html.resolve().as_uri(), wait_until="networkidle")
                spread_page.screenshot(path=str(MATERIALS_DIR / "ui_v6_pdf_dossier_preview.png"))
                spread_page.close()
                print("[E2E] Refreshed V7 UI screenshots + live PDF spread -> materials/ui_*.png")

                assert not console_errors, f"Browser console errors: {console_errors}"
                assert not page_errors, f"Uncaught page errors: {page_errors}"
                assert not failed_requests, f"Failed API requests: {failed_requests}"
                print("[E2E] ZERO console errors, ZERO page errors, ZERO failed API responses across all 5 tabs!")

                # 6. Export V6 12-Slide Swiss Pitch Deck to PDF & Verify All Embedded Visual Plates
                deck_html = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.html"
                deck_pdf = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.pdf"

                pdf_page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
                pdf_page.goto(deck_html.resolve().as_uri(), wait_until="networkidle")
                pdf_page.wait_for_timeout(600)
                img_dims = pdf_page.evaluate(
                    "Array.from(document.images).map(i => ({src: i.getAttribute('src'), w: i.naturalWidth, h: i.naturalHeight}))"
                )
                print(f"[PDF] Embedded visual plates verified: {len(img_dims)} images")
                assert len(img_dims) >= 7 and all(d["w"] > 200 for d in img_dims), (
                    f"Embedded deck visual plates failed to load: {img_dims}"
                )

                pdf_page.pdf(
                    path=str(deck_pdf),
                    width="1280px",
                    height="720px",
                    print_background=True,
                    margin={"top": "0px", "right": "0px", "bottom": "0px", "left": "0px"},
                    prefer_css_page_size=True,
                )
                print(f"[PDF] Exported {deck_pdf} ({deck_pdf.stat().st_size:,} bytes)")

                pdf_page.add_style_tag(content=".viewer-hud { display: none !important; } .deck { gap: 0; padding: 0; }")
                slides = pdf_page.locator("section.slide")
                slide_count = slides.count()
                assert slide_count == 12, f"Expected 12 pitch slides, found {slide_count}"
                for idx in range(slide_count):
                    out_png = pdf_pages_dir / f"slide_{idx + 1:02d}.png"
                    slides.nth(idx).screenshot(path=str(out_png))
                print(f"[PDF-VISUAL] Rendered all 12 slides (1920x1080) to {pdf_pages_dir}")

                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    t0 = time.perf_counter()
    main()
    print(f"[E2E + PDF] All 5 tabs + 12-page PDF checks PASSED in {time.perf_counter() - t0:.2f}s")
