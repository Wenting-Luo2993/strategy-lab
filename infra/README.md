# Scheduled Azure paper-test infrastructure

Source of truth: [approved design](../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md)
and `.azure/infrastructure-plan.json` (including the separately approved
VM read-only role on `control`). Existing Supabase and Oracle are retained;
this template creates no trading database, secret values, competing login,
runbook schedule link or unattended authorization.

`main.bicep` creates the dedicated group and regional D2as_v5/two-SSD resources.
Ubuntu 24.04 x64/Gen2 uses an explicit image version; the example uses the
coordinator-observed `24.04.202612030`. The template keeps application ports
unpublished, denies inbound access except an optional operator SSH /32, uses
managed identities and container-scoped Blob roles, retains disks on VM
deletion, and omits the heartbeat query rule **until live commissioning**.
The VM Agent/Action Run Command is a privileged trust boundary, not a sandbox.
No cloud-init or other code starts the trading stack.

**Not release-ready:** lifecycle, stopped-writer backup and external daily
controller now have offline code; their deployment/commissioning, security and
cost gates remain open. The template does not publish that controller or link schedules. No resources exist
from this work. Deployment and session observation are separate gates.

The user approved **only** `Microsoft.Compute/locations/operations/read` as
a separate read-only grant at this dedicated resource group. The existing
five VM execution/read/start/deallocation actions remain assigned to the one
VM. No blanket Reader/Contributor, subscription grant, additional action or
Managed Run Command switch is authorized. The dispatcher pins
Compute `2024-11-01`; actual Automation MI access to the selected operation and
result endpoint at this scope remains a commissioning gate. A 403 stops the
job without automatic scope escalation.

## Offline gates

```powershell
az bicep build --file infra\main.bicep --outfile <session-artifacts>\azure-template.json
checkov -d infra --skip-download --skip-results-upload
checkov --file <session-artifacts>\azure-template.json --framework arm --skip-download --skip-results-upload
python -B -m pytest tests\deploy -q
python -B infra\validate_inputs.py <operator-owned-parameters.json>
```

`main.bicepparam` is an intentionally non-deployable offline example; its
synthetic public-key/recipient placeholders fail input validation. Real inputs
are operator-owned. Do not place a private SSH key, broker credentials,
expected account, service key or webhook in parameter files or command output.
Input validation accepts only the approved scope, explicit image, actual alert
recipient, public SSH key and optional single public IPv4 /32. A passed input
check is not resource-creation approval.

Checkov 3.4.14 source scan currently reports **49 passed, 0 failed, 6 skipped**.
Each skip is local to the affected resource and reflects a selected design
choice or a computed-name false positive: platform-key disk encryption instead
of CMK; VM Agent for reviewed Action Run Command instead of banning extensions;
authenticated public Blob/default-allow networking instead of paid private
endpoints; computed valid storage name; Standard_LRS instead of regional DR.
These are not blanket waivers, final security approval or evidence of private
network endpoints. Exact findings/resources and compensating controls still
require final security resolution before the IaC gate can pass.
Compiled ARM does not retain inline skip comments, so its corresponding raw
findings must also be retained and reviewed, not silently counted as passes.
The current raw ARM output is 45 passed / 6 failed / 0 skipped, zero parsing
errors, 29 resource definitions with the separate approved async-status role.
It is **not** a passing deployment gate.

No storage lifecycle rule expires complete backup sets. Private recovery uses
immutable `sets/<session>/<nonce>/` objects and manifest-last checksum readback.
The newest verified complete set remains through an indefinite pause; verified
successor/count-based pruning retains 14 completed sessions and checks named
versions/snapshots before conditional deletion. Unknown or inconsistent objects
remain for reconciliation, so 14 sets is not a hard upper bound on billed bytes.
Include seven-day soft-delete residuals and failed/interrupted uploads in pricing.
The non-secret snapshot producer, Gateway-settings classification and final
ordered-stop receipt still require integration; this is not actual restore evidence.

