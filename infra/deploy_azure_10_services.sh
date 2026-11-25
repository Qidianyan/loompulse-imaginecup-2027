#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# LoomPulse AI — 10-Service Azure Deployment & Imagine Cup $1/Service Warmup
# Usage:
#   export AZURE_SUBSCRIPTION_ID="<your-microsoft-for-startups-sub-id>"
#   ./deploy_azure_10_services.sh
# ============================================================================

SUB_ID="${AZURE_SUBSCRIPTION_ID:-}"
RG="${AZURE_RESOURCE_GROUP:-rg-loompulse-prod-eus2}"
LOCATION="${AZURE_LOCATION:-eastus2}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ -z "${SUB_ID}" ]]; then
  echo "[ERROR] Set AZURE_SUBSCRIPTION_ID to your Microsoft for Startups Azure Subscription ID first."
  exit 1
fi

echo "[1/5] Selecting Azure Subscription: ${SUB_ID}"
az account set --subscription "${SUB_ID}"

echo "[2/5] Creating Resource Group: ${RG} (${LOCATION})"
az group create --name "${RG}" --location "${LOCATION}" --tags competition=ImagineCup2027 app=LoomPulseAI -o table

echo "[3/5] Validating Bicep Template (main.bicep -> 10 unique Azure services)..."
az deployment group validate \
  --resource-group "${RG}" \
  --template-file "${SCRIPT_DIR}/main.bicep" \
  --parameters "@${SCRIPT_DIR}/parameters.prod.json" \
  -o none
echo "      Validation PASSED."

echo "[4/5] Deploying all 10 Azure services..."
DEPLOY_OUT=$(az deployment group create \
  --name "loompulse-imaginecup-2027-$(date +%Y%m%d%H%M)" \
  --resource-group "${RG}" \
  --template-file "${SCRIPT_DIR}/main.bicep" \
  --parameters "@${SCRIPT_DIR}/parameters.prod.json" \
  --query "properties.outputs" -o json)

echo "${DEPLOY_OUT}" | tee "${SCRIPT_DIR}/last_deployment_outputs.json"

echo "[5/5] Summary of Deployed Endpoints & Cost Verification:"
echo "  - Run real SKU catalog batch audits & OpenAI queries to organically exceed $1/service."
echo "  - Verify spend via Azure Cost Management:"
echo "    az consumption usage list --top 25 -o table"
echo "  - Retain all 10 services actively running through Imagine Cup World Championship (Jun 2027)."
