// ============================================================================
// LoomPulse AI — Production 10-Service Microsoft Azure Bicep Infrastructure
// Microsoft for Startups Imagine Cup 2027 (ELIDOT · Singapore)
//
// Provisions all 10 unique Azure services designed to satisfy the Imagine Cup
// 2027 >= $1.00 USD / service active-workload requirement using Microsoft for
// Startups Azure Credits:
//   1. Azure AI Foundry / Azure OpenAI (Microsoft.CognitiveServices/accounts)
//   2. Azure AI Search                 (Microsoft.Search/searchServices)
//   3. Azure Cosmos DB                 (Microsoft.DocumentDB/databaseAccounts)
//   4. Azure Container Apps            (Microsoft.App/containerApps + managedEnvironments)
//   5. Azure Static Web Apps           (Microsoft.Web/staticSites + linkedBackends)
//   6. Azure Blob Storage              (Microsoft.Storage/storageAccounts)
//   7. Azure Service Bus               (Microsoft.ServiceBus/namespaces)
//   8. Azure Key Vault                 (Microsoft.KeyVault/vaults + RBAC + Key Vault Secrets)
//   9. Azure API Management            (Microsoft.ApiManagement/service + subscriptions)
//  10. Azure Monitor / App Insights    (Microsoft.OperationalInsights + Microsoft.Insights)
// ============================================================================

targetScope = 'resourceGroup'

@description('Deployment prefix (lowercase alphanumeric, 3-10 chars)')
param projectPrefix string = 'loompulse'

@description('Environment name (prod, staging)')
@allowed([
  'prod'
  'staging'
])
param environmentName string = 'prod'

@description('Primary Azure region supporting OpenAI, Container Apps & APIM v2')
param location string = 'eastus2'

@description('Container image URI for LoomPulse AI Python API backend')
param apiContainerImage string = 'ghcr.io/elidot/loompulse-api:1.0.0'

@description('Container App revision tag')
param containerAppRevision string = 'v6-prod-r1'

@description('Publisher email for Azure API Management gateway')
param publisherEmail string = 'support@elidot.com'

@description('Publisher organization name for Azure API Management')
param publisherName string = 'ELIDOT (Singapore)'

var uniqueSuffix = take(uniqueString(resourceGroup().id, projectPrefix, environmentName), 6)
var containerAppName = 'ca-${projectPrefix}-api-${environmentName}'
var searchIndexName = 'loompulse-tariff-rules'
var tags = {
  application: 'LoomPulse AI'
  competition: 'ImagineCup2027'
  company: 'ELIDOT'
  origin: 'Singapore (UTC+8)'
  environment: environmentName
  managedBy: 'bicep'
}

// ============================================================================
// 10. Azure Monitor (Log Analytics Workspace + Application Insights)
// ============================================================================
resource logAnalytics 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
  }
}

resource appInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  kind: 'web'
  tags: tags
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalytics.id
    RetentionInDays: 90
    IngestionMode: 'LogAnalytics'
  }
}

// ============================================================================
// 8. Azure Key Vault (Zero-Trust Secret Management + RBAC)
// ============================================================================
resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: 'kv-${projectPrefix}-${uniqueSuffix}'
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 30
    sku: {
      family: 'A'
      name: 'premium'
    }
  }
}

// ============================================================================
// 6. Azure Blob Storage (WORM Compliance Dossiers, BOM PDFs & Lab Certificates)
// ============================================================================
resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: toLower('st${projectPrefix}${uniqueSuffix}')
  location: location
  tags: tags
  sku: {
    name: 'Standard_GRS'
  }
  kind: 'StorageV2'
  properties: {
    accessTier: 'Hot'
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
  }
}

resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = {
  parent: storageAccount
  name: 'default'
}

resource dossiersContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobService
  name: 'compliance-dossiers'
  properties: {
    publicAccess: 'None'
  }
}

// ============================================================================
// 1. Azure AI Foundry / Azure OpenAI (HS Classification & Statutory Reasoning)
// ============================================================================
resource openAiAccount 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: 'oai-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: 'oai-${projectPrefix}-${uniqueSuffix}'
    publicNetworkAccess: 'Enabled'
  }
}

