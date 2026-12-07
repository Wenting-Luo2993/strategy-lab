@description('Approved regional location.')
param location string
@description('Operator public SSH key; no password authentication.')
@secure()
param operatorSshPublicKey string
@description('Optional reviewed operator /32; empty denies operator IP ingress.')
param operatorIpv4Cidr string
@description('Operator-owned alert and budget email.')
@secure()
param alertEmail string
@description('Exact preflight-verified supported Ubuntu image version.')
param ubuntuImageVersion string
@description('Deployment user, retaining the UID-1000 host convention.')
param adminUsername string
@description('First day of the approved budget month.')
param budgetStartDate string
@description('Omit the query rule until the actual diagnostics table/query are commissioned. Never skip query validation.')
param deployHeartbeatAlert bool

var suffix = take(uniqueString(resourceGroup().id), 8)
var tags = {
  project: 'strategy-lab'
  environment: 'paper-test'
  budget: '50-usd-month'
}
var contributorRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
var readerRole = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')

resource nsg 'Microsoft.Network/networkSecurityGroups@2024-07-01' = {
  name: 'nsg-strategylab-paper-eus'
  location: location
  tags: tags
  properties: {
    securityRules: concat(operatorIpv4Cidr == '' ? [] : [{
      name: 'operator-ssh'
      properties: {
        priority: 100
        direction: 'Inbound'
        access: 'Allow'
        protocol: 'Tcp'
        sourceAddressPrefix: operatorIpv4Cidr
        sourcePortRange: '*'
        destinationAddressPrefix: '*'
        destinationPortRange: '22'
      }
    }], [{
      name: 'deny-inbound'
      properties: {
        priority: 200
        direction: 'Inbound'
        access: 'Deny'
        protocol: '*'
        sourceAddressPrefix: '*'
        sourcePortRange: '*'
        destinationAddressPrefix: '*'
        destinationPortRange: '*'
      }
    }])
  }
}

