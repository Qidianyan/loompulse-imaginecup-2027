"""LoomPulse AI — Production REST API Server (Python 3 ThreadingHTTPServer + SQLite + Azure Adapters).

Provides:
  - Full JSON REST API under /api/v1/*
  - OpenAPI 3.1 schema at /openapi.json
  - Real-time 8-market landed-cost simulation, HS classification, multi-market compliance auditing
  - Batch SKU CSV ingestion & audit queue processing
  - Downloadable Markdown & JSON Customs Compliance Dossiers
  - Azure 10-service live architecture & OpenTelemetry status endpoint
  - Optional static SPA serving from ../frontend/dist for single-container Azure Container Apps deployment
"""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import os
import pathlib
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from . import __version__
from .azure_adapters import AzureServiceHub
from .compliance_engine import (
    classify_hs_code,
    render_compliance_dossier_markdown,
    run_full_sku_audit,
)
from .compliance_pdf import generate_agent_pipeline_pdf, generate_tariff_stress_pdf
from .database import LoomPulseDatabase
from .hs_knowledge import HS_CATALOG, get_market_summary, search_hs_catalog
from .multi_agent_pipeline import (
    MAX_PAYLOAD_BYTES,
    SAMPLE_INVOICES_BY_ID,
    PipelineValidationError,
    list_sample_invoices,
    run_multi_agent_bom_pipeline,
)
from .tariff_engine import LandedCostInput, simulate_all_markets
from .tariff_stress_tester import (
    StressTestValidationError,
    list_portfolio_summary,
    run_tariff_stress_simulation,
)


def build_openapi_spec() -> dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "LoomPulse AI — Cross-Border Supply-Chain, Tariff & Compliance API",
            "version": __version__,
            "description": "Autonomous HS-10 classification, 8-market landed-cost unit economics, regulatory auditing & Azure 10-service telemetry API.",
        },
        "paths": {
            "/api/v1/health": {"get": {"summary": "Service & SQLite health probe"}},
            "/api/v1/markets": {"get": {"summary": "List 8 target destination market profiles"}},
            "/api/v1/hs-catalog": {"get": {"summary": "Search 46-entry HS-10 tariff & regulatory knowledge base"}},
            "/api/v1/skus": {"get": {"summary": "List persisted SKUs and latest audit snapshots"}},
            "/api/v1/skus/audit": {"post": {"summary": "Run full HS classification, 8-market economics, live LLM reasoning & compliance audit"}},
            "/api/v1/llm/analyze": {"post": {"summary": "Run live LLM cross-border HS-10 & statutory gap reasoning (CLIProxyAPI / Azure OpenAI + deterministic guard)"}},
            "/api/v1/simulate": {"post": {"summary": "Run instant 8-market landed-cost sensitivity simulation"}},
            "/api/v1/batch/csv": {"post": {"summary": "Batch ingest & audit multi-SKU CSV catalog"}},
            "/api/v1/audits": {"get": {"summary": "List recent persisted compliance audits"}},
            "/api/v1/audits/{audit_id}/dossier": {"get": {"summary": "Download Markdown or JSON Customs Compliance Dossier"}},
            "/api/v1/azure/status": {"get": {"summary": "Inspect 10-service Azure architecture, $1/service gate & OpenTelemetry spans"}},
            "/api/agents/samples": {"get": {"summary": "List 3 curated multi-SKU commercial invoice & BOM presets"}},
            "/api/agents/ingest-bom": {"post": {"summary": "Execute 4-Agent Autonomous Azure BOM & Commercial Invoice Pipeline (CSV/JSON/Text)"}},
            "/api/stress/portfolio": {"get": {"summary": "Inspect flagship 50-SKU supply-chain portfolio & CFO shock presets"}},
            "/api/stress/simulate": {"post": {"summary": "Run 50-SKU (or custom BOM) macro Section 301 + EU CBAM tariff shock & AI origin rescue simulation"}},
            "/api/compliance/export-pdf": {"post": {"summary": "Export multi-page SHA-256 sealed enterprise Customs Compliance Dossier PDF"}},
        },
    }


