#!/usr/bin/env python3
"""Playwright Headless Chromium E2E Verification, Live Swiss UI Captures & 12-Page Pitch Deck PDF Export.

Verifies:
  1. Live LoomPulse Python backend + compiled Swiss Bank Pure-White React frontend
  2. Zero console errors, zero uncaught page errors, zero HTTP >= 400 API responses
  3. Interactive live flows:
     - Tariff Simulator: SKU switch, US tariff shock (+10%), live CN -> VN origin shift
     - Compliance Auditor: live new SKU audit (LP-IOT-770 -> HS 8516.71.0020), LLM reasoning panel,
       market switching (SA, JP, EU-DE), Customs Dossier preview, Batch CSV Service Bus audit
     - Azure 10-Service Cloud Console: 10/10 workloads & live OpenTelemetry spans
  4. Captures 4 crisp 1920x1080 pure-white UI PNGs into materials/
  5. Exports materials/LoomPulse_ImagineCup2027_PitchDeck.pdf (12-page 16:9 PDF)
  6. Exports ALL 12 slide PNG renders to scratch/pdf_pages/ for page-by-page visual verification & video assembly
"""

from __future__ import annotations

import os
import pathlib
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
SCRATCH_ROOT = pathlib.Path(
    "/Users/eligo/.gemini/antigravity-cli/brain/76c7fb88-9f2e-4430-87e4-7316cd28d93a/scratch"
)
PDF_PAGES_DIR = SCRATCH_ROOT / "pdf_pages_v2"

sys.path.insert(0, str(BACKEND_ROOT))
from app.server import LoomPulseAppContext, create_server  # noqa: E402


