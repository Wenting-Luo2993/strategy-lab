# Scheduled Azure paper-test infrastructure

Source of truth: [approved design](../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md)
and `.azure/infrastructure-plan.json` (including the separately approved
VM read-only role on `control`). Existing Supabase and Oracle are retained;
this template creates no trading database, secret values, competing login,
published controller package or unattended authorization.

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
cost gates remain open. The template prepares the user-selected Functions/Python3.12
host with its timer disabled and heartbeat-only mode, not a published/running controller. No resources exist
from this work. Deployment and session observation are separate gates.

The user approved **only** `Microsoft.Compute/locations/operations/read` as
a separate read-only grant at this dedicated resource group. The existing
five VM execution/read/start/deallocation actions remain assigned to the one
VM. No blanket Reader/Contributor, subscription grant, additional action or
Managed Run Command switch is authorized. The dispatcher pins
Compute `2024-11-01`; actual Functions MI access to the selected operation and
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

The pre-Functions Checkov3.4.14 evidence was **49 passed, 0 failed, 6 skipped**.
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
Its raw ARM output was45 passed /6 failed /0 skipped, zero parsing errors.
Current Functions source is **67 passed /9 failed /6 skipped**; current raw ARM
is **63 passed /15 failed /0 skipped**, no parsing errors,38 resource definitions.
Both scanner exits are1 and all severity metadata is null. Original six findings
and nine new scoped findings are retained, not converted to nominal passes.
It is **not** a passing deployment gate.

No storage lifecycle rule expires complete backup sets. Private recovery uses
immutable `sets/<session>/<nonce>/` objects and manifest-last checksum readback.
The newest verified complete set remains through an indefinite pause; verified
successor/count-based pruning retains 14 completed sessions and checks named
versions/snapshots before conditional deletion. Unknown or inconsistent objects
remain for reconciliation, so 14 sets is not a hard upper bound on billed bytes.
Include seven-day soft-delete residuals and failed/interrupted uploads in pricing.
The bounded B3 stopped-writer producer/order/receipt and B4 consumer are accepted
offline; private Gateway settings, consistent restoration and actual sessions
remain commissioning gates, not local restore evidence.

| Check ID | Exact draft resource | Finding and scoped assessment |
| --- | --- | --- |
| `CKV_AZURE_93` | `Microsoft.Compute/disks.disk-strategylab-paper-eus` | Scanner requires a customer-managed disk-encryption set. Selected platform-key managed-disk encryption plus host encryption protects at-rest disk/cache data; CMK lifecycle/cost is outside the approved design. Scoped exception needs final review. |
| `CKV_AZURE_50` | `Microsoft.Compute/virtualMachines.vm-strategylab-paper-eus` | Scanner bans extension operations. VM Agent/Action Run Command is needed for the reviewed controller. Role is assigned only on this VM and cannot write extensions/create/delete/resize/roles, but Run Command is root-capable and therefore indirectly capable of accessing VM secrets. This is a trusted-controller boundary, not secret isolation; final review is required. |
| `CKV_AZURE_35` | `Microsoft.Storage/storageAccounts.[format('stslpaper{0}', variables('suffix'))]` | Scanner requires default-deny networking. Approved off-VM Functions uses a public authenticated endpoint. Anonymous/shared-key/SFTP/local-user access is disabled; OAuth, HTTPS/TLS1.2 and container-scoped identities remain mandatory. Public reachability is not private networking; final review is required. |
| `CKV_AZURE_59` | Same storage resource | Scanner requires public network access disabled. Same explicitly disclosed public/authenticated endpoint tradeoff and controls; final review is required. |
| `CKV_AZURE_43` | Same storage resource | Scanner cannot evaluate the computed name. `stslpaper` plus eight lowercase-alphanumeric `uniqueString` characters gives a valid17-character name. Actual global name availability remains a provisioning preflight gate. |
| `CKV_AZURE_206` | Same storage resource | Scanner requires stronger replication. Approved `Standard_LRS` has no regional disaster protection; retained source/history and operator-led recovery do not create automatic regional failover. Final review is required. |
| `CKV_AZURE_35`, `59` | `Microsoft.Storage/storageAccounts.functionStorage` | Separate native-host/package storage is likewise authenticated-public, not private. Anonymous/shared-key access is disabled; no SFTP configuration/local-user accounts are created. Functions Blob Data Owner only here, not on trading storage. Same network-defense tradeoff requires review. |
| `CKV_AZURE_43` | Same Functions storage | `stslfunc` plus eight lowercase-alphanumeric suffix characters is a valid16-character computed name; global availability remains unverified. |
| `CKV_AZURE_206` | Same Functions storage | Single-regionLRS matches the selected personal scope, with no regionalDR or automatic failover. Native locks/packages are isolated from bot recovery but not made redundant. |
| `CKV_AZURE_225`, `212` | `Microsoft.Web/serverfarms.functionPlan`; `Microsoft.Web/sites.controllerApp` | Zone redundancy/minimum failover instances introduce HA/always-ready capacity outside the approved on-demand512MB/max1 scope and budget. No fake worker-count setting or expanded paid capacity is added to green the scanner. |
| `CKV_AZURE_17` | `Microsoft.Web/sites.controllerApp` | Incoming-mTLS predicate: app has no HTTP trigger and public ingress is disabled. No new client-certificate/HTTP frontend is created for a timer-only app; actual endpoint isolation remains commissioning-gated. |
| `CKV_AZURE_78` | Same Functions app | Flex does not support FTP; exact native FTP/SCM basic-publishing resources set `allow=false`. Deprecated `ftpsState` is intentionally absent rather than added as an ignored scanner workaround. |
| `CKV_AZURE_213` | Same Functions app | Platform `healthCheckPath` is unsupported for FC1. No fabricated HTTP health endpoint; actual independent absence/failure alerting is still required. |

