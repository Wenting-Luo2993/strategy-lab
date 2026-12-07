targetScope = 'subscription'

@description('Dedicated new paper-test group. What-if must show no existing-resource modifications.')
param resourceGroupName string = 'rg-strategylab-paper-eus'

@description('Approved regional deployment; no zone selection or automatic failover.')
@allowed(['eastus'])
param location string = 'eastus'

@description('Public SSH key supplied by the operator; never a password/private key.')
@secure()
param operatorSshPublicKey string

@description('Optional approved operator IPv4 /32. Empty means no SSH/vault IP ingress.')
param operatorIpv4Cidr string = ''

@description('Independent alert/budget recipient, supplied privately by the operator.')
@secure()
param alertEmail string

@description('Exact supported Ubuntu 24.04 Gen2 image version verified in preflight, not latest.')
@minLength(8)
param ubuntuImageVersion string

@description('Existing UID-1000 deployment-user convention.')
@allowed(['ubuntu'])
param adminUsername string = 'ubuntu'

@description('First day of the approved budget month in UTC.')
param budgetStartDate string

@description('Separate heartbeat-only commissioning: set only after FunctionAppLogs and the live table-first query are verified and alert creation is approved. Does not arm trading.')
param deployHeartbeatAlert bool = false

resource group 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: resourceGroupName
  location: location
  tags: {
    project: 'strategy-lab'
    environment: 'paper-test'
    budget: '50-usd-month'
  }
}

module paper 'modules/paper.bicep' = {
  name: 'strategy-lab-paper'
  scope: group
  params: {
    location: location
    operatorSshPublicKey: operatorSshPublicKey
    operatorIpv4Cidr: operatorIpv4Cidr
    alertEmail: alertEmail
    ubuntuImageVersion: ubuntuImageVersion
    adminUsername: adminUsername
    budgetStartDate: budgetStartDate
    deployHeartbeatAlert: deployHeartbeatAlert
  }
}

output vmResourceId string = paper.outputs.vmResourceId
output vaultName string = paper.outputs.vaultName
output storageName string = paper.outputs.storageName
output controllerName string = paper.outputs.controllerName
output controllerStorageName string = paper.outputs.controllerStorageName