resource vnet 'Microsoft.Network/virtualNetworks@2024-07-01' = {
  name: 'vnet-strategylab-paper-eus'
  location: location
  tags: tags
  properties: {
    addressSpace: {
      addressPrefixes: ['10.42.0.0/24']
    }
  }
}
resource subnet 'Microsoft.Network/virtualNetworks/subnets@2024-07-01' = {
  parent: vnet
  name: 'snet-paper'
  properties: {
    addressPrefix: '10.42.0.0/26'
    defaultOutboundAccess: false
    networkSecurityGroup: { id: nsg.id }
    serviceEndpoints: [{ service: 'Microsoft.KeyVault' }]
  }
}
resource ip 'Microsoft.Network/publicIPAddresses@2024-07-01' = {
  name: 'pip-strategylab-paper-eus'
  location: location
  tags: tags
  sku: { name: 'Standard' }
  properties: {
    publicIPAddressVersion: 'IPv4'
    publicIPAllocationMethod: 'Static'
  }
}
resource nic 'Microsoft.Network/networkInterfaces@2024-07-01' = {
  name: 'nic-strategylab-paper-eus'
  location: location
  tags: tags
  properties: {
    enableIPForwarding: false
    ipConfigurations: [{
      name: 'primary'
      properties: {
        primary: true
        privateIPAllocationMethod: 'Dynamic'
        subnet: { id: subnet.id }
        publicIPAddress: { id: ip.id }
      }
    }]
  }
}
resource disk 'Microsoft.Compute/disks@2025-01-02' = {
  // checkov:skip=CKV_AZURE_93:Approved platform-key disk encryption; customer-managed keys are explicitly out of scope.
  name: 'disk-strategylab-paper-eus'
  location: location
  tags: tags
  sku: { name: 'StandardSSD_LRS' }
  properties: {
    diskSizeGB: 64
    creationData: { createOption: 'Empty' }
    encryption: { type: 'EncryptionAtRestWithPlatformKey' }
    networkAccessPolicy: 'DenyAll'
    publicNetworkAccess: 'Disabled'
  }
}
resource vm 'Microsoft.Compute/virtualMachines@2024-11-01' = {
  // checkov:skip=CKV_AZURE_50:Reviewed Action Run Command requires the VM Agent; controller role is scoped to this VM only.
  name: 'vm-strategylab-paper-eus'
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    hardwareProfile: { vmSize: 'Standard_D2as_v5' }
    priority: 'Regular'
    securityProfile: {
      securityType: 'TrustedLaunch'
      encryptionAtHost: true
      uefiSettings: {
        secureBootEnabled: true
        vTpmEnabled: true
      }
    }
    storageProfile: {
      imageReference: {
        publisher: 'Canonical'
        offer: 'ubuntu-24_04-lts'
        sku: 'server'
        version: ubuntuImageVersion
      }
      osDisk: {
        name: 'osdisk-strategylab-paper-eus'
        createOption: 'FromImage'
        deleteOption: 'Detach'
        diskSizeGB: 64
        caching: 'ReadWrite'
        managedDisk: { storageAccountType: 'StandardSSD_LRS' }
      }
      dataDisks: [{
        name: disk.name
        lun: 0
        createOption: 'Attach'
        deleteOption: 'Detach'
        caching: 'None'
        managedDisk: { id: disk.id }
      }]
    }
    osProfile: {
      computerName: 'strategylab-paper'
      adminUsername: adminUsername
      linuxConfiguration: {
        disablePasswordAuthentication: true
        provisionVMAgent: true
        ssh: {
          publicKeys: [{
            path: '/home/${adminUsername}/.ssh/authorized_keys'
            keyData: operatorSshPublicKey
          }]
        }
        patchSettings: {
          patchMode: 'ImageDefault'
          assessmentMode: 'ImageDefault'
        }
      }
    }
    networkProfile: {
      networkInterfaces: [{
        id: nic.id
        properties: {
          primary: true
          deleteOption: 'Detach'
        }
      }]
    }
    diagnosticsProfile: { bootDiagnostics: { enabled: true } }
  }
}
resource workspace 'Microsoft.OperationalInsights/workspaces@2025-02-01' = {
  name: 'log-strategylab-paper-eus'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    features: { disableLocalAuth: true }
  }
}
resource vault 'Microsoft.KeyVault/vaults@2024-11-01' = {
  name: 'kv-slpaper-eus-${suffix}'
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    accessPolicies: []
    enableSoftDelete: true
    softDeleteRetentionInDays: 90
    enablePurgeProtection: true
    enabledForDeployment: false
    enabledForTemplateDeployment: false
    enabledForDiskEncryption: false
    // Approved service-endpoint firewall, not a paid private endpoint.
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      defaultAction: 'Deny'
      bypass: 'None'
      ipRules: operatorIpv4Cidr == '' ? [] : [{ value: operatorIpv4Cidr }]
      virtualNetworkRules: [{
        id: subnet.id
        ignoreMissingVnetServiceEndpoint: false
      }]
    }
  }
}
resource vaultReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, vm.id, 'secrets-read')
  properties: {
    principalId: vm.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
  }
}
resource storage 'Microsoft.Storage/storageAccounts@2025-01-01' = {
  // checkov:skip=CKV_AZURE_35:Approved public authenticated Blob endpoint is required by off-VM cloud Automation; no anonymous/shared-key access.
  // checkov:skip=CKV_AZURE_59:Approved network-public, data-private endpoint; public containers and shared keys are disabled.
  // checkov:skip=CKV_AZURE_43:Computed stslpaper plus eight lowercase-alphanumeric uniqueString characters is within the 3-24-character naming contract.
  // checkov:skip=CKV_AZURE_206:Approved Standard_LRS single-region paper-test design; regional DR/GRS is explicitly out of scope.
  name: 'stslpaper${suffix}'
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: { name: 'Standard_LRS' }
  properties: {
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    allowCrossTenantReplication: false
    isLocalUserEnabled: false
    isSftpEnabled: false
    // Approved authenticated public endpoint for off-VM cloud Automation.
    publicNetworkAccess: 'Enabled'
    networkAcls: { defaultAction: 'Allow', bypass: 'None' }
    encryption: {
      keySource: 'Microsoft.Storage'
      services: {
        blob: { enabled: true }
        file: { enabled: true }
      }
    }
  }
}
resource blobs 'Microsoft.Storage/storageAccounts/blobServices@2025-01-01' = {
  parent: storage
  name: 'default'
  properties: {
    isVersioningEnabled: true
    deleteRetentionPolicy: { enabled: true, days: 7 }
    containerDeleteRetentionPolicy: { enabled: true, days: 7 }
  }
}
resource containers 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-01-01' = [for name in ['control', 'receipts', 'backups']: {
  parent: blobs
  name: name
  properties: { publicAccess: 'None' }
}]
// No age-based deletion: a long pause must not expire the newest recovery set.
// Pruning requires a verified successor and count-based complete-session policy.
resource automation 'Microsoft.Automation/automationAccounts@2024-10-23' = {
  name: 'aa-strategylab-paper-eus'
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    sku: { name: 'Basic' }
    disableLocalAuth: true
  }
}
resource vmControllerRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, 'paper-vm-controller')
  properties: {
    roleName: 'strategy-lab-paper-controller-${suffix}'
    description: 'Root-capable reviewed lifecycle management of this VM only; no create/delete/resize/role grants.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [{
      actions: [
        'Microsoft.Compute/virtualMachines/read'
        'Microsoft.Compute/virtualMachines/instanceView/read'
        'Microsoft.Compute/virtualMachines/start/action'
        'Microsoft.Compute/virtualMachines/runCommand/action'
        'Microsoft.Compute/virtualMachines/deallocate/action'
      ]
      notActions: []
      dataActions: []
      notDataActions: []
    }]
  }
}
resource controllerVm 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vm
  name: guid(vm.id, automation.id, 'lifecycle')
  properties: {
    principalId: automation.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: vmControllerRole.id
  }
}
// User-approved B4 exception: status reads only; VM execution stays VM-scoped.
resource asyncStatusRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, 'paper-async-status-reader')
  properties: {
    roleName: 'strategy-lab-paper-async-status-${suffix}'
    description: 'Read Compute asynchronous status at this dedicated group; no VM commands or other reads.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [{
      actions: ['Microsoft.Compute/locations/operations/read']
      notActions: []
      dataActions: []
      notDataActions: []
    }]
  }
}
resource controllerAsyncStatus 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, automation.id, 'async-status')
  properties: {
    principalId: automation.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: asyncStatusRole.id
  }
}
resource controllerControl 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: containers[0]
  name: guid(containers[0].id, automation.id, contributorRole)
  properties: {
    principalId: automation.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: contributorRole
  }
}
resource controllerReceipts 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: containers[1]
  name: guid(containers[1].id, automation.id, readerRole)
  properties: {
    principalId: automation.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: readerRole
  }
}
resource vmControlReader 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: containers[0]
  name: guid(containers[0].id, vm.id, readerRole)
  properties: {
    principalId: vm.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: readerRole
  }
}
resource vmPersistence 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for index in [1, 2]: {
  scope: containers[index]
  name: guid(containers[index].id, vm.id, contributorRole)
  properties: {
    principalId: vm.identity.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: contributorRole
  }
}]
resource automationDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: automation
  name: 'bounded-job-diagnostics'
  properties: {
    workspaceId: workspace.id
    logs: [
      { category: 'JobLogs', enabled: true }
      { category: 'JobStreams', enabled: true }
    ]
  }
}
resource vaultDiagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  scope: vault
  name: 'metadata-audit'
  properties: {
    workspaceId: workspace.id
    logs: [{ category: 'AuditEvent', enabled: true }]
  }
}
resource alerts 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-strategylab-paper'
  location: 'Global'
  properties: {
    enabled: true
    groupShortName: 'slpaper'
    emailReceivers: [{
      name: 'operator'
      emailAddress: alertEmail
      useCommonAlertSchema: true
    }]
  }
}
resource heartbeat 'Microsoft.Insights/scheduledQueryRules@2023-12-01' = if (deployHeartbeatAlert) {
  name: 'alert-strategylab-controller-absent'
  location: location
  tags: tags
  properties: {
    displayName: 'Paper controller missing heartbeat or failed job'
    description: 'Create after live heartbeat-only query commissioning; independent of VM and trading arming.'
    enabled: true
    severity: 1
    evaluationFrequency: 'PT15M'
    windowSize: 'PT2H'
    scopes: [workspace.id]
    autoMitigate: true
    skipQueryValidation: false
    criteria: {
      allOf: [{
        query: format('''
AzureDiagnostics
| where ResourceId =~ '{0}'
| summarize lastHeartbeat = maxif(TimeGenerated, Category == 'JobStreams' and ResultDescription startswith 'SL_HEARTBEAT '),
            failures = countif(TimeGenerated > ago(90m) and (
              (Category == 'JobLogs' and ResultType in ('Failed', 'Suspended', 'Stopped')) or
              (Category == 'JobStreams' and ResultDescription startswith 'SL_FAILURE ')))
| where isnull(lastHeartbeat) or lastHeartbeat < ago(90m) or failures > 0
''', automation.id)
        timeAggregation: 'Count'
        operator: 'GreaterThan'
        threshold: 0
        failingPeriods: {
          numberOfEvaluationPeriods: 1
          minFailingPeriodsToAlert: 1
        }
      }]
    }
    actions: { actionGroups: [alerts.id] }
  }
}
resource budget 'Microsoft.Consumption/budgets@2024-08-01' = {
  name: 'strategy-lab-paper-50-usd'
  properties: {
    amount: 50
    category: 'Cost'
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStartDate }
    notifications: {
      thirty: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 60, thresholdType: 'Actual', contactEmails: [alertEmail] }
      forty: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 80, thresholdType: 'Actual', contactEmails: [alertEmail] }
      fortyFive: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 90, thresholdType: 'Actual', contactEmails: [alertEmail] }
      fifty: { enabled: true, operator: 'GreaterThanOrEqualTo', threshold: 100, thresholdType: 'Actual', contactEmails: [alertEmail] }
    }
  }
}

output vmResourceId string = vm.id
output vaultName string = vault.name
output storageName string = storage.name
output automationName string = automation.name
