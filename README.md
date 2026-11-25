# LoomPulse AI — Autonomous Cross-Border Supply-Chain, Tariff & Compliance Copilot

**Built by Shanghai Elidot Technology Co., Ltd. (奇点砚 ELIDOT) for Microsoft for Startups Imagine Cup 2027.**

LoomPulse AI helps cross-border DTC and B2B retail brands eliminate the 14–22% gross margin erosion caused by HS-10 misclassification, sudden tariff shocks, and fragmented multi-market compliance blocks across **8 global trade corridors** (`US`, `EU-DE`, `UK`, `JP`, `SA`, `AE`, `AU`, `MX`).

## Repository Structure
- `backend/` — Python 3 REST API server (`app/server.py`), live OpenAI-compatible & Azure OpenAI LLM reasoning engine (`llm_engine.py`), 46-entry HS-10 & regulatory knowledge base (`app/hs_knowledge.py`), 8-market landed-cost engine (`app/tariff_engine.py`), autonomous compliance auditor & Customs Dossier renderer (`app/compliance_engine.py`), 10-service Microsoft Azure adapter hub (`app/azure_adapters.py`), SQLite local durable ledger (`app/database.py`), and `pytest` suite (`tests/test_loompulse_backend.py`).
- `frontend/` — Swiss Private Bank pure-white minimal React + TypeScript + Vite SaaS application (`#FFFFFF` / `#F6F7F8` / `#111111` / `#0F7B4F` / `#E5531A`) with Vitest unit contracts (`TariffSimulator`, `ComplianceAuditor`, `AzureCloudConsole`).
- `infra/` — Deployable 10-service Azure Bicep IaC (`main.bicep`, `parameters.prod.json`, `deploy_azure_10_services.sh`, `azure_10_services_cost_plan.md`).
- `scripts/` — End-to-end Playwright Chromium verification, screenshot capture, Pitch Deck PDF renderer, and 1080p product demo video builder.

## Local Quickstart (100% Live Real Runtime)
```bash
# 1. Start Backend API (SQLite + 46 HS codes + 8 markets + 10 Azure adapters)
cd backend && python3 -m app.server

# 2. Run Backend Test Suite
pytest -v backend/tests/test_loompulse_backend.py

# 3. Run Frontend Dev Server
cd frontend && npm install && npm run dev
```

## Production Azure Cloud Deployment (10 Unique Services)
```bash
export AZURE_SUBSCRIPTION_ID="<your-microsoft-for-startups-subscription-id>"
chmod +x infra/deploy_azure_10_services.sh
./infra/deploy_azure_10_services.sh
```
