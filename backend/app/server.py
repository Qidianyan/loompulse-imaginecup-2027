"""LoomPulse AI — Production REST API Server (Python 3 ThreadingHTTPServer + SQLite + Azure Adapters).

Provides:
  - Full JSON REST API under /api/v1/* and /api/*
  - OpenAPI 3.1 schema at /openapi.json
  - Strict payload boundary validation (MAX_PAYLOAD_BYTES, non-finite NaN/Inf rejection, zero HTTP 500s)
  - Real-time 8-market landed-cost simulation with USMCA/EVFTA RVC rules
  - 4-Agent Autonomous BOM pipeline, 50-SKU tariff stress tester, and multi-page SHA-256 PDF export
  - Honest Azure integration & Local Deterministic Mode telemetry reporting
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
from .azure_adapters import HONEST_LOCAL_MODE, AzureServiceHub
from .compliance_engine import (
    classify_hs_code,
    render_compliance_dossier_markdown,
    run_full_sku_audit,
)
from .compliance_pdf import generate_agent_pipeline_pdf, generate_tariff_stress_pdf
from .database import LoomPulseDatabase
from .hs_knowledge import HS_BY_CODE, HS_CATALOG, get_market_summary, search_hs_catalog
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
from .validation import (
    InputValidationError,
    parse_bool_field,
    parse_finite_float,
    parse_positive_int,
    parse_str_field,
)

MAX_BATCH_CSV_ROWS = 500


def _reject_nonfinite_json_constant(token: str) -> Any:
    raise InputValidationError(
        f"Invalid non-standard JSON numeric token '{token}'. Only finite RFC 8259 numbers are allowed.",
        status_code=400,
        code="NONFINITE_JSON",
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
            "/api/v1/hs-catalog": {"get": {"summary": "Search 46-entry HS-10 tariff & regulatory knowledge base (with Azure AI Search when live)"}},
            "/api/v1/skus": {"get": {"summary": "List persisted SKUs and latest audit snapshots"}},
            "/api/v1/skus/audit": {"post": {"summary": "Run full HS classification, 8-market economics, live LLM reasoning & compliance audit"}},
            "/api/v1/llm/analyze": {"post": {"summary": "Run live LLM cross-border HS-10 & statutory gap reasoning (Azure AI Foundry / Azure OpenAI + deterministic WCO GRI guard)"}},
            "/api/v1/simulate": {"post": {"summary": "Run instant 8-market landed-cost & USMCA/EVFTA RVC sensitivity simulation"}},
            "/api/v1/batch/csv": {"post": {"summary": "Batch ingest & audit multi-SKU CSV catalog"}},
            "/api/v1/audits": {"get": {"summary": "List recent persisted compliance audits"}},
            "/api/v1/audits/{audit_id}/dossier": {"get": {"summary": "Download Markdown or JSON Customs Compliance Dossier"}},
            "/api/v1/azure/status": {"get": {"summary": "Inspect 10-service Azure architecture, $1/service gate & OpenTelemetry spans"}},
            "/api/agents/samples": {"get": {"summary": "List 3 curated multi-SKU commercial invoice & BOM presets"}},
            "/api/agents/ingest-bom": {"post": {"summary": "Execute 4-Agent Autonomous Azure BOM & Commercial Invoice Pipeline (CSV/JSON/Text)"}},
            "/api/stress/portfolio": {"get": {"summary": "Inspect flagship 50-SKU supply-chain portfolio & CFO shock presets"}},
            "/api/stress/simulate": {"post": {"summary": "Run 50-SKU (or custom BOM) macro Section 301 + EU CBAM tariff shock & AI origin rescue simulation"}},
            "/api/compliance/export-pdf": {"post": {"summary": "Export multi-page SHA-256 sealed enterprise Customs Compliance Dossier PDF + Blob/Cosmos archive"}},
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
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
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

        def _drain_bounded_body(self, total_length: int) -> None:
            remaining = min(max(0, total_length), 4 * 1024 * 1024)
            while remaining > 0:
                chunk = self.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)

        def _read_content_length(self) -> int:
            raw_hdr = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_hdr)
            except ValueError as exc:
                raise InputValidationError(
                    f"Invalid Content-Length header: {raw_hdr!r}.",
                    status_code=400,
                    code="INVALID_CONTENT_LENGTH",
                ) from exc
            if length < 0:
                raise InputValidationError(
                    "Content-Length cannot be negative.",
                    status_code=400,
                    code="INVALID_CONTENT_LENGTH",
                )
            return length

        def _read_json_body(self) -> dict[str, Any]:
            length = self._read_content_length()
            if length > MAX_PAYLOAD_BYTES:
                self._drain_bounded_body(length)
                raise InputValidationError(
                    f"Request payload exceeds maximum allowed size of {MAX_PAYLOAD_BYTES // 1024} KB.",
                    status_code=422,
                    code="PAYLOAD_TOO_LARGE",
                )
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                decoded = raw.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise InputValidationError(
                    "Request body must be valid UTF-8.",
                    status_code=400,
                    code="INVALID_UTF8",
                ) from exc
            try:
                parsed = json.loads(decoded or "{}", parse_constant=_reject_nonfinite_json_constant)
            except json.JSONDecodeError as exc:
                raise InputValidationError(
                    f"Malformed JSON request body: {exc.msg}.",
                    status_code=400,
                    code="MALFORMED_JSON",
                ) from exc
            if not isinstance(parsed, dict):
                raise InputValidationError(
                    "JSON request body must be an object.",
                    status_code=400,
                    code="INVALID_BODY",
                )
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
            try:
                self._handle_get()
            except InputValidationError as exc:
                self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
            except Exception as exc:
                self._send_json({"error": f"Request handling guard: {exc}", "code": "SAFE_REQUEST_GUARD"}, status=400)

        def _handle_get(self) -> None:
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
                search_meta: dict[str, Any] = {
                    "provider": "local-deterministic-hs-index",
                    "mode": HONEST_LOCAL_MODE,
                    "hits": 0,
                    "results": [],
                }
                if q:
                    search_meta = app_ctx.azure.query_tariff_search_index(q)
                    if search_meta.get("provider") == "azure-ai-search-live" and search_meta.get("results"):
                        local_by_hs = {item["hs_code"]: item for item in entries}
                        prioritized: list[dict[str, Any]] = []
                        seen_hs: set[str] = set()
                        for hit in search_meta["results"]:
                            code = str(hit.get("hs_code") or "")
                            if not code or code in seen_hs:
                                continue
                            seen_hs.add(code)
                            if code in local_by_hs:
                                enriched = dict(local_by_hs[code])
                                enriched["search_score"] = hit.get("score", 0.0)
                                prioritized.append(enriched)
                            elif code in HS_BY_CODE:
                                rec = HS_BY_CODE[code]
                                prioritized.append(
                                    {
                                        "hs_code": rec.hs_code,
                                        "chapter": rec.chapter,
                                        "category": rec.category,
                                        "title": rec.title,
                                        "tariff_citation": rec.tariff_citation,
                                        "us_mfn_pct": round(rec.mfn_rates["US"] * 100, 2),
                                        "us_addl_pct": round(rec.additional_rates["US"] * 100, 2),
                                        "eu_mfn_pct": round(rec.mfn_rates["EU-DE"] * 100, 2),
                                        "search_score": hit.get("score", 0.0),
                                    }
                                )
                        for item in entries:
                            if item["hs_code"] not in seen_hs:
                                prioritized.append(item)
                        entries = prioritized[:60]

                service_label = app_ctx.azure.describe_service_target(
                    "azure_ai_search",
                    "Azure AI Search (Live)",
                    "Azure AI Search",
                )
                self._record_op(
                    "hs_catalog.search",
                    t0,
                    200,
                    service_label,
                    {"query": q, "hits": len(entries), "search_provider": search_meta["provider"]},
                )
                self._send_json(
                    {
                        "count": len(entries),
                        "search_provider": search_meta["provider"],
                        "search_mode": search_meta["mode"],
                        "search_hits": search_meta.get("hits", 0),
                        "items": entries,
                    }
                )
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
                blob_label = app_ctx.azure.describe_service_target(
                    "azure_blob_storage",
                    "Azure Blob Storage (Live)",
                    "Azure Blob Storage",
                )
                if fmt == "json":
                    content = json.dumps(record["audit_result"], indent=2, ensure_ascii=False, allow_nan=False)
                    blob_meta = app_ctx.azure.archive_dossier_blob(
                        f"{audit_id}_{sku_safe}_dossier.json", content, "application/json"
                    )
                    self._record_op(
                        "dossier.export_json",
                        t0,
                        200,
                        blob_label,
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
                    blob_label,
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
            try:
                self._handle_post()
            except InputValidationError as exc:
                self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
            except Exception as exc:
                self._send_json({"error": f"Request handling guard: {exc}", "code": "SAFE_REQUEST_GUARD"}, status=400)

        def _handle_post(self) -> None:
            t0 = time.perf_counter()
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/")

            if path in {"/api/agents/ingest-bom", "/api/v1/agents/ingest-bom"}:
                raw_len = self._read_content_length()
                if raw_len > MAX_PAYLOAD_BYTES * 2:
                    self._drain_bounded_body(raw_len)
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
                        parsed_body = (
                            json.loads(raw_text, parse_constant=_reject_nonfinite_json_constant)
                            if raw_text.strip()
                            else {}
                        )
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
                    sample_id = parse_str_field(parsed_body, "sample_id", default="", max_len=120)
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
                        target_market = parse_str_field(
                            parsed_body, "target_market", default=preset.target_market, max_len=16
                        ) or preset.target_market
                    else:
                        doc_content = parsed_body.get("content", "")
                        if doc_content is None:
                            doc_content = ""
                        elif not isinstance(doc_content, str):
                            doc_content = json.dumps(doc_content, allow_nan=False)
                        doc_filename = parse_str_field(
                            parsed_body, "filename", default="uploaded_invoice.csv", max_len=240
                        ) or "uploaded_invoice.csv"
                        doc_format = parse_str_field(parsed_body, "format", default="auto", max_len=24) or "auto"
                        target_market = parse_str_field(parsed_body, "target_market", default="", max_len=16)
                    use_llm = parse_bool_field(parsed_body, "use_llm", default=False)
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
                        azure_hub=app_ctx.azure,
                    )
                    self._record_op(
                        "agents.ingest_bom_4agent",
                        t0,
                        200,
                        pipeline_result["runtime_mode"],
                        {
                            "filename": doc_filename,
                            "format": pipeline_result["detected_format"],
                            "skus": pipeline_result["summary"]["total_skus"],
                            "savings_usd": pipeline_result["summary"]["totalSavingsUsd"],
                            "sha256": pipeline_result["audit_fingerprint_sha256"][:16],
                        },
                    )
                    self._send_json(pipeline_result, status=200)
                except (PipelineValidationError, InputValidationError) as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                return

            body = self._read_json_body()

            if path in {"/api/stress/simulate", "/api/v1/stress/simulate"}:
                try:
                    custom_items = body.get("custom_items")
                    if "custom_items" in body and not isinstance(custom_items, list):
                        raise StressTestValidationError("custom_items must be an array of SKU objects.", status_code=422)
                    portfolio_label = (
                        parse_str_field(
                            body,
                            "portfolio_label",
                            default="50-SKU Flagship Cross-Border Portfolio",
                            max_len=240,
                        )
                        or "50-SKU Flagship Cross-Border Portfolio"
                    )
                    stress_res = run_tariff_stress_simulation(
                        us_section301_shock_pct=body.get("us_section301_shock_pct", 35.0),
                        eu_cbam_eur_per_ton=body.get("eu_cbam_eur_per_ton", 85.0),
                        nearshore_logistics_premium_pct=body.get("nearshore_logistics_premium_pct", 10.0),
                        target_margin_floor_pct=body.get("target_margin_floor_pct", 20.0),
                        custom_items=custom_items,
                        portfolio_label=portfolio_label,
                    )
                    service_label = app_ctx.azure.describe_service_target(
                        "azure_container_apps",
                        "Azure Container Apps Tariff Stress Engine",
                        "Azure Container Apps",
                    )
                    self._record_op(
                        "stress.simulate_portfolio",
                        t0,
                        200,
                        service_label,
                        {
                            "skus": stress_res["summary"]["total_skus"],
                            "shock_pct": stress_res["params"]["us_section301_shock_pct"],
                            "rescued_usd": stress_res["summary"]["rescued_margin_usd"],
                        },
                    )
                    self._send_json(stress_res, status=200)
                except (StressTestValidationError, InputValidationError) as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                except (ValueError, TypeError, KeyError) as exc:
                    self._send_json({"error": str(exc), "code": "INVALID_STRESS_PAYLOAD"}, status=422)
                return

            if path in {"/api/compliance/export-pdf", "/api/v1/compliance/export-pdf"}:
                raw_type = parse_str_field(body, "report_type", default="", max_len=64).lower()
                if not raw_type:
                    raw_type = (
                        "tariff_stress"
                        if (body.get("stress_result") or "us_section301_shock_pct" in body)
                        else "agent_pipeline"
                    )

                if raw_type == "agent_pipeline":
                    try:
                        pipe_res = body.get("pipeline_result")
                        if pipe_res is not None:
                            if (
                                not isinstance(pipe_res, dict)
                                or not isinstance(pipe_res.get("summary"), dict)
                                or not isinstance(pipe_res.get("lines"), list)
                                or not str(pipe_res.get("audit_fingerprint_sha256") or "").strip()
                            ):
                                raise ValueError(
                                    "Invalid pipeline_result structure; expected dict with summary, lines, and audit_fingerprint_sha256."
                                )
                            resolved_pipe = pipe_res
                        else:
                            sample_id = parse_str_field(body, "sample_id", default="", max_len=120)
                            if sample_id and not body.get("content"):
                                preset = SAMPLE_INVOICES_BY_ID.get(sample_id)
                                if preset is None:
                                    self._send_json({"error": f"Unknown sample_id: {sample_id}", "code": "UNKNOWN_SAMPLE"}, status=400)
                                    return
                                resolved_pipe = run_multi_agent_bom_pipeline(
                                    content=preset.content,
                                    filename=preset.filename,
                                    doc_format=preset.format,
                                    default_target_market=parse_str_field(
                                        body, "target_market", default=preset.target_market, max_len=16
                                    )
                                    or preset.target_market,
                                    azure_hub=app_ctx.azure,
                                )
                            else:
                                resolved_pipe = run_multi_agent_bom_pipeline(
                                    content=parse_str_field(body, "content", default="", max_len=MAX_PAYLOAD_BYTES),
                                    filename=parse_str_field(
                                        body, "filename", default="commercial_invoice.csv", max_len=240
                                    )
                                    or "commercial_invoice.csv",
                                    doc_format=parse_str_field(body, "format", default="auto", max_len=24) or "auto",
                                    default_target_market=parse_str_field(body, "target_market", default="", max_len=16),
                                    azure_hub=app_ctx.azure,
                                )
                        pdf_bytes = generate_agent_pipeline_pdf(resolved_pipe)
                        sha_hex = str(resolved_pipe["audit_fingerprint_sha256"])
                        download_name = f"LoomPulse_Compliance_Dossier_{sha_hex[:12]}.pdf"
                        kv_sig = app_ctx.azure.attest_dossier_signature(sha_hex)
                        blob_meta = app_ctx.azure.archive_dossier_blob(download_name, pdf_bytes, "application/pdf")
                        cosmos_meta = app_ctx.azure.replicate_audit_to_cosmos(
                            f"PDF-{sha_hex[:12]}",
                            {
                                "sku_code": resolved_pipe["lines"][0]["sku_code"] if resolved_pipe.get("lines") else "BOM-PDF",
                                "report_type": "agent_pipeline",
                                "sha256": sha_hex,
                                "blob_uri": blob_meta["uri"],
                                "key_vault_mode": kv_sig["mode"],
                            },
                        )
                        op_service = app_ctx.azure.describe_service_target(
                            "azure_blob_storage",
                            "Azure Blob Storage + Cosmos DB (Live)",
                            "Azure Blob Storage / Key Vault / Cosmos DB",
                        )
                        self._record_op(
                            "compliance.export_pdf_agent",
                            t0,
                            200,
                            op_service,
                            {
                                "bytes": len(pdf_bytes),
                                "sha256": sha_hex[:16],
                                "blob_provider": blob_meta["provider"],
                                "cosmos_provider": cosmos_meta["provider"],
                                "kv_provider": kv_sig["provider"],
                            },
                        )
                        self._send_binary(
                            pdf_bytes,
                            content_type="application/pdf",
                            status=200,
                            download_filename=download_name,
                            extra_headers={
                                "X-Audit-SHA256": sha_hex,
                                "X-Blob-Provider": str(blob_meta["provider"]),
                                "X-Cosmos-Provider": str(cosmos_meta["provider"]),
                                "X-KeyVault-Mode": str(kv_sig["mode"]),
                                "Access-Control-Expose-Headers": "X-Audit-SHA256, X-Blob-Provider, X-Cosmos-Provider, X-KeyVault-Mode, Content-Disposition",
                            },
                        )
                    except (PipelineValidationError, InputValidationError, KeyError, TypeError, ValueError, AttributeError) as exc:
                        status_code = exc.status_code if isinstance(exc, (PipelineValidationError, InputValidationError)) else 422
                        code_str = exc.code if isinstance(exc, (PipelineValidationError, InputValidationError)) else "INVALID_REPORT_PAYLOAD"
                        self._send_json({"error": str(exc), "code": code_str}, status=status_code)
                    return

                if raw_type == "tariff_stress":
                    try:
                        st_res = body.get("stress_result")
                        if st_res is not None:
                            if (
                                not isinstance(st_res, dict)
                                or not isinstance(st_res.get("summary"), dict)
                                or not isinstance(st_res.get("params"), dict)
                                or not str(st_res.get("stress_fingerprint_sha256") or "").strip()
                            ):
                                raise ValueError(
                                    "Invalid stress_result structure; expected dict with summary, params, and stress_fingerprint_sha256."
                                )
                            resolved_st = st_res
                        else:
                            resolved_st = run_tariff_stress_simulation(
                                us_section301_shock_pct=body.get("us_section301_shock_pct", 35.0),
                                eu_cbam_eur_per_ton=body.get("eu_cbam_eur_per_ton", 85.0),
                                nearshore_logistics_premium_pct=body.get("nearshore_logistics_premium_pct", 10.0),
                                target_margin_floor_pct=body.get("target_margin_floor_pct", 20.0),
                                custom_items=body.get("custom_items"),
                                portfolio_label=parse_str_field(
                                    body,
                                    "portfolio_label",
                                    default="50-SKU Flagship Cross-Border Portfolio",
                                    max_len=240,
                                )
                                or "50-SKU Flagship Cross-Border Portfolio",
                            )
                        pdf_bytes = generate_tariff_stress_pdf(resolved_st)
                        sha_hex = str(resolved_st["stress_fingerprint_sha256"])
                        download_name = f"LoomPulse_Tariff_Stress_Dossier_{sha_hex[:12]}.pdf"
                        kv_sig = app_ctx.azure.attest_dossier_signature(sha_hex)
                        blob_meta = app_ctx.azure.archive_dossier_blob(download_name, pdf_bytes, "application/pdf")
                        cosmos_meta = app_ctx.azure.replicate_audit_to_cosmos(
                            f"PDF-{sha_hex[:12]}",
                            {
                                "sku_code": "STRESS-50SKU",
                                "report_type": "tariff_stress",
                                "sha256": sha_hex,
                                "blob_uri": blob_meta["uri"],
                                "key_vault_mode": kv_sig["mode"],
                            },
                        )
                        op_service = app_ctx.azure.describe_service_target(
                            "azure_blob_storage",
                            "Azure Blob Storage + Cosmos DB (Live)",
                            "Azure Blob Storage / Key Vault / Cosmos DB",
                        )
                        self._record_op(
                            "compliance.export_pdf_stress",
                            t0,
                            200,
                            op_service,
                            {
                                "bytes": len(pdf_bytes),
                                "sha256": sha_hex[:16],
                                "blob_provider": blob_meta["provider"],
                                "cosmos_provider": cosmos_meta["provider"],
                                "kv_provider": kv_sig["provider"],
                            },
                        )
                        self._send_binary(
                            pdf_bytes,
                            content_type="application/pdf",
                            status=200,
                            download_filename=download_name,
                            extra_headers={
                                "X-Audit-SHA256": sha_hex,
                                "X-Blob-Provider": str(blob_meta["provider"]),
                                "X-Cosmos-Provider": str(cosmos_meta["provider"]),
                                "X-KeyVault-Mode": str(kv_sig["mode"]),
                                "Access-Control-Expose-Headers": "X-Audit-SHA256, X-Blob-Provider, X-Cosmos-Provider, X-KeyVault-Mode, Content-Disposition",
                            },
                        )
                    except (StressTestValidationError, InputValidationError, KeyError, TypeError, ValueError, AttributeError) as exc:
                        status_code = exc.status_code if isinstance(exc, (StressTestValidationError, InputValidationError)) else 422
                        code_str = exc.code if isinstance(exc, (StressTestValidationError, InputValidationError)) else "INVALID_REPORT_PAYLOAD"
                        self._send_json({"error": str(exc), "code": code_str}, status=status_code)
                    return

                self._send_json(
                    {"error": f"Unsupported report_type: {raw_type!r}. Use 'agent_pipeline' or 'tariff_stress'.", "code": "INVALID_REPORT_TYPE"},
                    status=400,
                )
                return

            if path == "/api/v1/simulate":
                try:
                    sku_code = parse_str_field(body, "sku_code", default="SIM-SKU", max_len=120) or "SIM-SKU"
                    product_name = parse_str_field(body, "product_name", default="Simulated SKU", max_len=300) or "Simulated SKU"
                    description = parse_str_field(body, "description", default="", max_len=2000)
                    materials = parse_str_field(body, "materials", default="", max_len=1000)
                    hs_code = parse_str_field(body, "hs_code", default="", max_len=40)
                    if not hs_code:
                        cls = classify_hs_code(
                            product_name=product_name,
                            description=description,
                            materials=materials,
                        )
                        hs_code = cls["hs_code"]

                    shipping_mode = (parse_str_field(body, "shipping_mode", default="ocean", max_len=32) or "ocean").lower()
                    if shipping_mode not in {"ocean", "air", "express"}:
                        raise InputValidationError(
                            f"Field 'shipping_mode' must be 'ocean', 'air', or 'express' (got {shipping_mode!r}).",
                            status_code=422,
                            code="INVALID_SHIPPING_MODE",
                        )
                    origin_country = (parse_str_field(body, "origin_country", default="CN", max_len=16) or "CN").upper()
                    if not origin_country.isalpha() or len(origin_country) > 8:
                        raise InputValidationError(
                            f"Field 'origin_country' must be a valid ISO-style code (got {origin_country!r}).",
                            status_code=422,
                            code="INVALID_ORIGIN",
                        )

                    fob_usd = (
                        parse_finite_float(body["fob_usd"], "fob_usd", strictly_positive=True, max_value=1_000_000.0)
                        if "fob_usd" in body
                        else 16.0
                    )
                    retail_price_usd = (
                        parse_finite_float(body["retail_price_usd"], "retail_price_usd", strictly_positive=True, max_value=10_000_000.0)
                        if "retail_price_usd" in body
                        else 75.0
                    )
                    weight_kg = (
                        parse_finite_float(body["weight_kg"], "weight_kg", strictly_positive=True, max_value=50_000.0)
                        if "weight_kg" in body
                        else 0.5
                    )
                    volume_cbm = (
                        parse_finite_float(body["volume_cbm"], "volume_cbm", min_value=0.0, max_value=5_000.0)
                        if "volume_cbm" in body
                        else 0.004
                    )
                    tariff_shock_pct = (
                        parse_finite_float(body["tariff_shock_pct"], "tariff_shock_pct", min_value=0.0, max_value=200.0)
                        if "tariff_shock_pct" in body
                        else 0.0
                    )
                    freight_multiplier = (
                        parse_finite_float(body["freight_multiplier"], "freight_multiplier", min_value=0.1, max_value=20.0)
                        if "freight_multiplier" in body
                        else 1.0
                    )
                    marketing_cac_usd = (
                        parse_finite_float(body["marketing_cac_usd"], "marketing_cac_usd", min_value=0.0, max_value=1_000_000.0)
                        if "marketing_cac_usd" in body
                        else 8.0
                    )
                    annual_units = (
                        parse_positive_int(body["annual_units"], "annual_units", min_value=1, max_value=100_000_000)
                        if "annual_units" in body
                        else 10000
                    )
                    rvc_pct = (
                        parse_finite_float(body["regional_value_content_pct"], "regional_value_content_pct", min_value=0.0, max_value=100.0)
                        if ("regional_value_content_pct" in body and body["regional_value_content_pct"] is not None)
                        else None
                    )
                    substantial_transformation = parse_bool_field(body, "substantial_transformation_verified", default=True)

                    spec = LandedCostInput(
                        sku_code=sku_code,
                        product_name=product_name,
                        hs_code=hs_code,
                        fob_usd=fob_usd,
                        retail_price_usd=retail_price_usd,
                        weight_kg=weight_kg,
                        volume_cbm=volume_cbm,
                        shipping_mode=shipping_mode,
                        origin_country=origin_country,
                        tariff_shock_pct=tariff_shock_pct,
                        freight_multiplier=freight_multiplier,
                        marketing_cac_usd=marketing_cac_usd,
                        annual_units=annual_units,
                        regional_value_content_pct=rvc_pct,
                        substantial_transformation_verified=substantial_transformation,
                    )
                    sim = simulate_all_markets(spec)
                    service_label = app_ctx.azure.describe_service_target(
                        "azure_container_apps",
                        "Azure Container Apps (Live)",
                        "Azure Container Apps",
                    )
                    self._record_op(
                        "tariff.simulate_8_markets",
                        t0,
                        200,
                        service_label,
                        {"hs_code": hs_code, "origin": spec.origin_country, "shock_pct": spec.tariff_shock_pct},
                    )
                    self._send_json(sim)
                except InputValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                except (ValueError, TypeError, KeyError) as exc:
                    self._send_json({"error": str(exc), "code": "INVALID_SIMULATE_INPUT"}, status=400)
                return

            if path == "/api/v1/llm/analyze":
                try:
                    product_name = parse_str_field(body, "product_name", required=True, max_len=300)
                    description = parse_str_field(body, "description", default="", max_len=2000)
                    materials = parse_str_field(body, "materials", default="", max_len=1000)
                    origin_country = (parse_str_field(body, "origin_country", default="CN", max_len=16) or "CN").upper()
                    preferred_hs = parse_str_field(body, "hs_code", default="", max_len=40)
                except InputValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                    return

                cls = classify_hs_code(
                    product_name=product_name,
                    description=description,
                    materials=materials,
                    preferred_hs_code=preferred_hs,
                )
                reasoning = app_ctx.azure.enrich_classification_with_openai(
                    product_name=product_name,
                    description=description,
                    baseline_hs=cls["hs_code"],
                    baseline_title=cls["title"],
                    materials=materials,
                    origin_country=origin_country,
                )
                llm_service_label = (
                    "Azure AI Foundry / Azure OpenAI (Live)"
                    if reasoning.get("provider") == "azure-openai-live"
                    else str(reasoning.get("azure_service") or HONEST_LOCAL_MODE)
                )
                self._record_op(
                    "llm.crossborder_compliance_reasoning",
                    t0,
                    200,
                    llm_service_label,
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
                    audit_svc = (
                        "Azure AI Foundry / Azure OpenAI (Live)"
                        if ai_note.get("provider") == "azure-openai-live"
                        else str(ai_note.get("azure_service") or HONEST_LOCAL_MODE)
                    )
                    self._record_op(
                        "sku.full_compliance_audit",
                        t0,
                        200,
                        audit_svc,
                        {
                            "audit_id": audit_id,
                            "sku_code": audit_result["sku_code"],
                            "hs_code": audit_result["classification"]["hs_code"],
                            "blocks": audit_result["compliance"]["summary"]["total_block"],
                        },
                    )
                    self._send_json(audit_result, status=201)
                except InputValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                except (ValueError, TypeError, KeyError) as exc:
                    self._send_json({"error": str(exc), "code": "INVALID_AUDIT_PAYLOAD"}, status=400)
                return

            if path == "/api/v1/batch/csv":
                try:
                    csv_text = parse_str_field(body, "csv_text", required=True, max_len=MAX_PAYLOAD_BYTES)
                    filename = parse_str_field(body, "filename", default="merchant_catalog.csv", max_len=240) or "merchant_catalog.csv"
                    if len(csv_text.encode("utf-8")) > MAX_PAYLOAD_BYTES:
                        raise InputValidationError(
                            f"csv_text exceeds maximum allowed size of {MAX_PAYLOAD_BYTES // 1024} KB.",
                            status_code=422,
                            code="PAYLOAD_TOO_LARGE",
                        )

                    reader = csv.DictReader(io.StringIO(csv_text))
                    if not reader.fieldnames:
                        raise InputValidationError("CSV header row is required.", status_code=400, code="MALFORMED_CSV")

                    prepared_payloads: list[dict[str, Any]] = []
                    for idx, row in enumerate(reader, start=1):
                        if idx > MAX_BATCH_CSV_ROWS:
                            raise InputValidationError(
                                f"CSV exceeds maximum {MAX_BATCH_CSV_ROWS} SKU rows per synchronous batch.",
                                status_code=422,
                                code="TOO_MANY_ROWS",
                            )
                        if None in row:
                            raise InputValidationError(
                                f"CSV Row {idx}: extra unmapped columns detected.",
                                status_code=422,
                                code="INVALID_CSV_ROW",
                            )
                        prod_name = str(row.get("product_name") or "").strip()
                        if not prod_name:
                            continue

                        raw_fob = (row.get("fob_usd") or "").strip()
                        fob_usd = (
                            parse_finite_float(raw_fob, f"row[{idx}].fob_usd", strictly_positive=True, max_value=1_000_000.0)
                            if raw_fob
                            else 14.0
                        )
                        raw_retail = (row.get("retail_price_usd") or "").strip()
                        retail_usd = (
                            parse_finite_float(raw_retail, f"row[{idx}].retail_price_usd", strictly_positive=True, max_value=10_000_000.0)
                            if raw_retail
                            else 65.0
                        )
                        raw_weight = (row.get("weight_kg") or "").strip()
                        weight_kg = (
                            parse_finite_float(raw_weight, f"row[{idx}].weight_kg", strictly_positive=True, max_value=50_000.0)
                            if raw_weight
                            else 0.5
                        )
                        raw_cbm = (row.get("volume_cbm") or "").strip()
                        volume_cbm = (
                            parse_finite_float(raw_cbm, f"row[{idx}].volume_cbm", min_value=0.0, max_value=5_000.0)
                            if raw_cbm
                            else 0.004
                        )
                        raw_cac = (row.get("marketing_cac_usd") or "").strip()
                        cac_usd = (
                            parse_finite_float(raw_cac, f"row[{idx}].marketing_cac_usd", min_value=0.0, max_value=1_000_000.0)
                            if raw_cac
                            else 7.0
                        )
                        raw_units = (row.get("annual_units") or "").strip()
                        annual_units = (
                            parse_positive_int(raw_units, f"row[{idx}].annual_units", min_value=1, max_value=100_000_000)
                            if raw_units
                            else 5000
                        )
                        shipping_mode = (row.get("shipping_mode") or "ocean").strip().lower()
                        if shipping_mode not in {"ocean", "air", "express"}:
                            raise InputValidationError(
                                f"CSV Row {idx}: unsupported shipping_mode {shipping_mode!r}.",
                                status_code=422,
                                code="INVALID_CSV_ROW",
                            )
                        origin_country = (row.get("origin_country") or "CN").strip().upper()
                        if not origin_country.isalpha() or len(origin_country) > 8:
                            raise InputValidationError(
                                f"CSV Row {idx}: invalid origin_country {origin_country!r}.",
                                status_code=422,
                                code="INVALID_CSV_ROW",
                            )

                        sku_payload = {
                            "sku_code": (row.get("sku_code") or f"CSV-{idx:03d}").strip(),
                            "product_name": prod_name,
                            "description": (row.get("description") or "").strip(),
                            "materials": (row.get("materials") or "").strip(),
                            "hs_code": (row.get("hs_code") or "").strip(),
                            "fob_usd": fob_usd,
                            "retail_price_usd": retail_usd,
                            "weight_kg": weight_kg,
                            "volume_cbm": volume_cbm,
                            "shipping_mode": shipping_mode,
                            "origin_country": origin_country,
                            "marketing_cac_usd": cac_usd,
                            "annual_units": annual_units,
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
                        prepared_payloads.append({"payload": sku_payload, "audited": audited})

                    if not prepared_payloads:
                        self._send_json({"error": "No valid SKU rows found in CSV", "code": "EMPTY_CSV"}, status=400)
                        return

                    results: list[dict[str, Any]] = []
                    blocked_skus = 0
                    for entry in prepared_payloads:
                        sku_payload = entry["payload"]
                        audited = entry["audited"]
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
                    sb_label = app_ctx.azure.describe_service_target(
                        "azure_service_bus",
                        "Azure Service Bus (Live)",
                        "Azure Service Bus",
                    )
                    self._record_op(
                        "batch.csv_catalog_audit",
                        t0,
                        201,
                        sb_label,
                        {"job_id": job_id, "sku_count": len(results), "blocked_skus": blocked_skus},
                    )
                    self._send_json(summary, status=201)
                except InputValidationError as exc:
                    self._send_json({"error": exc.message, "code": exc.code}, status=exc.status_code)
                except (csv.Error, ValueError, TypeError, KeyError) as exc:
                    self._send_json({"error": f"Invalid CSV payload: {exc}", "code": "INVALID_CSV"}, status=422)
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