class LoomPulseAppContext:
    def __init__(
        self,
        db_path: pathlib.Path | None = None,
        artifact_dir: pathlib.Path | None = None,
        static_dir: pathlib.Path | None = None,
    ) -> None:
        base_dir = pathlib.Path(__file__).resolve().parent.parent
        data_dir = base_dir / "data"
        self.db = LoomPulseDatabase(db_path or (data_dir / "loompulse.db"))
        self.azure = AzureServiceHub(artifact_dir or (data_dir / "dossiers"))
        self.static_dir = static_dir or (base_dir.parent / "frontend" / "dist")


def create_server(
    host: str = "127.0.0.1",
    port: int = 8088,
    context: LoomPulseAppContext | None = None,
) -> ThreadingHTTPServer:
    app_ctx = context or LoomPulseAppContext()

    class LoomPulseRequestHandler(BaseHTTPRequestHandler):
        server_version = f"LoomPulseAI/{__version__}"

        def log_message(self, format: str, *args: Any) -> None:
            if os.environ.get("LOOMPULSE_QUIET_LOGS") == "1":
                return
            super().log_message(format, *args)

        def _send_cors_headers(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, Ocp-Apim-Subscription-Key")
            self.send_header("X-Powered-By", "LoomPulse-AI-Azure-Container-Apps")

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(
            self,
            text: str,
            content_type: str = "text/markdown; charset=utf-8",
            status: int = 200,
            download_filename: str | None = None,
        ) -> None:
            body = text.encode("utf-8")
            self._send_binary(body, content_type=content_type, status=status, download_filename=download_filename)

        def _send_binary(
            self,
            body: bytes,
            content_type: str = "application/octet-stream",
            status: int = 200,
            download_filename: str | None = None,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self._send_cors_headers()
            self.send_header("Content-Type", content_type)
            if download_filename:
                self.send_header("Content-Disposition", f'attachment; filename="{download_filename}"')
            if extra_headers:
                for hk, hv in extra_headers.items():
                    self.send_header(hk, hv)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            parsed = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(parsed, dict):
                raise ValueError("JSON request body must be an object")
            return parsed

        def _record_op(self, op: str, t0: float, status: int, service: str, meta: dict[str, Any]) -> None:
            dur = (time.perf_counter() - t0) * 1000.0
            app_ctx.db.record_telemetry(op, dur, status, service, meta)
            app_ctx.azure.emit_telemetry_span(op, dur, status, meta)

        def do_OPTIONS(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.end_headers()

        def do_GET(self) -> None:
            t0 = time.perf_counter()
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/api/v1/health":
                self._send_json(
                    {
                        "status": "ok",
                        "service": "LoomPulse AI Trade & Compliance API",
                        "version": __version__,
                        "hs_catalog_entries": len(HS_CATALOG),
                        "markets_supported": 8,
                        "azure_services_mapped": 10,
                    }
                )
                return

            if path == "/openapi.json":
                self._send_json(build_openapi_spec())
                return

            if path == "/api/v1/markets":
                self._send_json({"markets": get_market_summary()})
                return

            if path == "/api/v1/hs-catalog":
                q = qs.get("q", [""])[0]
                cat = qs.get("category", [""])[0]
                entries = search_hs_catalog(query=q, category=cat, limit=60)
                if q:
                    app_ctx.azure.query_tariff_search_index(q)
                self._record_op("hs_catalog.search", t0, 200, "Azure AI Search", {"query": q, "hits": len(entries)})
                self._send_json({"count": len(entries), "items": entries})
                return

            if path == "/api/v1/skus":
                items = app_ctx.db.list_latest_skus(limit=40)
                self._send_json({"count": len(items), "skus": items})
                return

            if path == "/api/v1/audits":
                audits = app_ctx.db.list_audits(limit=30)
                batches = app_ctx.db.list_batch_jobs(limit=10)
                self._send_json({"audits": audits, "batch_jobs": batches})
                return

            if path.startswith("/api/v1/audits/") and path.endswith("/dossier"):
                parts = path.split("/")
                audit_id = parts[4] if len(parts) >= 6 else ""
                record = app_ctx.db.get_audit(audit_id)
                if record is None:
                    self._send_json({"error": f"Audit {audit_id} not found"}, status=404)
                    return
                fmt = qs.get("format", ["markdown"])[0].lower()
                sku_safe = record["audit_result"]["sku_code"].replace("/", "_")
                if fmt == "json":
                    content = json.dumps(record["audit_result"], indent=2, ensure_ascii=False)
                    blob_meta = app_ctx.azure.archive_dossier_blob(
                        f"{audit_id}_{sku_safe}_dossier.json", content, "application/json"
                    )
                    self._record_op(
                        "dossier.export_json",
                        t0,
                        200,
                        "Azure Blob Storage",
                        {"audit_id": audit_id, "provider": blob_meta["provider"]},
                    )
                    self._send_text(
                        content,
                        content_type="application/json; charset=utf-8",
                        download_filename=f"LoomPulse_{sku_safe}_{audit_id}.json",
                    )
                    return

                md = render_compliance_dossier_markdown(record["audit_result"])
                blob_meta = app_ctx.azure.archive_dossier_blob(
                    f"{audit_id}_{sku_safe}_dossier.md", md, "text/markdown"
                )
                self._record_op(
                    "dossier.export_markdown",
                    t0,
                    200,
                    "Azure Blob Storage",
                    {"audit_id": audit_id, "provider": blob_meta["provider"]},
                )
                self._send_text(
                    md,
                    content_type="text/markdown; charset=utf-8",
                    download_filename=f"LoomPulse_{sku_safe}_{audit_id}.md",
                )
                return

            if path == "/api/v1/azure/status":
                telemetry = app_ctx.db.get_telemetry_summary()
                status_payload = app_ctx.azure.get_services_status(telemetry)
                self._send_json(status_payload)
                return

            if path in {"/api/agents/samples", "/api/v1/agents/samples"}:
                self._send_json({"samples": list_sample_invoices()})
                return

            if path in {"/api/stress/portfolio", "/api/v1/stress/portfolio"}:
                self._send_json(list_portfolio_summary())
                return

            # Static SPA fallback when running single-container deployment
            if app_ctx.static_dir.exists():
                rel = path.lstrip("/") or "index.html"
                candidate = (app_ctx.static_dir / rel).resolve()
                if not str(candidate).startswith(str(app_ctx.static_dir.resolve())) or not candidate.is_file():
                    candidate = app_ctx.static_dir / "index.html"
                if candidate.is_file():
                    mime, _ = mimetypes.guess_type(str(candidate))
                    raw = candidate.read_bytes()
                    self.send_response(200)
                    self._send_cors_headers()
                    self.send_header("Content-Type", mime or "application/octet-stream")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return

            self._send_json({"error": f"Route not found: {path}"}, status=404)

        def do_POST(self) -> None:
            t0 = time.perf_counter()
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")

            if path in {"/api/agents/ingest-bom", "/api/v1/agents/ingest-bom"}:
                try:
                    raw_len = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    raw_len = 0
                if raw_len > MAX_PAYLOAD_BYTES * 2:
                    # Drain up to 4 MB in 64 KB chunks so HTTP/1.1 clients read the 422 JSON cleanly (no TCP RST)
                    remaining = min(raw_len, 4 * 1024 * 1024)
                    while remaining > 0:
                        chunk = self.rfile.read(min(remaining, 65536))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                    self._send_json(
                        {
                            "error": f"Request payload exceeds maximum allowed size ({MAX_PAYLOAD_BYTES // 1024} KB).",
                            "code": "PAYLOAD_TOO_LARGE",
                        },
                        status=422,
                    )
                    return

                ctype = (self.headers.get("Content-Type") or "").lower()
                raw_bytes = self.rfile.read(raw_len) if raw_len > 0 else b""
                raw_text = raw_bytes.decode("utf-8", errors="replace")

                if "application/json" in ctype or (not ctype and raw_text.lstrip().startswith("{")):
                    try:
                        parsed_body = json.loads(raw_text) if raw_text.strip() else {}
                    except json.JSONDecodeError as exc:
                        self._send_json(
                            {"error": f"Malformed JSON request body: {exc.msg}", "code": "MALFORMED_JSON"},
                            status=400,
                        )
                        return
                    if not isinstance(parsed_body, dict):
                        self._send_json(
                            {"error": "JSON request body must be an object with 'content' or 'sample_id'.", "code": "INVALID_BODY"},
                            status=400,
                        )
                        return
                    sample_id = str(parsed_body.get("sample_id") or "").strip()
                    if sample_id and not parsed_body.get("content"):
                        preset = SAMPLE_INVOICES_BY_ID.get(sample_id)
                        if preset is None:
                            self._send_json(
                                {"error": f"Unknown sample_id: {sample_id}", "code": "UNKNOWN_SAMPLE"},
                                status=400,
                            )
                            return
                        doc_content = preset.content
                        doc_filename = preset.filename
                        doc_format = preset.format
                        target_market = str(parsed_body.get("target_market") or preset.target_market)
                    else:
                        doc_content = parsed_body.get("content", "")
                        if not isinstance(doc_content, str):
                            doc_content = json.dumps(doc_content)
                        doc_filename = str(parsed_body.get("filename") or "uploaded_invoice.csv")
                        doc_format = str(parsed_body.get("format") or "auto")
                        target_market = str(parsed_body.get("target_market") or "")
                    use_llm = bool(parsed_body.get("use_llm", False))
                else:
                    doc_content = raw_text
                    doc_filename = str(self.headers.get("X-Filename") or "uploaded_invoice.txt")
                    doc_format = "csv" if "text/csv" in ctype else "auto"
                    target_market = str(self.headers.get("X-Target-Market") or "")
                    use_llm = False

                try:
                    pipeline_result = run_multi_agent_bom_pipeline(
                        content=doc_content,
                        filename=doc_filename,
                        doc_format=doc_format,
                        default_target_market=target_market,
                        use_llm=use_llm,
                    )
                    self._record_op(
                        "agents.ingest_bom_4agent",
                        t0,
                        200,
                        "Azure AI Foundry / Multi-Agent Orchestrator",
                        {
                            "filename": doc_filename,
                            "format": pipeline_result["detected_format"],
                            "skus": pipeline_result["summary"]["total_skus"],
                            "savings_usd": pipeline_result["summary"]["totalSavingsUsd"],
                            "sha256": pipeline_result["audit_fingerprint_sha256"][:16],
                        },
                    )
                    self._send_json(pipeline_result, status=200)
                except PipelineValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                return

            try:
                body = self._read_json_body()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": f"Invalid JSON payload: {exc}"}, status=400)
                return

            if path in {"/api/stress/simulate", "/api/v1/stress/simulate"}:
                try:
                    custom_items = body.get("custom_items")
                    if custom_items is not None and not isinstance(custom_items, list):
                        raise StressTestValidationError("custom_items must be an array of SKU objects.", status_code=422)
                    stress_res = run_tariff_stress_simulation(
                        us_section301_shock_pct=body.get("us_section301_shock_pct", 35.0),
                        eu_cbam_eur_per_ton=body.get("eu_cbam_eur_per_ton", 85.0),
                        nearshore_logistics_premium_pct=body.get("nearshore_logistics_premium_pct", 10.0),
                        target_margin_floor_pct=body.get("target_margin_floor_pct", 20.0),
                        custom_items=custom_items,
                        portfolio_label=str(body.get("portfolio_label") or "50-SKU Flagship Cross-Border Portfolio"),
                    )
                    self._record_op(
                        "stress.simulate_portfolio",
                        t0,
                        200,
                        "Azure Container Apps Tariff Stress Engine",
                        {
                            "skus": stress_res["summary"]["total_skus"],
                            "shock_pct": stress_res["params"]["us_section301_shock_pct"],
                            "rescued_usd": stress_res["summary"]["rescued_margin_usd"],
                        },
                    )
                    self._send_json(stress_res, status=200)
                except StressTestValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                return

            if path in {"/api/compliance/export-pdf", "/api/v1/compliance/export-pdf"}:
                report_type = str(body.get("report_type") or "").strip().lower()
                if not report_type:
                    if body.get("stress_result") or "us_section301_shock_pct" in body:
                        report_type = "tariff_stress"
                    else:
                        report_type = "agent_pipeline"

                if report_type == "agent_pipeline":
                    try:
                        pipe_res = body.get("pipeline_result")
                        if pipe_res is not None:
                            if (
                                not isinstance(pipe_res, dict)
                                or not isinstance(pipe_res.get("summary"), dict)
                                or not isinstance(pipe_res.get("lines"), list)
                                or not str(pipe_res.get("audit_fingerprint_sha256") or "").strip()
                            ):
                                raise ValueError("Invalid pipeline_result structure; expected dict with summary, lines, and audit_fingerprint_sha256.")
                            resolved_pipe = pipe_res
                        else:
                            sample_id = str(body.get("sample_id") or "").strip()
                            if sample_id and not body.get("content"):
                                preset = SAMPLE_INVOICES_BY_ID.get(sample_id)
                                if preset is None:
                                    self._send_json({"error": f"Unknown sample_id: {sample_id}", "code": "UNKNOWN_SAMPLE"}, status=400)
                                    return
                                resolved_pipe = run_multi_agent_bom_pipeline(
                                    content=preset.content,
                                    filename=preset.filename,
                                    doc_format=preset.format,
                                    default_target_market=str(body.get("target_market") or preset.target_market),
                                )
                            else:
                                resolved_pipe = run_multi_agent_bom_pipeline(
                                    content=str(body.get("content") or ""),
                                    filename=str(body.get("filename") or "commercial_invoice.csv"),
                                    doc_format=str(body.get("format") or "auto"),
                                    default_target_market=str(body.get("target_market") or ""),
                                )
                        pdf_bytes = generate_agent_pipeline_pdf(resolved_pipe)
                        sha_hex = str(resolved_pipe["audit_fingerprint_sha256"])
                        self._record_op(
                            "compliance.export_pdf_agent",
                            t0,
                            200,
                            "Azure Blob Storage / Compliance PDF",
                            {"bytes": len(pdf_bytes), "sha256": sha_hex[:16]},
                        )
                        self._send_binary(
                            pdf_bytes,
                            content_type="application/pdf",
                            status=200,
                            download_filename=f"LoomPulse_Compliance_Dossier_{sha_hex[:12]}.pdf",
                            extra_headers={
                                "X-Audit-SHA256": sha_hex,
                                "Access-Control-Expose-Headers": "X-Audit-SHA256, Content-Disposition",
                            },
                        )
                    except (PipelineValidationError, KeyError, TypeError, ValueError, AttributeError) as exc:
                        status_code = exc.status_code if isinstance(exc, PipelineValidationError) else 422
                        code_str = exc.code if isinstance(exc, PipelineValidationError) else "INVALID_REPORT_PAYLOAD"
                        self._send_json({"error": str(exc), "code": code_str}, status=status_code)
                    return

                if report_type == "tariff_stress":
                    try:
                        st_res = body.get("stress_result")
                        if st_res is not None:
                            if (
                                not isinstance(st_res, dict)
                                or not isinstance(st_res.get("summary"), dict)
                                or not isinstance(st_res.get("params"), dict)
                                or not str(st_res.get("stress_fingerprint_sha256") or "").strip()
                            ):
                                raise ValueError("Invalid stress_result structure; expected dict with summary, params, and stress_fingerprint_sha256.")
                            resolved_st = st_res
                        else:
                            resolved_st = run_tariff_stress_simulation(
                                us_section301_shock_pct=body.get("us_section301_shock_pct", 35.0),
                                eu_cbam_eur_per_ton=body.get("eu_cbam_eur_per_ton", 85.0),
                                nearshore_logistics_premium_pct=body.get("nearshore_logistics_premium_pct", 10.0),
                                target_margin_floor_pct=body.get("target_margin_floor_pct", 20.0),
                                custom_items=body.get("custom_items"),
                                portfolio_label=str(body.get("portfolio_label") or "50-SKU Flagship Cross-Border Portfolio"),
                            )
                        pdf_bytes = generate_tariff_stress_pdf(resolved_st)
                        sha_hex = str(resolved_st["stress_fingerprint_sha256"])
                        self._record_op(
                            "compliance.export_pdf_stress",
                            t0,
                            200,
                            "Azure Blob Storage / Compliance PDF",
                            {"bytes": len(pdf_bytes), "sha256": sha_hex[:16]},
                        )
                        self._send_binary(
                            pdf_bytes,
                            content_type="application/pdf",
                            status=200,
                            download_filename=f"LoomPulse_Tariff_Stress_Dossier_{sha_hex[:12]}.pdf",
                            extra_headers={
                                "X-Audit-SHA256": sha_hex,
                                "Access-Control-Expose-Headers": "X-Audit-SHA256, Content-Disposition",
                            },
                        )
                    except (StressTestValidationError, KeyError, TypeError, ValueError, AttributeError) as exc:
                        status_code = exc.status_code if isinstance(exc, StressTestValidationError) else 422
                        code_str = exc.code if isinstance(exc, StressTestValidationError) else "INVALID_REPORT_PAYLOAD"
                        self._send_json({"error": str(exc), "code": code_str}, status=status_code)
                    return

                self._send_json(
                    {"error": f"Unsupported report_type: {report_type!r}. Use 'agent_pipeline' or 'tariff_stress'.", "code": "INVALID_REPORT_TYPE"},
                    status=400,
                )
                return

            if path == "/api/v1/simulate":
                try:
                    hs_code = str(body.get("hs_code") or "").strip()
                    if not hs_code:
                        cls = classify_hs_code(
                            product_name=str(body.get("product_name") or "Smart Product"),
                            description=str(body.get("description") or ""),
                            materials=str(body.get("materials") or ""),
                        )
                        hs_code = cls["hs_code"]
                    spec = LandedCostInput(
                        sku_code=str(body.get("sku_code") or "SIM-SKU"),
                        product_name=str(body.get("product_name") or "Simulated SKU"),
                        hs_code=hs_code,
                        fob_usd=float(body.get("fob_usd", 16.0)),
                        retail_price_usd=float(body.get("retail_price_usd", 75.0)),
                        weight_kg=float(body.get("weight_kg", 0.5)),
                        volume_cbm=float(body.get("volume_cbm", 0.004)),
                        shipping_mode=str(body.get("shipping_mode", "ocean")),
                        origin_country=str(body.get("origin_country", "CN")),
                        tariff_shock_pct=float(body.get("tariff_shock_pct", 0.0)),
                        freight_multiplier=float(body.get("freight_multiplier", 1.0)),
                        marketing_cac_usd=float(body.get("marketing_cac_usd", 8.0)),
                        annual_units=int(body.get("annual_units", 10000)),
                    )
                    sim = simulate_all_markets(spec)
                    self._record_op(
                        "tariff.simulate_8_markets",
                        t0,
                        200,
                        "Azure Container Apps",
                        {"hs_code": hs_code, "origin": spec.origin_country, "shock_pct": spec.tariff_shock_pct},
                    )
                    self._send_json(sim)
                except (ValueError, KeyError) as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            if path == "/api/v1/llm/analyze":
                product_name = str(body.get("product_name") or "").strip()
                if not product_name:
                    self._send_json({"error": "product_name is required"}, status=400)
                    return
                description = str(body.get("description") or "").strip()
                materials = str(body.get("materials") or "").strip()
                origin_country = str(body.get("origin_country") or "CN").strip().upper()
                cls = classify_hs_code(
                    product_name=product_name,
                    description=description,
                    materials=materials,
                    preferred_hs_code=str(body.get("hs_code") or "").strip(),
                )
                reasoning = app_ctx.azure.enrich_classification_with_openai(
                    product_name=product_name,
                    description=description,
                    baseline_hs=cls["hs_code"],
                    baseline_title=cls["title"],
                    materials=materials,
                    origin_country=origin_country,
                )
                self._record_op(
                    "llm.crossborder_compliance_reasoning",
                    t0,
                    200,
                    "Azure AI Foundry / Azure OpenAI",
                    {"model": reasoning.get("model", ""), "provider": reasoning.get("provider", "")},
                )
                self._send_json({"classification": cls, "reasoning": reasoning})
                return

            if path == "/api/v1/skus/audit":
                try:
                    audit_result = run_full_sku_audit(body)
                    ai_note = app_ctx.azure.enrich_classification_with_openai(
                        product_name=audit_result["product_name"],
                        description=audit_result["description"],
                        baseline_hs=audit_result["classification"]["hs_code"],
                        baseline_title=audit_result["classification"]["title"],
                        materials=audit_result["materials"],
                        origin_country=audit_result["origin_country"],
                    )
                    audit_result["ai_reasoning"] = ai_note
                    audit_id = app_ctx.db.save_audit(body, audit_result)
                    cosmos_sync = app_ctx.azure.replicate_audit_to_cosmos(audit_id, audit_result)
                    audit_result["audit_id"] = audit_id
                    audit_result["persistence"] = {
                        "sqlite_audit_id": audit_id,
                        "cosmos_sync": cosmos_sync,
                    }
                    self._record_op(
                        "sku.full_compliance_audit",
                        t0,
                        200,
                        "Azure AI Foundry / Azure OpenAI",
                        {
                            "audit_id": audit_id,
                            "sku_code": audit_result["sku_code"],
                            "hs_code": audit_result["classification"]["hs_code"],
                            "blocks": audit_result["compliance"]["summary"]["total_block"],
                        },
                    )
                    self._send_json(audit_result, status=201)
                except (ValueError, KeyError) as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            if path == "/api/v1/batch/csv":
                csv_text = str(body.get("csv_text") or "").strip()
                filename = str(body.get("filename") or "merchant_catalog.csv").strip()
                if not csv_text:
                    self._send_json({"error": "csv_text is required"}, status=400)
                    return

                reader = csv.DictReader(io.StringIO(csv_text))
                results: list[dict[str, Any]] = []
                blocked_skus = 0
                for idx, row in enumerate(reader, start=1):
                    prod_name = (row.get("product_name") or "").strip()
                    if not prod_name:
                        continue
                    sku_payload = {
                        "sku_code": (row.get("sku_code") or f"CSV-{idx:03d}").strip(),
                        "product_name": prod_name,
                        "description": (row.get("description") or "").strip(),
                        "materials": (row.get("materials") or "").strip(),
                        "hs_code": (row.get("hs_code") or "").strip(),
                        "fob_usd": float(row.get("fob_usd") or 14.0),
                        "retail_price_usd": float(row.get("retail_price_usd") or 65.0),
                        "weight_kg": float(row.get("weight_kg") or 0.5),
                        "volume_cbm": float(row.get("volume_cbm") or 0.004),
                        "shipping_mode": (row.get("shipping_mode") or "ocean").strip(),
                        "origin_country": (row.get("origin_country") or "CN").strip().upper(),
                        "marketing_cac_usd": float(row.get("marketing_cac_usd") or 7.0),
                        "annual_units": int(float(row.get("annual_units") or 5000)),
                        "certifications_held": [
                            c.strip() for c in (row.get("certifications_held") or "").split("|") if c.strip()
                        ],
                        "label_languages_ready": [
                            lg.strip() for lg in (row.get("label_languages_ready") or "English").split("|") if lg.strip()
                        ],
                        "has_local_responsible_person": str(row.get("has_local_responsible_person") or "").lower()
                        in {"true", "1", "yes"},
                    }
                    audited = run_full_sku_audit(sku_payload)
                    audit_id = app_ctx.db.save_audit(sku_payload, audited)
                    if audited["compliance"]["summary"]["total_block"] > 0:
                        blocked_skus += 1
                    results.append(
                        {
                            "audit_id": audit_id,
                            "sku_code": audited["sku_code"],
                            "product_name": audited["product_name"],
                            "hs_code": audited["classification"]["hs_code"],
                            "confidence": audited["classification"]["confidence"],
                            "best_market": audited["economics"]["summary"]["best_market"],
                            "best_margin_pct": audited["economics"]["summary"]["best_net_margin_pct"],
                            "worst_market": audited["economics"]["summary"]["worst_market"],
                            "worst_margin_pct": audited["economics"]["summary"]["worst_net_margin_pct"],
                            "avg_readiness_score": audited["compliance"]["summary"]["average_readiness_score"],
                            "total_blocks": audited["compliance"]["summary"]["total_block"],
                        }
                    )

                if not results:
                    self._send_json({"error": "No valid SKU rows found in CSV"}, status=400)
                    return

                job_id = f"BATCH-{uuid.uuid4().hex[:8].upper()}"
                avg_margin = round(sum(r["best_margin_pct"] for r in results) / len(results), 2)
                avg_ready = round(sum(r["avg_readiness_score"] for r in results) / len(results), 1)
                queue_receipt = app_ctx.azure.enqueue_batch_audit_event(job_id, len(results))
                summary = {
                    "job_id": job_id,
                    "filename": filename,
                    "total_skus": len(results),
                    "blocked_skus": blocked_skus,
                    "avg_best_margin_pct": avg_margin,
                    "avg_readiness_score": avg_ready,
                    "queue_receipt": queue_receipt,
                    "rows": results,
                }
                app_ctx.db.save_batch_job(
                    job_id=job_id,
                    filename=filename,
                    total_skus=len(results),
                    blocked_skus=blocked_skus,
                    avg_margin_pct=avg_margin,
                    avg_readiness_score=avg_ready,
                    queue_provider=queue_receipt["provider"],
                    summary=summary,
                )
                self._record_op(
                    "batch.csv_catalog_audit",
                    t0,
                    201,
                    "Azure Service Bus",
                    {"job_id": job_id, "sku_count": len(results), "blocked_skus": blocked_skus},
                )
                self._send_json(summary, status=201)
                return

            self._send_json({"error": f"Route not found: {path}"}, status=404)

    return ThreadingHTTPServer((host, port), LoomPulseRequestHandler)


def main() -> None:
    host = os.environ.get("LOOMPULSE_HOST", "127.0.0.1")
    port = int(os.environ.get("LOOMPULSE_PORT", "8088"))
    server = create_server(host=host, port=port)
    print(f"[LoomPulse AI] Live API listening on http://{host}:{port} (HS entries={len(HS_CATALOG)}, Azure services=10)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
