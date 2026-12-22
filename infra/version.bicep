// One version of Draftline: a public dashboard, a backend that only the dashboard uses, a job
// that migrates the database, and for the private version the daily job.

param name string
param isDemo bool
param location string
param environmentId string
param backendImage string
param dashboardImage string
param databaseHost string
param databaseOwner string

@secure()
param ownerPassword string

@secure()
param appPassword string

@secure()
param anthropicApiKey string = ''

var draftline = '/app/.venv/bin/draftline'
var appUser = '${name}_app'
var place = '${databaseHost}:5432/${name}?sslmode=require'
var ownerUrl = 'postgresql+psycopg://${databaseOwner}:${uriComponent(ownerPassword)}@${place}'
var appUrl = 'postgresql+psycopg://${appUser}:${uriComponent(appPassword)}@${place}'

var common = [
  { name: 'DRAFTLINE_ENVIRONMENT', value: 'production' }
  { name: 'DRAFTLINE_DEMO', value: string(isDemo) }
]

// The daily job and the backend share these files. The demo keeps nothing.
var volumes = isDemo
  ? []
  : [
      { name: 'outbox', storageType: 'AzureFile', storageName: 'outbox', mountOptions: 'uid=1000,gid=1000,dir_mode=0755,file_mode=0644' }
      { name: 'cache', storageType: 'AzureFile', storageName: 'cache', mountOptions: 'uid=1000,gid=1000,dir_mode=0755,file_mode=0644' }
    ]
var volumeMounts = isDemo
  ? []
  : [
      { volumeName: 'outbox', mountPath: '/outbox' }
      { volumeName: 'cache', mountPath: '/.cache' }
    ]

resource migrate 'Microsoft.App/jobs@2025-01-01' = {
  name: '${name}-migrate'
  location: location
  properties: {
    environmentId: environmentId
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 0
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      secrets: [
        { name: 'owner-url', value: ownerUrl }
        { name: 'app-password', value: appPassword }
      ]
    }
    template: {
      containers: [
        {
          name: 'migrate'
          image: backendImage
          command: ['sh', '-c', isDemo ? '${draftline} migrate && ${draftline} demo-seed' : '${draftline} migrate']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(common, [
            { name: 'DRAFTLINE_DATABASE_URL', secretRef: 'owner-url' }
            { name: 'DRAFTLINE_APP_DATABASE_USER', value: appUser }
            { name: 'DRAFTLINE_APP_DATABASE_PASSWORD', secretRef: 'app-password' }
          ])
        }
      ]
    }
  }
}

resource backend 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${name}-backend'
  location: location
  properties: {
    environmentId: environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      // Not reachable from the internet. Plain http stays inside the environment.
      ingress: { external: false, targetPort: 8000, allowInsecure: true }
      secrets: [{ name: 'app-url', value: appUrl }]
    }
    template: {
      containers: [
        {
          name: 'backend'
          image: backendImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(common, [
            { name: 'DRAFTLINE_DATABASE_URL', secretRef: 'app-url' }
            { name: 'DRAFTLINE_TRUST_VISITOR_HEADER', value: 'true' }
          ])
          volumeMounts: volumeMounts
          probes: [
            { type: 'Startup', httpGet: { path: '/health', port: 8000 }, periodSeconds: 3, failureThreshold: 30 }
            { type: 'Liveness', httpGet: { path: '/health', port: 8000 }, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/ready', port: 8000 }, periodSeconds: 15, timeoutSeconds: 6 }
          ]
        }
      ]
      volumes: volumes
      // The limits on requests and passwords are counted in memory, so never more than one.
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource dashboard 'Microsoft.App/containerApps@2025-01-01' = {
  name: '${name}-dashboard'
  location: location
  properties: {
    environmentId: environmentId
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 3000, allowInsecure: false }
    }
    template: {
      containers: [
        {
          name: 'dashboard'
          image: dashboardImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'NUXT_BACKEND_URL', value: 'http://${backend.name}' }
            { name: 'NUXT_BEHIND_PROXY', value: 'true' }
            { name: 'NUXT_DEMO', value: isDemo ? 'true' : 'false' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource daily 'Microsoft.App/jobs@2025-01-01' = if (!isDemo) {
  name: '${name}-daily'
  location: location
  properties: {
    environmentId: environmentId
    configuration: {
      triggerType: 'Schedule'
      replicaTimeout: 3600
      // No retry: the next day tries again, and a person gets an email.
      replicaRetryLimit: 0
      scheduleTriggerConfig: { cronExpression: '0 6 * * *', parallelism: 1, replicaCompletionCount: 1 } // UTC
      secrets: [
        { name: 'app-url', value: appUrl }
        { name: 'anthropic-api-key', value: anthropicApiKey }
      ]
    }
    template: {
      containers: [
        {
          name: 'daily'
          image: backendImage
          command: [draftline, 'daily', 'tenders', '--mode', 'live']
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(common, [
            { name: 'DRAFTLINE_DATABASE_URL', secretRef: 'app-url' }
            { name: 'ANTHROPIC_API_KEY', secretRef: 'anthropic-api-key' }
            { name: 'DRAFTLINE_DAILY_BUDGET_USD', value: '0.50' }
            { name: 'DRAFTLINE_MONTHLY_BUDGET_USD', value: '2' }
          ])
          volumeMounts: volumeMounts
        }
      ]
      volumes: volumes
    }
  }
}

output url string = 'https://${dashboard.properties.configuration.ingress.fqdn}'
