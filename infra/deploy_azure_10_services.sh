#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# LoomPulse AI — 10-Service Azure Deployment, Container Push, SWA Deploy & Search Seed
# Usage:
#   export AZURE_SUBSCRIPTION_ID="<your-microsoft-for-startups-sub-id>"
#   ./deploy_azure_10_services.sh
# ============================================================================

SUB_ID="${AZURE_SUBSCRIPTION_ID:-}"
RG="${AZURE_RESOURCE_GROUP:-rg-loompulse-prod-eus2}"
LOCATION="${AZURE_LOCATION:-eastus2}"
IMAGE_URI="${LOOMPULSE_API_IMAGE:-ghcr.io/elidot/loompulse-api:1.0.0}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if [[ -z "${SUB_ID}" ]]; then
  echo "[ERROR] Set AZURE_SUBSCRIPTION_ID to your Microsoft for Startups Azure Subscription ID first."
  exit 1
fi

for cmd in az npm python3; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "[ERROR] Required CLI '${cmd}' not found in PATH."
    exit 1
  fi
done

echo "[1/7] Selecting Azure Subscription: ${SUB_ID}"
az account set --subscription "${SUB_ID}"

echo "[2/7] Creating Resource Group: ${RG} (${LOCATION})"
az group create --name "${RG}" --location "${LOCATION}" --tags competition=ImagineCup2027 app=LoomPulseAI -o table

if [[ -n "${AZURE_ACR_NAME:-}" ]]; then
  echo "[2b] Building & pushing backend container via Azure Container Registry: ${AZURE_ACR_NAME}"
  IMAGE_URI="${AZURE_ACR_NAME}.azurecr.io/loompulse-api:v6-prod"
  az acr build --registry "${AZURE_ACR_NAME}" --image "loompulse-api:v6-prod" "${REPO_ROOT}/backend"
elif command -v docker >/dev/null 2>&1 && [[ "${LOOMPULSE_PUSH_IMAGE:-0}" == "1" ]]; then
  echo "[2b] Building & pushing Docker image: ${IMAGE_URI}"
  docker build -t "${IMAGE_URI}" "${REPO_ROOT}/backend"
  docker push "${IMAGE_URI}"
fi

echo "[3/7] Validating Bicep Template (main.bicep -> 10 unique Azure services)..."
az deployment group validate \
  --resource-group "${RG}" \
  --template-file "${SCRIPT_DIR}/main.bicep" \
  --parameters "@${SCRIPT_DIR}/parameters.prod.json" \
  --parameters apiContainerImage="${IMAGE_URI}" \
  -o none
echo "      Validation PASSED."

echo "[4/7] Deploying all 10 Azure services..."
DEPLOY_OUT=$(az deployment group create \
  --name "loompulse-imaginecup-2027-$(date +%Y%m%d%H%M)" \
  --resource-group "${RG}" \
  --template-file "${SCRIPT_DIR}/main.bicep" \
  --parameters "@${SCRIPT_DIR}/parameters.prod.json" \
  --parameters apiContainerImage="${IMAGE_URI}" \
  --query "properties.outputs" -o json)

echo "${DEPLOY_OUT}" | tee "${SCRIPT_DIR}/last_deployment_outputs.json"

API_FQDN=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["apiContainerAppFqdn"]["value"])' <<< "${DEPLOY_OUT}")
SWA_NAME=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["staticWebAppName"]["value"])' <<< "${DEPLOY_OUT}")
SEARCH_ENDPOINT=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["aiSearchEndpoint"]["value"])' <<< "${DEPLOY_OUT}")
SEARCH_NAME="${SEARCH_ENDPOINT#https://}"
SEARCH_NAME="${SEARCH_NAME%%.*}"

echo "[5/7] Seeding 46-entry HS-10 Tariff & Regulatory Index in Azure AI Search (${SEARCH_NAME})..."
SEARCH_ADMIN_KEY=$(az search admin-key show --resource-group "${RG}" --service-name "${SEARCH_NAME}" --query "primaryKey" -o tsv)
AZURE_SEARCH_ENDPOINT="${SEARCH_ENDPOINT}" \
AZURE_SEARCH_API_KEY="${SEARCH_ADMIN_KEY}" \
AZURE_SEARCH_INDEX="loompulse-tariff-rules" \
PYTHONPATH="${REPO_ROOT}/backend" python3 -m app.azure_adapters --seed-search

echo "[6/7] Building & Deploying React 19 Trade Desk to Azure Static Web Apps (${SWA_NAME})..."
pushd "${REPO_ROOT}/frontend" >/dev/null
VITE_API_BASE="https://${API_FQDN}" npm run build
SWA_TOKEN=$(az staticwebapp secrets list --name "${SWA_NAME}" --resource-group "${RG}" --query "properties.apiKey" -o tsv)
npx --yes @azure/static-web-apps-cli deploy ./dist --deployment-token "${SWA_TOKEN}" --env production
popd >/dev/null

echo "[7/7] Verifying Live 10/10 Azure Status & Imagine Cup $1/Service Readiness:"
curl -fsS "https://${API_FQDN}/api/v1/azure/status" | python3 -m json.tool | head -n 40
echo "  - Verify spend via Azure Cost Management:"
echo "    az consumption usage list --top 25 -o table"
echo "  - Retain all 10 services actively running through Imagine Cup World Championship (Jun 2027)."