Host encryption resolves the earlier `CKV_AZURE_97` and `CKV_AZURE_151`
findings in both scans. Offline mode intentionally obtains no severity
metadata from a third-party platform; do not invent high/critical ratings or
treat source suppressions as approval. Phase-6 self-check remains incomplete:
cloud runtime/controller commissioning, exact what-if, current cost assumptions, security exception
review and cloud alert commissioning have not passed.

Platform-key `encryptionAtHost` is requested for VM caches/temp disks.
Coordinator preflight verified D2as_v5 support and completed separately
user-approved EncryptionAtHost feature registration/Compute re-registration.
The actual VM has not been allocated; preserve this flag with no silent fallback.
The cold deployment defaults `deployHeartbeatAlert=false`: even a disabled
rule can require a table that does not yet exist, so no query-rule resource is
created before diagnostics ingestion. First commission heartbeat-only jobs with
no trading/guest actions, verify the actual `FunctionAppLogs` table/schema and
table-first query through Azure, then obtain separate approval to deploy the
enabled rule with `deployHeartbeatAlert=true`. Never use `skipQueryValidation=true`.
[Current Monitor constraints](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-log-query)
reject new/modified non-cross-resource `union`/`search` alerts; the draft fuzzy
union fallback was removed. `summarize` without grouping retains an absence
result for an existing empty table; it cannot create a missing table.
The earlier Automation query's literal-interpolation defect is retained as
historical evidence. The current query uses ARM `format` to bind the actual
Functions resource ID and table-first `FunctionAppLogs` query.
Test ingestion delay, absent jobs, initially empty table, paused/unarmed no-op
jobs and actual email delivery before trading arming. Local KQL reasoning,
input validation and Bicep compilation do not prove alert API acceptance or delivery.

## Supported controller packaging and cost boundary

The user replaced retired AutomationPython3.10 with FunctionsPython3.12:
FC1 Linux512MB, max1, zero always-ready, UTC monitored timer
`0 15,30 * * * *`, no startup replay. Calendar/DST/lease/receipt/ARM behavior is
the accepted B4 code, not a rewritten execution system. Initial timer is
disabled; heartbeat-only commissioning does not enable controller/owner arming.
Functions host timeout600s leaves margin for the original60-570s policy deadline.
App public ingress and SCM/FTP basic publishing are disabled. Dedicated
host/package Blob Data Owner and AppInsights Metrics Publisher roles do not
broaden the single-VM execution/dedicated-RG status-read rights.

Native offline preparation produces **released-package.zip** with hash-locked
LinuxPython3.12 dependencies and exact committed source/policy. Candidates are
noninstallable and cannot run controller mode. No cloud source upload or job
was executed. Microsoft Learn requires literal ARM `/onedeploy` with
`remoteBuild=false`; direct container upload is **not deployment**. Public push
tools are not assumed reachable with ingress disabled. The original source
OAuth contract remains unestablished. The user subsequently selected design
and offline preparation of operator-only, at-most15-minute HTTPS/read-only
user-delegation SAS for exactly one reviewed package/snapshot. See the existing
deployment README's scoped operator procedure. This changes neither IaC nor
runtime MI/VM/RG permissions: shared keys/anonymous source/app ingress remain
disabled. No real token, assignment, upload, publication or job is approved
by offline preparation. Exact Flex activation/ID correlation, minimum operator
permissions and ARM/history/log exposure remain commissioning gates. No new
fixed-charge resource is proposed; actual source/snapshot bytes/operations
still consume the conditional allowance.

Read-only EastUS FC1/Python3.12 availability is listed; ordinary Web quotas are
not FC1 subscription-memory capacity. Microsoft.App registration is pending.
The refreshed conditional **USD49.08** assumes22x8h compute, both E6 disk
transaction caps176h,730hIPv4,2500totalfunction-minutes/1488executions, combined
1GB diagnostic ingestion,40GB-month retained cloud bytes plus bounded
operations/email/egress and3USDcontingency, without shared free grants.
23x8h reaches **USD50.28**; a31-day IPv4 month adds0.07. Archive/partial/
soft-delete growth and extra allocated time are not measured bounds.
No deletion or spending-cap removal follows from this estimate.
See the canonical B5 evidence for component prices and limitations.

**Phase-6 self-check:** compilation passes; exact native package/source CI
must be recorded; security exception resolution, current FC1 quota, real-input
additive what-if and delivered independent alert/host commissioning have not
passed. Severity metadata remains unknown, not a blanket high/critical waiver.
This offline handoff does not advance to Phase7 or authorize resources.

Before creation, obtain a reviewed-main release, final honest estimate below
$50, names/image/network/quota/feature checks, an additive subscription what-if
with no existing-resource modifications, and explicit risk-acknowledged approval.
Private import, source stop/consistent transfer, destination Gateway login and
unattended arming retain separate approvals. No deletion, spending-cap removal,
feature-branch host deployment or hand-typed Compose operations are authorized.