resource openAiChatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: openAiAccount
  name: 'gpt-4o-mini'
  sku: {
    name: 'GlobalStandard'
    capacity: 30
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-4o-mini'
      version: '2024-07-18'
    }
  }
}

// ============================================================================
// 2. Azure AI Search (Hybrid Vector + BM25 Tariff & Regulation Index)
// ============================================================================
resource aiSearch 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: 'srch-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  sku: {
    name: 'basic'
  }
  properties: {
    replicaCount: 1
    partitionCount: 1
    hostingMode: 'default'
    semanticSearch: 'standard'
  }
}

// ============================================================================
// 3. Azure Cosmos DB (Global Multi-Region SKU & Compliance Audit Ledger)
// ============================================================================
resource cosmosAccount 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: 'cosmos-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    capabilities: [
      {
        name: 'EnableServerless'
      }
    ]
    locations: [
      {
        locationName: location
        failoverPriority: 0
        isZoneRedundant: false
      }
    ]
  }
}

resource cosmosDatabase 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmosAccount
  name: 'loompulse'
  properties: {
    resource: {
      id: 'loompulse'
    }
  }
}

resource cosmosAuditsContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = {
  parent: cosmosDatabase
  name: 'audits'
  properties: {
    resource: {
      id: 'audits'
      partitionKey: {
        paths: [
          '/sku_code'
        ]
        kind: 'Hash'
      }
    }
  }
}

// ============================================================================
// 7. Azure Service Bus (Async Bulk CSV Catalog Audit & Tariff Alert Queues)
// ============================================================================
resource serviceBusNamespace 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: 'sb-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
}

resource serviceBusAuthRule 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' = {
  parent: serviceBusNamespace
  name: 'RootManageSharedAccessKey'
  properties: {
    rights: [
      'Listen'
      'Manage'
      'Send'
    ]
  }
}

resource skuAuditQueue 'Microsoft.ServiceBus/namespaces/queues@2022-10-01-preview' = {
  parent: serviceBusNamespace
  name: 'sku-audit-queue'
  properties: {
    deadLetteringOnMessageExpiration: true
    maxDeliveryCount: 5
    lockDuration: 'PT2M'
  }
}

// ============================================================================
// 5. Azure Static Web Apps (Global Edge React Trade Ledger Dashboard)
// ============================================================================
resource staticWebApp 'Microsoft.Web/staticSites@2023-12-01' = {
  name: 'swa-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: union(tags, {
    'azd-service-name': 'web'
  })
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  properties: {
    stagingEnvironmentPolicy: 'Enabled'
    allowConfigFileUpdates: true
  }
}

// ============================================================================
// 9. Azure API Management (Enterprise Merchant API Gateway & Rate Limiting)
// ============================================================================
resource apimService 'Microsoft.ApiManagement/service@2023-09-01-preview' = {
  name: 'apim-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  sku: {
    name: 'BasicV2'
    capacity: 1
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    publisherEmail: publisherEmail
    publisherName: publisherName
  }
}

resource apimMerchantProduct 'Microsoft.ApiManagement/service/products@2023-09-01-preview' = {
  parent: apimService
  name: 'loompulse-enterprise-tier'
  properties: {
    displayName: 'LoomPulse Enterprise Trade API'
    subscriptionRequired: true
    approvalRequired: false
    state: 'published'
  }
}

resource apimMerchantSub 'Microsoft.ApiManagement/service/subscriptions@2023-09-01-preview' = {
  parent: apimService
  name: 'loompulse-merchant-primary'
  properties: {
    displayName: 'LoomPulse Primary Merchant Subscription'
    scope: apimMerchantProduct.id
    state: 'active'
  }
}

// ============================================================================
// Store Service Credentials Inside Azure Key Vault (Zero Raw Secret Leakage)
// ============================================================================
resource kvSecretOpenAi 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'openai-api-key'
  properties: {
    value: openAiAccount.listKeys().key1
  }
}

resource kvSecretSearch 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'search-api-key'
  properties: {
    value: aiSearch.listAdminKeys().primaryKey
  }
}

