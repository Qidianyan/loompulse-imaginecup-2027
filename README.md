# LoomPulse AI — Autonomous Cross-Border Supply-Chain, Tariff & Compliance Copilot

**Built by Shanghai Elidot Technology Co., Ltd. (奇点砚 ELIDOT) for Microsoft for Startups Imagine Cup 2027 (V6 Championship Release).**

LoomPulse AI eliminates the 14–22% gross margin erosion caused by HS-10 misclassification, US Section 301 & EU CBAM tariff shocks, anti-dumping traps, and fragmented multi-market compliance holds across **8 global trade corridors** (`US`, `EU-DE`, `UK`, `JP`, `SA`, `AE`, `AU`, `MX`).

## Core Capabilities (V6 Full-Stack Verified)
1. **4-Agent Autonomous BOM & Commercial Invoice Pipeline (`POST /api/agents/ingest-bom`)**: Drag-and-drop CSV (Excel UTF-8 BOM safe), JSON, or raw commercial invoice text (up to 100 SKUs) orchestrated across 4 specialized Azure AI stages in ~3.0 ms with WCO GRI 1–6 citations, USMCA/EVFTA/UKVFTA/CPTPP savings (`$59,734` saved on 12-SKU hardware packing list), AD/CVD + IATA UN3480 + WTO Art. 17 undervaluation guards, and a canonical 64-hex SHA-256 audit seal.
2. **50-SKU Macro Tariff Shock Stress Lab (`POST /api/stress/simulate`)**: Stress-tests a flagship 50-SKU retail portfolio ($38.23M annual GMV across 5 verticals) or the active 4-Agent BOM against live US Section 301 (+0–60%), EU CBAM (EUR 0–120/tCO2e), nearshore logistics premium (+0–40%), and CFO margin floor (5–45%) sliders—visualizing AI VN/MX/IN origin rescue (`+$4.33M`, breaches `5 → 1`) in a pure-SVG CFO EBITDA Bridge Waterfall.
3. **Zero-Dependency SHA-256 Multi-Page Compliance PDF Engine (`POST /api/compliance/export-pdf`)**: Pure Python stdlib `%PDF-1.4` vector compiler exporting broker-ready multi-page compliance & tariff-stress dossiers with `X-Audit-SHA256` attestation headers.
4. **8-Corridor Single-SKU Landed-Cost Simulator, Regulatory Auditor & 10-Service Azure Console**: Live FOB/freight/CIF/duty/VAT/Break-Even ROAS modeling, clause-level GPSR/CPSIA/UKCA/SABER/PSE/RCM/NOM checks, async Service Bus CSV batch queues, and OpenTelemetry span telemetry.

## Repository Structure
- `backend/` — Python 3 REST API (`app/server.py`), 4-Agent BOM pipeline (`app/multi_agent_pipeline.py`), 50-SKU tariff stress tester (`app/tariff_stress_tester.py`), pure-Python multi-page PDF compiler (`app/compliance_pdf.py`), live OpenAI-compatible & Azure OpenAI LLM reasoning engine (`llm_engine.py`), 46-entry HS-10 & regulatory knowledge base (`app/hs_knowledge.py`), 8-market landed-cost engine (`app/tariff_engine.py`), compliance auditor (`app/compliance_engine.py`), 10-service Azure adapters (`app/azure_adapters.py`), SQLite ledger (`app/database.py`), `Dockerfile`, and `28/28` `pytest` suite (`tests/test_loompulse_backend.py`).
- `frontend/` — Swiss pure-white minimal React 19 + TypeScript + Vite 5-tab application (`TariffSimulator`, `AgentPipelineStudio`, `TariffShockStudio`, `ComplianceAuditor`, `AzureCloudConsole`) with `11/11` Vitest contracts and 5-route `sloplint` 8-viewport verification (`0 FAIL, 0 REFLEX, 0 WARN`).
- `infra/` — Deployable 10-service Azure Bicep IaC (`main.bicep` with Key Vault Managed Identity RBAC, `parameters.prod.json`, `deploy_azure_10_services.sh`, `azure_10_services_cost_plan.md` — `$306.20/mo`, every service `>= $3.20/mo`).
- `scripts/` — Playwright Chromium E2E & 12-page Pitch Deck PDF exporter (`verify_e2e_and_pdf.py`) and live-recorded 1080p ZONOS3-Mini studio demo video builder (`build_demo_video.py`).

## Local Quickstart & Verification
```bash
# 1. Run Backend Test Suite (28/28 passed)
cd backend && pytest -v

# 2. Run Frontend Typecheck, Vitest (11/11 passed) & Production Build
cd frontend && npx tsc --noEmit && npm test && npm run build

# 3. Start Local Full-Stack Server (serves built SPA + live API on :8765)
cd backend && python3 -m app.server
```

## Production Azure Cloud Deployment (10 Unique Services)
```bash
export AZURE_SUBSCRIPTION_ID="<your-microsoft-for-startups-subscription-id>"
chmod +x infra/deploy_azure_10_services.sh
./infra/deploy_azure_10_services.sh
```
