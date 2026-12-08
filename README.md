# LoomPulse AI — Autonomous Cross-Border Supply-Chain, Tariff & Compliance Copilot

**Built by ELIDOT (Singapore · UTC+8) for Microsoft for Startups Imagine Cup 2027 (Retail Track).**

LoomPulse AI models pre-shipment cross-border gross-margin exposure caused by HS-10 misclassification, US Section 301 & EU CBAM tariff shocks, anti-dumping traps, USMCA/EVFTA Regional Value Content (RVC) origin rules, and fragmented multi-market product safety rules across **8 global trade corridors** (`US`, `EU-DE`, `UK`, `JP`, `SA`, `AE`, `AU`, `MX`).

> **Runtime Mode Honesty**: Local sessions without bound Azure credentials execute in **`Local Deterministic Mode (Azure-Ready)`** on Python + SQLite (with optional live Azure AI Foundry / Azure OpenAI or OpenAI-compatible reasoning when `use_llm=true`). Live Azure deployments bind all 10 Azure services via `azure.yaml` (`azd`) + `infra/main.bicep` + `infra/deploy_azure_10_services.sh`.

## Core Capabilities
1. **4-Agent Autonomous BOM & Commercial Invoice Pipeline (`POST /api/agents/ingest-bom`)**: Drag-and-drop CSV (Excel UTF-8 BOM safe), JSON, or raw commercial invoice text (up to 100 SKUs) orchestrated across 4 auditable stages (Structured BOM Parser → WCO GRI 1–6 HS Classifier with optional `use_llm=true` 15 s reasoning & Azure AI Search → 8-Country FTA & RVC Optimizer → AD/CVD + IATA UN3480 + WTO Art. 17 Compliance Verifier with SHA-256 sealing).
2. **50-SKU Macro Tariff Shock Stress Lab (`POST /api/stress/simulate`)**: Stress-tests a modeled 50-SKU retail portfolio ($38.23M modeled annual GMV across 5 verticals) or the active 4-Agent BOM against live US Section 301 (+0–60%), EU CBAM (EUR 0–120/tCO2e), nearshore logistics premium (+0–40%), and CFO margin floor (5–45%) sliders—visualizing AI VN/MX/IN origin rescue (subject to RVC rules) in a pure-SVG CFO EBITDA Bridge Waterfall.
3. **Zero-Dependency SHA-256 Multi-Page Compliance PDF Engine (`POST /api/compliance/export-pdf`)**: Pure Python stdlib `%PDF-1.4` vector compiler exporting broker-ready multi-page compliance & tariff-stress dossiers with `X-Audit-SHA256`, invoking Azure Blob archival, Key Vault HMAC attestation, and Cosmos DB replication.
4. **8-Corridor Single-SKU Landed-Cost Simulator, Regulatory Auditor & 10-Service Azure Console**: Live FOB/freight/CIF/duty/VAT/Break-Even ROAS modeling with USMCA/EVFTA RVC checks, clause-level GPSR/CPSIA/UKCA/SABER/PSE/RCM/NOM checks, async Service Bus CSV batch queues, and strict HTTP 400/422 payload boundary guards.

## Repository Structure
- `backend/` — Python 3 REST API (`app/server.py`), strict input validators (`app/validation.py`), 4-Agent BOM pipeline (`app/multi_agent_pipeline.py`), 50-SKU tariff stress tester (`app/tariff_stress_tester.py`), pure-Python multi-page PDF compiler (`app/compliance_pdf.py`), LLM reasoning engine (`llm_engine.py`, 15 s timeout), 46-entry HS-10 knowledge base (`app/hs_knowledge.py`), 8-market & RVC engine (`app/tariff_engine.py`), compliance auditor (`app/compliance_engine.py`), 10-service Azure adapters (`app/azure_adapters.py`), SQLite ledger (`app/database.py`), `Dockerfile` (installing `requirements.txt`), and `pytest -W error` suite (`tests/test_loompulse_backend.py`).
- `frontend/` — Swiss pure-white minimal React 19 + TypeScript + Vite 5-tab application (`TariffSimulator`, `AgentPipelineStudio`, `TariffShockStudio`, `ComplianceAuditor`, `AzureCloudConsole`) with Vitest unit contracts and 390px mobile zero-overflow responsive tables.
- `azure.yaml` — Azure Developer CLI (`azd`) manifest binding `api` (Azure Container Apps) and `web` (Azure Static Web Apps) directly to `infra/main.bicep`.
- `infra/` — Deployable 10-service Azure Bicep IaC (`main.bicep` with Key Vault secrets, Managed Identity RBAC, all 10 service env vars, `azd-service-name` tags, and SWA `linkedBackends`, `parameters.prod.json`, `deploy_azure_10_services.sh`, `azure_10_services_cost_plan.md`).
- `scripts/` — Playwright Chromium E2E & 12-page Pitch Deck PDF exporter (`verify_e2e_and_pdf.py`) and 135–165s live-recorded 1080p ZONOS3-Mini studio demo video builder (`build_demo_video.py`).

## Local Quickstart & Verification
```bash
# 1. Run Backend Test & Fuzz Suite (with warnings treated as errors)
cd backend && pytest -W error -v

# 2. Run Frontend Typecheck, Vitest & Production Build
cd frontend && npx tsc --noEmit && npm test && npm run build

# 3. Start Local Full-Stack Server (serves built SPA + live API on :8088)
cd backend && python3 -m app.server
```

## Production Azure Cloud Deployment (10 Unique Services)
```bash
# Option A: One-command deployment, AI Search seeding, SWA deploy & health verification
export AZURE_SUBSCRIPTION_ID="<your-microsoft-for-startups-subscription-id>"
chmod +x infra/deploy_azure_10_services.sh
./infra/deploy_azure_10_services.sh

# Option B: Azure Developer CLI (azd) — main.bicep uses resourceGroup targetScope
azd auth login
azd env new loompulse-prod
azd env set AZURE_RESOURCE_GROUP rg-loompulse-prod-eus2
azd up
```