resource kvSecretCosmos 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'cosmos-master-key'
  properties: {
    value: cosmosAccount.listKeys().primaryMasterKey
  }
}

resource kvSecretStorageSas 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'storage-sas-token'
  properties: {
    value: storageAccount.listAccountSAS('2023-05-01', {
      signedServices: 'b'
      signedResourceTypes: 'co'
      signedPermission: 'rwl'
      signedProtocol: 'https'
      signedExpiry: '2027-07-01T00:00:00Z'
    }).accountSasToken
  }
}

resource kvSecretServiceBus 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'servicebus-sas-key'
  properties: {
    value: serviceBusAuthRule.listKeys().primaryKey
  }
}

resource kvSecretApim 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'apim-subscription-key'
  properties: {
    value: apimMerchantSub.listSecrets().primaryKey
  }
}

resource kvSecretAppInsights 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'appinsights-conn'
  properties: {
    value: appInsights.properties.ConnectionString
  }
}

resource kvSecretSigningHmac 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'loompulse-signing-hmac-key'
  properties: {
    value: uniqueString(resourceGroup().id, keyVault.id, subscription().subscriptionId, 'hmac-v1')
  }
}

// ============================================================================
// 4. Azure Container Apps (Autoscaling Python Trade & Compliance API)
// ============================================================================
resource containerAppEnv 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${projectPrefix}-${environmentName}-${uniqueSuffix}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalytics.properties.customerId
        sharedKey: logAnalytics.listKeys().primarySharedKey
      }
    }
  }
}

resource containerAppIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${projectPrefix}-api-${uniqueSuffix}'
  location: location
  tags: tags
}

// Grant User-Assigned Managed Identity least-privilege Key Vault Secrets User RBAC BEFORE Container App boots
resource keyVaultSecretsUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(keyVault.id, containerAppIdentity.id, '4633458b-17de-408a-b874-0445c86b69e6')
  scope: keyVault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: containerAppIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource storageBlobContributorRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storageAccount.id, containerAppIdentity.id, 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
  scope: storageAccount
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
    principalId: containerAppIdentity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource containerApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: containerAppName
  location: location
  tags: union(tags, {
    'azd-service-name': 'api'
  })
  identity: {
    type: 'SystemAssigned, UserAssigned'
    userAssignedIdentities: {
      '${containerAppIdentity.id}': {}
    }
  }
  dependsOn: [
    keyVaultSecretsUserRole
    storageBlobContributorRole
  ]
  properties: {
    managedEnvironmentId: containerAppEnv.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8088
        transport: 'auto'
        allowInsecure: false
      }
      secrets: [
        {
          name: 'openai-api-key'
          keyVaultUrl: kvSecretOpenAi.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'search-api-key'
          keyVaultUrl: kvSecretSearch.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'cosmos-master-key'
          keyVaultUrl: kvSecretCosmos.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'storage-sas-token'
          keyVaultUrl: kvSecretStorageSas.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'servicebus-sas-key'
          keyVaultUrl: kvSecretServiceBus.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'apim-subscription-key'
          keyVaultUrl: kvSecretApim.properties.secretUri
          identity: containerAppIdentity.id
        }
        {
          name: 'appinsights-conn'
          keyVaultUrl: kvSecretAppInsights.properties.secretUri
          identity: containerAppIdentity.id
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'loompulse-api'
          image: apiContainerImage
          resources: {
            cpu: json('0.5')
            memory: '1Gi'
          }
          env: [
            { name: 'AZURE_LOCATION', value: location }
            { name: 'AZURE_RESOURCE_GROUP', value: resourceGroup().name }
            { name: 'AZURE_CLIENT_ID', value: containerAppIdentity.properties.clientId }
            { name: 'CONTAINER_APP_NAME', value: containerAppName }
            { name: 'CONTAINER_APP_REVISION', value: containerAppRevision }
            { name: 'AZURE_OPENAI_ENDPOINT', value: openAiAccount.properties.endpoint }
            { name: 'AZURE_OPENAI_DEPLOYMENT', value: openAiChatDeployment.name }
            { name: 'AZURE_OPENAI_API_KEY', secretRef: 'openai-api-key' }
            { name: 'AZURE_SEARCH_ENDPOINT', value: 'https://${aiSearch.name}.search.windows.net' }
            { name: 'AZURE_SEARCH_INDEX', value: searchIndexName }
            { name: 'AZURE_SEARCH_API_KEY', secretRef: 'search-api-key' }
            { name: 'AZURE_COSMOS_ENDPOINT', value: cosmosAccount.properties.documentEndpoint }
            { name: 'AZURE_COSMOS_DATABASE', value: cosmosDatabase.name }
            { name: 'AZURE_COSMOS_CONTAINER', value: cosmosAuditsContainer.name }
            { name: 'AZURE_COSMOS_KEY', secretRef: 'cosmos-master-key' }
            { name: 'AZURE_SWA_HOSTNAME', value: staticWebApp.properties.defaultHostname }
            { name: 'AZURE_STORAGE_ACCOUNT', value: storageAccount.name }
            { name: 'AZURE_STORAGE_CONTAINER', value: dossiersContainer.name }
            { name: 'AZURE_STORAGE_SAS_TOKEN', secretRef: 'storage-sas-token' }
            { name: 'AZURE_SERVICEBUS_NAMESPACE', value: serviceBusNamespace.name }
            { name: 'AZURE_SERVICEBUS_QUEUE', value: skuAuditQueue.name }
            { name: 'AZURE_SERVICEBUS_SAS_KEY', secretRef: 'servicebus-sas-key' }
            { name: 'AZURE_KEYVAULT_URI', value: keyVault.properties.vaultUri }
            { name: 'AZURE_APIM_GATEWAY_URL', value: apimService.properties.gatewayUrl }
            { name: 'AZURE_APIM_SUBSCRIPTION_KEY', secretRef: 'apim-subscription-key' }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-conn' }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 10
        rules: [
          {
            name: 'http-concurrency'
            http: {
              metadata: {
                concurrentRequests: '50'
              }
            }
          }
        ]
      }
    }
  }
}

