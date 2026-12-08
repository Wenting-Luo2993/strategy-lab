using './main.bicep'

// Offline example only. Real values are operator-owned deployment inputs.
param operatorSshPublicKey = 'ssh-ed25519 SYNTHETIC_NOT_A_VALID_KEY offline-only'
param operatorIpv4Cidr = ''
param alertEmail = 'offline@example.invalid'
param ubuntuImageVersion = '24.04.202612030'
param budgetStartDate = '2026-12-01T00:00:00Z'
