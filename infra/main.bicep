// Everything Draftline needs in Azure: the public demo and the private version.
// A person applies this file. The workflow in .github/workflows/deploy.yml only replaces the
// images, so GitHub never gets a password. See docs/operations.md.

@description('Commit whose images to start with. They must already be on ghcr.io.')
param commit string

@description('Where alerts are sent.')
param alertEmail string

@description('Owner of the tables: 16 characters or more. Only the migrate jobs get it.')
@secure()
@minLength(16)
param ownerPassword string

@secure()
@minLength(16)
param demoPassword string

@secure()
@minLength(16)
param privatePassword string

@secure()
param anthropicApiKey string

param location string = resourceGroup().location
param images string = 'ghcr.io/jayvdmeij/backoffice-agent'
param repository string = 'JayvdMeij/Backoffice-agent'

var suffix = uniqueString(resourceGroup().id)
var owner = 'draftline_owner'
var backendImage = '${images}-backend:${commit}'
var dashboardImage = '${images}-dashboard:${commit}'

// ---- Logs

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'draftline-logs'
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 1 }
  }
}

// ---- Database: one server, and a database and a user for each version

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'draftline-${suffix}'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '17'
    administratorLogin: owner
    administratorLoginPassword: ownerPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
}

resource demoDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'demo'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// The server handles one change at a time, hence dependsOn.
resource privateDatabase 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'private'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
  dependsOn: [demoDatabase]
}

// This special address means: anything inside Azure, also of other customers. They still need a
// password. A private network is safer and is listed as open in docs/security.md.
resource fromAzure 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgres
  name: 'from-azure'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
  dependsOn: [privateDatabase]
}

// ---- Files that must survive a restart: approved decisions and downloaded notices

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'draftline${suffix}'
  location: location
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
  }
}

resource files 'Microsoft.Storage/storageAccounts/fileServices@2023-05-01' = {
  parent: storage
  name: 'default'
}

var shareNames = ['outbox', 'cache']

resource shares 'Microsoft.Storage/storageAccounts/fileServices/shares@2023-05-01' = [
  for name in shareNames: {
    parent: files
    name: name
    properties: { shareQuota: 5 }
  }
]

// ---- Containers

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' = {
  name: 'draftline'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

resource mounts 'Microsoft.App/managedEnvironments/storages@2025-01-01' = [
  for (name, index) in shareNames: {
    parent: environment
    name: name
    properties: {
      azureFile: {
        accountName: storage.name
        accountKey: storage.listKeys().keys[0].value
        shareName: shares[index].name
        accessMode: 'ReadWrite'
      }
    }
  }
]

module demo 'version.bicep' = {
  name: 'demo'
  params: {
    name: 'demo'
    isDemo: true
    location: location
    environmentId: environment.id
    backendImage: backendImage
    dashboardImage: dashboardImage
    databaseHost: postgres.properties.fullyQualifiedDomainName
    databaseOwner: owner
    ownerPassword: ownerPassword
    appPassword: demoPassword
  }
  dependsOn: [fromAzure]
}

module private 'version.bicep' = {
  name: 'private'
  params: {
    name: 'private'
    isDemo: false
    location: location
    environmentId: environment.id
    backendImage: backendImage
    dashboardImage: dashboardImage
    databaseHost: postgres.properties.fullyQualifiedDomainName
    databaseOwner: owner
    ownerPassword: ownerPassword
    appPassword: privatePassword
    anthropicApiKey: anthropicApiKey
  }
  dependsOn: [fromAzure, mounts]
}

// ---- Alerts by email

resource email 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'draftline-email'
  location: 'global'
  properties: {
    groupShortName: 'draftline'
    enabled: true
    emailReceivers: [{ name: 'owner', emailAddress: alertEmail, useCommonAlertSchema: true }]
  }
}

// The table appears with the first log line, so Azure cannot check these queries beforehand.
resource failures 'Microsoft.Insights/scheduledQueryRules@2021-08-01' = {
  name: 'draftline-failures'
  location: location
  kind: 'LogAlert'
  properties: {
    displayName: 'Draftline: a run failed or the cost limit is reached'
    severity: 2
    enabled: true
    scopes: [logs.id]
    evaluationFrequency: 'PT15M'
    windowSize: 'PT30M'
    skipQueryValidation: true
    autoMitigate: true
    criteria: {
      allOf: [
        {
          query: '''
ContainerAppConsoleLogs_CL
| extend line = parse_json(Log_s)
| where tostring(line.event) in ("run_failed", "budget_reached", "batch_failed")
'''
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
        }
      ]
    }
    actions: { actionGroups: [email.id] }
  }
}

// A job that never starts writes no error. So this one looks for what is missing.
resource silence 'Microsoft.Insights/scheduledQueryRules@2021-08-01' = {
  name: 'draftline-no-daily-job'
  location: location
  kind: 'LogAlert'
  properties: {
    displayName: 'Draftline: the daily job did not finish in the last 26 hours'
    severity: 2
    enabled: true
    scopes: [logs.id]
    evaluationFrequency: 'PT1H'
    windowSize: 'PT1H'
    overrideQueryTimeRange: 'P2D'
    skipQueryValidation: true
    autoMitigate: true
    criteria: {
      allOf: [
        {
          query: '''
ContainerAppConsoleLogs_CL
| where TimeGenerated > ago(26h)
| extend line = parse_json(Log_s)
| where tostring(line.event) == "batch_finished"
| summarize rounds = count()
| where rounds == 0
'''
          timeAggregation: 'Count'
          operator: 'GreaterThan'
          threshold: 0
          failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 }
        }
      ]
    }
    actions: { actionGroups: [email.id] }
  }
}

// ---- GitHub signs in as this identity, without a password

resource github 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'draftline-github'
  location: location
}

resource trust 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: github
  name: 'production'
  properties: {
    issuer: 'https://token.actions.githubusercontent.com'
    subject: 'repo:${repository}:environment:production'
    audiences: ['api://AzureADTokenExchange']
  }
}

var contributor = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  'b24988ac-6180-42a0-ab88-20f7382dd24c'
)

resource deployRights 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, github.id, contributor)
  properties: {
    roleDefinitionId: contributor
    principalId: github.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output demoUrl string = demo.outputs.url
output privateUrl string = private.outputs.url
output databaseHost string = postgres.properties.fullyQualifiedDomainName
output githubClientId string = github.properties.clientId
output tenantId string = tenant().tenantId
output subscriptionId string = subscription().subscriptionId
