"""Comprehensive pytest suite for LoomPulse AI Backend.

Covers:
  - 46-entry HS knowledge base & 8 destination market profiles
  - 8-market landed-cost unit economics math (FOB, freight, CIF, MFN/Sec301 duties, VAT/GST, ROAS, origin shift)
  - Explainable HS-10 classification across key commercial verticals
  - Multi-market regulatory compliance rules (EU GPSR, US CPSIA/FCC/FDA, UKCA, JP PSE/TELEC, SA SABER/G-Mark, AE ECAS, AU RCM, MX NOM)
  - SQLite persistence, seeded SKUs, batch CSV auditing, downloadable Customs Dossiers
  - Live HTTP REST API endpoints & 10-service Azure adapter readiness
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import threading
import urllib.error
import urllib.request

import pytest

BACKEND_ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.azure_adapters import AZURE_SERVICES_CATALOG, AzureServiceHub
from app.compliance_engine import (
    audit_market_compliance,
    classify_hs_code,
    render_compliance_dossier_markdown,
    run_full_sku_audit,
)
from app.compliance_pdf import generate_agent_pipeline_pdf, generate_tariff_stress_pdf
from app.database import LoomPulseDatabase
from app.hs_knowledge import HS_BY_CODE, HS_CATALOG, MARKET_ORDER, MARKETS, search_hs_catalog
from app.multi_agent_pipeline import (
    MAX_PAYLOAD_BYTES,
    SAMPLE_INVOICES,
    SAMPLE_INVOICES_BY_ID,
    PipelineValidationError,
    run_multi_agent_bom_pipeline,
)
from app.server import LoomPulseAppContext, create_server
from app.tariff_engine import LandedCostInput, calculate_market_economics, simulate_all_markets
from app.tariff_stress_tester import (
    PORTFOLIO_50_SKUS,
    PORTFOLIO_CATEGORIES,
    StressTestValidationError,
    list_portfolio_summary,
    run_tariff_stress_simulation,
)
from llm_engine import (
    DEFAULT_MODEL_CHAIN,
    analyze_sku_with_llm,
    is_model_allowed,
    resolve_llm_config,
)


def test_hs_knowledge_base_integrity() -> None:
    assert len(HS_CATALOG) >= 45
    assert len(MARKET_ORDER) == 8
    assert set(MARKETS.keys()) == {"US", "EU-DE", "UK", "JP", "SA", "AE", "AU", "MX"}
    for rec in HS_CATALOG:
        assert len(rec.hs_code.replace(".", "")) == 10
        assert set(rec.mfn_rates.keys()) == set(MARKET_ORDER)
        assert set(rec.additional_rates.keys()) == set(MARKET_ORDER)
        for m in MARKET_ORDER:
            assert 0.0 <= rec.mfn_rates[m] <= 0.60
            assert 0.0 <= rec.additional_rates[m] <= 0.80


def test_tariff_math_across_all_8_markets() -> None:
    spec = LandedCostInput(
        sku_code="TEST-GAN-100",
        product_name="100W GaN USB-C Wall Charger",
        hs_code="8504.40.8500",
        fob_usd=12.00,
        retail_price_usd=55.00,
        weight_kg=0.35,
        volume_cbm=0.002,
        shipping_mode="ocean",
        origin_country="CN",
        tariff_shock_pct=0.0,
        freight_multiplier=1.0,
        marketing_cac_usd=6.00,
        annual_units=10000,
    )
    sim = simulate_all_markets(spec)
    assert len(sim["markets"]) == 8

    by_market = {row["market_code"]: row for row in sim["markets"]}

    # Verify US duty is assessed on FOB (25% Sec. 301 List 3 on $12.00 = $3.00)
    us = by_market["US"]
    assert us["effective_duty_rate_pct"] == 25.0
    assert us["duty_usd"] == pytest.approx(3.00, abs=0.02)
    assert us["cif_usd"] == pytest.approx(us["fob_usd"] + us["freight_usd"] + us["insurance_usd"], abs=0.02)
    assert us["landed_cost_usd"] == pytest.approx(
        us["cif_usd"] + us["duty_usd"] + us["vat_gst_usd"] + us["brokerage_usd"], abs=0.02
    )
    assert us["break_even_roas"] is not None and us["break_even_roas"] > 1.0

    # Verify EU-DE import VAT (19%) applies to (CIF + Duty)
    de = by_market["EU-DE"]
    assert de["effective_duty_rate_pct"] == 0.0
    assert de["vat_gst_usd"] == pytest.approx((de["cif_usd"] + de["duty_usd"]) * 0.19, abs=0.02)

    # Verify tariff shock (+15%) increases US duty by 15% of FOB ($1.80) and lowers margin
    shock_spec = LandedCostInput(**{**spec.__dict__, "tariff_shock_pct": 15.0})
    us_shock = calculate_market_economics(shock_spec, HS_BY_CODE["8504.40.8500"], "US")
    assert us_shock["effective_duty_rate_pct"] == 40.0
    assert us_shock["duty_usd"] == pytest.approx(4.80, abs=0.02)
    assert us_shock["net_margin_pct"] < us["net_margin_pct"]

    # Verify origin shift CN -> VN drops China-specific Sec. 301 duty in US to 0%
    vn_spec = LandedCostInput(**{**spec.__dict__, "origin_country": "VN"})
    us_vn = calculate_market_economics(vn_spec, HS_BY_CODE["8504.40.8500"], "US")
    assert us_vn["effective_duty_rate_pct"] == 0.0
    assert us_vn["duty_usd"] == 0.0


def test_hs_classification_and_search() -> None:
    cls_earbuds = classify_hs_code(
        product_name="Wireless Bluetooth 5.4 Noise Canceling Earbuds",
        description="TWS rechargeable headphones with Li-ion battery case",
    )
    assert cls_earbuds["hs_code"] == "8517.62.0090"
    assert cls_earbuds["confidence"] >= 0.80
    assert "wireless_rf" in cls_earbuds["detected_attributes"]

    cls_toys = classify_hs_code(
        product_name="STEM Magnetic Building Blocks Toy Set for Kids",
        description="100-piece translucent magnetic tiles puzzle",
    )
    assert cls_toys["hs_code"] == "9503.00.0073"
    assert "children_product" in cls_toys["detected_attributes"]

    cls_serum = classify_hs_code(
        product_name="Botanical Hyaluronic Acid Facial Serum Skincare",
        description="Hydrating cosmetic cream and moisturizer",
    )
    assert cls_serum["hs_code"] == "3304.99.5000"
    assert "cosmetic_topical" in cls_serum["detected_attributes"]

    hits = search_hs_catalog(query="tumbler")
    assert any(h["hs_code"] == "9617.00.1000" for h in hits)


def test_regulatory_compliance_rules_across_markets() -> None:
    # Children's toy without CPSIA CPC, EU GPSR RP, or GCC G-Mark must trigger BLOCKs
    rec = HS_BY_CODE["9503.00.0073"]
    eu_block = audit_market_compliance(
        market_code="EU-DE",
        hs_record=rec,
        attributes={"children_product", "small_parts_magnets"},
        certifications_held=set(),
        label_languages_ready={"English"},
        has_local_responsible_person=False,
        origin_country="CN",
    )
    assert eu_block["overall_status"] == "BLOCK"
    rule_ids = {c["rule_id"]: c["status"] for c in eu_block["checks"]}
    assert rule_ids["EU-GPSR-01"] == "BLOCK"
    assert rule_ids["EU-EN71"] == "BLOCK"

    # Once EU RP + EN71 + LUCID + German label are held, EU-DE must PASS
    eu_pass = audit_market_compliance(
        market_code="EU-DE",
        hs_record=rec,
        attributes={"children_product", "small_parts_magnets"},
        certifications_held={"EN71", "LUCID"},
        label_languages_ready={"English", "German"},
        has_local_responsible_person=True,
        origin_country="CN",
    )
    assert eu_pass["overall_status"] == "PASS"
    assert eu_pass["readiness_score"] == 100.0

    # Saudi Arabia SABER + GCC G-Mark check on AC mains charger
    sa_block = audit_market_compliance(
        market_code="SA",
        hs_record=HS_BY_CODE["8504.40.8500"],
        attributes={"ac_mains", "electronics"},
        certifications_held=set(),
        label_languages_ready={"English"},
        has_local_responsible_person=False,
        origin_country="CN",
    )
    assert sa_block["overall_status"] == "BLOCK"
    sa_ids = {c["rule_id"] for c in sa_block["checks"]}
    assert {"SA-SASO-SABER", "SA-GCC-GMARK"}.issubset(sa_ids)


def test_azure_10_services_catalog_and_dossier_markdown(tmp_path: pathlib.Path) -> None:
    assert len(AZURE_SERVICES_CATALOG) == 10
    for svc in AZURE_SERVICES_CATALOG:
        assert svc.projected_monthly_usd >= 1.0

    hub = AzureServiceHub(tmp_path / "dossiers")
    status = hub.get_services_status({"total_operations": 5, "avg_latency_ms": 11.4, "availability_sla_pct": 100.0})
    assert status["total_azure_services"] == 10
    assert all(s["meets_one_dollar_gate"] for s in status["services"])

    audit = run_full_sku_audit(
        {
            "sku_code": "DOSS-01",
            "product_name": "Smart Espresso Coffee Maker 1200W",
            "description": "Electric countertop espresso brewer with 220V plug and stainless boiler",
            "fob_usd": 38.0,
            "retail_price_usd": 179.0,
            "weight_kg": 2.9,
            "origin_country": "CN",
            "certifications_held": ["CE", "UL"],
            "label_languages_ready": ["English", "German"],
            "has_local_responsible_person": True,
        }
    )
    md = render_compliance_dossier_markdown(audit)
    assert "DOSS-01" in md
    assert "8516.71.0020" in md
    assert "EU-DE" in md and "JP" in md and "SA" in md


def test_llm_engine_model_hygiene_and_deterministic_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    # Enforce strict blocklist against deprecated model prefixes
    assert not is_model_allowed("gemini-3.8-pro")
    assert not is_model_allowed("text-davinci-003")
    assert is_model_allowed("gpt-4o-mini")
    assert is_model_allowed("phi-4")
    assert all(is_model_allowed(m) for m in DEFAULT_MODEL_CHAIN)

    # Verify Azure OpenAI env priority resolution without leaking secrets
    az_cfg = resolve_llm_config(
        {
            "AZURE_OPENAI_ENDPOINT": "https://oai-loompulse.openai.azure.com",
            "AZURE_OPENAI_API_KEY": "test-azure-runtime-key",
            "AZURE_OPENAI_DEPLOYMENT": "gpt-4o-mini",
        }
    )
    assert az_cfg.provider == "azure-openai"
    assert az_cfg.deployment == "gpt-4o-mini"

    # Verify OpenAI-compatible gateway resolution filters out any blocked model prefixes
    compat_cfg = resolve_llm_config(
        {
            "OPENAI_COMPAT_BASE_URL": "https://models.inference.ai.azure.com/v1",
            "OPENAI_COMPAT_API_KEY": "test-compat-runtime-key",
            "LOOMPULSE_LLM_MODELS": "gpt-4o-mini,gemini-3.8-pro,phi-4",
        }
    )
    assert compat_cfg.provider == "openai-compatible"
    assert compat_cfg.model_chain == ("gpt-4o-mini", "phi-4")

    # Verify offline deterministic fallback returns complete, auditable trade analysis
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    result = analyze_sku_with_llm(
        product_name="100W GaN USB-C Fast Wall Charger",
        description="100-240V AC mains power adapter",
        origin_country="CN",
    )
    assert result["provider"] == "deterministic-verified-fallback"
    assert result["hs_code_verified"] == "8504.40.8500"
    assert "GRI" in result["gri_rule"]
    assert len(result["regulatory_gaps"]) >= 1
    assert "VN" in result["origin_advice"]


def test_sqlite_persistence_and_live_http_api(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    ctx = LoomPulseAppContext(
        db_path=tmp_path / "test_loompulse.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"

    def _get(path: str) -> tuple[int, str]:
        with urllib.request.urlopen(f"{base}{path}", timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")

    def _post(path: str, payload: dict) -> tuple[int, dict]:
        req = urllib.request.Request(
            f"{base}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    try:
        # 1. Health & Markets & Seeded SKUs
        code, raw = _get("/api/v1/health")
        assert code == 200
        health = json.loads(raw)
        assert health["azure_services_mapped"] == 10
        assert health["markets_supported"] == 8

        code, raw = _get("/api/v1/skus")
        assert code == 200
        skus_data = json.loads(raw)
        assert skus_data["count"] == 6

        # 2. Live SKU Audit + SQLite Persistence + Dossier Export
        code, created = _post(
            "/api/v1/skus/audit",
            {
                "sku_code": "LP-NEW-900",
                "product_name": "AeroPure HEPA H13 Smart Wi-Fi Air Purifier",
                "description": "AC mains smart room air purifier with Bluetooth/Wi-Fi app control",
                "fob_usd": 29.50,
                "retail_price_usd": 149.00,
                "weight_kg": 3.1,
                "volume_cbm": 0.028,
                "shipping_mode": "ocean",
                "origin_country": "CN",
                "certifications_held": ["FCC", "CE"],
                "label_languages_ready": ["English", "German"],
                "has_local_responsible_person": True,
            },
        )
        assert code == 201
        assert created["classification"]["hs_code"] == "8421.39.0115"
        audit_id = created["audit_id"]

        code, dossier_md = _get(f"/api/v1/audits/{audit_id}/dossier?format=markdown")
        assert code == 200
        assert "LP-NEW-900" in dossier_md
        assert "8421.39.0115" in dossier_md

        code, dossier_json = _get(f"/api/v1/audits/{audit_id}/dossier?format=json")
        assert code == 200
        assert json.loads(dossier_json)["sku_code"] == "LP-NEW-900"

        # 3. Fast Simulation Endpoint
        code, sim = _post(
            "/api/v1/simulate",
            {
                "sku_code": "LP-NEW-900",
                "hs_code": "8421.39.0115",
                "fob_usd": 29.50,
                "retail_price_usd": 149.00,
                "weight_kg": 3.1,
                "tariff_shock_pct": 12.0,
                "origin_country": "CN",
            },
        )
        assert code == 200
        assert len(sim["markets"]) == 8

        # 4. Batch CSV Audit Endpoint
        sample_csv = (
            "sku_code,product_name,fob_usd,retail_price_usd,weight_kg,origin_country,certifications_held,label_languages_ready,has_local_responsible_person\n"
            "CSV-01,Portable Bluetooth Smart Speaker 20W,14.5,69.0,0.65,CN,FCC|CE,English|German,true\n"
            "CSV-02,Organic Cotton Heavyweight Fleece Hoodie,11.2,68.0,0.58,VN,OEKO-TEX,English|Japanese,true\n"
        )
        code, batch = _post("/api/v1/batch/csv", {"filename": "q1_drop.csv", "csv_text": sample_csv})
        assert code == 201
        assert batch["total_skus"] == 2
        assert batch["rows"][0]["hs_code"] == "8518.22.0000"
        assert batch["rows"][1]["hs_code"] == "6110.20.2069"

        # 5. Live LLM Compliance Analysis Endpoint
        code, llm_resp = _post(
            "/api/v1/llm/analyze",
            {
                "product_name": "Smart Bluetooth Wireless Earbuds",
                "description": "Rechargeable TWS headphones with Li-ion battery",
                "origin_country": "CN",
            },
        )
        assert code == 200
        assert llm_resp["classification"]["hs_code"] == "8517.62.0090"
        assert llm_resp["reasoning"]["hs_code_verified"] == "8517.62.0090"

        # 6. Azure 10-Service Status & Live Telemetry
        code, raw = _get("/api/v1/azure/status")
        assert code == 200
        az_status = json.loads(raw)
        assert az_status["total_azure_services"] == 10
        assert az_status["telemetry"]["persisted_audits"] >= 9
        assert az_status["telemetry"]["batch_jobs_processed"] == 1
    finally:
        server.shutdown()
        server.server_close()


def test_bicep_iac_10_services_and_secret_hygiene() -> None:
    """Validate all 10 Azure resource declarations, balanced Bicep syntax, JSON params, and zero hardcoded secrets."""
    import re
    import subprocess

    project_root = BACKEND_ROOT.parent
    bicep_path = project_root / "infra" / "main.bicep"
    params_path = project_root / "infra" / "parameters.prod.json"
    deploy_sh = project_root / "infra" / "deploy_azure_10_services.sh"

    bicep_text = bicep_path.read_text(encoding="utf-8")
    assert bicep_text.count("{") == bicep_text.count("}"), "Unbalanced braces in main.bicep"
    assert bicep_text.count("[") == bicep_text.count("]"), "Unbalanced brackets in main.bicep"

    expected_providers = (
        "Microsoft.OperationalInsights/workspaces",
        "Microsoft.Insights/components",
        "Microsoft.KeyVault/vaults",
        "Microsoft.KeyVault/vaults/secrets",
        "Microsoft.Storage/storageAccounts",
        "Microsoft.CognitiveServices/accounts",
        "Microsoft.Search/searchServices",
        "Microsoft.DocumentDB/databaseAccounts",
        "Microsoft.ServiceBus/namespaces",
        "Microsoft.ServiceBus/namespaces/AuthorizationRules",
        "Microsoft.App/containerApps",
        "Microsoft.Web/staticSites",
        "Microsoft.Web/staticSites/linkedBackends",
        "Microsoft.Web/staticSites/config",
        "Microsoft.ApiManagement/service",
        "Microsoft.ApiManagement/service/subscriptions",
        "Microsoft.Authorization/roleAssignments",
    )
    for provider in expected_providers:
        assert provider in bicep_text, f"Missing Azure resource provider in main.bicep: {provider}"

    for env_key in (
        "AZURE_STORAGE_SAS_TOKEN",
        "AZURE_SERVICEBUS_SAS_KEY",
        "AZURE_SWA_HOSTNAME",
        "AZURE_APIM_GATEWAY_URL",
        "AZURE_APIM_SUBSCRIPTION_KEY",
        "CONTAINER_APP_NAME",
        "CONTAINER_APP_REVISION",
        "VITE_API_BASE",
        "AZURE_KEYVAULT_URI",
    ):
        assert env_key in bicep_text, f"Missing env var or linking setting in main.bicep: {env_key}"

    # Verify Container App uses Key Vault secret references rather than raw listKeys() secrets directly
    assert "keyVaultUrl:" in bicep_text

    # Verify Dockerfile installs requirements.txt and packages app/ + llm_engine.py
    dockerfile_text = (BACKEND_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY requirements.txt /app/requirements.txt" in dockerfile_text
    assert "pip install" in dockerfile_text and "-r /app/requirements.txt" in dockerfile_text
    assert "COPY app/ /app/app/" in dockerfile_text
    assert "COPY llm_engine.py /app/llm_engine.py" in dockerfile_text

    # Verify azure.yaml (Azure Developer CLI) binds api + web to infra/main.bicep
    azd_yaml = (project_root / "azure.yaml").read_text(encoding="utf-8")
    assert "provider: bicep" in azd_yaml
    assert "host: containerapp" in azd_yaml
    assert "host: staticwebapp" in azd_yaml
    assert "'azd-service-name': 'api'" in bicep_text
    assert "'azd-service-name': 'web'" in bicep_text
    assert "Singapore (UTC+8)" in bicep_text

    params_data = json.loads(params_path.read_text(encoding="utf-8"))
    assert params_data["parameters"]["location"]["value"] == "eastus2"
    assert params_data["parameters"]["projectPrefix"]["value"] == "loompulse"
    assert "Singapore" in params_data["parameters"]["publisherName"]["value"]

    license_text = (project_root / "LICENSE").read_text(encoding="utf-8")
    assert "ELIDOT (Singapore)" in license_text
    assert "Shanghai Elidot" not in license_text

    deploy_text = deploy_sh.read_text(encoding="utf-8")
    assert "--seed-search" in deploy_text
    assert "staticwebapp" in deploy_text
    proc = subprocess.run(["bash", "-n", str(deploy_sh)], check=False, capture_output=True, text=True)
    assert proc.returncode == 0, f"deploy_azure_10_services.sh syntax error: {proc.stderr}"

    # Verify zero hardcoded live secret patterns, private paths, or CGNAT IPs across repo source & infra
    secret_pat = re.compile(r"(AIza[0-9A-Za-z\-_]{35}|sk-[A-Za-z0-9]{24,}|ghp_[A-Za-z0-9]{30,})")
    cgnat_pat = re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")
    private_pat = re.compile(r"(?:/Us" + r"ers/[A-Za-z0-9_.-]+|/Volumes/" + r"Extra|~/\." + r"secrets/)")
    for path in (
        list((project_root / "infra").rglob("*"))
        + list((project_root / "backend").rglob("*.py"))
        + list((project_root / "scripts").rglob("*.py"))
    ):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        content = path.read_text(encoding="utf-8", errors="ignore")
        assert not secret_pat.search(content), f"Potential hardcoded secret detected in {path}"
        assert not cgnat_pat.search(content), f"Private Tailscale CGNAT IP detected in {path}"
        if path.name != "test_loompulse_backend.py":
            assert not private_pat.search(content), f"Private local path detected in {path}"


def test_4agent_csv_fast_fashion_bom_and_savings_conservation() -> None:
    preset = SAMPLE_INVOICES_BY_ID["fast_fashion_bom"]
    res = run_multi_agent_bom_pipeline(
        content=preset.content,
        filename=preset.filename,
        doc_format="csv",
        default_target_market="US",
    )
    assert res["detected_format"] == "csv"
    assert len(res["agents"]) == 4
    assert [a["step"] for a in res["agents"]] == [1, 2, 3, 4]
    assert all(a["status"] == "COMPLETED" and a["duration_ms"] >= 0.0 for a in res["agents"])
    assert len(res["lines"]) == 6
    assert len(res["corridor_summary"]) == 8

    by_sku = {ln["sku_code"]: ln for ln in res["lines"]}
    assert by_sku["FF-TEE-101"]["hs_code"] == "6109.10.0012"
    assert by_sku["FF-LEG-103"]["hs_code"] == "6204.63.9010"
    assert by_sku["FF-JKT-104"]["hs_code"] == "6201.40.7511"
    assert by_sku["FF-SNK-106"]["hs_code"] == "6404.11.9020"
    assert all("WCO GRI" in ln["gri_rule"] for ln in res["lines"])

    # Exact mathematical conservation across every line and summary total
    sum_orig = round(sum(ln["original_duty_usd"] for ln in res["lines"]), 2)
    sum_opt = round(sum(ln["optimized_duty_usd"] for ln in res["lines"]), 2)
    sum_save = round(sum(ln["savings_usd"] for ln in res["lines"]), 2)
    assert res["summary"]["total_original_duty_usd"] == pytest.approx(sum_orig, abs=0.02)
    assert res["summary"]["total_optimized_duty_usd"] == pytest.approx(sum_opt, abs=0.02)
    assert res["summary"]["totalSavingsUsd"] == pytest.approx(round(sum_orig - sum_opt, 2), abs=0.02)
    assert res["summary"]["total_savings_usd"] == res["summary"]["totalSavingsUsd"]
    assert sum_save == pytest.approx(res["summary"]["totalSavingsUsd"], abs=0.05)
    assert res["summary"]["totalSavingsUsd"] > 10000.0


def test_4agent_json_smart_hardware_12sku_manifest() -> None:
    preset = SAMPLE_INVOICES_BY_ID["smart_hardware_12sku"]
    res = run_multi_agent_bom_pipeline(
        content=preset.content,
        filename=preset.filename,
        doc_format="auto",
        default_target_market="US",
    )
    assert res["detected_format"] == "json"
    assert res["summary"]["total_skus"] == 12
    assert len(res["lines"]) == 12
    assert res["document_meta"]["invoice_no"] == "INV-SZ-2027-0412"

    by_sku = {ln["sku_code"]: ln for ln in res["lines"]}
    assert by_sku["HW-001"]["hs_code"] == "8517.62.0090"
    assert by_sku["HW-002"]["hs_code"] == "8507.60.0020"
    assert by_sku["HW-003"]["hs_code"] == "8504.40.8500"
    assert by_sku["HW-006"]["hs_code"] == "8518.22.0000"
    assert any(f["code"] == "IATA-UN3480" for f in by_sku["HW-002"]["risk_findings"])
    assert res["summary"]["totalSavingsUsd"] > 20000.0


def test_4agent_plain_text_antidumping_and_undervaluation_flags() -> None:
    preset = SAMPLE_INVOICES_BY_ID["antidumping_high_tariff"]
    res = run_multi_agent_bom_pipeline(
        content=preset.content,
        filename=preset.filename,
        doc_format="text",
        default_target_market="US",
    )
    assert res["detected_format"] == "text"
    assert res["summary"]["total_skus"] == 5
    assert res["summary"]["ad_cvd_alerts"] >= 4
    assert res["summary"]["undervaluation_alerts"] >= 1

    by_sku = {ln["sku_code"]: ln for ln in res["lines"]}
    assert by_sku["AD-EBK-01"]["hs_code"] == "8711.60.0050"
    assert by_sku["AD-EBK-01"]["risk_level"] == "CRITICAL"
    assert by_sku["AD-SOL-02"]["hs_code"] == "8504.40.9580"
    assert by_sku["AD-CER-05"]["hs_code"] == "6912.00.4810"
    assert any(f["code"] == "WTO-VAL-ART17" for f in by_sku["AD-CER-05"]["risk_findings"])


def test_4agent_missing_optional_fields_flagged_explicitly() -> None:
    csv_missing = (
        "product_name,unit_price_usd,quantity\n"
        "GaN USB-C 100W Wall Charger,12.50,500\n"
    )
    res = run_multi_agent_bom_pipeline(content=csv_missing, filename="partial.csv")
    assert res["summary"]["anomaly_lines"] == 1
    line = res["lines"][0]
    assert "materials" in line["missing_fields"]
    assert "origin_country" in line["missing_fields"]
    assert any(f["code"] == "DOC-MISSING-META" for f in line["risk_findings"])


def test_4agent_sha256_fingerprint_determinism_and_tamper_sensitivity() -> None:
    csv_base = (
        "sku_code,product_name,materials,unit_price_usd,quantity,origin_country\n"
        "DET-01,Bluetooth Wireless Earbuds,ABS + Li-ion,15.00,1000,CN\n"
    )
    csv_tampered = (
        "sku_code,product_name,materials,unit_price_usd,quantity,origin_country\n"
        "DET-01,Bluetooth Wireless Earbuds,ABS + Li-ion,15.01,1000,CN\n"
    )
    r1 = run_multi_agent_bom_pipeline(content=csv_base, filename="a.csv")
    r2 = run_multi_agent_bom_pipeline(content=csv_base, filename="b.csv")
    r3 = run_multi_agent_bom_pipeline(content=csv_tampered, filename="a.csv")
    assert len(r1["audit_fingerprint_sha256"]) == 64
    assert r1["audit_fingerprint_sha256"] == r2["audit_fingerprint_sha256"]
    assert r1["audit_fingerprint_sha256"] != r3["audit_fingerprint_sha256"]


def test_4agent_boundary_validation_empty_oversized_malformed_and_negative() -> None:
    with pytest.raises(PipelineValidationError) as exc_empty:
        run_multi_agent_bom_pipeline(content="   \n  ", filename="empty.csv")
    assert exc_empty.value.status_code == 400
    assert exc_empty.value.code == "EMPTY_INPUT"

    oversized = "sku_code,product_name,unit_price_usd,quantity\n" + ("A,Charger,10,1\n" * 40000)
    assert len(oversized.encode("utf-8")) > MAX_PAYLOAD_BYTES
    with pytest.raises(PipelineValidationError) as exc_big:
        run_multi_agent_bom_pipeline(content=oversized, filename="huge.csv")
    assert exc_big.value.status_code == 422
    assert exc_big.value.code == "PAYLOAD_TOO_LARGE"

    with pytest.raises(PipelineValidationError) as exc_json:
        run_multi_agent_bom_pipeline(content="{not valid json", filename="bad.json", doc_format="json")
    assert exc_json.value.status_code == 422
    assert exc_json.value.code == "MALFORMED_DOCUMENT"

    with pytest.raises(PipelineValidationError) as exc_csv:
        run_multi_agent_bom_pipeline(content="col_a,col_b\n1,2\n", filename="bad.csv", doc_format="csv")
    assert exc_csv.value.status_code == 422
    assert exc_csv.value.code == "MALFORMED_DOCUMENT"

    neg_csv = "sku_code,product_name,unit_price_usd,quantity\nNEG-1,GaN Charger,-14.50,200\n"
    with pytest.raises(PipelineValidationError) as exc_neg:
        run_multi_agent_bom_pipeline(content=neg_csv, filename="neg.csv", doc_format="csv")
    assert exc_neg.value.status_code == 422
    assert exc_neg.value.code == "INVALID_LINE_ITEM"

    zero_qty_csv = "sku_code,product_name,unit_price_usd,quantity\nZQ-1,GaN Charger,14.50,0\n"
    with pytest.raises(PipelineValidationError) as exc_qty:
        run_multi_agent_bom_pipeline(content=zero_qty_csv, filename="zq.csv", doc_format="csv")
    assert exc_qty.value.status_code == 422


def test_4agent_freeform_text_negative_price_blocked() -> None:
    bad_text = "1. 100W GaN Charger - 200 pcs @ -$11.50, Origin: CN, Material: GaN PCBA"
    with pytest.raises(PipelineValidationError) as exc:
        run_multi_agent_bom_pipeline(content=bad_text, filename="bad_invoice.txt", doc_format="text")
    assert exc.value.status_code == 422
    assert exc.value.code == "INVALID_LINE_ITEM"


def test_4agent_http_endpoints_ingest_bom_and_error_status_codes(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    ctx = LoomPulseAppContext(
        db_path=tmp_path / "test_agents.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        with urllib.request.urlopen(f"{base}/api/agents/samples", timeout=5) as resp:
            assert resp.status == 200
            samples_data = json.loads(resp.read().decode("utf-8"))
            assert len(samples_data["samples"]) == len(SAMPLE_INVOICES) == 3

        # 1. Valid JSON sample_id execution
        req = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=json.dumps({"sample_id": "smart_hardware_12sku"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["summary"]["total_skus"] == 12
            assert len(body["agents"]) == 4
            assert len(body["audit_fingerprint_sha256"]) == 64

        # 2. Raw text/csv upload directly to /api/agents/ingest-bom
        raw_csv = b"sku_code,product_name,materials,unit_price_usd,quantity,origin_country\nRAW-1,Stainless Tumbler,304 steel,7.20,800,CN\n"
        req_csv = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=raw_csv,
            headers={"Content-Type": "text/csv", "X-Filename": "direct.csv"},
            method="POST",
        )
        with urllib.request.urlopen(req_csv, timeout=5) as resp:
            assert resp.status == 200
            body_csv = json.loads(resp.read().decode("utf-8"))
            assert body_csv["lines"][0]["hs_code"] == "9617.00.1000"

        # 3. Empty content returns HTTP 400 (never 500)
        req_empty = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=json.dumps({"content": "   "}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_400:
            urllib.request.urlopen(req_empty, timeout=5)
        assert err_400.value.code == 400
        err_400.value.close()

        # 4. Negative unit price returns HTTP 422 (never 500)
        req_neg = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=json.dumps(
                {"content": "sku_code,product_name,unit_price_usd,quantity\nX1,Speaker,-5.00,100\n", "format": "csv"}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_422:
            urllib.request.urlopen(req_neg, timeout=5)
        assert err_422.value.code == 422
        err_422.value.close()

        # 5. Oversized HTTP payload (> MAX_PAYLOAD_BYTES * 2) returns 422 cleanly without reading unbounded body
        big_body = ("x" * (MAX_PAYLOAD_BYTES * 2 + 1024)).encode("utf-8")
        req_big = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=big_body,
            headers={"Content-Type": "text/plain"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_big:
            urllib.request.urlopen(req_big, timeout=5)
        assert err_big.value.code == 422
        err_big.value.close()
    finally:
        server.shutdown()
        server.server_close()


def test_4agent_excel_utf8_bom_and_trailing_blank_csv_rows() -> None:
    excel_csv = (
        "\ufeffsku_code,product_name,materials,unit_price_usd,quantity,origin_country\n"
        "EX-01,100W GaN Fast Wall Charger,GaN PCBA,12.00,500,CN\n"
        ",,,,,\n"
        "EX-02,Vacuum Insulated Stainless Steel Tumbler,304 steel,7.00,1000,CN\n"
        ",,,,,\n"
    )
    res = run_multi_agent_bom_pipeline(content=excel_csv, filename="excel_export.csv")
    assert res["detected_format"] == "csv"
    assert res["summary"]["total_skus"] == 2
    assert res["lines"][0]["sku_code"] == "EX-01"
    assert res["lines"][1]["sku_code"] == "EX-02"


def test_4agent_corridor_override_wins_over_json_default_while_preserving_line_dest() -> None:
    preset = SAMPLE_INVOICES_BY_ID["smart_hardware_12sku"]
    # Explicit default_target_market="EU-DE" must override JSON top-level "target_market": "US"
    res_eu = run_multi_agent_bom_pipeline(
        content=preset.content,
        filename=preset.filename,
        doc_format="json",
        default_target_market="EU-DE",
    )
    assert all(ln["target_market"] == "EU-DE" for ln in res_eu["lines"])

    # Per-line destination (Dest: EU-DE) in text manifest must still be respected even if default is JP
    ad_preset = SAMPLE_INVOICES_BY_ID["antidumping_high_tariff"]
    res_ad = run_multi_agent_bom_pipeline(
        content=ad_preset.content,
        filename=ad_preset.filename,
        doc_format="text",
        default_target_market="JP",
    )
    by_sku = {ln["sku_code"]: ln for ln in res_ad["lines"]}
    assert by_sku["AD-EBK-01"]["target_market"] == "EU-DE"
    assert by_sku["AD-SOL-02"]["target_market"] == "US"


def test_stress_50sku_portfolio_structure_and_baseline_math() -> None:
    assert len(PORTFOLIO_50_SKUS) == 50
    meta = list_portfolio_summary()
    assert meta["total_skus"] == 50
    assert len(meta["presets"]) == 3
    for vert in PORTFOLIO_CATEGORIES:
        assert meta["categories"][vert] == 10
    for spec in PORTFOLIO_50_SKUS:
        assert spec.hs_code in HS_BY_CODE

    base = run_tariff_stress_simulation(
        us_section301_shock_pct=0.0,
        eu_cbam_eur_per_ton=0.0,
        nearshore_logistics_premium_pct=10.0,
        target_margin_floor_pct=18.0,
    )
    assert base["summary"]["total_skus"] == 50
    assert base["summary"]["ebitda_exposure_usd"] == 0.0
    assert base["summary"]["shocked_cbam_levy_usd"] == 0.0
    assert len(base["waterfall"]) == 6
    assert len(base["category_breakdown"]) == 5
    assert len(base["top_urgent_skus"]) == 12


def test_stress_monotonicity_section301_cbam_and_nearshore_premium() -> None:
    # 1. Section 301 shock monotonicity (0 -> 20 -> 40 -> 60%)
    s_vals = [
        run_tariff_stress_simulation(us_section301_shock_pct=p, eu_cbam_eur_per_ton=0.0, nearshore_logistics_premium_pct=10.0)
        for p in (0.0, 20.0, 40.0, 60.0)
    ]
    exposures = [r["summary"]["ebitda_exposure_usd"] for r in s_vals]
    duties = [r["summary"]["shocked_total_duty_usd"] for r in s_vals]
    assert exposures[0] < exposures[1] < exposures[2] < exposures[3]
    assert duties[0] < duties[1] < duties[2] < duties[3]

    # 2. EU CBAM carbon levy monotonicity (0 -> 50 -> 120 EUR/t)
    c_vals = [
        run_tariff_stress_simulation(us_section301_shock_pct=0.0, eu_cbam_eur_per_ton=c, nearshore_logistics_premium_pct=10.0)
        for c in (0.0, 50.0, 120.0)
    ]
    cbam_levies = [r["summary"]["shocked_cbam_levy_usd"] for r in c_vals]
    assert cbam_levies[0] == 0.0
    assert cbam_levies[0] < cbam_levies[1] < cbam_levies[2]

    # 3. Nearshore logistics premium monotonicity (higher friction reduces rescue upside, always >= 0)
    n_vals = [
        run_tariff_stress_simulation(us_section301_shock_pct=35.0, eu_cbam_eur_per_ton=85.0, nearshore_logistics_premium_pct=n)
        for n in (0.0, 15.0, 35.0)
    ]
    rescues = [r["summary"]["rescued_margin_usd"] for r in n_vals]
    assert rescues[0] > rescues[1] > rescues[2] >= 0.0


def test_stress_custom_bom_items_and_deterministic_sha256() -> None:
    custom = [
        {"sku_code": "CB-1", "product_name": "100W GaN USB-C Wall Charger", "unit_price_usd": 11.5, "quantity": 5000, "origin_country": "CN"},
        {"sku_code": "CB-2", "product_name": "Performance Compression Yoga Leggings", "unit_price_usd": 9.8, "quantity": 6000, "origin_country": "CN"},
    ]
    r1 = run_tariff_stress_simulation(35.0, 80.0, 10.0, 20.0, custom_items=custom)
    r2 = run_tariff_stress_simulation(35.0, 80.0, 10.0, 20.0, custom_items=custom)
    r3 = run_tariff_stress_simulation(36.0, 80.0, 10.0, 20.0, custom_items=custom)
    assert r1["source_mode"] == "active-4agent-bom"
    assert r1["summary"]["total_skus"] == 2
    assert len(r1["stress_fingerprint_sha256"]) == 64
    assert r1["stress_fingerprint_sha256"] == r2["stress_fingerprint_sha256"]
    assert r1["stress_fingerprint_sha256"] != r3["stress_fingerprint_sha256"]


def test_stress_extreme_and_invalid_parameter_rejection() -> None:
    for kwargs in (
        {"us_section301_shock_pct": -5.0},
        {"us_section301_shock_pct": 150.0},
        {"eu_cbam_eur_per_ton": -1.0},
        {"eu_cbam_eur_per_ton": 900.0},
        {"nearshore_logistics_premium_pct": -2.0},
        {"target_margin_floor_pct": 95.0},
        {"us_section301_shock_pct": float("nan")},
        {"us_section301_shock_pct": float("inf")},
        {"us_section301_shock_pct": True},
        {"custom_items": []},
    ):
        with pytest.raises(StressTestValidationError):
            run_tariff_stress_simulation(**kwargs)  # type: ignore[arg-type]


def test_stress_waterfall_conservation_and_non_negative_rescue() -> None:
    res = run_tariff_stress_simulation(45.0, 100.0, 12.0, 20.0)
    wf = {w["id"]: w["amount_usd"] for w in res["waterfall"]}
    assert wf["baseline_ebitda"] + wf["sec301_shock"] + wf["eu_cbam_levy"] == pytest.approx(wf["shocked_ebitda"], abs=0.05)
    assert wf["shocked_ebitda"] + wf["ai_reroute_rescue"] == pytest.approx(wf["post_rescue_ebitda"], abs=0.05)
    assert all(s["rescued_margin_usd"] >= 0.0 for s in res["skus"])
    assert res["summary"]["breached_after_reroute_count"] <= res["summary"]["breached_before_reroute_count"]


def test_compliance_pdf_agent_pipeline_multipage_valid_and_sha256(tmp_path: pathlib.Path) -> None:
    preset = SAMPLE_INVOICES_BY_ID["smart_hardware_12sku"]
    pipe_res = run_multi_agent_bom_pipeline(content=preset.content, filename=preset.filename, doc_format="json")
    pdf_bytes = generate_agent_pipeline_pdf(pipe_res)

    assert pdf_bytes.startswith(b"%PDF-1.4\n")
    assert pdf_bytes.endswith(b"%%EOF\n")
    assert len(pdf_bytes) > 6000
    assert pdf_bytes.count(b"/Type /Page\n") + pdf_bytes.count(b"/Type /Page ") >= 2
    assert pipe_res["audit_fingerprint_sha256"].encode("ascii") in pdf_bytes
    assert b"8518.22.0000" in pdf_bytes
    assert b"xref\n" in pdf_bytes and b"startxref\n" in pdf_bytes

    out_pdf = tmp_path / "agent_dossier.pdf"
    out_pdf.write_bytes(pdf_bytes)
    assert out_pdf.stat().st_size == len(pdf_bytes)


def test_compliance_pdf_tariff_stress_multipage_valid_and_sha256() -> None:
    stress_res = run_tariff_stress_simulation(35.0, 85.0, 10.0, 20.0)
    pdf_bytes = generate_tariff_stress_pdf(stress_res)

    assert pdf_bytes.startswith(b"%PDF-1.4\n")
    assert pdf_bytes.endswith(b"%%EOF\n")
    assert len(pdf_bytes) > 5000
    assert pdf_bytes.count(b"/Type /Page ") >= 2
    assert stress_res["stress_fingerprint_sha256"].encode("ascii") in pdf_bytes
    assert b"CFO Portfolio" in pdf_bytes or b"CFO EBITDA Bridge Waterfall" in pdf_bytes


def test_stress_and_pdf_http_endpoints_end_to_end(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    ctx = LoomPulseAppContext(
        db_path=tmp_path / "test_v5.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. GET /api/stress/portfolio
        with urllib.request.urlopen(f"{base}/api/stress/portfolio", timeout=5) as resp:
            assert resp.status == 200
            port_data = json.loads(resp.read().decode("utf-8"))
            assert port_data["total_skus"] == 50

        # 2. POST /api/stress/simulate (valid)
        req_sim = urllib.request.Request(
            f"{base}/api/stress/simulate",
            data=json.dumps(
                {
                    "us_section301_shock_pct": 40.0,
                    "eu_cbam_eur_per_ton": 90.0,
                    "nearshore_logistics_premium_pct": 10.0,
                    "target_margin_floor_pct": 20.0,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_sim, timeout=5) as resp:
            assert resp.status == 200
            sim_body = json.loads(resp.read().decode("utf-8"))
            assert sim_body["summary"]["total_skus"] == 50
            assert sim_body["summary"]["rescuedMarginUsd"] > 100000.0

        # 3. POST /api/stress/simulate (negative shock -> HTTP 422, never 500)
        req_bad_sim = urllib.request.Request(
            f"{base}/api/stress/simulate",
            data=json.dumps({"us_section301_shock_pct": -15.0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_sim:
            urllib.request.urlopen(req_bad_sim, timeout=5)
        assert err_sim.value.code == 422
        err_sim.value.close()

        # 4. POST /api/compliance/export-pdf (agent_pipeline)
        req_pdf_agent = urllib.request.Request(
            f"{base}/api/compliance/export-pdf",
            data=json.dumps({"report_type": "agent_pipeline", "sample_id": "antidumping_high_tariff"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_pdf_agent, timeout=5) as resp:
            assert resp.status == 200
            assert "application/pdf" in resp.headers.get("Content-Type", "")
            sha_hdr = resp.headers.get("X-Audit-SHA256", "")
            raw_pdf = resp.read()
            assert len(sha_hdr) == 64
            assert raw_pdf.startswith(b"%PDF-1.4\n")
            assert sha_hdr.encode("ascii") in raw_pdf

        # 5. POST /api/compliance/export-pdf (tariff_stress)
        req_pdf_stress = urllib.request.Request(
            f"{base}/api/compliance/export-pdf",
            data=json.dumps({"report_type": "tariff_stress", "stress_result": sim_body}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_pdf_stress, timeout=5) as resp:
            assert resp.status == 200
            assert "application/pdf" in resp.headers.get("Content-Type", "")
            sha_hdr2 = resp.headers.get("X-Audit-SHA256", "")
            raw_pdf2 = resp.read()
            assert sha_hdr2 == sim_body["stress_fingerprint_sha256"]
            assert raw_pdf2.startswith(b"%PDF-1.4\n")
            assert sha_hdr2.encode("ascii") in raw_pdf2

        # 6. POST /api/compliance/export-pdf (invalid report_type -> HTTP 400)
        req_bad_type = urllib.request.Request(
            f"{base}/api/compliance/export-pdf",
            data=json.dumps({"report_type": "unsupported_format"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err_type:
            urllib.request.urlopen(req_bad_type, timeout=5)
        assert err_type.value.code == 400
        err_type.value.close()

        # 7. POST /api/compliance/export-pdf (malformed direct report payload -> HTTP 422, never 500)
        for bad_payload in (
            {"report_type": "agent_pipeline", "pipeline_result": {"summary": "bad", "lines": "bad", "audit_fingerprint_sha256": "abc"}},
            {"report_type": "tariff_stress", "stress_result": {"summary": 123, "params": {}, "stress_fingerprint_sha256": "abc"}},
            {"report_type": "tariff_stress", "custom_items": "not-a-list"},
        ):
            req_malformed = urllib.request.Request(
                f"{base}/api/compliance/export-pdf",
                data=json.dumps(bad_payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as err_mal:
                urllib.request.urlopen(req_malformed, timeout=5)
            assert err_mal.value.code == 422
            err_mal.value.close()
    finally:
        server.shutdown()
        server.server_close()


def test_stress_custom_sku_optional_numeric_validation_and_fob_fallback() -> None:
    # Explicit None unit_price_usd falls back cleanly to fob_usd
    ok = run_tariff_stress_simulation(
        35.0,
        80.0,
        10.0,
        20.0,
        custom_items=[
            {"sku_code": "FB-1", "product_name": "GaN 100W Wall Charger", "unit_price_usd": None, "fob_usd": 12.0, "quantity": None, "annual_units": 2000}
        ],
    )
    assert ok["summary"]["total_skus"] == 1
    assert ok["summary"]["total_annual_units"] == 2000

    # Invalid optional numeric fields must raise StressTestValidationError (422), never raw ValueError (500)
    for bad_item in (
        {"product_name": "GaN Charger", "unit_price_usd": 12.0, "quantity": 100, "weight_kg": "not-a-number"},
        {"product_name": "GaN Charger", "unit_price_usd": 12.0, "quantity": 100, "retail_price_usd": -20.0},
        {"product_name": "GaN Charger", "unit_price_usd": 12.0, "quantity": 100, "carbon_kg_per_unit": float("nan")},
        {"product_name": "GaN Charger", "unit_price_usd": 12.0, "quantity": 100, "weight_kg": True},
    ):
        with pytest.raises(StressTestValidationError) as exc:
            run_tariff_stress_simulation(35.0, 80.0, 10.0, 20.0, custom_items=[bad_item])
        assert exc.value.status_code == 422


def test_compliance_pdf_snake_case_summary_alias_compatibility() -> None:
    preset = SAMPLE_INVOICES_BY_ID["fast_fashion_bom"]
    pipe_res = run_multi_agent_bom_pipeline(content=preset.content, filename=preset.filename, doc_format="csv")
    pipe_res["summary"].pop("totalSavingsUsd", None)
    pdf_bytes = generate_agent_pipeline_pdf(pipe_res)
    assert pdf_bytes.startswith(b"%PDF-1.4\n")
    assert pipe_res["audit_fingerprint_sha256"].encode("ascii") in pdf_bytes


def test_usmca_and_evfta_regional_value_content_rvc_constraints() -> None:
    # 1. USMCA MX -> US with RVC >= 62.5% qualifies for 0% preferential MFN + 0% Sec. 301
    hs_knit = HS_BY_CODE["6110.20.2069"]
    mx_qualified = calculate_market_economics(
        LandedCostInput(
            sku_code="RVC-MX-PASS",
            product_name="Fleece Hoodie",
            hs_code="6110.20.2069",
            fob_usd=13.0,
            retail_price_usd=68.0,
            weight_kg=0.6,
            origin_country="MX",
            regional_value_content_pct=65.0,
            substantial_transformation_verified=True,
        ),
        hs_knit,
        "US",
    )
    assert mx_qualified["rvc_qualified"] is True
    assert mx_qualified["rvc_required_pct"] == 62.5
    assert mx_qualified["effective_duty_rate_pct"] == 0.0

    # 2. USMCA MX -> US with RVC shortfall (< 62.5%) forfeits 0% FTA preference and pays MFN
    mx_shortfall = calculate_market_economics(
        LandedCostInput(
            sku_code="RVC-MX-FAIL",
            product_name="Fleece Hoodie",
            hs_code="6110.20.2069",
            fob_usd=13.0,
            retail_price_usd=68.0,
            weight_kg=0.6,
            origin_country="MX",
            regional_value_content_pct=45.0,
            substantial_transformation_verified=True,
        ),
        hs_knit,
        "US",
    )
    assert mx_shortfall["rvc_qualified"] is False
    assert mx_shortfall["effective_duty_rate_pct"] == pytest.approx(hs_knit.mfn_rates["US"] * 100.0, abs=0.05)

    # 3. EVFTA VN -> EU-DE requires >= 50.0% RVC / double transformation
    vn_shortfall = calculate_market_economics(
        LandedCostInput(
            sku_code="RVC-VN-FAIL",
            product_name="Fleece Hoodie",
            hs_code="6110.20.2069",
            fob_usd=13.0,
            retail_price_usd=68.0,
            weight_kg=0.6,
            origin_country="VN",
            regional_value_content_pct=30.0,
            substantial_transformation_verified=True,
        ),
        hs_knit,
        "EU-DE",
    )
    assert vn_shortfall["rvc_qualified"] is False
    assert vn_shortfall["rvc_required_pct"] == 50.0
    assert vn_shortfall["effective_duty_rate_pct"] == pytest.approx(hs_knit.mfn_rates["EU-DE"] * 100.0, abs=0.05)


def test_honest_local_mode_and_real_azure_wiring_hooks(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    for var in (
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_OPENAI_DEPLOYMENT",
        "AZURE_SEARCH_ENDPOINT",
        "AZURE_SEARCH_API_KEY",
        "AZURE_COSMOS_ENDPOINT",
        "AZURE_COSMOS_KEY",
        "AZURE_STORAGE_ACCOUNT",
        "AZURE_STORAGE_SAS_TOKEN",
        "AZURE_SERVICEBUS_NAMESPACE",
        "AZURE_SERVICEBUS_SAS_KEY",
        "AZURE_KEYVAULT_URI",
        "AZURE_APIM_GATEWAY_URL",
        "AZURE_APIM_SUBSCRIPTION_KEY",
        "AZURE_SWA_HOSTNAME",
        "CONTAINER_APP_NAME",
        "CONTAINER_APP_REVISION",
        "APPLICATIONINSIGHTS_CONNECTION_STRING",
    ):
        monkeypatch.delenv(var, raising=False)

    ctx = LoomPulseAppContext(
        db_path=tmp_path / "honest.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    archive_calls: list[str] = []
    cosmos_calls: list[str] = []
    search_calls: list[str] = []
    orig_archive = ctx.azure.archive_dossier_blob
    orig_cosmos = ctx.azure.replicate_audit_to_cosmos
    orig_search = ctx.azure.query_tariff_search_index

    def spy_archive(filename: str, content: str | bytes, content_type: str) -> dict:
        archive_calls.append(filename)
        return orig_archive(filename, content, content_type)

    def spy_cosmos(audit_id: str, document: dict) -> dict:
        cosmos_calls.append(audit_id)
        return orig_cosmos(audit_id, document)

    def spy_search(query: str, top: int = 5) -> dict:
        search_calls.append(query)
        return orig_search(query, top=top)

    monkeypatch.setattr(ctx.azure, "archive_dossier_blob", spy_archive)
    monkeypatch.setattr(ctx.azure, "replicate_audit_to_cosmos", spy_cosmos)
    monkeypatch.setattr(ctx.azure, "query_tariff_search_index", spy_search)

    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    try:
        # 1. Offline status must honestly report Local Deterministic Mode (Azure-Ready)
        with urllib.request.urlopen(f"{base}/api/v1/azure/status", timeout=5) as resp:
            status_body = json.loads(resp.read().decode("utf-8"))
        assert status_body["runtime_profile"] == "Local Deterministic Mode (Azure-Ready)"
        assert status_body["live_cloud_connected"] == 0
        assert all(s["mode"] == "Local Deterministic Mode (Azure-Ready)" for s in status_body["services"])

        # 2. 4-Agent pipeline offline must NOT claim Azure AI Document Intelligence or Key Vault HSM
        req_pipe = urllib.request.Request(
            f"{base}/api/agents/ingest-bom",
            data=json.dumps({"sample_id": "smart_hardware_12sku", "use_llm": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_pipe, timeout=5) as resp:
            pipe_body = json.loads(resp.read().decode("utf-8"))
        assert pipe_body["runtime_mode"] == "Local Deterministic Mode (Azure-Ready)"
        for ag in pipe_body["agents"]:
            assert "Document Intelligence" not in ag["azure_service"]
            assert "Key Vault HSM" not in ag["azure_service"]
            assert "Local Deterministic Mode (Azure-Ready)" in ag["azure_service"]

        # 3. HS catalog search consumes query_tariff_search_index()
        with urllib.request.urlopen(f"{base}/api/v1/hs-catalog?q=earbuds", timeout=5) as resp:
            cat_body = json.loads(resp.read().decode("utf-8"))
        assert cat_body["search_mode"] == "Local Deterministic Mode (Azure-Ready)"
        assert "earbuds" in search_calls

        # 4. export-pdf must invoke archive_dossier_blob(), replicate_audit_to_cosmos(), and attest_dossier_signature()
        req_pdf = urllib.request.Request(
            f"{base}/api/compliance/export-pdf",
            data=json.dumps({"report_type": "agent_pipeline", "pipeline_result": pipe_body}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_pdf, timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("X-Blob-Provider") == "local-deterministic-vault"
            assert resp.headers.get("X-Cosmos-Provider") == "local-sqlite-ledger"
            assert resp.headers.get("X-KeyVault-Mode") == "Local Deterministic Mode (Azure-Ready)"
        assert any(fn.endswith(".pdf") for fn in archive_calls)
        assert any(cid.startswith("PDF-") for cid in cosmos_calls)
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    "endpoint,raw_body,expected_statuses",
    [
        # --- /api/v1/simulate adversarial cases ---
        ("/api/v1/simulate", b'{"fob_usd": null}', (400, 422)),
        ("/api/v1/simulate", b'{"annual_units": null}', (400, 422)),
        ("/api/v1/simulate", b'{"fob_usd": -50}', (400, 422)),
        ("/api/v1/simulate", b'{"fob_usd": 0}', (400, 422)),
        ("/api/v1/simulate", b'{"fob_usd": NaN}', (400, 422)),
        ("/api/v1/simulate", b'{"retail_price_usd": Infinity}', (400, 422)),
        ("/api/v1/simulate", b'{"fob_usd": "not-a-number"}', (400, 422)),
        ("/api/v1/simulate", b'{"annual_units": true}', (400, 422)),
        # --- /api/v1/skus/audit adversarial cases ---
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "fob_usd": null}', (400, 422)),
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "annual_units": -10}', (400, 422)),
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "certifications_held": 123}', (400, 422)),
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "target_markets": 123}', (400, 422)),
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "target_markets": []}', (400, 422)),
        ("/api/v1/skus/audit", b'{"product_name": "GaN Charger", "label_languages_ready": "English"}', (400, 422)),
        # --- /api/v1/batch/csv adversarial cases ---
        ("/api/v1/batch/csv", b'{"csv_text": null}', (400, 422)),
        (
            "/api/v1/batch/csv",
            json.dumps({"csv_text": "sku_code,product_name,fob_usd,annual_units\nB1,GaN Charger,abc,500\n"}).encode("utf-8"),
            (400, 422),
        ),
        (
            "/api/v1/batch/csv",
            json.dumps({"csv_text": "sku_code,product_name,fob_usd,annual_units\nB2,GaN Charger,12.5,not_int\n"}).encode("utf-8"),
            (400, 422),
        ),
        (
            "/api/v1/batch/csv",
            json.dumps({"csv_text": "sku_code,product_name,fob_usd,annual_units\nB3,GaN Charger,-10,500\n"}).encode("utf-8"),
            (400, 422),
        ),
        # --- /api/stress/simulate adversarial cases ---
        ("/api/stress/simulate", b'{"us_section301_shock_pct": null}', (400, 422)),
        ("/api/stress/simulate", b'{"eu_cbam_eur_per_ton": "invalid"}', (400, 422)),
        ("/api/stress/simulate", b'{"us_section301_shock_pct": NaN}', (400, 422)),
        ("/api/stress/simulate", b'{"custom_items": [{"product_name": "X", "unit_price_usd": -5, "quantity": 10}]}', (400, 422)),
        # --- Malformed JSON / non-object JSON ---
        ("/api/v1/simulate", b'[1, 2, 3]', (400, 422)),
        ("/api/v1/skus/audit", b'{broken json', (400, 422)),
    ],
)
def test_adversarial_http_fuzz_never_500_or_nan(
    endpoint: str,
    raw_body: bytes,
    expected_statuses: tuple[int, ...],
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    ctx = LoomPulseAppContext(
        db_path=tmp_path / "fuzz.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}{endpoint}"

    try:
        req = urllib.request.Request(
            url,
            data=raw_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(req, timeout=5)
        with err.value as e:
            assert e.code in expected_statuses
            err_json = json.loads(e.read().decode("utf-8"))
        assert isinstance(err_json.get("error"), str) and err_json["error"]
    finally:
        server.shutdown()
        server.server_close()


def test_max_payload_bytes_rejected_cleanly_across_json_endpoints(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOOMPULSE_QUIET_LOGS", "1")
    monkeypatch.setenv("LOOMPULSE_LLM_OFFLINE", "1")
    ctx = LoomPulseAppContext(
        db_path=tmp_path / "oversize.db",
        artifact_dir=tmp_path / "dossiers",
        static_dir=tmp_path / "no_static",
    )
    server = create_server(host="127.0.0.1", port=0, context=ctx)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"

    oversized_json = json.dumps({"product_name": "A" * (MAX_PAYLOAD_BYTES + 2048)}).encode("utf-8")
    try:
        for ep in ("/api/v1/simulate", "/api/v1/skus/audit", "/api/v1/batch/csv", "/api/stress/simulate"):
            req = urllib.request.Request(
                f"{base}{ep}",
                data=oversized_json,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as err:
                urllib.request.urlopen(req, timeout=5)
            with err.value as e:
                assert e.code == 422
                payload = json.loads(e.read().decode("utf-8"))
            assert payload["code"] == "PAYLOAD_TOO_LARGE"
    finally:
        server.shutdown()
        server.server_close()