| Check ID | Exact draft resource | Finding and scoped assessment |
| --- | --- | --- |
| `CKV_AZURE_93` | `Microsoft.Compute/disks.disk-strategylab-paper-eus` | Scanner requires a customer-managed disk-encryption set. Selected platform-key managed-disk encryption plus host encryption protects at-rest disk/cache data; CMK lifecycle/cost is outside the approved design. Scoped exception needs final review. |
| `CKV_AZURE_50` | `Microsoft.Compute/virtualMachines.vm-strategylab-paper-eus` | Scanner bans extension operations. VM Agent/Action Run Command is needed for the reviewed controller. Role is assigned only on this VM and cannot write extensions/create/delete/resize/roles, but Run Command is root-capable and therefore indirectly capable of accessing VM secrets. This is a trusted-controller boundary, not secret isolation; final review is required. |
| `CKV_AZURE_35` | `Microsoft.Storage/storageAccounts.[format('stslpaper{0}', variables('suffix'))]` | Scanner requires default-deny networking. Approved off-VM cloud Automation uses a public authenticated endpoint. Anonymous/shared-key/SFTP/local-user access is disabled; OAuth, HTTPS/TLS1.2 and container-scoped identities remain mandatory. Public reachability is not private networking; final review is required. |
| `CKV_AZURE_59` | Same storage resource | Scanner requires public network access disabled. Same explicitly disclosed public/authenticated endpoint tradeoff and controls; final review is required. |
| `CKV_AZURE_43` | Same storage resource | Scanner cannot evaluate the computed name. `stslpaper` plus eight lowercase-alphanumeric `uniqueString` characters gives a valid 16-character name. Actual global name availability remains a provisioning preflight gate. |
| `CKV_AZURE_206` | Same storage resource | Scanner requires stronger replication. Approved `Standard_LRS` has no regional disaster protection; retained source/history and operator-led recovery do not create automatic regional failover. Final review is required. |

Host encryption resolves the earlier `CKV_AZURE_97` and `CKV_AZURE_151`
findings in both scans. Offline mode intentionally obtains no severity
metadata from a third-party platform; do not invent high/critical ratings or
treat source suppressions as approval. Phase-6 self-check remains incomplete:
runtime/controller integration, exact what-if, final quote, security exception
review and cloud alert commissioning have not passed.

Platform-key `encryptionAtHost` is requested for VM caches/temp disks.
Coordinator preflight verified D2as_v5 support and completed separately
user-approved EncryptionAtHost feature registration/Compute re-registration.
The actual VM has not been allocated; preserve this flag with no silent fallback.
The cold deployment defaults `deployHeartbeatAlert=false`: even a disabled
rule can require a table that does not yet exist, so no query-rule resource is
created before diagnostics ingestion. First commission heartbeat-only jobs with
no trading/guest actions, verify the actual `AzureDiagnostics` table/schema and
table-first query through Azure, then obtain separate approval to deploy the
enabled rule with `deployHeartbeatAlert=true`. Never use `skipQueryValidation=true`.
[Current Monitor constraints](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-log-query)
reject new/modified non-cross-resource `union`/`search` alerts; the draft fuzzy
union fallback was removed. `summarize` without grouping retains an absence
result for an existing empty table; it cannot create a missing table.
The actual Bicep compilation also revealed that multiline strings keep
`${automation.id}` literally. The query now uses ARM `format` to bind the actual
Automation resource ID; the compiled condition/reference was checked directly.
Test ingestion delay, absent jobs, initially empty table, paused/unarmed no-op
jobs and actual email delivery before trading arming. Local KQL reasoning,
input validation and Bicep compilation do not prove alert API acceptance or delivery.

Before creation, obtain a reviewed-main release, final honest estimate below
$50, names/image/network/quota/feature checks, an additive subscription what-if
with no existing-resource modifications, and explicit risk-acknowledged approval.
Private import, source stop/consistent transfer, destination Gateway login and
unattended arming retain separate approvals. No deletion, spending-cap removal,
feature-branch host deployment or hand-typed Compose operations are authorized.