resource apimLoomPulseApi 'Microsoft.ApiManagement/service/apis@2023-09-01-preview' = {
  parent: apimService
  name: 'loompulse-trade-api'
  properties: {
    displayName: 'LoomPulse AI Trade & Compliance API'
    path: 'loompulse'
    protocols: [
      'https'
    ]
    serviceUrl: 'https://${containerApp.properties.configuration.ingress.fqdn}'
    subscriptionRequired: true
  }
}

resource apimProductApiLink 'Microsoft.ApiManagement/service/products/apis@2023-09-01-preview' = {
  parent: apimMerchantProduct
  name: apimLoomPulseApi.name
  dependsOn: [
    apimLoomPulseApi
  ]
}

// Link Azure Static Web Apps frontend directly to Container Apps backend & propagate VITE_API_BASE
resource staticWebAppLinkedBackend 'Microsoft.Web/staticSites/linkedBackends@2023-12-01' = {
  parent: staticWebApp
  name: 'backend'
  properties: {
    backendResourceId: containerApp.id
    region: location
  }
}

resource staticWebAppAppSettings 'Microsoft.Web/staticSites/config@2023-12-01' = {
  parent: staticWebApp
  name: 'appsettings'
  properties: {
    VITE_API_BASE: 'https://${containerApp.properties.configuration.ingress.fqdn}'
    AZURE_APIM_GATEWAY_URL: apimService.properties.gatewayUrl
  }
}

// ============================================================================
// Deployment Outputs
// ============================================================================
output apiContainerAppFqdn string = containerApp.properties.configuration.ingress.fqdn
output staticWebAppName string = staticWebApp.name
output staticWebAppDefaultHostname string = staticWebApp.properties.defaultHostname
output apimGatewayUrl string = apimService.properties.gatewayUrl
output openAiEndpoint string = openAiAccount.properties.endpoint
output aiSearchEndpoint string = 'https://${aiSearch.name}.search.windows.net'
output cosmosDbEndpoint string = cosmosAccount.properties.documentEndpoint
output blobStorageAccount string = storageAccount.name
output serviceBusNamespaceName string = serviceBusNamespace.name
output keyVaultUri string = keyVault.properties.vaultUri
output appInsightsName string = appInsights.name