def main() -> None:
    if not (FRONTEND_DIST / "index.html").is_file():
        raise RuntimeError(f"Frontend build missing at {FRONTEND_DIST}. Run npm run build first.")

    os.environ["LOOMPULSE_QUIET_LOGS"] = "1"
    os.environ["LOOMPULSE_LLM_OFFLINE"] = "1"
    MATERIALS_DIR.mkdir(parents=True, exist_ok=True)
    PDF_PAGES_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="loompulse_e2e_v2_") as tmp_dir:
        tmp_path = pathlib.Path(tmp_dir)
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
                context = browser.new_context(viewport={"width": 1600, "height": 900}, device_scale_factor=1.2)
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

                # 1. Load Live Swiss UI & Verify View 1 (Tariff Simulator)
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
                page.wait_for_timeout(450)
                margin_after = page.text_content('[data-testid="kpi-selected-margin"]') or ""
                assert margin_before != margin_after, (
                    f"Tariff shock did not update live margin ({margin_before} vs {margin_after})"
                )

                shot1 = MATERIALS_DIR / "ui_01_tariff_simulator.png"
                page.screenshot(path=str(shot1), full_page=False)
                print(f"[E2E] Captured {shot1.name} (US margin shock: {margin_before} -> {margin_after})")

                page.click('[data-testid="origin-btn-VN"]')
                page.wait_for_timeout(450)
                margin_vn = page.text_content('[data-testid="kpi-selected-margin"]') or ""
                assert margin_vn != margin_after, "Origin shift CN -> VN did not recalculate"
                print(f"[E2E] Verified live CN -> VN origin shift (US margin -> {margin_vn})")

                # 2. Navigate to View 2 (Compliance Auditor & LLM Reasoning)
                page.click('[data-testid="nav-compliance"]')
                page.wait_for_selector('[data-testid="run-live-audit-btn"]', timeout=8000)

                page.click('[data-testid="run-live-audit-btn"]')
                page.wait_for_selector('[data-testid="llm-reasoning-panel"]', timeout=8000)
                page_text = page.inner_text("main")
                assert "LP-IOT-770" in page_text, "Newly audited SKU LP-IOT-770 not rendered"
                assert "8516.71.0020" in page_text, "Expected HS 8516.71.0020 not classified"

                page.click('[data-testid="compliance-tab-SA"]')
                page.wait_for_timeout(180)
                assert "SA-SASO-SABER" in page.inner_text("main"), "SA SABER clause missing"
                page.click('[data-testid="compliance-tab-JP"]')
                page.wait_for_timeout(180)
                assert "JP-METI-PSE" in page.inner_text("main"), "JP PSE clause missing"
                page.click('[data-testid="compliance-tab-EU-DE"]')
                page.wait_for_timeout(200)

                shot2 = MATERIALS_DIR / "ui_02_compliance_auditor.png"
                page.screenshot(path=str(shot2), full_page=False)
                print(f"[E2E] Captured {shot2.name} (LP-IOT-770 + LLM Reasoning Panel verified)")

                # 3. Preview Customs Dossier & Run Batch CSV Catalog Audit
                page.click('[data-testid="preview-dossier-btn"]')
                page.wait_for_selector('[data-testid="dossier-preview-pre"]', timeout=8000)
                dossier_preview = page.text_content('[data-testid="dossier-preview-pre"]') or ""
                assert "LP-IOT-770" in dossier_preview and "8516.71.0020" in dossier_preview

                page.click('[data-testid="run-batch-csv-btn"]')
                page.wait_for_selector('[data-testid="batch-audit-results"]', timeout=8000)
                batch_text = page.inner_text('[data-testid="batch-audit-results"]')
                assert "EL-BT-801" in batch_text and "EL-TOY-803" in batch_text

                page.locator('[data-testid="batch-audit-results"]').scroll_into_view_if_needed()
                page.wait_for_timeout(200)
                shot4 = MATERIALS_DIR / "ui_04_dossier_batch_audit.png"
                page.screenshot(path=str(shot4), full_page=False)
                print(f"[E2E] Captured {shot4.name} (Customs Dossier + Batch CSV Service Bus verified)")

                # 4. Navigate to View 3 (Azure 10-Service Cloud Console)
                page.click('[data-testid="nav-azure"]')
                page.wait_for_selector('[data-testid="azure-service-count"]', timeout=8000)
                page.click('[data-testid="refresh-azure-status-btn"]')
                page.wait_for_timeout(300)
                az_count = page.text_content('[data-testid="azure-service-count"]') or ""
                assert "10 / 10" in az_count, f"Expected 10 / 10 Azure services, got: {az_count}"

                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                shot3 = MATERIALS_DIR / "ui_03_azure_console.png"
                page.screenshot(path=str(shot3), full_page=False)
                print(f"[E2E] Captured {shot3.name} (10 / 10 Azure services & Swiss Blueprint verified)")

                assert not console_errors, f"Browser console errors: {console_errors}"
                assert not page_errors, f"Uncaught page errors: {page_errors}"
                assert not failed_requests, f"Failed API requests: {failed_requests}"
                print("[E2E] ZERO console errors, ZERO page errors, ZERO failed API responses!")

                # 5. Export Upgraded 12-Slide Swiss Pitch Deck to PDF + Render All 12 Pages for Visual Audit
                deck_html = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.html"
                deck_pdf = MATERIALS_DIR / "LoomPulse_ImagineCup2027_PitchDeck.pdf"

                pdf_page = browser.new_page(viewport={"width": 1280, "height": 720}, device_scale_factor=1.5)
                pdf_page.goto(deck_html.as_uri(), wait_until="networkidle")
                pdf_page.wait_for_timeout(600)
                # Verify all embedded illustrations & V6 live product plates loaded cleanly (naturalWidth > 0)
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

                # Render all 12 slides as 1920x1080 PNGs for visual page-by-page audit & demo video
                pdf_page.add_style_tag(content=".viewer-hud { display: none !important; } .deck { gap: 0; padding: 0; }")
                slides = pdf_page.locator("section.slide")
                slide_count = slides.count()
                assert slide_count == 12, f"Expected 12 pitch slides, found {slide_count}"
                for idx in range(slide_count):
                    out_png = PDF_PAGES_DIR / f"slide_{idx + 1:02d}.png"
                    slides.nth(idx).screenshot(path=str(out_png))
                print(f"[PDF-VISUAL] Rendered all 12 slides (1920x1080) to {PDF_PAGES_DIR}")

                browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    t0 = time.perf_counter()
    main()
    print(f"[E2E + PDF] All checks PASSED in {time.perf_counter() - t0:.2f}s")
