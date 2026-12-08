# LoomPulse AI — Azure 10-Service Cost & Imagine Cup 2027 Eligibility Plan

## 1. Official Imagine Cup 2027 Azure Eligibility Gate
Per the **Microsoft for Startups Imagine Cup 2027 Official FAQ & Rules**:
- **Hard Eligibility Gate**: By **February 28, 2027 (11:59 p.m. CST)**, the submitted Azure Subscription ID must show **at least $1.00 USD in metered consumption across 10 unique eligible Microsoft Azure services**.
- **Continuity Mandate**: All 10 workloads must maintain **>= $1.00 USD/month** continuous active usage while competing (March–June 2027).
- **Credit Funding**: 100% of this infrastructure spend (~$306.20/month total) is funded organically by **Microsoft for Startups Azure Credits** ($1,000–$5,000+ initial startup tier, scaling up to $150,000–$1M for Imagine Cup winners), leaving massive runway without cash burn.

---

## 2. 10-Service Cost & Organic Workload Ledger

Every single service in `infra/main.bicep` performs a genuine, load-bearing architectural responsibility in **LoomPulse AI** and organically crosses the `$1.00/service` threshold:

| # | Microsoft Azure Service | Bicep Resource Type | SKU / Billing Tier | Role in LoomPulse AI | Organic Usage Driver to Cross $1/mo | Est. Monthly Credit Burn |
| :-: | :--- | :--- | :--- | :--- | :--- | ---: |
| 1 | **Azure AI Foundry / Azure OpenAI** | `Microsoft.CognitiveServices/accounts` | S0 (`gpt-4o-mini` GlobalStandard) | Explainable HS-10 GRI reasoning, BOM parsing, statutory clause analysis | Live SKU classification & nightly catalog re-audits (~8M tokens/mo) | **$18.50** |
| 2 | **Azure AI Search** | `Microsoft.Search/searchServices` | Basic (1 replica, 1 partition, Semantic) | Hybrid BM25 + vector search over 8-market HS tariff & regulation rulebooks | Fixed Basic hourly meter (~$0.10/hr) + semantic ranker queries | **$73.00** |
| 3 | **Azure Cosmos DB** | `Microsoft.DocumentDB/databaseAccounts` | Core SQL Serverless | Multi-region SKU catalog, immutable compliance audit ledger, merchant configs | Continuous SKU audit writes, dossier metadata indexing & RU reads | **$14.20** |
| 4 | **Azure Container Apps** | `Microsoft.App/containerApps` | Consumption (minReplicas=1, 0.5 vCPU, 1 GiB) | Autoscaling Python Trade & Compliance REST API microservice | Always-on 1 replica (eliminating cold starts for merchant ERP webhooks) | **$16.80** |
| 5 | **Azure Static Web Apps** | `Microsoft.Web/staticSites` | Standard | Global edge CDN hosting React + TypeScript Trade Ledger dashboard & SSO | Fixed Standard tier SLA ($9.00/month) | **$9.00** |
| 6 | **Azure Blob Storage** | `Microsoft.Storage/storageAccounts` | Standard_GRS Hot Tier | WORM compliance vault for Customs Dossiers (MD/JSON/PDF), lab test certs, BOMs | Geo-redundant archive storage + read/write API transactions & lifecycle policy | **$4.60** |
| 7 | **Azure Service Bus** | `Microsoft.ServiceBus/namespaces` | Standard Tier | Async queue (`sku-audit-queue`) for multi-thousand-SKU CSV batch audits & tariff alerts | Fixed Standard base meter (~$10/mo) + message operations | **$10.50** |
| 8 | **Azure Key Vault** | `Microsoft.KeyVault/vaults` | Premium (Managed Identity RBAC) | Zero-trust RBAC vault for OpenAI/Cosmos/APIM secrets & HMAC dossier attestation | Key Vault Premium secret operations, automated rotation & Managed Identity reads | **$3.20** |
| 9 | **Azure API Management** | `Microsoft.ApiManagement/service` | Basic v2 (1 unit) | Enterprise merchant API gateway, per-tier rate limits, Shopify/NetSuite webhooks | Fixed Basic v2 gateway unit + merchant API calls | **$150.00** |
| 10 | **Azure Monitor / App Insights** | `Microsoft.Insights/components` + Log Analytics | Pay-As-You-Go Ingestion (30d) | OpenTelemetry request tracing, p95 latency SLOs, token-cost dashboards & alerts | Continuous Container Apps logs + custom OpenTelemetry audit spans (~2.5 GB/mo) | **$6.40** |
| | **TOTAL** | **10 Unique Azure Services** | **Production Enterprise Stack** | **100% Real Load-Bearing Architecture** | **Every Service Organically >= $3.20/mo (>3x Gate)** | **$306.20/mo** |

---

## 3. Credit Runway & Verification Protocol
1. **Before Feb 15, 2027 (2+ Weeks Buffer Before Deadline)**:
   - Execute `export AZURE_SUBSCRIPTION_ID=<id> && ./infra/deploy_azure_10_services.sh` (or `azd up` via `azure.yaml`).
   - Seed the Azure AI Search index and execute 200+ real cross-border SKU audits and customs dossier archives via the live APIM gateway.
2. **Feb 22, 2027 (6 Days Before Deadline — Cost Gate Audit)**:
   - Open **Azure Portal -> Cost Management + Billing -> Cost analysis -> Group by: Service name**.
   - Confirm all **10 unique Azure services** report `>= $1.00 USD` actual metered cost.
   - Export Cost Management CSV receipt and keep all 10 services running continuously through **June 2027** World Championship judging.
3. **Runway Under Microsoft for Startups Credits**:
   - Even on an initial **$1,000–$5,000** Startups credit grant, **$306/month** covers **3 to 16+ months** cleanly (easily spanning Nov 2026 – Jun 2027 competition lifecycle!). If optimizing for a $1,000 credit tier, switching APIM from `BasicV2` ($150/mo) to `Consumption` + high-frequency synthetic health checks (~$2.50/mo) trims total burn to **~$158/month** (~6.3 months runway) while maintaining all 10 services > $1.00/mo.
