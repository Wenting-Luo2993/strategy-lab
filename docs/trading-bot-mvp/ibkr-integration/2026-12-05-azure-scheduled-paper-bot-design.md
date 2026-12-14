<!-- taskboard
{"id":"azure-scheduled-paper-design","title":"Scheduled Azure paper-trading VM and safe shutdown design","projects":["execution-quality","live-reliability","deployment-cicd"],"status":"current","kind":"plan","reviewed":"2026-12-07"}
-->
# Scheduled Azure paper-trading design

## Supervised MVP operator adapter candidate (2026-12-13)

The current bounded candidate adds a separately named `azure_operator.py`
workstation entrypoint over the existing guarded controller. Its
[explicit invocation procedure](../../../deploy/ibkr-docker/README.md#explicit-supervised-operator-route-offline-candidate-2026-12-13)
requires an already authenticated Azure CLI user plus the exact approved
subscription/tenant/session and genuine existing unarmed operator grant.
There is no service-MI fallback, grant synthesis, unattended arming, policy/risk
change or live operation. `dispatch` invokes the existing calendar-governed
start/initialization/ordered-stop path; `observe` is read-only, including
inspection of an otherwise matching paused owner after uncertainty. Unknown
operations remain sticky, with no replay or receipt/backup adoption shortcut.

The source base is approved PR7 merge
`a5ce5ebf88a103f300ef8c139a85f46581fda320`, with no checkout drift.
None of the 19 installed immutable helper sources, installer or dependency
specification changes. This is an offline candidate, not an installed/released
operator tool or commissioned VM. Focused synthetic tests cover the explicit
adapter, credentials/target/session authority, unsafe start window, observation,
ordered receipt-backed shutdown, uncertain operations and unchanged core
bounded retries. No real Azure credentials, private resources, boot/login,
trade or Oracle operation supplied this evidence.

Validation on Windows/Python3.12: the selected controller/operator, Functions
and host-package test files passed **86 tests**, with **37 existing native
Linux package/root-host cases skipped**. The controller/operator file alone
has 60 passing cases with no native skips. The absent Functions test SDK and
its transitive packages were restored only in a disposable session directory,
not the shared Python installation or repository dependency specification.
Taskboard validation/regeneration passed. All 19 helper files, installer and
dependency specification were compared against the base and remained unchanged;
native host installation/migration and actual cloud authentication/operation
were not qualified by this run.

For this supervised paper-only MVP, Functions/Flex/publication, a scheduler,
automated-alert/automated-DR qualification, three-session qualification and an
independent historical CAD simulator are deferred, rather than prerequisites
added to this candidate. The prior scheduled/unattended plan below remains
historical scope context, not current permission. Genuine identity/ownership,
the single original VM/account and exclusive login, real session/deadline,
persistent UUID/UID1000 mount, exact release/image, native account/E0/FX inputs,
durable history/usable complete backup and bot-before-Gateway stop still apply.
The user has accepted observed-total CAD semantics for supervised paper-account
slippage samples. Those semantics still require reviewed implementation and real
entry-admission checks; this launcher candidate does not change or activate CAD
code, and healthy CAD inputs remain entry-blocked in this checkout. The separate
CAD implementation does not block finishing this offline invocation candidate.

```taskboard-task
{"id":"azure-mvp-operator-adapter","title":"Review the offline supervised operator invocation candidate","project":"deployment-cicd","status":"review","milestone":"Supervised paper MVP","note":"Separate CLI-user adapter and focused synthetic evidence only; no publication, installation, cloud authority changes or real operational qualification. All 19 immutable host helper sources remain unchanged.","acceptance":"Review the explicit selected-identity route, existing unarmed exact grant checks, read-only observation and original guarded ordered stop without service fallback or uncertain-operation replay.","reviewed":"2026-12-13","depends_on":[],"refs":["azure-scheduled-paper-design"]}
```

## Current execution plan and release authorization (2026-12-08 UTC)

The user explicitly approved `release_to_main=true`: synchronize this
documentation, open the existing Azure release PR as review-ready and merge
it into `main` after normal release checks and ordinary merge requirements.
This is **PR/main authorization only**, not cloud, Oracle, package-publication,
job, private-import, broker, host-start or arming authority. The coordinator's
committed documentation head
`c6df17b6ffc000a69140fffa70cb9d27e78723a9` is integrated here without discarding
the more detailed `c4bdb191eb04b3f186fbd9977465ac1b10a71d7a` budget closure,
accepted source or historical evidence. No new implementation/audit batch.

| Order | Work | Current state and exit |
| --- | --- | --- |
| 1 | Finish and accept private-publication preparation | Complete offline at `dbc12f6e`; one integrated review/exact CI accepted. B3/B4/corrected B5 remain closed. No real token or publication performed. |
| 2 | Finish finite preparation gates | Ten risks accepted, five static applicability dispositions closed, full resource access register and genuine-input39-create-only preview complete. Measured initial source plus explicit growth/copy assumptions support the conditional three-session$49.85510080 forecast below. |
| 3 | Release to `main` | **User approved opening and merging the release PR** after this docs synchronization and normal non-deploying checks. Observed base `dfaca74d6b75db7c92d1fbe68d4703d81e55ac81`, source/docs head `c4bdb191eb04b3f186fbd9977465ac1b10a71d7a`; exact PR/check/merged revision belongs in the resulting handoff, not an invented advance claim. Stop after the release handoff. |
| 4 | Specifically approve cold resources/IAM and unarmed commissioning | Not authorized by the release. Actual Flex quota/configuration is checked in the app-specific diagnostic during this separately approved unarmed phase, before controller reliance. Prove actual MI/package/host/restore/independent alert controls before relying on them. |
| 5 | Exclusive cutover and account/risk acceptance | Separate fresh source/broker review, source stop/consistent private transfer and destination login/start approvals. Preserve CAD/software-USD freshness/full mixed-currency replay and entry fencing. |
| 6 | Three eligible sessions, then unattended arming | **0 of3 observed** on Azure. Five symbols/risk unchanged; half-days skipped. Explicit arming follows complete observed evidence, not code/liveness. |

Research/dashboard expansion, experiment reruns and runner optimization remain
**deferred**, not Azure launch dependencies. Existing task IDs and B1-B6 gates
are preserved. The old PC/laptop cutover is historical; Azure is the selected
destination. Earlier statements that release/main approval or a support ticket
are still needed describe their historical boundary, superseded only by the
specific decisions here.

### User-directed quota gate correction

The user approved skipping Help + support as a **precreation** prerequisite.
[Microsoft's Flex regional-memory guidance](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan#regional-subscription-memory-quotas)
states that memory quota constrains execution/scaling/deployments but new apps
can still be created, and identifies the app's **Diagnose and solve problems ->
Flex Consumption Quota** tool. Generic portal **No data** is neither zero nor
a quota pass; published defaults are not this subscription's measured quota.

After specifically approved cold creation, verify actual regional quota and
the selected512MB/max1/no-always-ready configuration during **unarmed
commissioning, before controller reliance**. Stop on concrete quota,
offer/eligibility or provider failures; contact Microsoft only for that actual
problem. No automatic quota increase, provider/hosting escalation or probe
resource is approved. Microsoft.App registration remains conditional on being
required for the exact selected route and still unregistered. Its documented
VNet and portal/Functions-CLI registration enforcement does not by itself prove
necessity for this no-VNet ARM route.

The operator signed into and inspected the existing subscription's App Service
(Public Preview), All regions/Show all quota view: both `Flex` and `memory`
searches returned no data. An initial support question was entered, but
**Go was not clicked and no inquiry/ticket was submitted**. Do not repeat the
generic search or request sign-in/support as a prerequisite. Available
**$150 monthly credit** is neither quota nor an increase of the retained
**$50 forecast policy**. This correction moves the actual app-specific quota
observation to its achievable commissioning milestone; it does not claim
capacity, allocation, activation or operational safety passed.

## B5 bounded readiness result (2026-12-07)

**Budget planning closure:** the approved source aggregate collection is
complete, and the measured initial footprint plus the explicit growth/copy
allowances below support a conservative **$49.85510080 three-session launch-month
forecast** under the retained $50 ceiling. This closes the missing-source-input/
planning calculation, not actual commissioning or a hard billing guarantee.
**Resource creation remains unauthorized:** the user approved the PR/main
release step only; exact cold-resource/IAM/operational approvals remain
separate. Actual FC1 verification follows the user-directed unarmed
commissioning correction above, not a precreation Microsoft request.
Accepted source, security dispositions, scanner and CI evidence stay unchanged.

### Completed source aggregates and budget-only closure (2026-12-08 UTC)

The user approved the operator's metadata report and narrowly scoped
`sudo -n` stat-only completion. The coordinator supplied these observations;
the implementer performed no new source measurement, privilege request or
private-file access. At **01:44:19Z**, actual source mounts were verified:

| Configured source root / observation | Logical bytes | File count / qualification |
| --- | ---: | --- |
| Required logs | 60,657,018 | 6 files |
| Entire Gateway settings tree | 18,409,706 | 46 files; size only, not non-secret classification |
| Known legacy backup | 9,494,869 | 1 archive |
| Compose backups directory | absent | Not evidence about unlisted/external history |
| Bot data, completed at **01:47:02Z** | 164,840,037 | 96 files;165,003,264 allocated bytes;9 DBs/16 WAL-SHM;zero reported errors/symlinks/special/archive |

The completed bot-data stat report **supersedes only its earlier
permission-denied lower bound**. The different-time difference is not growth.
Active three-root total is243,906,761 logical bytes; with the known legacy
archive, **253,401,630 bytes =241.662626 MiB =0.235998658 GiB**. The common
source filesystem reported15,437,115,392 free of48,274,628,608 bytes
(14.376934 GiB free). That is source headroom, not the destination's usable
64-GiB disk capacity.

These are nonsimultaneous live size observations, **not a consistent backup,
complete target-store identity check, private Gateway restore or actual daily
growth series**. Nine source DBs do not establish the seven required target
stores. Historical daily growth and other external history remain unknown,
not zero. The approved listed-root collection is finished: no additional
source/manifests/contents, monitoring or research collection is requested.

#### Finite planning assumptions, not measured limits or enforced caps

The accepted mechanisms matter to the count: `recovery_sets.py` creates distinct
immutable provisional `checkpoints/` and final `sets/` objects with readback;
provisionals/partial/unknown objects cannot be treated as automatically pruned.
Its14-completed-session rule applies only to eligible cloud final sets after
a verified successor, **not local history or a hard cloud byte ceiling**.
`azure_resume.restore_exact` stages the adopted set and moves existing
configured roots into `history/<grant>`, preserving late control/receipt
history; a failed attempt retains originals/staging. Neither earlier archive
deletion nor successful temporary cleanup is needed for the planning totals.

| Planning quantity | Explicit allowance and its interpretation |
| --- | --- |
| Initial whole required set plus inherited history | Round the measured0.235999GiB **up to1GiB**, leaving820,340,194 bytes of initial slack for target-only stores, manifests and unlisted-history uncertainty. This is an assumption, not certification that external history is complete. Any required excess is preserved and reduces remaining allowance at commissioning. |
| Future growth of the whole live set | Add **4GiB total**, modeled as1GiB for commissioning and1GiB per each of the3 sessions, so every budgeted full-copy slot is priced at **5GiB**, even copies made earlier. This deliberately does not extrapolate a measured daily growth rate. Further growth is possible. |
| Cloud new/retained recovery copies | **28 live full-copy-equivalent slots**:6 for three sessions' provisional+final pairs,16 for up to8 additional manual/commissioning/reconciliation snapshot-producing attempts' pairs, and6 for other inherited/partial/unknown/restoration-copy overhead. All are charged at5GiB for the full month; no scheduled/manual success or deletion is assumed. The64 manual Functions invocation allowance therefore does **not** imply zero snapshots:8 snapshot-producing attempts are explicitly included; the remaining invocations are assumed heartbeat/status/other non-snapshot work. More snapshot-producing calls require a forecast recheck, not an automatic retry. |
| Soft-deleted/older recovery residuals | A further **12 full-copy slots at5GiB** for the full month, in addition to the28 live slots. No seven-day expiry credit is needed to fit this forecast; newest final/provisional/unknown history is preserved. These40 total slots are a scenario, not a retention policy or permission to delete the41st. |
| Functions host/package/source snapshots and byte overhead | **16GiB additional** for host locks/state, reviewed package/source snapshots, their residual versions and manifest/metadata overhead. This is separate from the40 recovery-copy slots. No package upload/activation has happened. |
| Local data-disk peak | **8 full-copy slots at5GiB**:active1, three daily history archives3, restore/checkpoint/final staging workspaces2 and retained failed/interrupted workspaces2; plus **8GiB** for other runtime/local metadata, inherited history and allocation overhead. Total48GiB versus nominal64GiB leaves16GiB nominal margin, not measured usable free space. There is **no local14-copy retention** and no promise that an arbitrary number of manual restores/failures fits8 slots. |
| OS-disk peak | Separately assume **32GiB** for Ubuntu, pinned images/helper/venv/wheels and ordinary runtime, plus **10GiB** for two5GiB temporary full-copy workspaces if `/tmp` is on OS storage:42GiB versus nominal64GiB. Charging the same possible workspaces on both disks is conservative placement allowance, not a claim that two copies are always duplicated. Actual placement/usable capacity remains commissioning-checked. |

Cloud byte envelope is therefore `(28+12)*5GiB+16GiB =216GiB =
231,928,233,984 bytes =231.928233984 decimal GB`, below the priced
**256 decimal GB-month** allowance by24.071766016GB. Binary/decimal units
are not silently interchanged. Every copy is charged for a full month,
without deduplication/compression,14-session pruning, expired soft-delete or
free-grant credit. Unpruned provisional/unknown history is included in those
slots, not ignored. The counts/growth figures are **planning assumptions,
not measured maxima, software-enforced limits or guarantees**.

Keep the existing100K write/list and500K read/other operation allowances.
At the accepted1024-component maximum,28 recovery-copy slots represent
28,672 component writes before manifests; the remaining allowance covers
host/package operations and further partials. Repeated verification/downloads,
small files or timer-host traffic may exceed the read/write assumptions;
the forecast is not a request cap. Keep2GB combined diagnostic ingestion
and10K Key Vault operations/1000emails. Commissioning verifies those meters
before paper reliance; no log suppression or secret/history deletion is added.

#### Final launch-month forecast using retained rates only

Refine the earlier56h/10GB-egress scenario to **48 allocated VM hours**:
24hours for3 eligible sessions,12hours unarmed commission/boot/restore and
12hours extra allocation/failure reconciliation. The user's approved
reduce-hours/admissions policy permits this smaller plan; it is not a
48-hour runtime cap or advance approval of any session.

Increase separately priced egress from10 to **34 decimal GB**, rather than
quietly assuming no commissioning/operator restores: for scale, six full5GiB
downloads plus1GiB of package/other downloads are33.285996544GB. This is a
charged-egress allowance, not a claim that every same-region verification
or materialization incurs Internet egress or a six-download enforcement limit.
Normal recovery upload/readback/restore operations are included in the
operation/copy allowances above; actual transfer classifications and usage
are reconciled in commissioning. No new price lookup or free transfer grant
is used.

| Full initial-month planning component | USD |
| --- | ---: |
| Two E6 disks all month plus retained IPv4 for744hours | 13.32000000 |
| D2as_v5,48hx0.086 | 4.12800000 |
| Both E6 transaction caps,48hx2x162400ops/hx0.002/10000 | 3.11808000 |
| FC1,1488scheduled+64manual invocations, each512MB/600s, plus executions | 12.10622080 |
| One15-minute log alert plus one resource | 0.55000000 |
| Combined diagnostics2GBx2.30 | 4.60000000 |
| Combined cloud256GB-monthx0.0208;100Kwrite/list and500Kread/other | 6.02480000 |
| Key Vault10Koperations/1000emails0.05;34GBegressx0.087 | 3.00800000 |
| Additional ancillary growth/usage contingency, already inside total | 3.00000000 |
| **Source-based planning forecast, rounded $49.86** | **49.85510080** |

Remaining headroom is **$0.14489920**, separate from the **already-included**
$3 contingency and12 extra allocated hours; do not spend a reserve twice.
No shared free allowances, unused credits, compression, deletion or release
of retained disks/IP is needed for the arithmetic. Existing Supabase is
separately billed. No paid private networking/new storage/disk is proposed.
This is a defensible conservative planning envelope against the measured
initial footprint and selected copy behavior, **not an absolute billing cap**.
For sensitivity, another8 allocated hours at VM+both transaction-cap rates
adds$1.20768 and yields$51.06278080 before any reserve reallocation.

**Budget preparation gate: complete at planning level; no further source input
is required by this batch.** Historical daily growth/other external history
are explicitly uncertain and covered by finite assumptions, not magically
measured. At approved unarmed commissioning, compare actual inherited/adopted
inventory, retained copies, local usable space, package/temporary footprint
and usage meters against this same envelope, before paper admission.
That is the existing commissioning check, not a new source collection stage
or a claim commissioning passed. Before any later admission or additional
snapshot-producing manual/retry work, review the complete forecast and reduce/
defer future sessions if needed. No stop deadline is extended to fit money;
uncertain/failed safe stop preserves history and allocation, alerts and
prevents automatic resume. If required preserved history/failure allocation
exceeds the assumption, the$50 forecast no longer passes: report that finite
overrun/incompatibility and pause future work, never prune/force deallocate.

The original budget-only handoff performed no cloud/quota/provider/IAM/main/
resource/token/upload/job/private/source/broker/start/arming action. The later
user-directed PR/main approval and quota-gate correction are recorded above.
Resource creation and every commissioning/cutover/session/arming operation
still require their existing specific approvals. No source collection is reopened.

### Azure resource access-control register (synchronized from parent)

The user accepted explained authenticated-public storage and required access
documentation for every resource. This is the complete parent
`7a959b22653b80e9cc79fbeb4c665ad7d3030665` register, read from committed
`c6df17b6`, reconciled against the accepted
[resource-group template](https://github.com/Wenting-Luo2993/strategy-lab/blob/83f9462fa8303e0f2379b74e6069558eaa5ae52a/infra/main.bicep)
and [resource module](https://github.com/Wenting-Luo2993/strategy-lab/blob/83f9462fa8303e0f2379b74e6069558eaa5ae52a/infra/modules/paper.bicep).
Short names are Bicep symbols, covering all38 resource/module bindings plus
implicit OS disk and expanded container grants. This records intended access,
not new grants, a live audit or creation permission. The system-assigned
identities are distinct; control plane, data plane, network and guest/root
access are different boundaries. Inherited access remains to be verified.

#### Resource and network boundaries

| Resource(s) | Intended access and restrictions |
| --- | --- |
| Dedicated resource group `group`, module deployment `paper` | `rg-strategylab-paper-eus`; separately approved deployment operator creates/configures only reviewed additive resources. No runtime RG Contributor/Owner. Controller's sole RG exception is operation-status read below. Deployment/role-assignment permissions require separate approval. |
| Virtual network `vnet`, VM subnet `subnet` | `10.42.0.0/24`, VM subnet `/26`; NSG and Key Vault service endpoint. Default outbound access disabled; explicit outbound via VM public IP. No Functions VNet integration/private endpoint. Runtime identities have no network-management role. |
| Network security group `nsg` | Deny inbound except optional approved operator IPv4 `/32` TCP22. No application, broker API or VNC port. Default outbound rules are not a destination allowlist. |
| Public IPv4 `ip`, NIC `nic` | Standard static IP attached to the VM; IP forwarding disabled. Reachability is not authentication; NSG/SSH key checks apply. No runtime role to reconfigure these resources. |
| VM `vm` | Public-key SSH only; passwords disabled. Controller has only five VM-scoped actions below. VM Agent/Run Command is root-capable; actual guest/deploy-user/root/helper/mount behavior requires commissioning. |
| VM-generated OS disk, data disk `disk` | Two64GiB platform-key Standard SSDs; VM deletion detaches, not deletes both. Data disk explicitly denies network export/public access; implicit OS disk lacks that standalone explicit property. Guest root/Run Command can access mounted data; no separate runtime disk-management role. Host encryption is not CMK/root isolation. |
| Key Vault `vault` | Entra RBAC, not access policies; VM Secrets User below. Public endpoint/default-deny firewall/no trusted-service bypass, only VM subnet service endpoint plus optional approved operator `/32`. Private import needs separate operator data rights; network access alone grants no secret read. Soft delete/purge protection do not prevent authorized reads. |
| Recovery/control storage `storage`, Blob service `blobs` | `stslpaper{suffix}`; HTTPS/TLS1.2, anonymous/Shared Key disabled, public authenticated endpoint/default-Allow/no bypass. Local users/SFTP/cross-tenant replication explicitly disabled. Versioning and7day blob/container soft delete; no age-based recovery pruning. Runtime RBAC is container-scoped below. |
| `containers`: `control`, `receipts`, `backups` | Each `publicAccess=None`; exact grants below. Contributor includes delete capability, so application-preserved backups/versions are not immutable/WORM. No controller direct backup grant. |
| `functionStorage`, `functionBlobs`, `functionPackage` | Separate `stslfunc{suffix}`/private `packages`; public authenticated HTTPS/TLS1.2, no anonymous/Shared Key,7day soft delete. No SFTP/local-user resource. Host locks/state and packages share this account, not trading storage. Functions account-scoped Blob Data Owner; no VM grant. |
| Functions hosting plan `functionPlan` | Linux FC1; no runtime plan-management role. Separately approved deployment operator only. Max1/512MB/no-always-ready app settings are not HA. |
| Functions app `controllerApp` | Separate MI, public ingress disabled/HTTPS/TLS1.2; reviewed package timer-only/no HTTP trigger. Timer disabled/default heartbeat-only. No runtime ARM app-configuration/publication/role-assignment grant; package-storage write authority is different. Actual isolation/activation commissioning required. |
| `functionScmPublishing`, `functionFtpPublishing` | Both `allow=false`; no SCM/FTP basic credentials. Does not deny all Entra-authorized ARM deployments. Future publication is separately approved operator workflow, not public SCM push. |
| Log Analytics `workspace` | Local auth disabled,30day retention; selected diagnostics/workspace-based Insights. No runtime query/admin role. Operator query rights separately approved. No private ingestion/query network endpoint. Never log credentials, SAS URLs or raw private account exports. |
| App Insights `functionInsights` | Workspace-based, local auth disabled/Entra ingestion. Functions component-scoped Metrics Publisher below; connection string is not a query role grant. |
| `controllerDiagnostics`, `vaultDiagnostics` | Platform routes `FunctionAppLogs`/Key Vault `AuditEvent` to workspace; not runtime reader/admin roles. Actual table/delivery unproved by settings alone. |
| Email action group `alerts` | Azure Monitor delivers to genuine privately supplied operator recipient. No runtime receiver/action-group edit role. Values stay out of Git/chat/output; actual independent delivered notification still required. |
| Conditional query alert `heartbeat` | Absent by default. Separate creation approval only after actual diagnostic table/query commissioning; Azure Monitor evaluates query/invokes `alerts`. No runtime rule-management role. Absence/empty/failure delivery must work without VM/controller; trading remains unarmed. |
| Resource-group budget `budget` | $50/month Cost budget; email at$30/$40/$45/$50; no runtime edit. Notification is not billing cap, entry admission or unsafe shutdown authority. |

#### Exact runtime role assignments

These are all declared assignments, not evidence that inherited permissions
are absent. Built-in roles retain full capabilities, not only helper intent.

| Resource scope | Principal and role | Assignment symbol |
| --- | --- | --- |
| This Key Vault | VM: **Key Vault Secrets User**, all secrets in this vault, not one name; no Functions direct vault role | `vaultReader` |
| Recovery `control` container | Functions: **Storage Blob Data Contributor**; VM: **Storage Blob Data Reader** | `controllerControl`, `vmControlReader` |
| Recovery `receipts` container | VM: **Storage Blob Data Contributor**; Functions: **Storage Blob Data Reader** | `vmPersistence` index1, `controllerReceipts` |
| Recovery `backups` container | VM: **Storage Blob Data Contributor**; no Functions direct grant | `vmPersistence` index2 |
| Entire separate Functions storage account | Functions: **Storage Blob Data Owner**, including container/blob administration/data/ACL/user-delegation-key generation; no VM grant | `functionHostStorage` |
| This App Insights component | Functions: **Monitoring Metrics Publisher**, not workspace query/reader | `functionMetrics` |
| This single VM | Functions custom `vmControllerRole`, assigned only at VM | `controllerVm` |
| This dedicated RG | Functions custom `asyncStatusRole`, exactly `Microsoft.Compute/locations/operations/read`, no other RG reads/writes | `controllerAsyncStatus` |

`vmControllerRole` contains exactly these control-plane actions, with no data
actions, wildcard, VM create/delete/resize, role assignment or extension-write:

```text
Microsoft.Compute/virtualMachines/read
Microsoft.Compute/virtualMachines/instanceView/read
Microsoft.Compute/virtualMachines/start/action
Microsoft.Compute/virtualMachines/runCommand/action
Microsoft.Compute/virtualMachines/deallocate/action
```

Both custom role **definitions** (`vmControllerRole`, `asyncStatusRole`) have
the dedicated group as assignable scope, not group-wide assignments.
`controllerVm` is VM-only; `controllerAsyncStatus` is RG-scoped.
Container Reader/Contributor does not authorize an account-level delegation
key. Functions' account-scoped **Owner does**, including
`Microsoft.Storage/storageAccounts/blobServices/generateUserDelegationKey/action`.
Operator-only publication is workflow/ARM authority, **not IAM denial of MI
SAS generation**. The helper's15minute window is not an account-wide issuance
limit; no narrower role is claimed. Owner can modify host/package blobs, so
that account is not an integrity boundary against the Functions identity.
No direct Functions Key Vault/backup role likewise does not isolate those
secrets/data from a compromised root-capable controller acting through the VM.

#### Operator and live-verification boundaries

Provisioning, role definitions/assignments, private import, queries, optional
SSH, publication and recovery remain separate operator permissions/approvals,
not standing runtime roles. Do not silently use subscription Contributor/Owner
or assume inherited developer access is reviewed. Proposed publisher needs
delegation-key generation only at this Functions account, read/upload only at
source container, publication/exact-status only at selected app. No account
keys/subscription-wide data rights. Minimum actual ARM/status rights and
RP/history/log privacy still require commissioning.

The exact reviewed source snapshot may receive the separately approved
HTTPS/read-only <=15minute bearer SAS. It is not VM-bound or permission to
write/publish. No real token/upload/publication has happened. Before reliance,
record actual principals/scopes/inherited access without secret values and
verify intended access, expected denials and delivered independent alerts
within approved unarmed commissioning. Supabase/Oracle/broker credentials
remain external dependencies, not new Azure grants or a second trading DB.

### Synchronized genuine-input and actual preview evidence

Parent `15a55f2` records completed operator-local public key/recipient entry,
redacted validation by **exact committed `83f9462`**, and successful accepted
template compile without source diagnostics. No private-key/passphrase,
recipient or parameter values were opened/displayed/committed here. Private
parameter/full response stay in the operator's local input directory, not
Git/Library. SSH ingress remains denied and heartbeat query resource omitted.

Actual read-only subscription what-if
`sl-paper-preflight-20261207t234705z` exited0/Succeeded:
39planned creates including roles,0existing modifications/deletions,
0out-of-`rg-strategylab-paper-eus`,0other/ignored/unsupported change types.
Every resource ID/type was checked, not just status. Compiled template SHA256
is `1bc9d2732d1c2da97f6ca0c7938215c096386914f7d0e94ca6accd4c151fec4e`;
private response SHA256
`19435ba880765105903a98437389dfc822e725676d7ea7452109dfea45d59fcc`.
Both computed storage names/vault were available, not reserved. Group remained
absent, App NotRegistered, other selected providers including Insights
registered. No resource/role/provider mutation occurred. Preview does not
prove actual quota/MI/activation/restore/independent delivery/CAD replay.
The current quota correction and source-based forecast above, not historical
requests for genuine inputs/support, govern remaining readiness.

### Earlier bounded readiness result (historical input request superseded)

The earlier result below requested the source aggregates now supplied above;
do not request another report or reinterpret incomplete-to-complete bytes as
growth. Its$48.97478080/56h/10GB scenario is replaced by the final48h/34GB
forecast above; exact historical arithmetic/evidence is preserved.

This reconciles the coordinator's subsequent evidence without replacing the
older implementation history below:

- The user accepted **only the ten mapped design-risk instances** in packet
  `83f9462`, accepted explained authenticated-public storage, retained the
  **$50 monthly forecast ceiling**, and approved reduced planned hours/sessions
  and pausing future admissions. There is no guaranteed22-session allowance.
  Microsoft.App registration is permitted only if required for the selected
  route and still unregistered; no such necessity or registration is inferred.
- Parent `7a959b22653b80e9cc79fbeb4c665ad7d3030665` records every38 source
  resource/module binding, implicit OS disk and expanded container grants.
  Functions' account-scoped **Storage Blob Data Owner includes**
  `generateUserDelegationKey/action` and package writes. Operator-only
  publication is a workflow/ARM-authority boundary, not IAM denial of runtime
  SAS issuance or package integrity against that MI. Container-scoped
  Reader/Contributor does not grant account-level delegation. Public
  authenticated storage is neither VM-only access nor private networking.
  No accepted role or IaC change is proposed.
- Parent `15a55f2bffcecde27ebb09313c7c7d99ca995226` completes genuine local
  inputs/redacted validation, accepted-template compilation and actual
  subscription what-if `sl-paper-preflight-20261207t234705z`:
  **39 Create /0 Modify /0 Delete /0 outside the dedicated RG /0 other types**,
  exit0/Succeeded, every ID/type checked. Both computed storage names and the
  vault name were available at that observation, not reserved. Template SHA256:
  `1bc9d2732d1c2da97f6ca0c7938215c096386914f7d0e94ca6accd4c151fec4e`.
  The dedicated group remained absent; App remained NotRegistered and the
  other selected providers were registered. Private parameters/responses stay
  operator-local and were not accessed here. **Genuine inputs, actual additive
  what-if and those point-in-time name checks are no longer missing gates.**

Earlier sections saying those inputs/preview or the ten risk decisions are
pending describe their historical boundary; this dated result supersedes only
that readiness status, not their evidence or the remaining operational gates.

### Five technical applicability dispositions: static closure, not live proof

These are resource-specific technical adjudications under the selected
preparation scope, **not five new user risk waivers**. They reuse retained
Checkov3.4.14 predicates, the accepted `infra/modules/paper.bicep`,
`deploy/azure-functions/function_app.py`, the existing platform analysis and
the parent's actual preview/name evidence. No scanner suppression, unsupported
property, HTTP frontend or role change is needed.

| Retained raw instance | Static disposition and exact evidence | Actual control still required at its existing milestone |
| --- | --- | --- |
| `CKV_AZURE_43`, `stslpaper` recovery/control account | **Resolved: computed-name false positive.** Literal regex is `^[a-z0-9]{3,24}$`; `stslpaper` plus `take(uniqueString(resourceGroup().id),8)` gives17 lowercase-alphanumeric characters. Parent's actual Azure name check returned available. | Recheck availability only when needed for approved creation; an available name is not a reservation. No generic naming redesign or new scan. |
| `CKV_AZURE_43`, `stslfunc` host/package account | **Resolved: computed-name false positive.** Same predicate; `stslfunc` plus the same8-character suffix gives16 valid characters. Its actual Azure name check also returned available. | Same point-in-time availability boundary, not evidence that the account already exists. |
| `CKV_AZURE_17`, controller app | **Resolved as inapplicable incoming-HTTP-mTLS predicate for this timer-only app.** The sole committed function has a timer trigger, not an HTTP binding; IaC sets `publicNetworkAccess='Disabled'`, `httpsOnly=true` and TLS1.2. Absence of `clientCertEnabled=true` does not expose a configured HTTP trigger. | Commission actual app/SCM ingress denial and the deployed trigger/configuration before operational reliance. This does not claim network isolation of the separate storage endpoints. |
| `CKV_AZURE_78`, controller app | **Resolved as legacy-property mismatch for Flex.** The retained rule accepts `siteConfig/ftpsState=Disabled` or `FtpsOnly`; that deprecated property is not supported on this selected hosting model. Exact native `basicPublishingCredentialsPolicies/ftp` and `/scm` resources both have `allow=false`; Flex FTP is unsupported. | Verify actual native publishing policies/expected denials in approved unarmed commissioning. ARM OneDeploy activation and bearer-secret handling remain separate, not proven by this disposition. |
| `CKV_AZURE_213`, controller app | **Resolved at static applicability/design level: unsupported App-Service health-path mechanism, with an explicit replacement control.** The rule expects `siteConfig/healthCheckPath`; FC1 does not support it. The selected timer has no HTTP health endpoint. Prepared independent missing-heartbeat/failure query and delivery, not a fictional health URL, are the replacement. | **Operating effectiveness remains OPEN.** Actual `FunctionAppLogs` ingestion/schema, table-first query, empty-table/absent/failed/late/paused-unarmed cases and independent delivered alerts must pass before trading/arming reliance. Do not equate static closure with delivered monitoring. |

Together with the user's ten accepted design risks, all15 retained instances
now have a specific static disposition. Raw scanner results remain
63pass/15fail/0skip, source67pass/9fail/6skip, both exit1 and failed severity
metadata null: no new passing scan, invented severity or blanket waiver is
claimed. The resource-specific **static applicability work is complete**;
Phase-6/operational security acceptance is not.

### Complete priced launch-month envelope, with explicit unverified inputs

The approved reduce-hours policy permits a conservative **initial month of
three eligible eight-hour sessions**, not22 guaranteed sessions. For planning,
price **56 total allocated VM hours**:24session +16unarmed commissioning/
boot/restore +16extra allocation/failure reconciliation. These are allowances,
not promised durations or authority to force-stop/deallocate. Unused hours
are not admission permission; later admissions require a recomputed forecast.

Use the already retained USD East US price rows, **no refreshed quote/free
grant/credit**, a full31-day IPv4 month, both64-GiB E6 disks all month, original
512-MB/max1/no-always-ready FC1, and all categories below. Functions pricing
deliberately allows1488scheduled invocations (2/hour for31days) plus64manual/
commissioning invocations, **each charged at600seconds**: this avoids relying
on the old unmeasured2500-minute assumption. It does not extend the controller's
original <=570-second authority or change its600-second host setting.

| Selected planning allowance, including commissioning and retained history | USD |
| --- | ---: |
| Both E6 disks,2x4.80; retained static IPv4,744hx0.005 | 13.32000000 |
| D2as_v5,56hx0.086 | 4.81600000 |
| Both E6 transaction caps,56hx2x162400ops/hx0.002/10000 | 3.63776000 |
| FC1,1552x600sx0.5GBx0.000026/GB-s plus1552x0.40/million | 12.10622080 |
| 15-minute log alert plus one resource | 0.55000000 |
| Combined diagnostics ingestion,2GBx2.30; selected retention unchanged | 4.60000000 |
| Combined cloud recovery/host/package storage,256GB-monthx0.0208;100Kwrite/listx0.05/10K and500Kread/otherx0.004/10K | 6.02480000 |
| Key Vault10Koperations and1000emails,0.05; egress10GBx0.087 | 0.92000000 |
| Additional ancillary growth/usage contingency,inside this total | 3.00000000 |
| **Conditional complete estimate** | **48.97478080 ($48.97 rounded)** |

The arithmetic is complete; **the source/growth basis is not yet verified,
so this is not a release-approved forecast or allocation guarantee**.
It leaves$1.02521920 below50, in addition to the already-included$3 contingency
and16extra allocated hours. Do not count those reserves twice. At retained
rates each extra allocated VM hour plus both disk-operation caps adds$0.15096;
another8h gives$50.18246080, another1GB of logs alone gives$51.27478080,
and another100GB-month of cloud storage alone gives$51.05478080.
These are sensitivities, not tolerances silently accepted beyond$50.

The256GB-month allowance must cover **all** adopted/final/provisional/partial/
unknown recovery objects, restoration/test copies, retained source/package
snapshots, host storage and seven-day soft-delete residuals, not just three
new final backups. Conservatively charge retained byte inventory for the full
month when its time profile is unproved. Fourteen completed-session retention
requires a verified successor; newest recovery survives indefinite pause and
unknown/interrupted objects are preserved. No history is deleted to fit256GB.
Local daily full-set archives also consume the64-GiB data disk even though
they do not add a new Azure disk meter. The old182547698-byte metadata report
does not substantiate current inventory, daily growth or restore headroom.
Existing Supabase remains separate; no network/private-endpoint spend is added.

**Exact minimum missing budget action; owner: operator, routed by coordinator.**
Seek separate approval for **one operator-run read-only aggregate metadata
report** in the existing Oracle terminal, over the already configured B3 bot
data/required-log and Gateway settings/log roots, plus existing backup
manifests only. Return a timestamp and totals only:
(1) bytes/file count of these configured roots, including present DBs/WAL/SHM;
the entire configured Gateway tree can be a conservative size bound without
new secret classification. Explicitly note any absent target store rather
than pretending all seven target DBs already exist on the old source;
(2) aggregate bytes of retained local archives,
checkpoints and partial/unknown recovery history; (3) the largest observed
daily increase over the existing available metadata window, with its dates
and coverage, or explicitly unknown if absent; (4) available filesystem bytes
for those stores. No credentials/content/account IDs/raw file listings, new
backup/checkpoint, broker request/login, source stop or private-file inspection
by the agent. Live file sizes are a budgeting observation, **not a consistent
backup**. Do not add a new monitoring/research stage if historical totals
do not exist; keep growth explicitly unknown and report the resulting bound.

Use those totals plus the existing accepted recovery-copy/retention procedure
and prepared package sizes to bound month-end cloud bytes and local active+
staging+archive headroom. Unknown copies/growth cannot be treated as zero.
If the conservative bound does not fit, reduce planned admissions again under
the approved policy; if even fixed/required retained history does not fit, the
coordinator must return that finite incompatibility rather than change
retention, storage roles, disks or the$50 ceiling. Actual cloud usage is then
reconciled during approved unarmed commissioning **before** any paper admission.
Failure may exceed reserved hours; preserve safe-stop/history, alert and pause
future work rather than promise a hard billing cap or unsafe deallocation.

### Historical FC1 support request (superseded by user-directed gate correction)

The request below was prepared, never submitted. It is **not a precreation
requirement** after the user's explicit correction at the top. Actual
app-specific quota diagnosis belongs to separately approved unarmed
commissioning before controller reliance; contact Microsoft only for a
concrete quota/eligibility/provider failure.

Retained CLI Quota/Web usage did not expose actual FC1 memory headroom.
The parent's later generic Web sites/serverfarms0/0 "No Limit" result and
successful what-if do not repair that absence. Region/SKU listings and public
default quotas are not subscription proof. No supported retained read-only
observation establishes this exact subscription's available FC1 memory;
no repeated generic query, undocumented endpoint research or quota-probe
resource is selected.

**Historical proposed owner: subscription operator/Microsoft**
using the existing subscription privately, not an ID pasted into public notes:

> Please confirm the current Azure Functions Flex Consumption **regional
> subscription-memory quota in East US** for this existing subscription:
> quota name/unit, limit, current consumed or reserved amount, remaining
> headroom, observation time and authoritative portal record or Microsoft
> reference. Does it admit **one Linux FC1/Python3.12 app,512MB,max1,
> zero always-ready instances**, with the selected **non-VNet ARM/Bicep**
> deployment route? State the quota/reservation actually required by this
> configuration rather than assuming512MB is the quota increment. Also state
> whether Microsoft.App registration is required for this exact route.
> This is confirmation only: **no quota increase, resource/probe creation
> or provider registration is requested**.

An existing portal record that exposes those **memory** fields is sufficient;
otherwise obtain that same answer from Microsoft rather than rerunning
generic counts. An inability to confirm is an explicit FC1 gate, not evidence
of zero capacity or an instruction to switch hosting. Quota headroom does not
reserve future physical capacity; even after confirmation, an approved
deployment must fail/stop on allocation or403 errors without scope escalation.
Conditional Microsoft.App permission applies only after route necessity is
confirmed and a fresh status still shows unregistered; this packet performs
no registration and grants no resource, role or quota increase.

### Go/no-go and the precreation/commissioning boundary

This table preserves the earlier `78fa5f3` readiness snapshot. Its source-
metadata request is now completed and its conditional budget scenario is
superseded by the source-based planning closure above; FC1/approval and actual
commissioning boundaries remain active.

| Gate | Bounded readiness result | Owner / smallest remaining action |
| --- | --- | --- |
| Accepted code, ten risks, five static applicability dispositions | Complete for offline preparation; no new implementation defect/review selected. | Coordinator preserves exact existing acceptance and parent's resource access register. No new user risk form. |
| Genuine inputs, redacted validation, actual additive what-if and names | Complete at parent's recorded observation; no resources exist. | Coordinator retains15a55f2 evidence. No repeat operator input collection or preview. |
| Complete under$50 source-backed forecast | Arithmetic/categorical allowance complete at conditional$48.97478080 for three-session launch month; aggregate inventory/growth/headroom unverified. | Operator's one specifically approved metadata-only report above, then coordinator checks the bound under the existing reduce-hours/pause policy. |
| Actual FC1 memory capacity and exact-route provider requirement | Not established by available retained evidence. | Operator/Microsoft supplies the one subscription-specific confirmation above; no increase or probe resource. |
| Actual app/SCM denials, native publishing controls, MI endpoint, package activation, root/mount/restore and delivered monitoring | Commissioning-blocked, not static implementation defects. | These cannot be demonstrated against nonexistent resources. After precreation inputs pass, obtain the existing specific reviewed-main/resource/unarmed-commissioning approvals; keep timer disabled/heartbeat-only, no broker login/owner arming. Then prove actual controls before relying on them. |

It would be impossible to require **delivered cloud heartbeat/alert or actual
destination-MI/restore proof before any destination exists**. The intended
sequence separates static precreation disposition from actual unarmed
commissioning and then paper admission/arming. This packet does **not** silently
move a required live check into a static pass. If a final release approver
instead requires every such live check before creation, the finite decision
is whether to approve creation **only for gated unarmed commissioning** or
hold the destination; code/tests/what-if cannot satisfy that circular condition.
No such creation/main/IAM/job/private action is authorized here.

CAD/native-total freshness, full mixed-currency replay and existing admission/
observed-loss-flattening fences remain unchanged. Preserve ordinary/protective
exits, five symbols/risk, full history, stopped-writer ordering and one paper
owner. Private import, exclusive source stop/consistent transfer, destination
Gateway/paper start, three complete eligible sessions (currently0/3) and
unattended arming all retain separate approvals. Stop at this readiness
handoff, not another code audit, cloud action or research stage.

## Frozen launch blockers (2026-12-06)

**User-directed scope freeze, version 1.1:** finish the implementer's current
task, give it one proportionate integrated review, then work only on the six
blockers below. The task active at the freeze was recovered logging
root/parent/first-active-file binding and its selected CLI/factory/application-
owner integration.
At the freeze it was uncommitted and not accepted or deployed. Its existing
documentation, validation and exact-revision committed handoff are now recorded
below at `57bc810c9404f7ba5dfb8dc909319f28a0813faf`, with canonical handoff
`0e1f5898ef22a9e0112283670628430845a03a66`. The coordinator's one integrated
review accepted that bounded task and selected one integrated B3 completion
batch, not another logging-inventory audit. The user subsequently approved the
stopped-writer ordering amendment below; its bounded offline B3 implementation
has now passed the one integrated review recorded below. Operational acceptance
remains commissioning/caller-gated; no deployment occurred. The user approved
the narrow Action Run Command status-read exception below. The single bounded
B4 implementation is now accepted offline after its single integrated review.
The current B5 batch includes the subsequently user-approved external
Functions/Python3.12 hosting and scoped operator-only publication-source
amendments below; no operational gate is waived.
This incorporates the coordinator's
documentation-only freeze
`80bf5a90eb0948f12dbd75a05a8237d432e19913` without replacing newer evidence.

The target is the existing five-symbol **personal paper bot**:
**start safely -> trade the unchanged ruleset -> preserve state -> stop safely**.
The backtest squash into `main` is already complete. Azure implementation
evidence belongs to its separate branch; no Azure deployment or new operational
permission follows from this freeze. Earlier draft statements that adapters
are unimplemented describe the design-stage snapshot, not current branch
acceptance.

| ID | Launch blocker | Finite exit evidence and existing work record |
| --- | --- | --- |
| B1 | Safe cold start and paper-account ownership | Reviewed pinned release, complete approved Key Vault configuration, correct data mount/permissions, calendar/session fence, explicit expected-account/order binding and one active paper host. Missing or inconsistent inputs block entries; no inherited-exposure reset or reboot bypass. Existing record: `reliability-azure-lifecycle`. |
| B2 | Correct software-USD risk on the CAD account | Unchanged five-symbol risk caps use authoritative whole-account totals and valid decision-time FX, preserving native CAD/USD labels and history. Missing/stale/ambiguous inputs block entries. Complete the existing freshness commissioning and mixed-currency replay acceptance at their recorded gates; neither is waived by USD-only tests or this freeze. No FX trade, base change, new historical download or research run. Existing record: `reliability-azure-lifecycle`; session tracking: `azure-currency-risk-contract`. |
| B3 | Recoverable state and truthful ordered shutdown | Preserve the practical configured bot/Gateway inventory, journals, risk/indicator/cache/log history and identity-bound Supabase/outbox replay. Verify a provisional bot checkpoint; fence entries and freshly reconcile flat/settled exposure immediately before actual joined bot-before-Gateway stop. Verify both stopped, then capture/verify/upload the complete stopped-writer recovery set before an expiring receipt/deallocation. Failure or uncertainty preserves history/allocation, alerts and forbids automatic resumption. Existing record: `reliability-azure-lifecycle`. |
| B4 | Safe external scheduling and deallocation | The existing controller handles calendar/DST, duplicate or late jobs, ownership loss, exact-session/boot/revision receipt expiry/replay, and ambiguous ARM results. Deallocate only from verified safe-stop evidence; otherwise alert and leave allocated. Independent failure/heartbeat alerts and pause work. A budget is not authority for unsafe shutdown. Existing record: `cicd-azure-controller`. |
| B5 | Bounded, secure and cost-reviewed Azure preparation | Accepted IaC/code unchanged; ten risks/five static dispositions/access/input/preview/budget planning complete. Conditional49.85510080USD three-session forecast preserves detailed assumptions below. User approved PR/main release after docs sync/normal checks, not resources. Actual app-specific Flex quota moves to separately approved unarmed commissioning before controller reliance; no support prerequisite/NoData pass/escalation. Exact cold-resource/IAM, activation/MI/root/restore/monitoring and later operational approvals remain. No more source collection; preserve existing Supabase/history/safe-stop priority. Existing records: `cicd-azure-infrastructure`, `execution-azure-prepare`. |
| B6 | Approved exclusive cutover and observed operation | Obtain the existing separate private-import, fresh source/broker inspection, Oracle stop/consistent transfer and destination-start approvals. Preserve protective orders and newest history; never run both hosts or automatically fail back. Retain three complete eligible cold-start sessions with reconciliation, persistence, EOD/backup/stop/deallocation evidence, then obtain explicit unattended-arming approval. Existing records: `execution-azure-cutover`, `execution-azure-shakedown`, `reliability-azure-arming`. |

These are six acceptance buckets, **not six new duplicated task records**.
Existing task IDs, historical failures, accepted fixes and retained regression
tests remain intact. Code preparation, unarmed provisioning, paper entry and
unattended arming are different milestones: a later operational observation is
not a prerequisite for writing code, and an offline pass is not permission to
trade. Live commissioning and private actions retain their existing approvals.

### Approved B3 ordering amendment

The user explicitly selected `stopped_writer_backup` in the coordinator's sole
December 6 decision, persisted in parent documentation-only
`99a7398f2ed68c963a58b89948b970da40f239a5`. Version 1.1 changes **only** B3 ordering:
verified provisional bot checkpoint -> fresh entry-fenced flat/settled
pre-disconnect checks -> actual joined/drained bot-before-Gateway stop and
both-stopped verification -> complete stopped-writer backup verified/uploaded
-> unexpired single-use success receipt/deallocation.

This supersedes the original full-bot/Gateway-before-SDK requirement.
Earlier evidence discussing that requirement, including the `6a1063b` blocker
below, remains **historical**, not an active contrary policy. No completed live
Gateway checkpoint has been established; public IBC findings are not private
pinned-image commissioning. The provisional checkpoint does not certify the
final set or later callbacks. A receipt records the safe-stop chain and final
backup, never a new live broker observation after disconnect. Preserve original
freshness/generation/deadlines; do not extend them to manufacture success.

Any checkpoint/drain/reconciliation/stop/backup/readback/upload/deadline failure
preserves disks/history, alerts, leaves allocated, denies a usable success
receipt and forbids automatic resumption. Partial stop never proves both stopped.
Credential exclusions and all order/data/source/CAD/replay safeguards remain.
B1/B2/B4/B5/B6 and main/resource/private/source/broker/host/session/arming
approvals are unchanged; this is design/code authority only.

### B4 acceptance and approved Functions hosting amendment

The coordinator accepted B4 source
`b1f6a80b1625c4ee8e96b456ba796644855ecb14` / canonical
`643f745a45d7f4ecc9d35cd6e266d78838058ba9` in documentation-only parent
`ec3723a024b07feaa8afb7b4036c73359afa7138`. Its one 18-file/caller review
selected no blocking finding. It independently inspected exact
[47744353754](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47744353754),
367 deployment / 1304 runtime passes, no skips, 1/34 warnings, every step and
build-only image `74c20e7612e06761b03dbc13a173de2a6f35881613250c3ae6f41f6cb23a7c65`.
Its independent native 113 controls include retained 71 B3 cases. Initial
Windows-wheel/native-cryptography runner mismatch was corrected without
source/test changes or dependency installation. This is coordinator evidence,
separate from the child's overlapping scopes, not new host/SDK commissioning.

The user selected **Azure Functions/Python3.12** in the sole runtime decision.
This approves design/code/IaC for the **external controller only**, not resource
creation, IAM assignment, jobs, main promotion, private actions, source stop,
broker/host/session start or arming. Automation Python3.10 packaging is
**superseded**, not accepted despite EOL. Python3.10 reached community EOL in
October2026; Microsoft's Automation retirement policy says retired runtimes
receive no security updates. Earlier Automation-specific schedules, hosting,
diagnostics and the $45.39 allowance below are historical design evidence,
superseded by this amendment and current B5 estimate. B1/B2/B3/B4/B6 safeguards,
five symbols/risk, disks, Supabase and the narrow RG status-read approval remain.

### B5 offline preparation and remaining release gates (2026-12-06)

Functions v4 / Linux FC1 / Python3.12 / 512 MB / one on-demand instance,
zero always-ready instances reuses the accepted `Controller.dispatch`.
The actual Python-v2 timer is UTC `0 15,30 * * * *`, monitored and never
`run_on_startup`: this supplies :30 startup/stop and :15 initialization checks
across EST/EDT without unsupported `TZ`/`WEBSITE_TIME_ZONE`. A late invocation
uses current calendar/session/lease state, not a replayed mutation; native
timer singleton behavior is not a substitute for the existing owner lease.
The cold IaC disables `PaperLifecycle` and sets heartbeat-only mode. Enabling
heartbeat-only diagnostics is distinct from controller mode and owner arming.

Prebuilt source/native dependencies and policy are hash-pinned in an offline
ZIP. Candidate packages cannot enter controller mode; installable bundles
require clean actual main/origin-main, exact approved runtime release and
policy hash. Host timeout is 600 seconds; Functions policy retains its original
60-570-second controller deadline, leaving cleanup margin without extending
receipt/token/broker authority. No Azure package/job or Functions host was run.
Official project/language tooling supports Python3.12; its timer-template
download returned HTTP302, so the actual Microsoft Learn Python-v2 timer
example supplied decorator shape rather than guessed template contents.

The Functions identity gets only the existing VM execution role at that VM,
the approved async-status read at the dedicated RG, control contributor and
receipts reader at their existing containers. Native timer locks/packages use
a **separate** host storage account with Storage Blob Data Owner only there;
no Storage Account Contributor, queue/table role or trading-backup read is added.
Monitoring Metrics Publisher is scoped only to workspace-based Application
Insights, with local auth disabled and `Authorization=AAD`. Native optional
Table diagnostic events are not granted; independent absence/failure alerting
must still be commissioned. Incoming Function-app public networking and basic
SCM/FTP publishing are disabled; authenticated public host/recovery Blob
endpoints remain disclosed, not private networking.

The root helper is prepared separately: finite 18-source bundle, full
transitive wheel hashes, actual reviewed-main comparison, offline venv/import
checks, fixed root-owned no-argument
`/usr/local/sbin/strategy-lab-azure-resume`, cleared environment and installed
interpreter. The only sudo rule names that wrapper with no arguments; it grants
no arbitrary `env`, Python, path or command. Initial operator installation
requires Ubuntu24.04/Python3.12, python3.12-venv, visudo, reviewed clean host main,
root-owned restricted parents and original deployment UID1000. Existing/partial
installation is refused for review; no root installation or services were run.

Local actual native Python3.12 resolved **12 host / 15 Functions wheels**,
installed only in an isolated temporary venv using full hashes, passed
`pip check` and imported actual helper source with Blob12.30.3/cryptography51.0.1.
Initial local ensurepip absence was handled using `venv --without-pip` plus
existing pure pip tooling, without changing shared Ubuntu packages. Initial
bundle tests exposed CRLF lock/fixture and Windows path issues, corrected;
Windows lacks isolated system tzdata and does not earn native-host import credit.
Initial focused native hosting/package/B4 caller scope passed66 cases/no skips;
final native scope passes68/no skips (10 Functions,16 packaging,42 retained B4)
with the existing pytest-asyncio configuration warning. Two added controls
cover early non-Linux installer refusal and installed-user-child interpreter/
root-credential-environment separation. Final exact release CI remains required.
Windows hosting/package controls pass25 with one explicit native-host import
skip; this is not Ubuntu credit. Missing Functions SDK in the default Windows
interpreter caused initial collection failure; zip-path namespace loading was
insufficient. Cached pure SDK wheels were installed only into a session-local
target, after that dependency failure, and the same cases passed. No shared
packages/services changed. An initial missing JSON comma introduced while
editing the plan was corrected; strict JSON/dependencies/YAML and taskboard
validation now pass, regenerated5projects/51tasks/18documents.

Read-only CLI confirms Microsoft.Web registered; East US FC1/Python3.12 and
512-MB/max-instance1 are listed, with runtime EOL2028-10-31. Microsoft.App is
NotRegistered. No provider registration/increase was performed. CLI Quota and
Web usage expose ordinary SKU counts and regional-VM limit0, **not FC1 memory
capacity**; published defaults are not subscription proof. Actual FC1 quota/
capacity and provider requirements remain gates. Compute regional/DASv5
20/0, IPv4 quota10/0, nonzonal D2as_v5 (only zones restricted), host encryption
and Ubuntu24.04.202612030 were refreshed read-only. Allocation is not guaranteed.
Real operator public SSH key and alert recipient are absent, so no additive
what-if was attempted with placeholders and no nominal success is claimed.

Actual Bicep compilation succeeds with no source diagnostic; the CLI prints
only an available-upgrade advisory. Final Checkov3.4.14 source is
**67 passed / 9 failed / 6 skipped**, raw ARM **63 passed / 15 failed /
0 skipped**, no parsing errors, 38 raw resource definitions; both scanner
exits are 1. Original six findings remain. Nine new scoped findings are
host-storage35/59/43/206 and generic App Service225/17/78/212/213.
The original platform-key/host encryption, authenticated public endpoints,
computed name and single-region LRS choices are unchanged; no skip is approval.
New storage has the same disclosed authenticated-public/LRS tradeoff, isolated
native-host scope and valid computed 16-character name. Generic failover/zone
checks demand HA outside the approved personal scope; platform healthCheckPath
is unsupported for FC1, and no HTTP trigger/public ingress exists for mTLS.
FTP is unsupported by FC1 and actual basic-publishing policies deny FTP/SCM;
adding deprecated `ftpsState` merely to satisfy a scanner is not a fix.
Supported HTTP2 is enabled; its prior18/67 findings cleared. Severity metadata
is null: no scanner high/critical score is fabricated. Contextual residual risk
is at-rest/network defense-in-depth and single-region availability, with a
high-impact trusted root-capable controller compromise boundary, **not secret
isolation or a proven exploitable bug**. Security exception resolution and the
Phase-6 self-check remain **not passed**; this handoff does not advance to deploy.

Refreshed public prices and all raw rows are retained as B5 session artifacts.
The current **conditional $49.08/month** scenario assumes no shared free grants:

| Selected consumption | USD/month |
| --- | ---: |
| D2as_v5 176 hours, two E6 disks, static IPv4 normalized730h | 28.386 |
| Both E6 transaction caps,162400/h/disk at0.002/10000,176h | 11.43296 |
| FC1 512MB,2500 total function-minutes at0.000026/GB-s,1488 executions at0.40/million | 1.95060 |
| 15-minute system-log alert plus one resource | 0.55 |
| Combined Functions/Insights/vault diagnostics,1GB at2.30 | 2.30 |
| Retained hot-LRS40GB-month at0.0208,20Kwrite/list and100Kread/other | 0.972 |
| Key Vault10Koperations,1000emails,5GBegress at0.087/GB | 0.485 |
| Extra allocation/boot/backup/egress/usage contingency | 3.00 |
| **Total (rounded)** | **49.08** |

The E6 mount meter applies to shared disks; these disks are not shared, so no
extra mount fee is charged in this scenario. Capacity/IP remain billed while
deallocated. Forty GB-month includes final/provisional/partial/soft-deleted
recovery, Function packages and growth; it is a scenario, not measured total
or permission to prune history. The earlier authorized 182547698-byte bot+
Gateway metadata footprint is not fresh complete-inventory/growth evidence.
Local history archives accumulate approximately N times the then-current set
size plus active/staging files; actual disk headroom and retained growth must
be checked privately at the existing gate. No private contents were inspected.
23 eight-hour sessions under the same assumptions reach **$50.28**; a31-day
IPv4 month adds0.07. Overrun/unknown growth pauses future admissions for review,
never deletes history or forces unsafe deallocation. No legal eligibility,
unused free allowance, paid-cap removal or hard spending/safe-uptime guarantee
is inferred. Supabase remains separately billed.

This is one bounded B5 code/preparation handoff, not Azure deployment. Supported
actual cloud package/MI/scope/boot/diagnostics/query/email, current FC1 quota,
real-input additive what-if, security resolution and specific main/resource/
private/source/destination-start/three-session/arming gates remain open.
Official [Flex infrastructure deployment](https://learn.microsoft.com/en-us/azure/azure-functions/functions-infrastructure-as-code?pivots=flex-consumption-plan)
requires `released-package.zip`, literal ARM `/onedeploy` and
`remoteBuild=false`; direct private-container upload does **not** activate code.
Public push tools are not assumed reachable with ingress disabled. Private
OAuth package-source fetching by the selected MI/OneDeploy route is not
established by those docs; it remains a finite B5 commissioning/policy blocker.
At that original B5 boundary no SAS, shared-key/public-source, temporarily
public ingress or added private-network spend/permission was approved. Only
the source policy is superseded by the explicit scoped amendment below.
The offline builder now uses the exact
required filename and the CI checks actual ZIP roots/dependencies/exclusions.

### B5 committed source and exact release CI

Source `a6537c4cd793fcc41cdb0d5e54500ba6d3cd96cf` is committed/pushed:
one21-file batch implements supported Functions/native package and narrow
host-helper preparation, associated IaC/docs/tests, not another B4 audit.
Exact [47751988465](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47751988465)
completed successfully on that full SHA. All3jobs/every27steps were personally
inspected: guardrails393passes/1warning, runtime1304passes/34warnings, no skips;
bash-n, ShellCheck and dummy Compose configuration pass. The Ubuntu24.04/
Python3.12 job actually installed full hash-locked native dependencies,
passed pipcheck, imported the original helpers with Blob12.30.3/
Functions1.26.0 and no application start, built/inspected the actual
`released-package.zip` root/dependencies/no wheelhouse-or-bytecode, imported the
actual decorator and refused candidate installation. This replaces the
earlier unexecuted-build draft claim with real native build evidence.

Full build-only runtime image:
`sha256:3f6e2d8fcd4e60305d7ffdfcd67cb4a4e55984541484e64d8665009bc279b1d3`.
No image, broker, Functions timer/cloud job or root installer was started.
Existing action runtime annotations note Node20 actions forced onto Node24;
these are separate from the1/34 Python warnings, not a new validation pass
or an unrequested action-upgrade stage. Local68 native and25Windows/
one explicit native-only skip remain distinct/overlapping evidence.

Exact metadata/full logs are retained in session `b5-release-ci-metadata.json`
and `b5-release-ci.log`. Raw/source Checkov files are retained unchanged
(PowerShell UTF16 output, not silently converted):
source SHA256 `3d295a1c170c6d1bda10643872cc7425d80fc908519d102344ca57387aeaf24b`,
raw SHA256 `d33e7335ec52537f79a2557efae6cbaf6c482a1421fb86ebb53ea73986c306ad`.
All failed severity fields are null;67/9/6 and63/15/0 remain non-passing.
Initial premature per-job log retrieval was unavailable until the whole run
completed; final full logs are actual completed-run evidence.

This source receives **one integrated B5 review/handoff**, not acceptance of
security/FC1 quota/private OneDeploy/real-input what-if/commissioning or
deployment. Follow-up evidence changes only documentation/project records, not
tested source. No main/resource/IAM/private/source/broker/host/session/arming
authority changed; stop here for the frozen review boundary.

### Sole B5 review finding: Functions artifact pin/import correction

The coordinator's one integrated review of `a6537c4` / `b8970db` found one
code blocker in `prepare_azure_functions.build`, not another ownership or
runtime stage. Its real `wheel_lock` reproduction accepted Functions1.25.0
although committed requirements pin1.26.0; shared host-only validation requires
Blob12.30.3, not Functions. The native Functions importer used `-I`, which still
loads ordinary site-packages; the CI installs an ambient1.26.0 SDK beforehand.
Thus bad/missing artifact SDK could be masked by ambient packages. The actual
original CI artifact contained1.26.0: its393/1304/no-skip success remains valid,
not retroactively failed.

The coordinator independently inspected original exact47751988465/all3jobs/
27steps/relevant execution logs, native package/negative candidate controls and
build-only image, and passed68 native cases. Separate50Windows/18skips and
session-local dependency-restoration failures are not additional native credit.
No other code-blocking finding was selected. B3/B4 acceptance and original
security15/raw, FC1/private publication/what-if/cost/commissioning gates remain.

The correction stays in the Functions builder: derive the SDK pin from exact
committed requirements, require it in the prepared artifact lock before pip,
then verify the installed metadata version and actual SDK module location.
Native import uses `-I -S` with explicit artifact paths, excluding ambient site
packages while retaining stdlib. Shared host `wheel_lock` is unchanged.

Four focused native regressions use original builder/shared wheel validation,
synthetic committed source/wheel metadata and simulated pip completion; they
do not claim actual bad-wheel installation. Missing/direct1.25.0 SDK refuses
before install; metadata-only artifact with declared1.26.0 or wrong1.25.0 cannot
borrow a real ambient1.26.0 SDK. Actual native import runs in those latter cases.
All4 failed on unchanged original builder with missing expected refusal and
pass after correction; all14 Functions cases now pass native/no skips.
An initial test-venv closure missed MarkupSafe through ambient pip tooling and
one shell-quoting command failed; only the owned temporary venv was corrected
with the full existing hash lock, no shared package/service changes.

The4 package cases require actual LinuxPython3.12 and are run explicitly in
the existing native packaging CI job. The general Python3.11 job reports their
platform skips rather than pretending that host contract ran there. One new
exact corrected-source CI/actual artifact build remains required; do not rerun
the old CI or open another implementation/audit batch.

Corrected source is committed/pushed at
`38e100ef8feaede15468d562f57e198cd47591db` (six files, only this finding,
focused tests/native CI selector and related documentation).
Exact [47922852254](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47922852254)
completed/success on that full SHA; all3jobs/every27steps/full relevant logs
were personally inspected. Python3.11 guardrails pass393 with4 explicit
Linux3.12-only skips/1warning; the native Python3.12 packaging job runs those
same4 cases and passes all4/no skips/1warning, then actually builds/imports
the exact1.26.0 artifact under `-I -S`, verifies ZIP content, pipcheck and the
negative candidate-install gate. Native package imports therefore cannot borrow
the globally installed SDK in this corrected run.

Runtime1304passes/no skips/34warnings and build-only image
`sha256:777ed1ea8032e7d7bd6d4a7a9068cb2cd4941da76000098e2b18f7dc8ea16a03`
are actual completed-run evidence, not startup/commissioning. Original
47751988465 was not rerun and remains valid. Metadata/full logs are retained
in `b5-correction-release-ci-metadata.json` and `b5-correction-release-ci.log`.
The owned temporary native correction venv was removed; shared packages,
resources, host-only wheel contract and IaC were untouched. Taskboard remains
valid/regenerated5projects/51tasks/18documents. This completes the sole code
correction and stops at corrected handoff; security15/raw, FC1/private OneDeploy,
genuine inputs/what-if,23-session50.28 cost and commissioning remain open.

### Accepted B5 code and scoped operator publication amendment (2026-12-07)

The coordinator accepted corrected offline source
`38e100ef8feaede15468d562f57e198cd47591db` / final canonical
`ab2b163575ef30a15ab30471e614feb89a8234b6`. Its independent exact47922852254
inspection and14 native Functions cases/no skips close the sole finding.
B3/B4/corrected-B5 code is not reopened and prior CI is not rerun.

The subsequent bounded official-source research establishes ARM service-side
pull without client-to-app ingress, but **not** which identity authenticates
a separate private OAuth `packageUri`. Destination deployment-storage MI is
not proof of source-fetch authentication. Direct Blob upload is not activation.
The user selected **prepare_scoped_user_delegation_sas**, not holding the
OAuth-only route pending support: **DESIGN AND OFFLINE PREPARATION ONLY** of
a nonrenewing <=15-minute HTTPS/read-only user-delegation SAS to one exact
reviewed package. Private/nonanonymous storage, `allowSharedKeyAccess=false`,
disabled app ingress, original destination system MI, controller and existing
VM/RG roles remain unchanged. No real token generation, private-value
inspection, IAM/provider/resource change, upload/publication/job, source
stop/transfer, broker/host/session start, main promotion or arming is approved.
This changes only B5's source policy, not the other frozen launch gates.

`publish_azure_functions.py` prepares a non-secret plan by default, entirely
offline. The tool verifies independently reviewed ZIP/release hashes, clean
exact main, noncandidate manifest/policy, required `released-package.zip` and
selected app/dedicated storage. It is an operator-workstation tool, not part of
the prepared18-source host/runtime-controller package. Existing B3/B4/helpers,
Functions builder/wheel locks, IaC and all runtime permissions remain untouched.

The future specifically approved operator-only TTY path has no SAS/credential
argument or output. It captures existing CLI OAuth privately, verifies disabled
ingress/original destination MI and private HTTPS/shared-key-disabled source,
uploads without overwrite, snapshots and hashes that exact snapshot, and
requests a bounded user delegation key/SAS. The SAS grants only read over
HTTPS to that one immutable package snapshot. Snapshot bytes/operations are
retained cost, not a second approved package or deletion authority. Upload time
consumes the original15-minute window; rollback, deadline and monotonic checks
never extend it. No fallback or automatic mutation/key/SAS renewal is offered.
The bearer URL exists in memory and the authenticated OneDeploy request body
only, with `remoteBuild=false`; the journal contains no SAS, key, response
body, URL, service error text or CLI token. Service errors/cleanup are redacted.
Private terminal/debug/transcript/core-dump handling is an operator prerequisite;
Python cannot guarantee memory erasure. ARM/resource-provider history/log
secrecy is **not** established by secure parameters or this tool.

The attempt journal is created exclusively before any cloud effect. Successful
upload, ARM HTTP200/`Succeeded` and `BuildSuccessful` are never activation.
Only the exact deployment ID returned by that submission and terminal HTTP200
`RuntimeSuccessful` with1successful/0failed/0pending instances/no errors can
report `activation_reported` within the original window. It does not claim
commissioned timers/MI/alerts or safe trading. No usable returned ID means
unknown/private operator correlation, never guessing `latest`.
Failure/lost response/timeout preserves source/history and refuses reissue.
The separate reconciliation path only GETs the recorded exact ID; late runtime
success is labelled `late_activation_observed_not_authorized_success`,
nonzero, and leaves original expiry unchanged. Actual Flex response-ID mapping,
terminal activation and secret handling at ARM remain commissioning-gated.

Necessary issuer/upload/snapshot/publisher rights are **operator-only** at
the dedicated host-storage account/source container/selected app, not runtime
MI grants. Delegation-key action is account-scoped; blob read/write is
source-container-scoped; app/OneDeploy and preflight reads remain at selected
resources. No blanket Contributor/Reader, `listKeys`, role grants, live
assignments, new VM/RG action or network spend is prepared. Exact registered/
accepted minimum status permission remains a commissioning question, not an
invented role action or automatic escalation. No additional fixed-charge
resource is added; actual upload/read/copy/snapshot/retention/egress usage is
unmeasured and consumes the existing conditional allowance, not a fresh quote.

Changed-scope validation: **45 offline cases pass on Windows Python3.12 /
actual Blob12.30.3**. Real signing uses only an explicitly synthetic delegation
key, never an Azure-issued key/token. Coverage includes exact ZIP/main/target,
nonoverwrite/snapshot/hash readback, actual SDK `r`/`https`/`bs` signing,
private policy drift, failures/disconnect/no returned ID, build-versus-runtime
status, mismatched/partial activation, lost-response/deadline/rollback,
read-only late reconciliation, non-TTY refusal, redacted errors/cleanup and
logging restoration. Initial redirect test expected the wrong existing helper
exception class; corrected the test, not the accepted shared helper. The
actual SDK URL test also corrected its synthetic snapshot to the service's
seven-digit UTC-Z format already required by the tool, not a local `+00:00`
datetime string interpreted as a query-space.
Source `dbc12f6e0443ca57ecede85a3a73c161e71f1e2f` is committed/pushed.
Its sole exact-source
[CI47928132856](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47928132856)
completed/success on that full SHA; all3jobs/every27steps and relevant actual
execution logs were personally inspected. Python3.11 guardrails pass438
(including the45 new publication controls), with the4 existing explicit
Linux3.12 package-only skips/1warning. The actual Ubuntu24.04/Python3.12 package
job executes those same4 cases/allpass/no skips/1warning, plus full hash install,
pipcheck, strict isolated artifact import, actual ZIP content and candidate
refusal. Existing runtime1304passes/no skips/34warnings; this is the one
required net-source CI, not an old-CI rerun or new B3/B4 audit.
Build-only image:
`sha256:4cc1492ab78ac500c0ff085dcffeeb6e16179c1e35c2de25405a939d1cc5435d`.
No image, service, timer, root installer, real OAuth/SAS or cloud job was started.
Full metadata/logs are retained in session
`b5-publication-release-ci-metadata.json` and `b5-publication-release-ci.log`.
Taskboard validates/regenerates5projects/51tasks/18documents. The final evidence
commit changes canonical/project records only; tested source remains exact.
These synthetic service responses are not real cloud, minimum-scope IAM,
RP/history/log privacy or activation evidence. Security15raw, FC1 quota/provider,
genuine key/recipient/additive what-if,23-session50.28 cost, host/MI/independent
alerts, CAD/full mixed replay and all B1-B6 commissioning/operational approvals
stay open. Stop after the one committed handoff/exact CI, not a new audit stage.

Official sources: [ARM pull versus client push](https://learn.microsoft.com/en-us/azure/azure-functions/functions-deployment-technologies#secured-virtual-networks),
[Flex OneDeploy source/filename](https://learn.microsoft.com/en-us/azure/azure-functions/deployment-zip-push#deploy-by-using-bicep-or-an-azure-resource-manager-template),
[2024-11-01 exact deployment-ID/runtime status](https://learn.microsoft.com/en-us/rest/api/appservice/web-apps/get-production-site-deployment-status?view=rest-appservice-2024-11-01),
[delegation-key scope](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-blob-user-delegation-sas-create-cli)
and [user-delegation SAS allowed with shared keys disabled](https://learn.microsoft.com/en-us/azure/storage/common/shared-key-authorization-prevent#understand-how-disallowing-shared-key-affects-sas-tokens).

### Consolidated release decision packet (2026-12-07)

**Historical pending-state snapshot at `83f9462`:** the later bounded readiness
result at the top records the user's ten accepted risks, completed genuine
inputs/preview, five static dispositions and current budget/capacity inputs.
Preserve this packet's exact predicates/evidence; do not re-ask its superseded
budget choice, risk decisions or genuine inputs.

**GO for accepted offline preparation only; NO-GO for resource creation,
cutover, paper-entry admission or unattended arming now.** The coordinator
accepted publication source `dbc12f6e0443ca57ecede85a3a73c161e71f1e2f` /
evidence-only final `205df197a01bed5863fa5bef5c83055ad986875f` after the one
seven-file/caller review, with no blocking finding. It independently inspected
the exact CI above and ran all45 Windows/Python3.12/Blob12.30.3 cases, no skips.
Its first two isolated-import collection failures were runner setup, corrected
without source/test changes or dependency installation. Those45 overlap the
existing controls; they are not45 additional behaviors or live commissioning.
B3/B4/corrected B5/publication code remain accepted, not reopened by this packet.

This is consolidation of **existing** evidence, not a new scan, price/quota
refresh, test/CI run or cloud operation. It closes the preparation handoff,
not the remaining release gates. B1/B3/B4 remain commissioning/permission-blocked;
B2 remains admission-policy/full-replay-blocked; B5 remains security, budget,
input and commissioning/permission-blocked. B6 is the already-defined later
cutover/session/arming milestone. No new implementation defect is selected.

#### Fifteen retained scanner findings: explicit dispositions still required

Evidence **S** is retained `b5-functions-checkov-source.json`:
67 passed /9 failed /6 skipped, SHA256
`3d295a1c170c6d1bda10643872cc7425d80fc908519d102344ca57387aeaf24b`.
Evidence **R** is `b5-functions-checkov.json`:63 passed /15 failed /0 skipped,
SHA256 `d33e7335ec52537f79a2557efae6cbaf6c482a1421fb86ebb53ea73986c306ad`.
Both Checkov3.4.14 runs exited1 with no parsing errors; all failed severity
and guideline fields are null. These files and the compiled
`b5-functions-template.json` remain in implementer session
`92554829-c8bd-41cd-8fbc-e0389dabda3c`. Reading its retained pinned Checkov
rule source supplies the exact predicates below; it does not rerun the scanner
or assign missing severity. Raw `evaluated_keys` are empty for some checks;
the predicates are not falsely attributed to those empty fields.

Resource aliases preserve the exact raw identities:

- **D:** `Microsoft.Compute/disks.disk-strategylab-paper-eus`.
- **V:** `Microsoft.Compute/virtualMachines.vm-strategylab-paper-eus`.
- **Rstore:** `Microsoft.Storage/storageAccounts.[format('stslpaper{0}', variables('suffix'))]`.
- **Hstore:** `Microsoft.Storage/storageAccounts.[format('stslfunc{0}', variables('suffix'))]` (source `functionStorage`).
- **P:** `Microsoft.Web/serverfarms.plan-strategylab-controller` (source `functionPlan`).
- **F:** `Microsoft.Web/sites.[format('func-strategylab-paper-{0}', variables('suffix'))]` (source `controllerApp`).

For every row, evidence is that exact **R** resource plus its retained compiled
configuration; source skips in **S** are not dispositions. **Owner** means the
user/security approver decides the named residual risk or applicability,
and the coordinator records the resource-specific outcome. None is approved
by this table. A rejected disposition requires only the corresponding approved
remediation/repricing, not an automatic broadening of the architecture.

| Raw instance | Exact existing predicate and selected control | Blocker and smallest disposition/action |
| --- | --- | --- |
| `CKV_AZURE_93`, D | `properties/encryption/diskEncryptionSetId` must match `ANY_VALUE`. Selected disk uses `EncryptionAtRestWithPlatformKey`; VM requests `encryptionAtHost=true`. | Owner: user/security approver. Explicitly disposition platform-key rather than CMK protection; otherwise separately approve CMK lifecycle/IaC/cost. Host encryption is not CMK. |
| `CKV_AZURE_50`, V | `properties/osProfile/allowExtensionOperations` must be `false`; it is absent, not false. Reviewed VM Agent/Action Run Command remains usable. Single-VM execution role cannot directly create/resize/delete VMs, write extensions or roles. | Owner: user/security approver. Explicitly accept the trusted root-capable controller boundary or reject this execution design. Root Run Command can indirectly read VM secrets; role scope is not secret isolation. |
| `CKV_AZURE_35`, Rstore | API year must be at least2017 and `properties/networkAcls/defaultAction` must be `Deny`; selected value is `Allow`. HTTPS/TLS1.2/OAuth/container RBAC, anonymous/shared-key/SFTP/local-user access disabled. | Owner: user/security approver. Disposition this recovery/control account's authenticated-public network surface; otherwise approve a separately priced supported network redesign. |
| `CKV_AZURE_59`, Rstore | `properties/publicNetworkAccess` forbids `Enabled`; selected value is `Enabled`, with the preceding authentication controls. | Owner: user/security approver. Record this distinct public-reachability disposition, not a private-network claim or anonymous-access exception. |
| `CKV_AZURE_43`, Rstore | Literal `name` must match `^[a-z0-9]{3,24}$`; scanner sees an ARM expression. `stslpaper` plus eight lowercase-alphanumeric characters gives17 valid characters. | Owner: coordinator/security approver for computed-name false-positive adjudication; cloud operator for later actual global availability. Do not waive name availability. |
| `CKV_AZURE_206`, Rstore | `sku/name` must be one of `Standard_GRS`, `Standard_RAGRS`, `Standard_GZRS`, `Standard_RAGZRS`; selected `Standard_LRS` is outside that list. Verified retained recovery/history is not regional DR. | Owner: user/security approver. Disposition this account's regional-loss exposure, or separately approve replication/cost changes. No automatic failover is implied. |
| `CKV_AZURE_35`, Hstore | Same API/default-`Deny` predicate; selected `Allow`. Separate native-host/package storage has HTTPS/OAuth, anonymous/shared-key disabled and only its scoped host identity. | Owner: user/security approver. Separately disposition the host/package account's authenticated-public network surface. The approved single-package user-delegation SAS is bearer authentication, not anonymity or private networking. |
| `CKV_AZURE_59`, Hstore | Same forbidden `publicNetworkAccess=Enabled` predicate; selected `Enabled` with separate host/package identity scope. | Owner: user/security approver. Record this account's distinct public-reachability disposition; app ingress remains disabled. |
| `CKV_AZURE_43`, Hstore | Same literal-name regex; `stslfunc` plus eight lowercase-alphanumeric characters gives16 valid characters, but the raw name is computed. | Owner: coordinator/security approver for computed-name adjudication; operator for later actual global availability. |
| `CKV_AZURE_206`, Hstore | Same four geo-replicated SKU values; selected `Standard_LRS`. Native locks/packages are isolated from bot recovery, not regionally redundant. | Owner: user/security approver. Disposition this account's separate availability exposure, or approve its replication/cost amendment. |
| `CKV_AZURE_225`, P | `properties/zoneRedundant` must be `true`; it is absent. Selected FC1 is on-demand512MB/max1/no always-ready, not HA. | Owner: user/security approver. Record the personal/non-HA availability disposition; any supported HA alternative needs explicit scope and cost review, not a fabricated setting. |
| `CKV_AZURE_17`, F | `properties/clientCertEnabled` must stringify to `true`; it is absent. Timer-only app has no HTTP trigger and `publicNetworkAccess=Disabled`. | Owner: coordinator/security approver. Resolve incoming-mTLS applicability for this non-HTTP/ingress-disabled app; operator must later verify actual endpoint isolation. Do not add a public HTTP frontend. |
| `CKV_AZURE_78`, F | `properties/siteConfig/ftpsState` must be `Disabled` or `FtpsOnly`; it is absent. Flex FTP is unsupported; native FTP/SCM basic-publishing policies have `allow=false`. | Owner: coordinator/security approver. Disposition the generic legacy-property predicate against the supported native policies; operator later verifies the deployed controls. No deprecated/ignored property workaround. |
| `CKV_AZURE_212`, F | `properties/siteConfig/numberOfWorkers` must be an integer greater than1; absent. FC1's actual model is max1/no always-ready, not this legacy worker setting. | Owner: user/security approver. Record the non-HA availability/platform disposition, or separately approve supported capacity/cost changes. No fake worker count. |
| `CKV_AZURE_213`, F | `properties/siteConfig/healthCheckPath` is tested against `ANY_VALUE`; absent and unsupported on FC1. Prepared independent absence/failure monitoring is the alternative control, not a new HTTP endpoint. | Owner: coordinator/security approver for platform/control applicability; operator for actual log/query/delivered-alert commissioning. Prepared monitoring alone cannot close this control. |

This is **10 scoped design-risk dispositions, two computed-name resolutions
and three platform/control-applicability resolutions**, not15 newly requested
code fixes or15 separate user forms. No retained evidence establishes a new
required code remediation. Neither null severity nor offline review classifies
every finding as low/false-positive: any material unresolved high/critical risk
still prevents the security gate passing. The Phase-6 security gate is **open**;
no blanket waiver, source skip, successful compilation or green CI closes it.

#### Remaining release inputs and finite next decisions

| Gate | Existing evidence | Blocker / owner | Smallest next decision or action; authority now |
| --- | --- | --- | --- |
| Security disposition | Exact15-instance register above and existing `infra/README.md` table; no new scan. | Resource-specific outcomes and final security gate absent. Owner: user/security approver, recorded by coordinator. | Review this one scoped disposition packet, not all code again. A rejection names its exact remediation/permission/cost change. No live action is approved. |
| FC1 provider and subscription capacity | Last read: Microsoft.Web registered, Microsoft.App NotRegistered; East US Linux/Python3.12/FC1/512MB/max1 listed. CLI Quota/Web usage did not expose actual FC1 memory capacity. Retained Compute regional/DASv5 limits20/usage0 and IPv4 limit10/usage0 do not establish FC1 capacity. | Selected Flex provider prerequisite and subscription-specific capacity unresolved. Owner: cloud operator/coordinator. | Seek specifically scoped approval to register Microsoft.App if still required/unregistered and obtain the actual FC1 capacity result. Registration, quota increase and resource creation are distinct; none is authorized here. Unknown/insufficient capacity stops provisioning rather than changing hosting or expanding scope. |
| Genuine inputs and additive what-if | Genuine public SSH key and alert recipient absent; placeholders intentionally fail. Nonzonal D2as_v5, host encryption and Ubuntu24.04.202612030 were observed earlier, not an allocation guarantee. | No real-input additive what-if/name-availability result. Owner: operator supplies inputs; coordinator prepares the exact review. | At the separately approved input/preflight step, operator supplies the public key, real alert destination and any enabled SSH `/32` restriction through the agreed private workflow. Do not collect them now. Review the dedicated-group/selected-resource additive what-if: no unrelated change/deletion, no placeholder success or resource creation. |
| Budget and retained growth | Existing public-price rows: `b5-retail-prices.json` observed2026-12-07T04:09:34.149796+00:00 and `b5-functions-prices.json`. Conditional22x8h estimate$49.08;23x8h$50.28;31-day IPv4 adds$0.07. Includes two retained disks/IP, disk transactions, Functions, alerts/logs, Blob, KV/email/egress and$3 contingency. | Strict selected estimate is below$50;23 sessions already exceed it,22 leaves only about$0.92. Actual growth/extra allocation and commissioning usage are unmeasured. Owner: user chooses policy; operator supplies later measured usage. | Choose **A:** retain below$50 forecast and reduce planned eligible sessions/hours as needed, pausing future admissions when the complete forecast does not fit; or **B:** explicitly amend the ceiling for23 sessions plus measured growth/commissioning reserve, with the amount chosen by the user. No new ceiling, guaranteed22-session allowance or spending-cap removal is inferred. |

The$3 contingency is **inside**$49.08, not another$3 of headroom. Forty
GB-month is an assumption covering recovery/provisional/partial/soft-deleted
objects, packages/source snapshots and retained growth, not a measured bound.
Local daily archives add roughly N times the then-current set plus active/
staging files. The old182547698-byte metadata footprint proves neither current
complete inventory nor monthly growth. Newest verified recovery survives
indefinite pause;14 completed-session retention needs a verified successor,
unknown/interrupted evidence stays, and seven-day soft deletion retains billed
bytes. These constraints cannot be pruned away to fit the estimate. Failure
can require allocation beyond8h; safe stop outranks cost, and only **future**
admissions pause. No free grant/credit eligibility or hard billing cap is assumed;
existing Supabase remains separate.

Only the budget choice, the mapped security dispositions and a specifically
bounded provider/capacity follow-up are ready to route as the next combined
decision packet. Real input delivery is a later operator action, not a request
to paste values into chat. Do not ask for blanket deployment authority now.

#### Conditional execution order: future approvals, not current permission

| Milestone / B bucket | Evidence and remaining check | Owner and exact future approval boundary |
| --- | --- | --- |
| Reviewed release and cold resources / B5 | Offline code accepted; security/budget/FC1/real-input additive what-if above still open. No reviewed-main promotion or created destination is claimed. | Coordinator/user approves the exact main promotion and, after release inputs pass, the risk/cost-reviewed additive resource deployment. Keep timer disabled/heartbeat-only and paper login unstarted. No such approval is granted by this packet. |
| Operator publication / B5 | Offline main/hash-bound tool accepted. Actual minimum issuer/upload/publisher/status permissions, ARM response-to-exact-ID mapping, terminal activation and ARM/RP/history/log bearer-secret handling are uncommissioned. | Operator-only, separately approved minimal grants at dedicated host-storage/source-container/selected-app scopes and one real publication attempt. Runtime controller/VM-only execution/RG-only status read stay unchanged. One reviewed package, HTTPS/read-only user-delegation SAS <=15minutes, no renewal/fallback; agent never reads/prints token. Unknown response/403/late activation stops, not permission escalation or replay. |
| Unarmed host and identity / B1/B3/B4/B5 | Actual Ubuntu24.04/Python3.12 root-helper/sudoers, UID1000, data UUID/mount/reboot ordering, pinned local images/no fallback and Functions MI's pinned Compute status endpoint at VM plus approved RG-only read remain unproved. | Separately approved unarmed host/MI checks through reviewed installation and `deploy.sh` procedures, not hand-typed Compose/systemctl. Root-capable authority is explicit. No broker login, guest trading job or owner arming follows. Any insufficient scope/mount/boot check fails closed. |
| Private credentials and recovery / B1/B3/B6 | Complete approved Key Vault versions, expiry/redaction/no stale fallback, actual bot/Gateway file classification, all journals/logs/Supabase identities/outbox/dead letters and exact adopted restore including later local control/receipt history remain private commissioning gates. | Operator-owned approved private import/consistent restore, with agent excluded from secret contents. Actual pinned Gateway cold-login restore cannot be claimed from offline snapshots; its live part waits for exclusive broker ownership/start approval below. No discarded history or fresh execution journal. |
| Independent monitoring / B4/B5 | Functions logs/schema/ingestion, actual absence/failure/late/empty-table and paused/unarmed alert delivery remain unproved. Prepared query/action group is not delivered evidence. | Separately approve heartbeat-only live jobs and delivery tests, including diagnostics IAM. Omit query-rule resource until its table exists, then separately approve its supported enablement; no `skipQueryValidation`. Heartbeat timer enablement does not arm controller ownership or permit guest/trading actions. |
| CAD admission and replay / B2 | Timestamped current FX does not date embedded native-total marks. CAD pretrade/regular-bracket-OCA entry transmission remain blocked; full mixed-currency replay is independently unresolved. Uncommissioned observed-loss flattening also stays blocked; ordinary/protective exits remain. | Existing separately approved exclusive-client bounded observation/policy acceptance and reviewed risk-contract/replay gates, not a new download/research task or bypass flag. May proceed with independently approved unarmed cloud checks, never infer entry/arming permission from them. |
| Source cutover and first destination paper start / B1/B3/B6 | Fresh source/broker exposure/protection review, verified actual source stop and complete consistent latest-state transfer are absent; old flat/liveness evidence is insufficient. | Specific user approvals for source review/Oracle stop/private transfer and destination Gateway/paper start, operator terminal only. Verify source stopped before destination login; preserve protection/history/Oracle and Supabase identity. No competing login or automatic failback. |
| Three eligible sessions, then unattended operation / B1-B6 | No Azure complete session observed. Need cold start/E0/fresh data, reconciled fills/commissions/persistence, EOD, provisional checkpoint -> fresh fenced flat/settled checks -> actual joined bot-before-Gateway/both-stopped -> verified full backup/upload -> unexpired receipt/deallocation. | Three complete eligible five-symbol sessions, half-days skipped, under their specific approvals and B2 admission gate. Failure preserves history/allocation, alerts and blocks automatic resume. Only afterward request explicit unattended arming for exact account/release/policy and observe scheduled operation. No test count, liveness or manual session substitutes. |

**Handoff boundary:** route the finite decisions, then approved unarmed
commissioning, approved exclusive cutover, three complete eligible sessions
and explicit arming, in that order. This packet authorizes none of them and
starts no research, audit, resource, IAM, provider, token, publication, job,
private/source/broker/host/session or arming action.

### Review and stopping rule

For a later specifically approved implementation batch, wait for its committed
handoff; do not reopen the accepted batches above or pre-review its live
worktree or send further speculative probes. Review the net current-task change
and its integration with the approved lifecycle, reuse its existing targeted
tests and inspect exact-revision CI. Accept the simplest correct supported
implementation. Generous review means proportionate review, **not** ignoring a
reproducible defect, inventing evidence or waiving broker/data/currency safety.

After that review, consolidate remaining work into integrated B1-B6 batches.
Exercise a supported successful lifecycle and representative failures such as
invalid bootstrap/FX, disconnect or unresolved orders, Supabase outage,
backup failure and stale receipts. Do not require a new stand-alone proof stage
for each helper. Run relevant checks during development and the existing final
net-release gate before promotion; do not restart full review for cosmetic or
evidence-only edits.

Every blocking finding must name B1-B6, a concrete failure or unmet existing
requirement, its launch impact and the smallest correction. Mark each bucket
as passed, implementation-blocked, commissioning/permission-blocked or deferred
to its already-defined later milestone, with evidence. A materially new
requirement outside this list requires the user's explicit scope amendment;
do not quietly add it or silently waive a newly discovered serious risk.

Deferred work includes new adversarial private-field/descriptor-substitution
campaigns without a concrete launch defect, universal external-reader/writer
or hostile-tamper guarantees, formal complete-provenance/latest-projection
projects, unrelated refactors, research/dashboard expansion, ten symbols and
high-availability/failover redesign. This does **not** defer the configured
state, logs, source joining or backup integrity required by B3. Unknown required
sources stay explicitly unsupported and cannot be relabeled verified.

## Decision and authorization boundary

**Recommendation: one D2as_v5 Linux VM, persistent Docker deployment, and an
external Azure Functions/Python3.12 controller.** Start approximately one hour before
the exchange opens; deallocate only after verified session completion.
The approved **draft resource selection** is 2 sustained vCPUs / 8 GiB RAM,
two 64-GiB Standard SSDs, restricted networking, Functions, Blob storage and
small external monitoring. The user chose a **strict $50 monthly estimate**
and declined further subscription inventory.

**User-directed update:** continue using the existing **Supabase project for
persisting trading data**, and add **Azure Key Vault for credentials**.
Blob storage is for lifecycle coordination and recovery backups, not a
replacement trading database. Key Vault is the credential source of record.

**Execution approval:** the user accepted this design and requested end-to-end
preparation: update this document, squash the current backtest continuation into
`main`, then prepare Azure code in a fresh branch. Implement and validate the
runtime/controller/infrastructure before resource creation. Current subscription,
price, quota and network preflight is now part of that authorized preparation.
Specific resource creation, private credential import, source stop/destination
login and unattended-operation arming retain their separate approval gates.

This is an approved design, not evidence of provisioning or operation.
Implementation has begun in the fresh post-squash Azure branch based on
`dfaca74d6b75db7c92d1fbe68d4703d81e55ac81`. Account binding and host-only
credential preparation have focused offline coverage. No Azure resources,
armed scheduler, daily runtime commands or shutdown permit exist yet.
Linux filesystem durability and complete lifecycle integration remain gates.
Oracle has not been stopped or freshly inspected.
The laptop destination is no longer selected; its
[November handoff](2026-11-24-laptop-paper-bot-handoff.md) remains historical
evidence. Preserve Oracle and its complete durable history.

Confirmed scope: individual **paper testing**, existing five-symbol strategy
and risk limits, daily rather than 24/7 compute. No real-money trading,
ten-symbol expansion, research reruns, automatic failover or increased risk.
Implementation is selected; resource creation, exclusive-host cutover and
unattended operation have separate approval/evidence gates.

Before the squash, verify the backtest continuation's regression gates,
including legacy ruleset content hashes and seeded execution/equity digests.
Absent new opt-in entry-filter blocks must not alter existing ruleset identities;
configured blocks must survive serialization and round-trip validation.
Preserve historical experiment records rather than rewriting their identities.

### VM versus App Service

The user confirmed the **scheduled VM** after comparing App Service.
App Service supports Linux custom-container sidecars and convenient application
settings; hosting Gateway and the bot there is possible, not categorically
unsupported. It would require adapting the existing Compose network, persistent
local journals/Gateway settings, single-owner deployment behavior and ordered
lifecycle. App Service persistent storage is not the existing managed data disk.

Stopping an app does not stop charges for its paid App Service plan; deallocating
the VM stops its compute billing. That difference matters for daily-window
savings. Both services support managed identity and Key Vault. App Service
remains a possible independent future dashboard/API host, not the selected
trading host.

## Architecture

```mermaid
flowchart LR
    Operator["Operator: approvals and email alerts"]
    Calendar["Pinned exchange calendar<br/>New York session boundaries"]
    Controller["Azure Automation cloud runbook<br/>Managed identity; bounded jobs"]
    State["Private Blob containers<br/>Owner lease, stop receipts, recovery backups"]
    Vault["Azure Key Vault Standard<br/>IBKR, Supabase and notification credentials"]
    Supabase["Existing Supabase project<br/>Persisted trading data and dashboard tables"]
    Monitor["Azure Monitor<br/>Job failures and missing controller heartbeat"]
    ARM["Azure control plane<br/>Start, Run Command, deallocate"]
    subgraph Host["Single Azure Linux VM: D2as_v5"]
        Guard["Reviewed lifecycle harness<br/>Entry fence and fresh shutdown permit"]
        Gateway["Pinned IB Gateway + IBC<br/>Paper login only"]
        Bot["Existing five-symbol bot<br/>Execution journal and cooldown"]
        Publisher["Existing RemoteDataPublisher<br/>Durable outbox to Supabase"]
        Disk["Separate persistent data SSD<br/>SQLite, Gateway state and bounded logs"]
        Guard --> Gateway
        Guard --> Bot
        Bot --> Disk
        Bot --> Publisher
        Publisher --> Disk
        Gateway --> Disk
    end
    Oracle["Existing Oracle instance<br/>Retain; stop only at approved cutover"]
    Broker["IBKR paper account"]
    Calendar --> Controller
    Calendar --> Guard
    Controller <--> State
    Controller --> ARM
    ARM --> Guard
    ARM --> Host
    Controller --> Monitor
    Monitor --> Operator
    Guard --> State
    Guard -. "VM managed identity: retrieve approved secret versions" .-> Vault
    Publisher --> Supabase
    Gateway <--> Broker
    Oracle -. "Private consistent transfer; never two active owners" .-> Disk
```

The controller must be hosted **outside the VM**: a deallocated VM cannot run
its own wake-up cron. VM allocation, Linux boot, Docker readiness, broker
login, data readiness and trading authorization are different states.
Automation is not an order-execution service and receives no trading secrets.

## Resources and security

Proposed region is **East US**, based on verified public prices, not verified
subscription capacity or a data-residency decision. Provisioning must check
quota, subscription restrictions, names, image compatibility and actual
SKU availability. A deallocated VM may fail to reacquire capacity.

| Resource | Selection and reason |
| --- | --- |
| Resource group | Dedicated paper-test resources and cost tags; no changes to existing Azure resources |
| Linux VM | D2as_v5, x86-64, non-Spot, non-burstable; supported Ubuntu LTS image, SSH keys, Trusted Launch where compatible |
| OS SSD | 64 GiB StandardSSD_LRS; OS, Docker and reviewed checkout; user retained the two-disk layout |
| Data SSD | 64 GiB StandardSSD_LRS; persistent runtime state separate from OS/rebuilds, not a redundant copy |
| Network | One VNet/subnet, NIC, NSG and Standard static IPv4; explicit outbound connectivity |
| Automation | Basic account, supported cloud PowerShell runtime, system-assigned identity; no Hybrid Worker on the sleeping VM |
| Supabase, existing | Retain the existing project, trading tables, publisher identity and dashboard integration; no replacement Azure database |
| Key Vault | Standard vault, Entra/RBAC, soft delete and purge protection; VM identity can read required credentials |
| Blob storage | StorageV2 Standard_LRS for coordination/recovery only, HTTPS/TLS 1.2+, anonymous/shared-key access disabled, identity-based access |
| Monitoring | Small PerGB2018 Log Analytics workspace, Automation diagnostics, independent scheduled-query alert and email action group |
| Budget | Dedicated resource-group $50 budget with alerts; **not a spending cap** |

Use names such as `vm-strategylab-paper-eus`, `aa-strategylab-paper-eus`
and `stslpaper` plus an eight-character lowercase alphanumeric suffix.
Storage names are globally unique and limited to 24 characters; verify
availability at provisioning. The machine-readable resource draft is
[`.azure/infrastructure-plan.json`](../../../.azure/infrastructure-plan.json).
Empty [insights](../../../.azure/insights.json) means **inventory was declined**,
not that the subscription has no resources. Preserve that historical meaning
until the newly authorized preflight records actual observations.

One managed disk would also preserve data through deallocation. Two were
selected for OS/data recovery separation, not because daily shutdown requires
two disks. Combining them on one 64-GiB disk would save $4.80/month but couple
OS rebuilds to journal recovery; one 128-GiB disk has the same disk subtotal as
the selected pair without that separation.

Only SSH TCP 22 from an explicitly supplied operator `/32` is permitted;
otherwise leave inbound access denied. No public broker API, health API,
VNC or Docker socket. The bot API stays `127.0.0.1:8080` and Gateway ports
remain inside Compose. Use an SSH tunnel for operator diagnostics.
Run Command uses Azure VM Agent/control-plane connectivity, not public SSH.
Constrain its scripts to reviewed lifecycle operations with fixed arguments.
It is root-capable: run-command RBAC is powerful, not a security sandbox.

Automation identity gets a custom role scoped to **this VM only**: read VM
and instance state, start, invoke Action Run Command and deallocate.
It has no create/delete/resize/role-assignment permission. Give separate
container-scoped Blob permissions for controller state, not backups.
The VM identity can write lifecycle receipts/backups but cannot deallocate
or grant roles. Define distinct `control`, `receipts` and `backups` containers;
only the controller can arm the active-owner record.
The owner lease is a cooperative fence, not proof that Oracle is stopped.

**Additional explicit user approval during implementation:** the VM gets
`Storage Blob Data Reader` scoped only to `control`, so runtime admission can
independently read fresh authenticated ownership state. It gets no control write,
role grants or deallocation permission. The controller remains the sole
ownership writer/armer; stale local ownership files are never a fallback.

Use platform encryption at rest and HTTPS in transit. Customer-managed
disk/storage encryption keys, Bastion, NAT Gateway, private endpoints, ACR,
AKS and a second trading VM remain intentionally omitted.
Blob endpoints are network-public but **data is private and authenticated**;
cloud Automation needs access. This is a documented tradeoff, not a
private-network architecture. Protect monitor access similarly with RBAC.

### Credentials: Key Vault to the Docker runtime

Use a dedicated vault per application/environment, such as
`kv-slpaper-eus` plus a unique suffix, within the 3-24-character vault limit.
Store the IBKR paper username/password, Supabase publisher service-role key,
Discord webhook, **expected IB paper account ID** and other existing private
configuration there. The account ID is a private identifier, not a login
credential; the user nevertheless selected Key Vault as its source of record.
Non-secret configuration such as the Supabase project URL, service ports,
client ID, symbols and ruleset selection remains reviewed VM application
configuration. Schemas, non-sensitive defaults and safety constraints can remain
in Git; a VM has no App-Service-style application-settings store.
Host configuration must not weaken the reviewed paper-only/risk/lifecycle guards.
No new Supabase project or credential is created by this design.

The **VM's managed identity** receives `Key Vault Secrets User` on this
dedicated vault; it can read secret values but cannot change/delete them or
grant access. `Key Vault Reader` alone does not permit reading values.
The approved operator has separate secret-management access.
Automation is given no Key Vault data-plane role and never transports secret
values in job parameters/output. Its root-capable Run Command permission
still makes it a privileged host-management trust boundary.

Enable RBAC explicitly, soft delete and purge protection with 90-day retention.
Use a Key Vault service endpoint on the VM subnet and a default-deny vault
firewall permitting that subnet and the approved operator IP. No blanket
trusted-services bypass or paid private endpoint is required.
Record metadata-only vault access diagnostics in the existing workspace.
This is a firewall-restricted public service endpoint, not a private endpoint.

Before containers can start, a reviewed host-side adapter retrieves the
**approved secret versions** using managed identity, validates the complete
set, then atomically prepares permission-restricted files compatible with the
existing Compose configuration. Preserve its UID 1000 and `600`/`400` rules.
Secret files are runtime working copies, not the authoritative store.
They and Docker's environment/container metadata may contain credentials on
the encrypted host disks; Key Vault does not magically remove local copies.
Never include values in Git, images, cloud-init, CLI arguments, debug logs,
runbook output or recovery backups.

Failed authorization, network access, retrieval, missing/disabled/expired
versions or partial file preparation blocks startup and alerts; never silently
fall back to stale files. Boot ordering must prevent `unless-stopped` container
recovery after an unexpected reboot from bypassing credential/mount checks.
Credential rotation and version promotion are separate approved maintenance;
do not hot-swap an IB login during a trading session. Retain rollback/version
metadata without printing values. The host-only adapter now retrieves exact approved versions, checks the complete
set, validates UUID/UID prerequisites and atomically promotes restricted files.
Synthetic denial/expiry/partial-retrieval/redaction/escaping tests pass on Windows;
Linux atomic symlink/UID/fsync checks remain unperformed here. No bootstrap or
daily resume integration is deployed or authorized by these code tests.

The initial Python-dotenv roundtrip was a proxy, not Compose proof: actual
Compose parsing exposed doubled trailing backslashes. Azure preparation now
writes literal single-line `KEY=value` files and requires Compose 2.30+
`env_file.format=raw` with an overriding env-file list, preserving quotes,
backslashes, dollar signs and whitespace without interpretation. The real
Compose 5.6 parser is exercised with synthetic values and a poisoned expansion
variable; no containers or IB logins are started. Config-rendering dollar
escaping is a serialization detail, not a runtime value change. Invalid
collection/account/metrics scope or unbounded account-data timeout is also
rejected before startup. The overlay remains inactive pending daily harness
integration and the specific destination approvals.

### Expected paper-account selection and binding

The operator privately identifies the intended account in the paper Gateway/IBKR
account list and stores its ID in Key Vault. The vault does not create an account
or choose one automatically. Account prefix, API port and client ID alone do not
prove paper authorization.

`BROKER__IB_ACCOUNT_ID` feeds the broker connection/account-summary configuration;
warm-up checks the returned account against the configured expectation. Without
an explicit ID, the current summary fallback accepts one account and rejects
multiple accounts. The Azure runtime requires an explicit expected paper account
and successful broker visibility/match checks before entries.
`DASHBOARD__ACCOUNT_ID` is a separate reporting/persistence identity, not the
trading-account selector. Preserve the existing Supabase account mapping.

Account-binding implementation in the Azure branch:

- Compose previously overrode `BROKER__IB_ACCOUNT_ID` explicitly. Its
  `environment` values take precedence over `env_file`, so hydrating Key Vault
  files alone could not replace that value. The inline override is removed;
  an existing host must privately populate the broker ID before deploying.
- `_to_ib_order` now binds the actual outbound `account` field. Configured
  account visibility and conflicting metadata are checked before transmission.
  Focused synthetic tests cover market/limit/stop orders, single brackets, OCA
  parents/children and missing/mismatched visibility. Dashboard identity remains
  separate. Real Gateway/host validation is not established by offline tests.

Missing, ambiguous or mismatched account state must prevent new entries with
explicit diagnostics. These changes need a reviewed-main release before use;
this design is not evidence that the guards are implemented or deployed.

## Normal day and controller behavior

| Time, America/New_York | Proposed behavior |
| --- | --- |
| 08:30 | Cloud dispatcher checks the approved owner/session/calendar, then starts the VM |
| 08:30-09:15 | Boot; verify data mount; retrieve approved Key Vault credentials; resume pinned containers; verify Gateway login, expected paper identity and durable state |
| 09:15 | Independent cloud readiness checkpoint; alert if boot/login/state readiness failed |
| 09:25 | Existing warm-up and fresh session-equity snapshot; entry authorization still depends on all strategy readiness checks |
| 09:30-16:00 | Existing strategy runs with unchanged five-symbol/full-day settings |
| 15:55 | Existing EOD exits; verify actual fills/order reconciliation, not just submission |
| 16:00 onward | Actual cooldown, reports, durable flush, backup and shutdown reconciliation |
| 16:30 | Cloud dispatcher requests guarded stop; deallocates only with a fresh stop receipt |
| Later hourly checks | Reconcile a pending safe shutdown; otherwise alert and leave allocated |

Use an hourly Automation schedule at `:30` and a weekday 09:15 checkpoint.
Most hourly invocations, including weekends/holidays, cheaply do nothing.
Use a supported local timezone and independently convert with
`America/New_York`; verify Automation's exact timezone identifier in an
integration test rather than assuming fixed UTC offsets. Scheduling supports
DST; neither cloud job launch nor VM start is an exact-time guarantee.
Newer APIs also support minute schedules, but this design needs only hourly
dispatch plus the readiness checkpoint.

Both components must consume the **same pinned exchange-session manifest**,
including calendar version/hash, open/close and early-close classification.
Refresh future manifests during reviewed maintenance. Missing, stale,
conflicting or unsupported calendar data blocks new entries and alerts.
Do not use Monday-Friday alone as the market calendar.

**Initial rollout skips early-close sessions.** The current ruleset has
15:00 cutoff/15:55 EOD, and the deployment guard protects weekdays through
16:05. Merely changing the scheduler would be unsafe on a 13:00 close.
Trading half-days needs a separately reviewed session-aware EOD/cutoff and
lifecycle guard, tests, and explicit approval for automated closed-market
operations during that otherwise protected interval. No existing guard is
bypassed by this plan. Holiday/half-day no-ops still emit controller heartbeats.

Every invocation reads persistent `paused/armed/owner` state, takes a short
Blob lease, and reconciles VM state plus the current session record.
Duplicate/concurrent jobs must not double-start, reopen entries or reuse a
stop receipt. ARM transitions are reconciled before retry; after a timeout,
do not assume either success or failure. Bound retries and job execution.
Long cloud polling is avoided; later dispatches reconcile pending operations.

Manual shakedown admission and unattended arming are distinct authorizations.
The VM-side owner contract requires a controller-written `admission` object
with the exact market-session date, `mode` (`operator_session` or `scheduled`)
and a nonempty 32-hex `grant_id`, alongside VM/generation/release/config/calendar
identity. `operator_session` requires `armed=false` and a specifically approved
one-session grant; `scheduled` requires `armed=true` after separate arming
approval. An armed flag alone never grants a session. VM control access is
read-only: it cannot mint either kind of grant. There are no actual grants yet.
The durable host fence also compares the current session to its immutable
admitted date, so a process surviving a missed shutdown cannot reuse yesterday's
permit. Final transmission checks re-evaluate the clock after lock waits and
pre-transmission journal writes, without resetting attempted-order history.

Never automatically start a missed session after its reviewed boot window.
A late boot/restart cannot make historical signals actionable or reset
one-attempt/daily-loss accounting. Entries require a fresh session admission
record, successful warm-up and existing strategy blockers cleared.
Without owner/state services, fail closed for **new entries**, while existing
broker-protected positions continue their approved management/EOD path.
No automatic intraday VM restart, image update or forced deallocation.

## Required runtime contracts (design baseline; current implementation evidence below)

The current [deploy harness](../../../deploy/ibkr-docker/deploy.sh) supports
`stop`, but stopping is **not** broker flattening or a daily-start contract.
Explicitly stopped `unless-stopped` containers do not resume just because
the Docker daemon/VM restarts. The `gateway` operation also pulls/builds a
release; it is unsuitable as a routine daily resume.

Add tested, supported lifecycle operations to that harness, not handwritten
cloud Compose commands. Names below describe proposed behavior, **not
available commands**:

| Contract | Required evidence |
| --- | --- |
| Daily resume | Clean reviewed main release; existing image digest/config hash unchanged; data mount and ownership correct; complete approved Key Vault credential set retrieved before container start; exclusive owner; no pull/build; paper/account/client identity reconciled; startup fence default closed |
| Session admission | Current calendar/session/boot/revision identity, no stale permit, correct paper account, fresh broker/data and journal recovery, warm-up/E0 success |
| Prepare shutdown | Entries durably fenced; normal strategy EOD left account flat and no working orders; actual cooldown/report work completed |
| Final stop receipt | Recorded fresh pre-disconnect checks, actual joined bot-before-Gateway stop and both-stopped verification, complete stopped-writer backup verified/uploaded, single-use unexpired receipt and fresh guest confirmation; not a new broker observation after disconnect |

Repository review found these specific gaps:

- [`cooldown.py`](../../../vibe/trading_bot/core/phases/cooldown.py) uses elapsed
  cooldown time for completion and logs completion before parity/publication
  cleanup; some failures are caught/logged.
- Local strategy positions are not fresh broker-confirmed account flatness.
- [`/api/health` and `/health/ready`](../../../vibe/trading_bot/api/health.py)
  establish other health layers, not successful durable end-of-session work.
- There is no atomic, replay-safe shutdown-ready permit.

Do not infer safety from a clock, log marker, API 200, empty local positions,
absence of a callback or a VM power-state response.

### Shutdown protocol

1. Confirm the exchange session ended and the approved operation is outside
   its applicable protection window. Persist an entry fence that survives
   restart; serialize against resume/recovery/order callbacks.
2. Complete ordinary EOD and cooldown. Use the execution client's fresh
   account-scoped broker positions **and complete open-order visibility**,
   including relevant other-client orders. Validate the expected paper account.
   Unknown visibility, disconnects, nonzero positions, working/PendingCancel
   orders or unresolved executions block shutdown. The cloud controller does
   not place, cancel or flatten orders.
3. Persist executions, commissions, reconciliation state, session bars and
   reports; drain writers/callbacks. A failed data/journal write blocks shutdown.
   Flush the existing publisher to Supabase and record acknowledged versions
   plus pending/failed/dead-letter counts. A publisher outage may pass only if retryable publication is durably
   represented by a tested outbox that survives tomorrow's replay; otherwise
   block. Dead-letter rows or stale-version rejection are not proof of delivery;
   explain/reconcile them rather than counting them as published.
   A notification failure is recorded/alerted, not disguised as success.
   Verify the provisional pre-stop bot recovery checkpoint; it is not the
   final full set while SDK/Gateway callbacks or writers remain.
4. Recheck broker state immediately before stopping; reject intervening events,
   unavailable visibility or identity changes. Actually drain/join bot and stop
   it before Gateway through the approved harness; verify both stopped.
5. Capture the complete stopped-writer bot/Gateway recovery set with manifest,
   integrity/checksum readback and completed upload, preserving required history
   and credential exclusions. Failed/late backup blocks receipt/deallocation.
6. Record a single-use receipt bound to session date, VM resource ID and boot
   ID, release/config/calendar hash, owner generation, broker observation,
   journal/backup manifest, stop results, nonce and short expiry (proposed
   five minutes). Controller atomically claims it under the lease, checks
   expiry/identity/closed fence and fresh original guest/backup/no-failure
   confirmation, then requests ARM deallocation. No fresh-after-disconnect
   broker claim is made.
7. Verify **Deallocated**, not just guest shutdown or Stopped/allocated.
   Reconcile delayed ARM completion. An expired receipt requires a fresh
   guarded verification, not extending its old expiry. Persist consumption
   and final power state so duplicate jobs cannot restart the same session.

A failed/unknown check leaves the VM allocated and alerts the operator; a cost
limit never authorizes unsafe shutdown. Protect this invariant against the
stop/deallocate race: durable fence remains closed, containers stay explicitly
stopped, and manual/automatic resume cannot bypass the owner generation.
Any manual interference invalidates the receipt.
Failure permits no automatic resumption; report the actual partial stop state.

## Persistence, backups and recovery

**Supabase remains the cloud persistence destination for trading data.**
Reuse the existing
[`SupabaseRestDestination` and `RemoteDataPublisher`](../../../vibe/trading_bot/publishing/remote_data_publisher.py):
the current mappings include accounts, trades, order events, price bars,
equity snapshots, positions, operational metrics and strategy annotations.
Preserve account/strategy/publisher identities and version-fenced writes;
do not create an Azure SQL database or move these tables into Blob storage.

Supabase persistence does **not** replace local execution/risk journals or
the SQLite publication outbox. They support crash recovery, reconciliation
and retries while Supabase is unavailable. Existing outbox machinery is
implemented, but complete export coverage and shutdown/reboot replay must
still be verified. Successful transport alone is not proof that every journal
field/commission/reconciliation record has been published.
Observe acknowledgements and retained backlog explicitly.

Keep the checkout at `/opt/strategy-lab`, with persistent runtime directories
on the data disk and existing Compose paths resolved to them.
Mount by filesystem UUID and **refuse startup if the correct data mount is
missing**; never create an empty replacement journal on the OS disk.
Preserve UID 1000 ownership, account/client ID 201 and publisher identity.

Retain SQLite databases and their consistent WAL state, execution/commission
journals, risk/session state, Gateway settings and deployment history.
Do not copy a live database naively: use SQLite online backup or stopped-writer
copy with verified integrity and a complete manifest.
Daily private Blob recovery backups exclude credentials; they supplement
Supabase and preserve local restart state, not a second trading database.
Verify the existing Supabase plan's retention, backups/export recovery and
usage limits separately; no destructive cleanup or plan upgrade is authorized.
Bound local Docker/file logs
and backup versions. Retain the newest complete verified recovery set and its
manifest through an indefinite pause until a successor is verified; 14 completed
sessions is not 14 elapsed calendar days. Immutable `sets/<session>/<nonce>/`
objects are uploaded and completely checksum-read back before manifest publication.
After verifying the newest successor, retain the newest complete set for each of
14 completed sessions. Prune only verified superseded objects and matching
versions/snapshots under a renewable exclusive backup lease. The previous draft
age-deletion rule on all `backups/` objects was unsafe and has been removed.
No lifecycle rule may expire the only latest recovery set, active owner or receipts.
Unknown/interrupted or checksum-conflicting history is preserved and reported for
reconciliation, not silently deleted. Price those bytes and 7-day soft-deleted
residuals; archive or revise the budget before discarding irreplaceable evidence.

Target recovery point: last verified completed session; recovery time:
operator-led before a future session, **not guaranteed automatic failover**.
LRS and a single VM are not regional disaster protection. Test restore on an
isolated, non-trading destination, with entries disabled and no broker login.
Restore approved credential versions through Key Vault, not backup archives.
Stop/deallocate retains disks; configure disk
retention on VM deletion and review any resource-group deletion separately.

## Budget: estimate, not a hard cloud cap

Public East US Linux consumption prices checked December 5, 2026:
D2as_v5 $0.086/hour; D4as_v5 $0.172/hour; 64-GiB Standard SSD $4.80/month;
Standard static IPv4 $0.005/hour. Disks/IP are retained for the whole month.
These are list prices, not a subscription-specific quote.

| Component | Monthly planning amount |
| --- | ---: |
| D2as_v5, 22 sessions x 8 hours = 176 hours | $15.14 |
| Two 64-GiB Standard SSDs | $9.60 |
| Static IPv4, normalized 730 hours | $3.65 |
| **Known compute/disk/IP subtotal** | **$28.39** |
| Automation allowance: <=2,500 job-minutes, without assuming free allowance | $5.00 |
| Blob backups, operations and disk transactions allowance | $2.00 |
| Small diagnostics/query-alert/email allowance | $3.00 |
| Key Vault Standard secret operations/audit allowance | $1.00 |
| Contingency for extra allocated hours/egress | $6.00 |
| **Azure planning envelope** | **$45.39** |

Automation public pricing includes 500 job-minutes/month on eligible offers,
then $0.002/minute. Included minutes are shared across the subscription.
About 744 hourly jobs plus 22 checkpoints at one minute would be ~$0.53
with the full allowance available; do not assume one-minute runtimes or
unused subscription benefits. Measure them and keep polling bounded.

The ancillary allowances are **engineering budgets, not verified consumption
ceilings**. Price the actual monitor rule/query frequency, retained GB,
operations and egress before provisioning. If their honest estimate exceeds
$50, revise the design first; do not omit safety monitoring to fit the quote.
No paid billing/spending-cap removal is authorized.

The public Monitor API lists a 15-minute system-log alert at $0.50/month and
a 15-minute monitored-resource meter at $0.05/month. Confirm which meters
apply to the actual rule; ingestion and other usage are additional.
This supports a small alert allowance, not a complete monitoring quote.

Public Key Vault secret-operation pricing is $0.03 per 10,000 operations.
The $1 allowance is conservative for a few daily credential reads; no HSM,
premium key operations or managed secret-renewal service is selected.
Existing **Supabase charges are separate from this Azure estimate** and cannot
be paid with Azure credits; retain the current plan and verify any usage change.

With these allowances held constant, 23 eight-hour sessions estimate $46.07.
At 730 allocated hours, the same D2 VM alone makes the compute/disk/IP
subtotal $76.03: a stuck-running VM breaks the budget. D4 with two disks has
a $43.52 base subtotal at 176 hours, before ancillary services, so it is not
the selected strict-budget design.

Set resource-group budget emails at $30/$40/$45/$50 and monitor controller
runtime, retained storage and allocated-hour estimates independently.
At a projected overrun, pause **future session admissions** pending operator
review; finish/manage existing exposure safely. Actual Azure budgets evaluate
delayed costs and do not stop consumption. Platform outages, unsafe exposure
or credit exhaustion can still defeat a spending/availability target.
There is no defensible promise of both an absolute $50 cap and unconditional
safe continuous operation.

The user confirmed **individual paper testing** with this subscription, not
real-money trading or a production service. That stated purpose is consistent
with the offer's dev/test intent, not a legal certification of eligibility.
The detected Visual Studio credit offer is for individual dev/test use,
**not production**, with no financially backed SLA and suspension/spending
restrictions. Daily shutdown reduces runtime; it does not change those terms
or guarantee capacity. Verify applicable subscription restrictions during preflight
before creating resources. If a production SLA becomes required, this design
and subscription must change.

### Authorized preflight and implementation checkpoint

The coordinator's December 5 read-only preflight, now recorded in
`.azure/insights.json`, observed the enabled Visual Studio Enterprise dev/test
subscription and absent dedicated target group. Compute/Network/Automation
were initially unregistered; separate user-approved registration completed.
Storage, Key Vault, OperationalInsights, Consumption and Insights are registered.
The initial empty Compute usage response was **not** quota evidence.
After registration, East US regional and DASv5-family quotas each show 0/20
vCPUs. D2as_v5 is listed with 2 vCPUs/8 GiB and no location restriction, but
zones 1/2/3 are unavailable to the subscription: keep deployment regional.
These observations do not guarantee actual allocation.

The coordinator refreshed core consumption prices: D2as_v5 $0.086/hour,
E6 Standard SSD LRS $4.80/month each, and Standard static IPv4 $0.005/hour.
The rounded core subtotal remains $28.39 at 176 compute/730 IPv4 hours.
The $45.39 envelope still includes engineering allowances, **not a complete
verified quote**. Final monitoring/ingestion, Automation runtime, Blob
operations/retention, egress and contingency consumption remain gates.
Subsequent coordinator refreshes observed paid Automation Basic Runtime
$0.002/minute, Analytics ingestion $2.30/GB and Standard Key Vault operations
$0.03/10,000. Hot LRS Blob capacity is conservatively $0.0208/GB-month,
write/list/create $0.05/10,000 and read/other operations $0.004/10,000.
Do not assume unused shared free allowances or volume discounts. The exact
15-minute System Log Monitored meter was subsequently refreshed at $0.50/month
plus Resource Monitored $0.05/month each; applicability/resource count and actual
query-rule acceptance/delivery remain unverified. Full recovery-set size and growth,
retained/soft-deleted/interrupted bytes, multipart/full readback/pruning and
coordination/lease requests, disk transactions, egress and bounded job minutes
are still needed: the $2 Blob allowance is not a verified conclusion.
At `2026-12-06T02:17:46Z`, the operator's separately approved metadata-only
`sudo-n du-sb` measured bot data 164,780,418 bytes and Gateway state 17,767,280
bytes, total 182,547,698 apparent bytes, exit 0 with no errors. The initial
unprivileged measurement had one permission denial and was rejected; comparing
those two totals would not measure growth. Fourteen complete copies at that
footprint have approximately $0.05/month capacity-only cost, before growth,
separate logs/deployment evidence, soft deletion, interrupted/staging data,
archive overhead and actual requests/transactions/egress. Daily growth is unknown.
No permissions changed and no contents were inspected. The previously inaccessible
subtree must be preserved and reconciled during separately approved private
transfer/recovery; size enumeration does not establish consistent or readable
snapshot coverage, source stop, transfer approval or recovery completeness.
An observed supported image is
`Canonical:ubuntu-24_04-lts:server:24.04.202612030`, x64/Gen2; no VM has booted it.
The original declined-inventory history is preserved rather than rewritten.

Offline code now includes exact account binding, restricted version-pinned
credential preparation, hash-pinned full-day calendar and transactional daily
fence contracts, authenticated fresh owner reads, and complete fresh broker
positions/all-client open-order observations with event/expiry invalidation.
These contracts are not yet connected to the orchestrator or daily harness.
There is no final stop receipt, consistent uploaded backup or external controller.
No local clock, liveness, data structure or contract test is shutdown authorization.

The foundation revision `086152fab014dc6cfcbbc3aa9dc9c71a10465d76` is pushed on
the Azure branch, not landed on main. Its Linux
[Deploy Guardrails run](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47594259696)
passed 125 checks, including actual Compose raw-env parsing and synthetic
Linux descriptor/fsync/symlink failure cases. Windows affected checks were
196 passed / 6 Linux-only skips. This is not actual Azure mount/UID/reboot evidence.

Further offline reporting fixes preserve the separate dashboard scope in fills,
metrics and durable trade replay, exclude known foreign-account history, retain
historical identity conflicts and propagate nested store/outbox failures during
strict recovery. Recovery-set retention and managed-identity Blob operations now
have synthetic prolonged-pause, failed replacement, checksum/version/snapshot,
lease-loss and duplicate-operation coverage. They are not yet connected to a
complete consistent snapshot producer or ordered stop receipt. Gateway settings
must be classified privately to retain required state without archiving credentials;
the generic non-secret snapshot component list does not establish that completeness.
The affected Windows deployment/reporting/broker/cloud-sync suite passes
244 checks with 6 Linux filesystem skips. Actual Azure Blob SDK 12.30.3 requests
were exercised through a synthetic HTTP transport, including `If-None-Match: *`
and the 60-second acquire/release lease protocol, not a cloud connection.

Draft Bicep under `infra/` compiles and its Checkov 3.4.14 source scan reports
48 passed / 0 failed / 6 resource-scoped documented findings for selected
platform-key/VM-Agent/public-authenticated-Blob/LRS choices and computed naming.
The compiled-ARM raw scan retains corresponding findings because comments
are not compiled; do not count these as unqualified security passes or final
security approval. Resolve the exact scanner IDs/resources and compensating
controls before the IaC gate passes; the
[infrastructure README](../../../infra/README.md) preserves each exact ID,
resource and scoped rationale. After removing unsafe age-based backup deletion,
raw compiled ARM reports 44 passes / 6 failures,
zero parsing errors and 27 resource definitions. The source suppressions do
not make this an approved resource-creation gate.
Coordinator preflight verified D2as_v5 EncryptionAtHostSupported=True.
Microsoft.Compute/EncryptionAtHost was initially NotRegistered, then Registered
after specific user approval; Compute was re-registered and verified Registered.
No existing VM encryption setting was changed. Preserve encryptionAtHost=true
in the template; actual allocation remains unverified.
No schedules are linked and no runnable controller is published. The cold
template now omits the heartbeat rule (`deployHeartbeatAlert=false`) until
heartbeat-only commissioning creates the diagnostics table and validates the live
table-first query. Current Monitor rules reject new/modified non-cross-resource
`union`/`search` queries, so the fuzzy-union absent-table fallback was removed.
An enabled query rule is a separately approved later additive step, not trading
arming; `skipQueryValidation=false` remains mandatory. Ungrouped `summarize`
can detect absence in an existing empty table, not establish a missing table.
No generic KQL test or compilation result establishes alert API acceptance/delivery.
Compiled output also exposed a literal multiline `${automation.id}` placeholder;
the query now uses ARM `format` for the actual resource ID. The cold default
condition, table-first query and compiled resource binding were inspected, not
treated as live alert acceptance. Linux guardrails for the reporting/recovery
revision `c8462f344a46e299eced4abf1c941b76ac2810d1` passed
[162 checks](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47597818450),
including synthetic filesystem cases and actual SDK/Compose transports.
Infrastructure, lifecycle integration and three complete-session observations
are separate unfinished gates. Code has not reached a host or been deployed.

## Monitoring and rollout gates

Cloud-side monitoring must survive a stopped VM and a failed/missing runbook.
Export bounded Automation JobLogs/JobStreams to the workspace; omit trading
secrets and raw account data. Emit a structured heartbeat even for a no-op,
and configure an independent scheduled-query alert for failed/suspended jobs
or stale/absent controller heartbeat. Handle the initially empty table and
log-ingestion delay explicitly; test a deliberately absent run.
Do not claim Activity Log alerts alone detect runbook failures/absence.
Commission heartbeat-only cloud jobs before enabling the freshness alert;
these can run with power/trading actions unarmed. An unarmed controller still
emits no-op heartbeats, so pausing trading does not disable failure detection.

The 09:15 checkpoint checks host/mount/Gateway startup, not the existing
trading-readiness endpoint that can normally be 503 before warm-up.
Market-data freshness and E0 remain mandatory admission checks at warm-up.

The opt-in durable E0 contract now verifies file/directory fsync and exact
readback, re-flushes recovered same-session bytes before credit, and checks
finite positive equity, explicit broker scope and actual pre-open availability.
An account request completing after the open is marked late, not backdated to
its request start. Corrupt/unknown or conflicting state is preserved without
mtime-based recovery; persistence failures block entries without interrupting
halt/exit handling. Structured warmup outcomes distinguish preparation, health
and equity from the legacy scalar return used for exposure management. Cloud
owner checks now include the approved image hash. These remain opt-in code
contracts: the full pre-store mount/adoption runtime, daily admission/harness,
publication, consistent snapshots and stop/receipt integration are unfinished.
Windows focused deployment/risk/warmup/owner checks passed before the currency
clarification (283 checks; 16 Linux-only skips). Native IO proof remains
subject to the exact-revision Linux guardrails; none is cloud/session evidence.

Earlier currency finding, before the ACCOUNT_BASE approval below: the user
clarified CAD paper funding/reset and observed USD cash after US-stock
trades; neither observation authorizes a base change or automatic FX. The
unsupported USD-base hydration constraint is removed in favor of an explicit
independently reviewed ISO base. The reviewed configuration remains CAD base
with USD instruments. Code inspection found no guaranteed full-account USD
valuation: the broker prefers the account-total BASE row, labels it from the
configured base, and passes raw NetLiquidation through. Legacy E0/risk arithmetic
then consumes bare numbers against USD prices/notionals, and AvailableFunds
currency is discarded. Native E0 now preserves actual units and rejects
unknown/CAD equity rather than treating it as USD; same-session historical
snapshots without currency evidence are preserved and blocked. Correct total
equity, current NLV, funds, exposure and daily-loss unit alignment requires an
approved valuation contract before CAD-base admission. No FX policy, cash
transaction, reset, account-label change or new broker session occurred.
E0/current-NLV percentage loss can be consistent in CAD if both are CAD; the
code does not thereby obtain USD total equity or validate USD price/funds sizing.
The final focused Windows run passed 293 checks with 16 Linux-only skips.
Monitor revision `fa9f2d149c5dbd4510c5f7ca41568cd5d3005965` separately passed
[169 Linux guardrails](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47599618910).
The new E0/native IO revision still requires its own Linux result; these checks
do not establish live currency evidence, resource readiness or a complete session.

**Historical 2026-12-06 ACCOUNT_BASE approval (superseded before deployment).** The user
explicitly approved keeping the reviewed CAD base and native CAD E0/current
NLV/daily-loss comparison. USD stock per-share stop risk, symbol/open/pending/OCA
notionals and money comparisons are normalized into CAD with validated current
broker FX before sizing/admission. Orders, prices and trade price-P&L/R remain
USD, with initial USD risk kept separate from CAD risk budgets. Existing risk
percentages/caps and five symbols are unchanged. Native NLV/AvailableFunds labels
are required; neither cash balances nor margin buying power replace those totals.
Actual account-scoped `CashBalance` rows preserve CAD/USD values when available;
cross-account `All` rows are not attributed to the expected paper account.
Per-currency settled cash is unavailable in this summary API and stays unknown.
Do not sum raw CAD and USD or add either again to account-total CAD NLV.

The implementation reuses the existing IB client and one owned USDCAD BidAsk
stream, not a new login or cached account-ledger ExchangeRate. Frozen evidence
uses explicit pair orientation and midpoint, real-time data type 1, a broker
market timestamp no older than 5 seconds, maximum 10-bps bid/ask spread and
receipt no later than decision time. These are implementation limits, not
evidence of live permissions or quote availability. Five shared tick slots leave
four stock slots during FX streaming. Same-currency USD uses rate 1 without FX.
Invalid/stale/delayed/wrong-pair quotes fail closed. Journaled immutable decision
FX and native NLV/funds/sizing inputs precede transmission; transmission rechecks
freshness. Restored historical evidence is validated at its original decision
time and never used as a current quote; unknown historic units remain unknown.
The opt-in durable E0 accepts native CAD evidence, with the same pre-open,
account-scope, flush/readback and failed/halted-state rules as USD.

The existing BacktestEngine is USD-only. Cooldown/offline replay now refuse
CAD/unknown E0 instead of feeding it into USD price/daily-loss arithmetic;
cooldown retains broker bars and explicitly unclassified price-R/FX diagnostics.
Recorded-decision isolated sizing can use native CAD E0 with its original FX,
but is **not** full native-CAD session parity. That acceptance/data-contract
conflict was reported to the coordinator and remains unresolved before unattended
arming; no full FX history or new simulation is invented. Focused Windows
currency/shared-client/E0/OCA/parity/notification checks passed (269 checks);
broader integration and exact-revision native Linux IO are still pending.
No cash FX trade, reset, account-label change, source probe, broker login,
resource creation or deployment occurred.
The coordinator subsequently reported that the user is reconsidering USD cash,
broker base and software valuation choices. This is a question, not replacement
authorization. Keep the reusable CAD/USD safety foundation unpromoted; do not
finalize an irreversible risk-basis choice, relabel historical BASE aggregates
as currency-specific cash, or arm schedules while that decision/replay gate is
open. Current implementation is offline and no runtime opt-in is armed.

**Superseding 2026-12-06 user decision: SOFTWARE_USD (not a cash conversion).**
The user selected USD-equivalent whole-account risk in software while keeping
the reviewed CAD broker base and real CAD/USD cash labels. This replaces the
native-CAD risk/E0/daily-loss policy above. Authoritative expected-account full
native NLV and AvailableFunds are normalized to USD; software E0, current
equity, daily-loss comparisons, percentage budgets and symbol/gross headroom
are consistently USD. Prices, per-share stop risk, notionals and trade
price-P&L/R stay USD. Numerical percentages/caps and five symbols are unchanged.
No cash sleeve replaces whole-account totals, no cash is added again to NLV,
and BASE aggregates never overwrite actual per-currency CashBalance rows.

The current bid/ask midpoint policy uses USDCAD (CAD per USD): divide native CAD
totals by midpoint. A correctly oriented reverse quote multiplies CAD by USD
per CAD. Do not pre-round money before sizing or loss comparison; retain
finite full-precision values and the existing final whole-share floors.
Native amount/currency, account identity and original FX evidence remain in
durable E0, order/sizing and loss-halt provenance. New evaluations/transmissions
require current real-time broker FX within the same 5-second/10-bps limits;
historical E0 conversion is validated at original decision time, never reused
as a new quote. Missing/ambiguous scopes, units and unsupported FX fail closed.
Native USD totals retain rate 1 without requesting FX.

Snapshot time means **input availability/decision time**, not a synchronized
market mark: record account-response availability, actual FX market/receipt
timestamps and the later valuation-ready time separately. IB account-summary
totals update about every three minutes; AccountSummaryEnd proves request
completeness, not an FX or whole-account market timestamp. Whole-account mark
as-of remains explicitly unknown. Admission still requires actual pre-open
availability; flat/no fills cannot recover late USD E0 for CAD cash because
FX can move even without trades. CAD cash movements now affect software USD
daily loss. For example, CAD 4,000 + USD 6,000 is broker CAD NLV 13,000 at
USDCAD 1.5 (USD 8,666.67); CAD NLV 16,000 at rate 2 is USD 8,000. This is a
USD 666.67 valuation decline, not a cash FX order or a simulated strategy result.

IBKR's verified [paper-base FAQ](https://www.interactivebrokers.com/support/faq/content/change-base-currency-paper-trading-40342142)
states that paper inherits the linked live base and cannot differ; live base
changes generally propagate the following trading day. No live/paper base
setting, reset, FX cash trade, broker login or source operation is authorized.
USD-normalized E0 still does **not** solve full-session parity: the existing USD
backtester lacks the CAD cash/FX account path. Report that replay unsupported,
retain recorded-input/FX and price-R diagnostics, and do not present them as an
independent full-account simulation. No parity waiver or historical FX/research
download is approved. The final affected offline scope passes 625 checks with
17 Windows skips for native Linux IO. Native Linux guardrails pass all 189 checks
at `3fe14ef87025259390e0ccbcfc993012af352543`
([run 47610612001](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47610612001)).
The first native run exposed global `os.fstat` fault injection leaking into
pytest's Linux descriptor capture; the fixture now restores it before capture
resumes. Production durability assertions were not weakened. This CI scope
validates deployment/native IO, not the entire application's currency tests.
The lifecycle, controller, resource and arming gates remain unfinished.

**Uncommissioned observed-total gate.** Normalization above means
USD-normalized **observed broker totals**, not synchronized/current USD market
equity. A fresh quote and complete request do not date the native total's
embedded FX/asset marks. The focused mixed-currency fault case holds CAD 4,000
cash and USD 6,000 assets: E0 is USD 8,666.67 at 1.5. At fresh USDCAD 1.6,
a CAD total still containing 1.5 remains 13,000 and normalizes to USD 8,125,
an observed USD 541.67 loss. Synchronized reference totals would be CAD 13,600 /
USD 8,500, a USD 166.67 loss. Only the distorted observation crosses the
unchanged USD 260 (3%) limit. These are synthetic fault calculations, not
broker observations or a backtest.

The risk manager rejects CAD-base pre-trade admission and the broker rejects
CAD-base entry transmission, including regular/bracket/OCA paths. There is no
local bypass/commissioned flag or inferred numerical latency tolerance.
The orchestrator also refuses to trigger flattening from uncommissioned
observed USD loss, preserving inherited protection and ordinary exits. Passing
durable pre-open E0/readback proves storage/availability only; it cannot remove
this gate. Full mixed-currency replay remains independently blocked.

**Proposed commissioning comparison (not authorized/executed).** After separate
operator approval and exclusive-host verification, use the existing single
broker client for one bounded read-only observation window (at most 15 minutes /
six account-total responses), with the already owned FX stream and no cash/order
change, new login or historical download. Compare labeled whole-account native
totals/funds, actual CAD/USD cash, the complete position/liability coverage and
any broker-supported whole-account USD report with its documented rate/as-of
semantics. A USD cash sleeve is not such a report; reapplying the same FX formula
is not independent corroboration. Preserve private observations locally; report
only approved aggregate/timing evidence. Capture response availability and
actual FX tick times without turning either into native-market timestamps.
Concrete acceptance requires documented meaning/completeness of each total,
evidence of its embedded FX/mark timing or explicit user acceptance of a measured
observed-total policy, and reviewed effects on the unchanged loss/sizing caps.
If the broker cannot expose the necessary semantics/comparison, leave admission
blocked and return that evidence for a decision. A future reviewed change must
implement the accepted contract; this proposal grants no bypass, deployment,
source action, collection-stability claim or mixed-currency replay waiver.

**Follow-up admission/readiness integration (offline only).** The daily fence
now requires the actual strict portfolio-risk manager and exact durable,
account/session-scoped pre-open E0 rather than `equity_ok=true`. It checks risk
blockers under the fence transaction, re-evaluates owner/broker/clock after
lock acquisition and again after risk-state readback, and cannot admit the
uncommissioned CAD path. Fault cases cover a boolean proxy, missing/corrupt or
non-durable E0, a concurrent halt, stale broker evidence, crossing open during
a lock wait/readback, and inherited working entries.

Warmup outcomes now distinguish preparation, health, verified E0, entry readiness
and continued exit management. Healthy CAD preparation/good E0 remains
**entry-degraded**, logs the actual uncommissioned reason, and sends a versioned,
market-timezone-aware MARKET_START embed without a false Ready title/message.
The existing scalar warmup return and protective/ordinary exits are unchanged;
the USD-ready log/embed path is preserved. Notifications use the existing
payload/context-manager lifecycle. Healthy/mismatch logs do not expose the
private expected account identifier.

Admission now consumes the actual fresh structured `WarmupOutcome`, not a scalar
warmup-success proxy. It requires preparation/health/equity/entry/exit-management
readiness and no blocked reason. It also replaces the journal-recovered boolean
with the actual owning IB API and its own completed all-client observation.
Copied/reconstituted observations cannot substitute for that request; failed
fresh requests invalidate the previous observation. Strict execution reconciliation
rejects an unavailable (`None`) result rather than interpreting it as zero fills.

The existing execution store now uses FULL synchronization and a fresh read-only,
WAL-aware integrity/readback fingerprint across orders, lifetimes and executions.
Verification has a five-second lock/query/read bound; uncommitted/weak-sync,
aliased/replaced/corrupt or unreadable state blocks admission. File identity is
bound across threads; a new thread cannot silently open a replacement journal.
Position callbacks join execution/order/connection events in invalidating broker
observations. The fence rechecks current broker/journal state after durable E0
verification, then rechecks owner/time before the phase update. Immutable hashes
of E0, warmup, broker and journal evidence remain in the daily row after entry
closure, without copying the private account identifier into admission metadata.
This is current-journal/request evidence, not proof of complete source transfer,
all Supabase exports, drained callbacks/writers, complete Gateway settings,
consistent backup or stopped containers. Runtime selection and the full
publication/backup/ordered-stop protocol remain unfinished.

New-transmission rejection does not cancel already broker-held ENTRY orders;
they can still fill. The uncommissioned-loss path deliberately does not cancel
or flatten from distorted FX loss. Fresh all-client order/position reconciliation
and the separately approved operator cutover must resolve inherited entries
before any new session/owner admission while preserving protection/exits. No
broker action is authorized by this implementation. The readiness correction at
`1135541c6de9013359443857af0632ef6efd717f` passed 637 affected checks with 17
Windows-native-IO skips and exact-revision Linux guardrails passed 189 checks
without skips ([run 47612099036](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47612099036)).
The newer structured-outcome/current-journal linkage passes 698 combined
affected checks with 19 Windows-native-IO skips. Native Linux guardrails pass
198 checks without skips at `acb552dbaf610e85b16c4575a3f0c83057efd8c8`
([run 47614022812](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47614022812)).
The first run at `54c2c68` passed 197 and failed one symlink-test message assertion:
the earlier bound-inode guard correctly rejected the alias as a replaced path.
The follow-up changes that test to accept either explicit rejection; runtime
code is unchanged. Fault coverage includes actual WAL readback/reopen,
changed commissions, pending/weak-sync/corrupt/aliased/replaced journals,
bounded lock/query verification, copied/failed observations, position events,
post-E0 broker/journal changes and preserved admission audit hashes.
Runtime/harness/controller wiring remains unfinished.

**Subsequent integrity/freshness correction (offline only).** Review identified
a second-thread connect-window race: the old inode was checked before opening,
but a later path stat could replace the global binding. New connections now
preserve the first binding, validate after opening and setup, close a mismatched
candidate and never publish/rebind it. A native Linux regression replaces the
path inside `sqlite3.connect` with a valid standalone cloned database on a second
thread; rejection is identity-driven, not a corrupt-schema side effect.

Journal verification now runs off the existing IB client's event loop, with a
bounded await and explicit closure of the verification thread's SQLite connection.
Positions/order/execution response availability is retained separately from
journal completion; `observed_at` remains the oldest positions-response
availability instead of being refreshed after hashing. After awaiting readback,
the collector rechecks actual response age, connection generation and delivered
broker-event sequence. Queued async position/order callbacks during a slow
verification invalidate evidence; an unchanged but expired response is rejected.
Cancellation/timeout cannot stop a running thread: its task remains tracked,
overlapping requests are refused and a late result cannot publish an observation.
The eventual runtime must drain those tasks before shutdown and keep blocking
fence/journal rechecks off-loop. None of these availability/completion timestamps
establish native NLV/asset-mark synchronization or remove the CAD gate.
Current combined affected validation: 703 passes/20 Windows-native-IO skips;
native Linux guardrails pass 199 checks without skips at
`2e6209c558ce4ff5f4cda88b7f09e39a670e3091`
([run 47615078309](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47615078309)),
including the valid-clone second-thread connect-window regression. No source, broker or cloud
operation occurred; mount/adoption and the full safe-stop/controller remain open.

**Anchored credential preparation (offline only).** The previous path-based
hydrator could re-resolve its data/runtime paths after a long retrieval and
write or recursively clean a replacement directory. It now retains opened
data/runtime/deployment directories, writes/fsyncs through their descriptors,
and removes only the files and directory created by that attempt. Mount/layout
and directory identity are rechecked before retrieval, after retrieval, before
promotion and after promotion/fsync. Nested runtime filesystems are refused.
A nonblocking file-description lock prevents overlapping hydrations and its
identity cannot be rebound. Retained original/new symlink descriptors prevent
unlink/recreate inode reuse from hiding a concurrent generation change.
A failed post-promotion check leaves the new generation intact for operator
review, returns failure and never selects an older credential fallback.

The reviewed manifest is read through one bounded no-follow descriptor with
root ownership, nonwritable-to-deployment-user mode, single-link, identity and
modification checks; FIFOs, oversized files and open-window substitutions fail.
Focused native WSL tests use synthetic values and native rename/shadow, lock,
symlink and file-descriptor operations, not actual Azure mounts or Key Vault.
The focused native run passed 67 tests, explicitly deselecting eight unchanged
Compose-parser cases: WSL exposes a Docker Desktop stub without integration,
which caused those eight cases to fail in the initial WSL run. They pass in the
Windows deployment scope (179 passes/40 native-IO skips). Complete native Linux
guardrails passed 219 tests/no skips at
`d83abead6a70061c54a5b954b349912272e77e14`
([run 47617206694](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47617206694)),
with one unused-asyncio-plugin warning. One isolated-WSL
warning concerns an unavailable asyncio pytest plugin, unused by these
synchronous hydration tests. Test dependencies are session-isolated; no WSL
system packages or Docker settings changed.

This hardens credential preparation only. Explicit pre-store runtime selection,
actual boot/release/image/config/calendar/adoption checks, all writer/readback
drain, consistent backups, ordered stop/receipts and controller remain unfinished.
No secret import, broker/source operation, main promotion, deployment, Azure
resource creation or arming occurred. CAD observed-total admission and full
cash/FX replay acceptance remain separate unresolved gates.

**Exact-target/cleanup correction (offline only).** Subsequent review found that
a temporary pointer substituted before its O_PATH capture could select the
valid old generation: parent-directory membership and independent staging
identity were insufficient. The captured pointer now must name this operation's
unique staging path exactly, and the promoted active pointer must resolve to
the exact anchored staging directory after promotion/fsync.
Cleanup validates retained original pointer, staged directory and duplicated
file-descriptor identities before unlinking anything. A conflicting replacement
is preserved with an explicit reconciliation failure; no stale credential
fallback or successful hydration is credited.
Native injections replace the pointer between symlink creation/capture and
before a failed promotion, and replace staged file/directory names before
cleanup, including missing-name faults. The valid old generation, foreign
replacements and displaced owned files remain intact. Focused WSL validation
passes 74 tests with eight explicitly
deselected unchanged Compose cases; Windows deploy scope passes 179 tests with
47 native-IO skips. Complete exact-revision Linux guardrails passed 226 tests/
no skips at `2c9c4e1b8e8b2b48b45d30b95409bd799aa08bd9`
([run 47618457184](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47618457184)),
with one unused-asyncio-plugin warning. No credential, broker, source or cloud operation was performed;
runtime linkage and all prior gates remain unfinished.

**Baked source-revision prerequisite (offline only).** The image previously
contained only manual version/import-time timestamps, which cannot establish a
reviewed source revision. Docker construction now bakes root-owned `0444`
`/app/image-release.json` with the full revision and actual UTC writer time, plus
an OCI revision label. Reviewed `deploy.sh` build operations pass the full main
SHA after their existing main/preflight/pull gates. An unspecified manual legacy
build remains explicitly unverified; it is not silently assigned a main SHA.
The strict reader requires an expected immutable full SHA and uses the shared
bounded regular-file helper with opt-in root-owner/read-only/post-open mutation
checks. Environment claims, import timestamps, missing/unverified artifacts,
wrong revisions/owners/modes, aliases and changed metadata cannot satisfy it.
Existing helper consumers retain their default behavior.

Native tests exercise the actual build-writer command, SHA-1/SHA-256 revision
support, read-only file modes, schema/time/owner faults, process-environment
independence and post-open replacement/in-place changes. The combined native
source/hydration/durable-IO scope passes 109 tests with eight explicitly
deselected unchanged Compose cases; Windows deploy scope passes 186 tests with
61 native-IO skips. Complete exact-revision Linux guardrails passed 247 tests/
no skips at `18c2107c857f3fc1ddd1caf105cde994a068d86f`
([run 47618986829](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47618986829)),
with one unused-asyncio-plugin warning.
The full Docker image has not been built/commissioned by this stage: a source
artifact/OCI label is not independent proof of image digest, clean main or
immutable running code. Actual cached-image inspection, read-only runtime and
pre-store mount/config/calendar/adoption selection remain unfinished, as do
writer/readback drain, snapshots, receipts and controller. No host, source,
broker or cloud action occurred; all commissioning/replay/creation/cutover/
arming gates remain unchanged.

**Retained owner-reader drain prerequisite (offline only).** The previous
untracked `asyncio.to_thread` owner read could outlive caller cancellation and
overlap a later read. The authenticated reader now retains/shields its worker,
refuses overlap and uses a bounded 12-second wait for two five-second HTTP
requests plus parsing/scheduling; this bound is not an ownership freshness or
market-mark tolerance. `await reader.drain()` waits for retained completion and
discards late data; timeout/failure is explicit, never a completed-shutdown
result. New reads are excluded while draining and always refetch, with no
previous result as fallback. Four offline threaded cases cover normal refetch,
caller cancellation, timeout, failed drain and worker failure. Windows deploy
scope passes 190 tests/61 native-IO skips; combined native owner/source/
hydration/durable-IO scope passes 113 tests/eight explicitly deselected unchanged
Compose cases. Exact-revision full Linux guardrails passed 251 tests/no skips
at `b0d543f4ba2c3159ab68956de2f1744580d3029d`
([run 47619483022](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47619483022)),
with one unused-asyncio-plugin warning; the final tests also cancel an active
drain without canceling its retained worker.
This is a reader prerequisite, not all-writer/executor drain or a shutdown
receipt. Actual pre-store and stop integration remains unfinished; no cloud,
host, broker or source operation occurred, and all prior gates are preserved.

**Activation-time credential expiry correction (offline only).** The original
adapter compared all expiry/not-before attributes with hydration-start time,
then discarded them; a version could expire while later requests, file writes
or directory fsyncs completed and still return prepared success. Exact version
retrieval now evaluates each response against current aware time and retains
the latest response availability plus earliest expiry across the complete set.
The adapter requires that evidence after retrieval, before atomic promotion and
after the final directory fsync. Clock rollback/ambiguity and missing activation
evidence fail closed. An early failure preserves the old generation and removes
only retained owned staging names; expiry after promotion preserves the new
generation while returning failure, never old-file fallback.

Nine focused faults cover expiry at a response, an early version expiring
during complete retrieval, backwards/naive clocks, missing evidence and expiry
after fetch/before promotion/after fsync. Full Windows deploy scope passes
194 tests/66 native-IO skips; combined native owner/source/hydration/durable-IO
scope passes 122 tests/eight explicitly deselected unchanged Compose cases.
Exact-revision full Linux guardrails passed 260 tests/no skips at
`2c271a1cf50136d8b9bdababf403b6138d3e841c`
([run 47619977126](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47619977126)),
with one unused-asyncio-plugin warning. These are credential
preparation checks only, not a reusable activation or shutdown receipt.
The eventual harness must still check active credentials immediately before
container start; actual runtime/start integration and all prior gates remain
unfinished. No secret retrieval, source/host/broker/cloud operation occurred.

The follow-up clock correction retains a per-bundle last-successfully-checked
high-water timestamp. A successful pre-promotion check at retrieval+4 seconds
followed by a final-fsync check at retrieval+3 seconds now fails, even though
both are after response availability and before expiry. The native injection
preserves the promoted generation and old files without prepared success or
fallback. Focused Windows hydration passes 53 tests/39 native-IO skips; native
hydration passes 84 tests/eight explicitly deselected unchanged Compose cases.
Exact-revision full Linux guardrails passed 261 tests/no skips at
`aba026ebfa7720d933569f18bf2740ddf8cdfd37`
([run 47620938409](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47620938409)),
with one unused-asyncio-plugin warning.
This is a chronology invariant, not host-clock commissioning or startup proof.

**Explicit bootstrap and actual broker/fence linkage (offline stage).** The bot
now has an opt-in `--azure-bootstrap` CLI selector; generic cloud-sync settings
cannot activate it. Before logging/application-store construction, the native
path validates a restricted root binding, actual kernel boot and managed-identity
VM, read-only application root with no unexpected nested code mounts, pinned
configuration/ruleset/calendar, the mounted device/root/UID and a freshly
authenticated session grant/recovery adoption. Complete local coverage and
checksums must match the complete private readback-verified set; missing
inherited stores, aliases, unknown files, changed checksums and inaccessible
subtrees fail without empty-journal fallback. A retained host lock excludes
cooperating process overlap. The actual UUID/cached Docker image/private
Gateway verification must still be performed by the unfinished trusted
launcher: a binding's hashes alone do not prove those host operations.

The orchestrator now selects the actual IB daily guard and strict durable
portfolio state. Fresh all-client broker/journal reconciliation must be flat
and settled before inherited carryover logic; rejection does not cancel working
entries or protection, flatten, or authorize a source action. Warmup invokes
actual durable admission before publishing readiness. Admission hashes run
off-loop and response age/generation/delivered-event sequence are checked after
the await; a queued callback or canceled worker cannot publish late readiness.
The uncommissioned CAD observed-total and full mixed-currency replay gates
remain unchanged. Entry readiness is separate from preparation/ordinary exits.

Opening transmission reservations run on retained workers while holding the
existing SQLite fence through the synchronous SDK/journal block. All OCA legs
remain uninterrupted; cancellation releases/joins the worker and terminates
the producer if cleanup fails. Descendant task contexts cannot reuse a released
reservation. Adopted daily-fence files preserve their first inode and reject
missing/replaced/connect-window clones rather than reopening daily admission.
Terminal closure fences new transmissions only; it never proves that
broker-held entries were canceled or all application writers stopped.
The daily process cannot roll into another session and returns failure without
safe-stop receipt evidence. Process/directory handles remain retained until
actual process exit. Publisher/all-writer drain, consistent snapshot/private
Gateway classification, ordered bot-before-Gateway stop, receipts and external
controller remain unfinished.

Combined Windows runtime/dashboard/deploy checks passed 431 tests with 79 native
skips; the targeted native runtime scope passed 205/no skips with 36 warnings
(plus an existing pytest-asyncio fixture-scope deprecation). An overlapping
Windows/WSL run initially hit two shared-default SQLite I/O failures; those
connection tests now use isolated temporary journals and the serialized native
rerun passed. The dedicated Linux runtime CI job uses existing application
requirements and these six focused files, not research/holdouts or the unrelated
HTTPX backlog. Exact-revision Linux CI passed at
`9a8de95f9cf34110a7d157ff1ef10f66443e491c`
([run 47624272626](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47624272626)):
deployment guardrails 261/no skips (one warning), actual runtime scope 205/no
skips (18 warnings plus the existing fixture-scope deprecation). Shell syntax,
ShellCheck and real dummy-secret Compose validation passed too. The existing
Node action-runtime deprecation is not an implementation failure. This is
verified offline-stage evidence, not complete migration/promotion acceptance.
No host, source, secret retrieval, broker,
resource or arming action occurred; all separately approved gates remain.

The follow-up startup correction moves fresh all-client reconciliation to
immediately before E0 and excludes the legacy automatic carryover-flatten
function entirely for Azure. An earlier flat response must not authorize that
function after intervening realtime-provider awaits. Ordinary non-Azure warmup
retains its existing behavior. The focused notification test asserts that the
Azure path never invokes carryover handling; native runtime scope again passes
205/no skips. Exact revision `14f8bbc0c56c7758571156688465d8fce6743f47`
passed [run 47625025190](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47625025190):
261 deployment/no skips and 205 runtime/no skips, with shell syntax, ShellCheck
and actual dummy-secret Compose validation. This evidence does not accept the
subsequently identified reconnect authority/recovery gaps.

The next offline correction binds successful entry admission to the actual
owning IB object and connection incarnation. Observed disconnect/upstream
loss/return and recovery entry immediately revoke local authority/readiness;
final synchronous rechecks reject changed incarnations without reopening or
resetting the daily fence. Cold-start adoption still rejects inherited
exposure without cancellation/flattening. Later same-runtime recovery instead
reconnects management/data/aggregator paths, obtains fresh complete broker
visibility and journal verification without requiring flatness, and reads
original durable E0 without taking a new snapshot. Its structured outcome is
always entry-degraded; missing E0 does not block genuinely recovered exit
management, while incomplete broker/journal visibility does. Existing explicit
ordinary-exit metadata now bypasses the CAD entry-valuation rejection just like
protective-stop metadata; this does not relax the separate observed-loss
flattening or CAD admission/replay gates. Actual runtime/IB/guard tests cover
loss, restored health, failed/nonflat reconciliation, the final held-reservation
SDK rejection, retained E0 and USD/CAD exposure management. The final native
six-file runtime scope passes 222/no skips (60 warnings and the existing
fixture-scope deprecation); combined Windows runtime/risk/execution/resting-stop
checks pass 387 with 12 native-only skips. Exact revision
`ee8820e90f3de36e6d66a71fd71a09d7a9ea48a4` passed
[run 47626045411](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47626045411):
261 deployment/no skips and 222 runtime/no skips (respectively one/18 warnings,
plus the existing fixture-scope deprecation). This is verified offline
correction evidence, not deployment, readmission or admission acceptance.
The native-currency recovery fixture/evidence follow-up at
`5b51e77e88584d6f66a25cd1bbe3a3fc21c84383` separately passed
[run 47626291169](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47626291169),
again 261 deployment/222 runtime with no skips.

Independent shutdown work now adds an explicit terminal
`OrderManager.stop_local_producers()` primitive. It closes manager inputs,
wakes/joins monitoring without initiating venue cancellation, retains accepted
in-flight operations and both detached/ordered lifecycle callbacks, and
preserves per-order callback ordering when a monitor is cancelled. A finished
callback's exception is checked directly even if its scheduled done hook has
not run; an initial synthetic fault reproduced a success-shaped drain at that
window and the corrected fault now rejects it. Failed/cancelled producers,
self-joining callbacks, or unfinished bounded work block success; interrupted
callers retain the joining task. The native eight-file
runtime/execution/resting-stop scope passes 345/no skips (121 warnings plus the
existing fixture-scope deprecation), and focused Windows execution checks pass
37. Exact implementation `bf019050ea2dba549907092372b5fd4615ffb23c`
passed [run 47628445321](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47628445321):
261 deployment/345 runtime, no skips (one/18 warnings), plus successful shell
syntax, ShellCheck and real dummy-secret Compose validation.
Recovery entry also revokes existing authority before rejecting a
conflicting broker, so a failed owner check cannot preserve old admission.
This is manager-local producer/callback joining only, not a complete
Azure shutdown integration: external SDK/orchestrator writers, broker
reconciliation, publication acknowledgements, consistent snapshot/private
Gateway classification and ordered host/receipt work remain unfinished. The
legacy cancel-all `OrderManager.shutdown()` is deliberately not substituted.

Terminal bootstrap linkage now distinguishes an owner-reader join from actual
closure: `AzureOwnerReader.close()` seals future identity/Blob requests and
discards any result that arrives after sealing. `AzureSessionRuntime.close()`
seals that reader synchronously, blocks API admission and future off-loop
bootstrap work, and retains a shielded close task. Fence, reader and bootstrap
joining run independently so a failed fence cannot skip the other retained
workers. Interrupted callers do not cancel the retained closure; failed work
still blocks success. This closes only these producers, not the owning IB SDK,
ordinary exposure transmission, application writers or publisher.
The expanded native nine-file scope passes 361/no skips
(123 warnings plus the existing fixture-scope deprecation); Windows
owner/runtime checks pass 43 with 11 native-only skips.
Complete shutdown/snapshot/receipt integration and all
existing resource, broker/source, commissioning/replay and arming gates remain.
Exact terminal-bootstrap implementation
`4cf05f61ab4843a98cab76fc6c842bc115461253` passed
[run 47629362007](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47629362007):
261 deployment/361 runtime, no skips (one/18 warnings).

A coupled initializer gap was found while linking shutdown: before the warmup
cold-start rejection, legacy component initialization could restore pending
orders and invoke `cancel_restored_expired_entries()`. Warmup-only fault
coverage did not establish safety of that earlier path. Azure initialization
now requires fresh complete flat/settled account/order/journal reconciliation
immediately after exchange initialization and before lifecycle producers.
It also excludes the legacy restoration/expiry-cancellation path entirely.
The initialization check deliberately does not set the cold-adoption marker
or seed/rebase E0; first warmup still takes the cold path and requires another
fresh reconciliation. Actual synthetic initializer tests reject inherited
positions/entries/protection without SDK transmission or cancellation and
verify that a flat initialization never starts legacy restoration. Native
nine-file checks pass 366/no skips (125 warnings plus the existing fixture
deprecation); focused Windows initializer checks pass five. Exact follow-up CI
passed at `c3defd6412f5e9d97c267deb873f62baa37d3804`:
[run 47630089067](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47630089067),
261 deployment/366 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and real dummy-secret Compose validation also successful.
This is an offline correction, not evidence of a deployed broker
action or acceptance of observed-total valuation, replay, cutover or arming.

The next bounded offline stage adds owning-IB terminal request/callback
closure. `close_owner()` requires the adapter's own fresh complete flat/settled
observation before sealing request and final SDK-send inputs. It joins accepted
request scopes, stock/FX subscriptions, retained quote cleanup, async execution
listeners and journal readback threads without initiating venue cancellation.
The existing explicit partial-OCA orphan rollback remains unchanged. An
unsupported transport or nonflat/incomplete observation is rejected before
sealing; no inherited protection is canceled to manufacture flatness.

Inspection of the installed SDK established that `IB.disconnectedEvent` emits
immediately after requesting disconnect, before the actual protocol closure.
The new adapter instead waits for `Connection.connection_lost`, preserving
final execution/commission/status writers until that boundary. A changed
owning SDK/transport, unexpected event/generation, failed/cancelled callback,
late callback or changed journal blocks evidence; the final hash runs off-loop.
Original broker response availability remains the freshness anchor, with the
existing five-second window, per-phase backward-clock rejection and a
monotonic elapsed-time bound. Cancelled/timed-out callers retain the close task;
a retry cannot substitute another observation or return invalidated evidence.

Focused synthetic tests use the actual installed IB SDK/protocol with an
in-memory transport, not a broker login. They cover pending qualification and
account/FX lock waiters, stock/FX cleanup, interrupted callers, changed
transport/events, late execution publication, a retained journal thread, clock
retreat, self-join and finished failed callbacks whose done hooks have not run.
The full native nine-file scope passes 392/no skips (125 warnings plus the
existing fixture-scope deprecation); Windows broker/shared-client/resting-stop
checks pass 185 (83 warnings). An initial combined run identified the old
resting-stop fixture's constructor bypass; it now uses normal initialization
before installing its synthetic client, rather than weakening runtime guards.
The timeout fault restores the normal caller bound only for its retained retry;
the intentionally short first wait still proves timeout and retained work.
Exact implementation `9c3f3353ecad4697a0ebe486e22fa2f4a31effe4` passed
[run 47632670235](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47632670235):
261 deployment/392 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and actual dummy-secret Compose validation also successful.
This is adapter-local evidence only. Complete orchestrator/input/writer closure,
publication acknowledgements, consistent snapshot/private Gateway classification,
ordered stop/receipts and controller integration remain unfinished. No main
promotion, source/broker/host action, resources, commissioning/replay acceptance
or arming is implied.

A subsequent review found that the preceding terminal clock checks did not carry
the observation's verification high-water into closure, and reconstructed
pre-close elapsed age from a fresh wall sample. The old checks could accept a
handoff at T+2.5 after journal verification at T+3, or undercount a pre-close
clock step. The correction privately retains the original positions-response
monotonic availability and shares a high-water across completed verification,
successful currentness checks and terminal checks. Both wall chronology and the
original five-second monotonic TTL must pass before disconnect; terminal evidence
uses a validated timestamp. Actual installed-SDK/in-memory-transport tests cover
both reported windows, retreat after a later currentness check, and monotonic
expiry during response gathering/journal verification. The earlier exact CI
results remain historical evidence, not proof of this subsequently identified
invariant.

The next publisher-only stage retains complete flush workers through remote
write/local acknowledgement and keeps their serialization lock despite caller
cancellation. Ordinary stop shields the loop and remains restartable; stop/wake
signals arriving during a flush are not cleared before the following wait.
Terminal close seals new start/flush/reconciliation/retention work, independently
joins retained loop/flush workers and keeps its joining task through caller
timeout/cancellation. Failed/cancelled workers and previous loop failures, even
before done hooks run or after restart, prevent a successful close.

Publisher fault tests also verify that a durable retryable outage remains failed
across reopening; joining is not delivery. Existing acknowledgement parsing,
legacy custom destinations returning `None`, retry/dead-letter and stale-fence
rules are unchanged. Empty/malformed acknowledgements are not independently
verified newer-remote-version evidence; final publication/backlog classification
still requires integration and reconciliation. No destination-failure history is
deleted or relabeled to manufacture success.

The combined native ten-file runtime/broker/publisher scope passes 434/no skips
(126 warnings plus the existing fixture-scope deprecation); focused Windows
broker/publisher checks pass 110 (11 warnings). Exact implementation
`0e02b3a848ff0b8e7b3fdf96f74b6118ea72254f` passed
[run 47634485346](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47634485346):
261 deployment/434 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and actual dummy-secret Compose validation also successful. These are offline
adapter/publisher-local corrections, not application-writer closure, publication
or backup proof. The lifecycle task remains in progress; consistent
snapshot/private Gateway classification, ordered bot-before-Gateway stopping,
receipts, controller and every promotion/resource/source/broker/valuation/replay/
arming gate remain unfinished or unaccepted.

A separate subsequent publication correction now distinguishes an actual
Supabase stale fence from an unknown response. Upsert requests require positive
bigint versions and explicit conflict identities; acknowledgements require
exactly one row with that identity and an uncoerced valid integer version.
The submitted version is applied; only a strictly newer matching row is a
verified stale rejection. Empty/malformed/older/wrong-identity responses follow
the existing durable failure/retry/dead-letter path, not success or automatic
remote-supersession credit. Equivalent aware price-bar timestamp representations
are compared as instants; ambiguous naive/wrong timestamps are not guessed.
Unknown custom-destination outcomes reject; legacy `None` success remains
supported and is not promoted to strict Azure evidence.

Retention deletion now checks explicit snapshot-ID inputs and, after an accepted
DELETE, performs a same-session authenticated `GET` (`select=snapshot_id`,
`limit=1`) confirming no targeted ID remains. Failed/malformed/nonempty readback
keeps the command unacknowledged and retryable. This extra read request per delete
must be counted in final operation/cost bounds; the existing request timeout
remains, not a new whole-flush deadline. Cancellation cannot release the retained
flush/serialization while that readback/local acknowledgement is unfinished.
HTTP/JSON failure history contains bounded metadata, not private response bodies.
No live Supabase call or schema operation was performed.

Focused Windows publisher plus existing local equity-retention progression
checks pass 79 (26 warnings). Combined native ten-file runtime/broker/publisher
scope plus that single retention selector passes 476/no skips (128 warnings plus
the existing fixture-scope deprecation). Exact implementation
`8364ab25ead18c26cdfa5de2c44f43eff049cb5d` passed
[run 47636083576](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47636083576):
261 deployment/476 runtime, no skips (one/18 warnings), plus shell syntax,
ShellCheck and actual dummy-secret Compose validation. The existing ledger/failure history is preserved, not
retroactively verified or relabeled. Durable acknowledgement-version provenance
and complete explained-backlog evidence still need integration, as do all
application writer, backup/private Gateway, ordered receipt, controller and
separate promotion/resource/source/broker/valuation/replay/arming gates.

A coupled maintenance/startup failure gap was corrected while preparing durable
publication evidence: a synchronous stale-claim reset could fail before creating
the loop task, and legacy retention maintenance logs SQL failure/returns zero.
Neither necessarily left a failed async worker for terminal joining to inspect.
SQL failures in startup reset or pruning now also set the sticky producer-failure
marker. Existing maintenance reporting behavior is preserved, but terminal close
rejects these failures rather than crediting a clean drain. Three focused tests
cover startup, direct pruning and caught maintenance failure. Combined native
checks pass 479/no skips (128 warnings plus the existing fixture-scope deprecation);
Windows publisher/retention checks pass 82 (26 warnings). Exact implementation
`254286453cb522e28402b5b2369e7663b80c930b` passed
[run 47636785851](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47636785851):
261 deployment/479 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and actual dummy-secret Compose validation. This is still a publisher-local correction, not all-writer, durable
acknowledgement-version/backlog, backup or receipt proof.

Follow-up review reproduced two remaining strict-ack shortcuts: an absent
submitted version was defaulted to one, and byte-identical naive/invalid
price-bar timestamps bypassed instant validation. New actual-destination/outbox
tests reproduced six failures before the correction. Supabase upserts now
require an explicitly present positive uncoerced bigint. Submitted `bar_start`
is validated as an aware valid instant before HTTP; returned `bar_start` is
always parsed, even for equal strings. Equivalent aware representations remain
valid. Unsupported legacy inputs and malformed acknowledgements follow durable
failure handling without publishing, superseding or changing payload/history.
No timezone is guessed and no historical evidence is upgraded. Windows
publisher/retention checks pass 92 (26 warnings); the combined native scope passes
489/no skips (128 warnings plus the existing fixture-scope deprecation).
Exact implementation `621db0554856c185968340aba394749c694ba283` passed
[run 47638087736](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47638087736):
261 deployment/489 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and actual dummy-secret Compose validation. The provenance/backlog, application writer,
backup/receipt, controller and all separately approved operational gates remain
unfinished; this correction is not admission, deployment or arming readiness.

The following offline stage now retains per-call immutable acknowledgement
provenance in the existing outbox/ledger rather than shared mutable destination
state. Supabase returns a typed envelope bound to the exact immutable event and
local payload, submitted and returned versions, submitted conflict identity,
endpoint/request-intent digests, publisher-declared code revision and aware
validation time. Upsert application and newer-version rejection, confirmed
deletion absence and an explicit empty no-op are distinct outcomes. Request
digests describe client intent, not independently verified remote payload
checksums; validation time is not market freshness or writer ownership.

Local completion and metadata commit atomically under a SQLite write transaction.
Ledger failure rolls back both. Retained exact-event lookup checks event, payload,
original publication version and outcome binding, including after pruning.
Corrupt/malformed/transplanted/version-conflicting evidence fails explicitly.
Existing unknown ledger versions/acknowledgements stay nullable; migration does
not reconstruct old values from the latest watermark, or promote legacy
`None`/enum-only destination success into validated provenance. Existing
generic publication/status APIs retain their legacy meanings. The new code
rejects contradictory immutable ledger history rather than rewriting it.

Windows publisher/storage/retention checks pass 121 (28 warnings); combined
native eleven-file scope plus the existing retention selector passes 518/no skips
(130 warnings plus the existing fixture-scope deprecation). The guardrail scope
now includes the existing storage tests and corresponding source trigger.
Exact implementation `d62f550a3a9ee552f3ef3c6c1b1589fdc13396f5` passed
[run 47639453397](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47639453397):
261 deployment/518 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and actual dummy-secret Compose validation. No live Supabase/schema/source/broker/host
operation occurred. Complete explained-backlog/source coverage, application
writer closure, anchored consistent backups/private Gateway classification,
ordered receipt, trusted launcher/controller and all separately approved
valuation/replay/promotion/resource/cutover/arming gates remain unfinished.

A further review reproduced four ledger-lookup failures: a well-formed foreign
`event_sha`, or a self-consistent deletion operation on a trade-upsert
acknowledgement, was returned both before and after pruning. The earlier checks
bound event ID/payload/version/outcome and document shape, but not the full
immutable context/operation checked by `require_event`.

New ledger completions now retain an immutable context digest and operation
computed independently from the actual original outbox row, not taken from
the acknowledgement JSON. Lookup checks those fields through pruning. If an
older ledger lacks them, the complete original outbox event must still be
available for full validation; otherwise even well-formed metadata remains
unverified (`None`). Missing historical bindings are not inferred from
acknowledgement fields, statuses or watermarks, and lookup/migration does not
rewrite the original unknown ledger cells. Contradictory retained context or
operation also blocks a new completion. No secret signing, remote payload
checksum or writer-ownership assertion is introduced.

The four failure regressions now pass; two additional before/after-prune
legacy-binding tests preserve unknown history. Windows publisher/storage/
retention checks pass 127 (28 warnings); combined native scope passes 524/no skips
(130 warnings plus the existing fixture-scope deprecation). Exact implementation
`f657b993dade7e57d831935e7cb6a0bd18245368` passed
[run 47640636209](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47640636209):
261 deployment/524 runtime, no skips (one/18 warnings); the workflow completed
successfully, including shell syntax, ShellCheck and dummy-secret Compose validation.
Complete source/backlog, mount/adoption, application writer,
consistent backup/receipt and controller integration, plus every separately
approved valuation/replay/promotion/resource/cutover/arming gate, remain unfinished.
No live service/source/broker/host action occurred.

The recovered-store construction follow-up reproduced 18 actual orchestrator
failures before its fix: missing or valid cloned SQLite files were adopted
inside the connect window for all six stores, and a valid same-inode update
after the global preflight was accepted by each constructor. The prior
preflight did not carry its independently verified state into actual opening.

The runtime now supplies retained original file/data-root descriptors and the
verified device/inode/size/mtime/ctime to the trades, owning IB journal, metrics,
price, dashboard and outbox stores. Initial state is rechecked before and after
`sqlite3.connect`, before application PRAGMA/schema writes. Adopted openings use
`mode=rw`, never create missing files/directories, and retain their original
identities for later thread connections/accesses without rebinding.
Common local SQLite setup is shared without changing non-Azure creation,
WAL or busy-timeout defaults. Once the verified first connection is established,
own schema/data changes may legitimately alter size/times; subsequent checks
retain identity, not an obsolete pre-write content signature.

The 18 regressions now pass. Six second-thread valid-checkpointed-clone tests
also verify refused connections close without being published or changing the
first binding, and the existing main-thread connection refuses the replaced
path. Two persistent-root connect-window faults reject before active-schema
publication; attempted daily-fence cleanup also fails explicitly with terminal
reconciliation required, rather than following a replacement root.
Windows local storage/dashboard/publisher checks pass 172 (141 warnings);
combined native runtime/broker/publisher/storage scope passes 596/no skips
(302 warnings plus the existing fixture-scope deprecation). Exact implementation
`31aabd6d5921e74603284dde8762437881064de5` passed
[run 47641714195](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47641714195):
261 deployment/596 runtime, no skips (one/18 warnings), with shell syntax,
ShellCheck and dummy-secret Compose validation all successful.
Descriptor/identity binding and calling-thread `close()` are not all-writer
sealing/joining, consistent snapshots, source/publication coverage or safe-stop
receipt proof. Those integrations and every separately approved
valuation/replay/promotion/resource/private cutover/arming gate remain unfinished.
No live service/source/broker/host operation occurred.

A review then demonstrated that pathname/original-descriptor checks at
`31aabd6` could accept a foreign SQLite candidate after the original directory
was restored (ABA). Native replay of the exact committed connection methods
against existing-schema, checkpointed WAL databases reproduced all 12 new
failure cases: restored-root first openings and restored-file later-thread
openings, across the six actual store classes including the owning journal.
Every old method accepted the candidate; no incidental schema/write failure
masked the fault.

The correction uses a small image-built SQLite extension, through the public
extension API and `SQLITE_FCNTL_HAS_MOVED`, rather than CPython/private-VFS
structure offsets or another pathname-only check. SQLite's Unix VFS validates
its actual open main-file inode against the current name; retained original
file/root checks still establish that name's reviewed authority. Loading
validates before application PRAGMA/schema writes or candidate publication;
later access revalidates the actual connection. A moved candidate or unsupported
VFS/native library fails closed. Loading is disabled in `finally`; the reviewed
library is built into the image, with no runtime compiler/download or bypass
configuration.

All 12 regression cases now reject, close their candidates, leave thread-local
connections unpublished and preserve original bindings/main-database bytes.
Foreign checkpointed WAL database bytes remain unchanged: there are no shadow
schema/data writes. An additional in-memory/unsupported-VFS test rejects
unverifiable authority and verifies loading is disabled after failure.
Using existing WAL schemas also exposed preflight-to-open updates held in a
new sidecar while the main-file signature stayed unchanged. Initial named
WAL/SHM/journal presence/signatures now check against complete verified recovery;
the six earlier same-inode state cases remain rejecting without a forced
checkpoint or hidden test fallback.

Windows storage/dashboard/publisher/shared-client checks pass 204 (144 warnings).
Combined native scope on SQLite 3.45.1 passes 609/no skips (302 warnings plus
the existing fixture-scope deprecation), including compilation with
`-std=c11 -Wall -Wextra -Werror`. Local Docker Desktop's Linux daemon is not
available; it was not started. The workflow now builds the actual full runtime
image without starting it, in addition to compiling/loading the extension in
native tests.
Exact implementation `2dc013d42103695751ad1476dd3230507cba8a7b` passed
[run 47643936247](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47643936247):
261 deployment/609 runtime, no skips (one/18 warnings). Shell syntax, ShellCheck,
dummy-secret Compose and actual full runtime image build all passed. The image
was built, never started; its builder output was
`sha256:d3efad55bac55c0746dc24d17ebc5c872ed0971048d754fb493a2f62c8b46216`.
This validates the actual main-file authority and initial named sidecar state,
not a complete WAL/SHM consistency/closure or all-source export proof.
Application sealing/joining, consistent private backups, ordered stop/receipt,
controller and all valuation/replay/promotion/resource/private cutover/arming
gates remain unfinished. No trading container, broker login or live
service/source/cloud-host operation occurred.

A subsequent offline source/publication step adds a read-transaction report
over retained outbox rows and ledger-only history. Strict original-event
acknowledgements classify applied upserts, authenticated deletion absence and
explicit empty no-ops separately. Remote newer-version rejection, the presence
of a local successor, unresolved supersession, pending/failed/publishing/dead
letters and unverified legacy publication are not delivery. Local-successor
presence does not prove why an event was superseded or that its successor
published. Published-row pruning preserves these classifications; retained
failure history is separately counted and never rewritten. Conflicting
complete-event evidence rejects the report, including after pruning.

Azure startup now validates every required supplied source reader and typed
event before enqueuing anything. A missing/broken reader or malformed event
fails explicitly and marks the publisher's terminal producer-failure state.
The existing source helpers remain whole-retained-history readers, not a
day-filtered export. Durable identified metrics now reconstruct the same remote
`metric_id` from the original idempotency key, including commission corrections;
this closes the metric-persistence-to-outbox crash gap without changing
reporting identity. Legacy metrics lacking that independent key remain
local/unverified, explicitly counted and warned about, never assigned invented
identities or rewritten. Existing non-strict reconciliation behavior remains
available outside Azure.

The supplied-reader failure also exposed a coupled entrypoint gap: `run()`
ignored a false component-initialization result. Azure now rejects that result
before starting the health server or trading loop; the existing non-Azure
behavior is unchanged. This does not complete initialization-failure resource
joining, which remains part of the unfinished application ownership work.

Thirteen focused actual destination/outbox/store/startup tests pass. Windows
publisher/storage/shared-client plus full dashboard-orchestrator scope passes
261 (295 warnings); combined native scope passes 622/no skips (310 warnings
plus the existing fixture-scope deprecation). The native workflow includes the
new actual orchestrator startup selector. This is retained publication
classification and identified-metric recovery, not complete journal/export
coverage, a historical unknown-data waiver, writer closure, consistent private
backup or safe-stop evidence. Application/signal ownership and terminal
integration remain unfinished; every separately approved valuation/replay,
main-promotion, resource/import, source/cutover and arming gate stays closed.
No live service/source/broker/host operation occurred.
Exact implementation `9fe5ed024d21b0522f7a631246e12671885c268f` passed
[run 47646299858](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47646299858):
261 deployment/622 runtime, no skips (one/18 warnings). Shell syntax, ShellCheck,
dummy-secret Compose and actual full runtime image build passed. The offline
image ID was
`sha256:81536b50b2f82cfa13812d9d0f0f4f0cfaeb6b03c3acf7c27647cf6fddc0cd4e`,
not a deployed registry manifest; no trading container was started.

Review found that the dataclass instance check at `9fe5ed0` did not validate
its fields. A typed `payload=None` was accepted, and a typed required-field
failure committed the good prefix before SQLite rejected the suffix.
Five new actual publisher/store regressions reproduce this boundary, including
unsupported payload serialization and a missing timestamp. Strict supplied
reconciliation now checks nonempty string identities/type/destination, supported
operation, object/serializable finite JSON payload and explicit timestamp
representations for every typed item before any enqueue/version allocation.
All five reject with zero outbox/ledger/watermark rows and sticky terminal
producer failure. This is common source-envelope validation, not destination
schema, synchronized marks or complete source coverage. Legacy non-strict
consumers are unchanged; no original history/identity is coerced or rewritten.
Exact typed-source correction
`801ad2ef673b53ae90f18fec91b7aa7f69919d56` passed
[run 47647468104](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47647468104):
261 deployment/627 runtime, no skips, with shell syntax, ShellCheck,
dummy-secret Compose and the full build-only runtime image. Its offline image
ID was
`sha256:b2a24d538b201358522d7777d3974616f4777f51c4fe17dc51effc206a600f32`,
not a deployed registry manifest.

The subsequent application ownership correction retains the actual `run()`
body and a singleton shielded cleanup worker. Stop requests synchronously close
Azure admission/reader registration before any await, including in-flight
warmup readmission. Initialization and health-start boundaries cannot resurrect
the loop after stop. Main-body completion precedes cleanup; caller cancellation
or timeout does not cancel the retained worker or authorize a receipt.
REST polling completes its current source operation and joins naturally.
Order-manager local producer stopping is used instead of its cancel-all
shutdown path; no venue cancellation or flattening is introduced.

Installed Uvicorn `serve()` was verified to replace CLI signal handlers.
The embedded health server now leaves process signals with the CLI and uses
the owner's stop event for graceful server/request joining. It does not start
after a stop request, suppress server failures or count cancellation as joined
request work. CLI signal delivery retains one shutdown task, joins before
runtime closure, and restores only its own handlers; a conflicting replacement
is preserved and rejected. Application cleanup failures retain the final
publication sink instead of silently closing dependencies underneath unfinished
work. Cleanup keeps that sink alive through exchange final projections.

This is partial application ownership, not all provider/aggregator/thread/store
writer closure, owning broker terminal proof, complete source export, a
consistent WAL/SHM backup or ordered Gateway/receipt evidence. All separate
valuation/replay, main-promotion, resource/private cutover and arming gates
remain closed. The unchanged HTTPX harness backlog is not part of this
server-ownership evidence; the new tests use an actual synthetic loopback
server/client, not `TestClient`.
Twenty-one focused ownership cases are covered, including the actual owning
runtime/IB/EntryGuard stop fence, retained caller failure, initialization races,
active request/poll completion, signal restoration and cleanup failure.
The affected Windows publication/application/CLI scope passed 288 checks
(328 warnings); the final combined native runtime scope passed 695/no skips
(485 warnings plus the existing fixture-scope deprecation). Existing compressed
lifecycle simulations now intercept the owner-local interruptible sleep and
use isolated temporary SQLite paths; no production `:memory:` handling was
changed. Exact ownership implementation
`a944044300066ca93c9b202e072dee5caaa2d6f8` passed
[run 47649611679](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47649611679):
261 deployment/695 runtime, no skips (one/19 warnings). Shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image passed.
The offline image ID was
`sha256:46312d6c9655dee544515f61e2774b31259dd96f49d2fd45ec8287046508d5aa`,
not a deployed registry manifest; no trading container was started.
Windows deployment checks passed 194 with 67 native-only skips. The local WSL
deployment attempt is not green: 243 passed/18 failed, comprising nine
Windows-worktree Git-metadata checks, eight unavailable WSL Compose checks and
one SDK transport-fixture `Chunks.response` failure under local cached
`azure-storage-blob` 12.31.1 rather than CI's configured 12.30.3. Those failures
were not masked or changed; the subsequently inspected exact native CI passed
the full deployment gate with its configured SDK and real checkout/Compose.

Subsequent review found a real sink call-contract defect in `a944044`:
application cleanup omitted the required `RemoteDataPublisher.close`
`timeout_seconds`. The prior ordering tests used permissive close mocks and
did not exercise that signature; their passing counts are not evidence that
the actual configured publisher closed. Four actual application/publisher/
outbox regressions failed with that `TypeError` before correction.
Cleanup now supplies the configured shutdown wait; the actual publisher
validates that it is finite and positive. Its real retained close worker
starts after final projection, preserves caller cancellation/timeout, and
retains producer failure without closing the trade-store dependency.
The synthetic destination's successful legacy result remains
`published_unverified`, not a strict acknowledgement or receipt.
Affected Windows application/publisher checks passed 190; combined native
runtime checks passed 699/no skips (493 warnings plus the existing fixture
deprecation). Exact correction
`e074a65cd85548d4fa4d6925d8bf925aee78da2c` passed
[run 47650824401](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47650824401):
261 deployment/699 runtime, no skips (one/19 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
Its offline image ID was
`sha256:1be44ecd29ba8eefbd624246380e4356c5fe132bfb734d4616fab3e933c390d0`,
not a deployed registry manifest; no trading container was started.
Owning broker terminal integration, all-writer/source completeness,
consistent private backups and ordered Gateway/receipt/controller work remain
unfinished; no live operation or existing valuation/replay gate changed.

A subsequent application-to-broker linkage replaces Azure's generic exchange
disconnect with the actual owning IB terminal boundary. The runtime, originally
adopted broker, exchange, entry guard, expected account and client identity are
checked across awaited reconciliation/closure. A fresh complete flat/settled
observation must pass the adapter's original response/event/clock checks;
`close_owner()` must observe the installed SDK's actual transport-close event.
There is no unsupported-owner or generic-disconnect fallback.
Only after that boundary does the application strictly repair durable
execution/commission projections and revalidate closure before retaining its
scoped broker evidence. Projection failure leaves the final publisher open.
Non-Azure cleanup retains its existing generic close behavior.

Six actual application/installed-SDK cases cover transport joining, nonflat
rejection, missing/foreign adoption identity, runtime replacement during close
and final projection failure. Four originally failed against the generic
disconnect path. The successful case also uses the real publisher/outbox:
the final execution and derived metrics remain **pending**, with no destination
call, after publisher-owned worker joining. Broker closure plus publisher
joining is therefore explicitly not strict delivery or receipt readiness.
The runtime/admission fixture in these boundary tests is synthetic; they do
not commission Azure ownership or currency admission.
Windows application/publisher scope passed 196 (216 warnings); the final
combined native scope passed 705/no skips (505 warnings plus the existing
fixture deprecation). Exact implementation
`078fcb23a3bb843439e1ad9ab966004476b35922` passed
[run 47652120809](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47652120809):
261 deployment/705 runtime, no skips (one/19 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:2fd9958701b8887f1927b3163a6f570e5bfbb611f0523102e591806fb79129e8`,
not a deployed registry manifest; no trading container was started.
Nonflat rejection does not cancel orders or close the SDK transport, but the
application body/local manager have already drained: this is not a promise of
continuing application exit-management readiness after a stop request.
Failure recovery/operational stop policy, all-writer/source coverage,
consistent private backups, Gateway/receipt/controller linkage and the
existing valuation/replay/operational approvals remain unfinished.
Review also identified an unfinished pre-broker handoff: cleanup currently
looks up the runtime again after earlier awaited joins. Removing/replacing
that runtime before the terminal helper begins must not select legacy cleanup
or rebind the stop owner. Binding the first stop's runtime across those awaits
is a separate pending ownership correction, not covered by the helper's
already-tested in-closure runtime replacement check.

The subsequent first-stop correction retains an immutable named application
owner before the main-body barrier: Azure-versus-legacy classification,
runtime, broker, exchange, guard, original adoption, expected account/client,
and primary/active/secondary provider identities and IB lifecycle authority.
The retained runtime is synchronously fenced even when current ownership has
changed. Every relevant join rechecks the original binding; removal, matching
clone replacement, coordinated broker/config/guard substitution and changed
provider authority cannot select legacy cleanup or rebind the terminal helper.
All Azure providers are preflighted before **any** provider disconnect: only
borrowers of the original execution broker are supported. An owning IB provider
could otherwise invoke generic broker disconnect before terminal proof; owning,
foreign and non-IB providers now fail explicitly instead. Ordinary non-Azure
generic cleanup remains supported under its frozen legacy classification.

Six initial actual application/installed-SDK/provider barrier cases failed
before this correction. The final coverage adds thirteen main-body substitution
cases, three all-provider preflight cases and two retained-runtime reader-join
cases. It exercises the actual application body/cleanup and borrowed/owning IB
data providers with the installed SDK's in-memory transport, without a broker
login, socket or venue order action. These component tests still use synthetic
runtime/adoption fixtures. The separate actual-runtime/IB/EntryGuard stop-fence
regression now consistently wires the application's exchange to the same
admitted broker; its previous fixture had a second unrelated broker.
The actual publisher timeout fixture also removes a fragile 50-ms timing gap:
its first caller captures a one-second wait before a synthetic phase supplies
a five-second publisher wait. This changes no production wait policy.
Affected Windows checks passed 310, with 50 explicit native-only skips and
296 warnings. Final combined native runtime checks passed 723/no skips
(554 warnings plus the existing fixture-scope deprecation), with explicit
native pytest exit 0. An earlier invocation printed the same passing count but
returned PowerShell wrapper exit 1 while exposing native warning stderr;
the repeated invocation merged streams inside WSL without suppressing warnings
and explicitly preserved the native exit code. Exact first-stop correction
`76780ccd8ca6515cbc224f298dd13aafb1596638` passed
[run 47655015564](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47655015564):
261 deployment/723 runtime, no skips (one/19 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:09d6315ce9d0a37b47cffe92ced2c3ace99572b0909f4044e3404ac0c68533a8`,
not a deployed registry manifest; no trading container was started.
The coordinator independently reviewed and accepted this correction as
original-object/classification/provider fencing, not the complete lifecycle.
All-writer/source coverage, final strict publication drain, consistent private
backup, stop/failure-management policy and Gateway/receipt/controller work
remain unfinished. No main promotion, resource/private/source/broker/host action,
valuation/replay waiver or arming approval is implied.
Subsequent writer-boundary tracing identified a separate fresh journal-readback
gap: its new read-only SQLite candidate did not install the actual-file authority
check used by retained writable connections. Two native restored-root/file
candidate cases failed against `76780cc`; that narrower readback correction is
under validation and remains separate from first-stop binding acceptance.

The readback correction reuses the existing reviewed native authority helper
on the **actual new read-only connection**, before reading any journal rows and
again before returning its fingerprint. It also rechecks the retained
file/root binding. No new pathname-only check substitutes for the candidate's
open-file authority. Two native cases use valid checkpointed synthetic journals
with the existing schema and a foreign fill: restore either the original root
or original file after opening the foreign candidate. Both previously returned
without rejection; both now reject before hash credit, close the candidate,
leave both files unchanged and keep the original journal usable without
rebinding. Existing non-adopted behavior remains unchanged. Focused native
readback/broker checks passed 75; the final combined native runtime scope passed
725/no skips (554 warnings plus the existing fixture deprecation), with explicit
pytest exit 0. Exact readback correction
`bc12c43a10dd32448782501b1a3339976ca698fc` passed
[run 47656103051](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47656103051):
261 deployment/725 runtime, no skips (one/19 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:43c161e99b74cc37674e08d2a1319de0d587ad0c98fc3d9e207b2d3498ba35db`,
not a deployed registry manifest; no trading container was started.
The coordinator independently reviewed and accepted the readback correction
as actual read-only candidate main-file authority.
This is main-file journal-readback authority, not WAL/SHM consistency,
all-writer/source completeness, strict delivery, a backup or a stop receipt.

The next bounded source-producer implementation retains Yahoo executor work
and the complete historical-manager cache/quality/update-callback operation
after caller cancellation or timeout. New source registration is terminally
sealed while accepted nested work is joined. Unexpected worker cancellation,
callback failure, cache persistence failure or self-joining cannot become
successful source closure. Original manager/provider/cache objects, retained
work scopes, mutation authority/path, manager callbacks and aggregator
objects/callbacks freeze at first stop and are rechecked across joins.
Azure cleanup closes these sources after API/provider joining and before the
owning IB terminal boundary. Existing aggregator callbacks join off-loop;
only final elapsed-bar projection runs on the application loop. Incomplete
bars remain retained and incomplete; manual `flush()` is not used to
manufacture completed data. Failed final price persistence retains the
publisher and refuses broker terminal evidence. Legacy generic cleanup and
historical retry/empty-data policy remain separate.

This is a partial source-producer boundary, not registered SQLite connection
closure, complete retained-source coverage, strict publication delivery,
consistent cache/SQLite WAL/SHM/private Gateway backup or a safe-stop receipt.
The ordinary store helper still closes only the calling thread. All-writer
registry/source inventory, nonflat/failure-management policy and the remaining
controller/operational gates are unfinished. Initial Windows affected checks
passed 144; the combined native runtime scope passed 791/no skips (594 warnings
plus the existing fixture deprecation), with explicit pytest exit 0. After
the final capture-failure fence regression, native source/data/application
checks passed 154/no skips (306 warnings plus fixture deprecation), exit 0.
The remaining current-price executor was also routed through the same retained
owner; final native source/data/application checks passed 155/no skips
(306 warnings plus fixture deprecation), exit 0, including 32 source cases.
Exact source-producer revision
`318f2f5fe5e22ae41c6a75c064799a40eb744e8a` passed
[run 47659123251](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47659123251):
261 deployment/793 runtime, no skips (one/28 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:291fc21e125c82cc9abf78f51e6e5312c52cb51da619b08254dee6f3ba569b53`,
not a deployed registry manifest; no trading container was started.
Independent scoped acceptance is pending for this partial source stage.
The coupled legacy cleanup path now also joins known retained source work
before generic exchange/publisher closure, so cancellation-safe work cannot
outlive that cleanup merely because Azure is disabled. Unsupported legacy
providers/aggregators do not acquire Azure acceptance or lifecycle authority.
The added actual-source/legacy-exchange regression and existing affected
Windows scope passed 156 (299 warnings). Exact follow-up revision
`a096671007fecb58b800f5dc60dc0c26f58ce7aa` passed
[run 47659910088](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47659910088):
261 deployment/794 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:fa3ef8e31b9ec1bf1238c8d3ace9fa858664cdeaea690e1ad3bfd5ff36342b0c`,
not a deployed registry manifest; no trading container was started.
The final scope includes 33 new source cases and still awaits independent
scoped review. All registered SQLite connection closure and complete retained
source inventory remain pending, not established by these passing checks.
The coordinator's scoped review found a failed-first-capture retry gap:
after malformed aggregator state made capture fail, repairing that state
could recapture a replacement runtime or select legacy cleanup after removing
the original runtime. Immediate admission fencing alone did not prevent this.
The correction permanently latches failed first capture before attempting the
fallible extended snapshot. Repeated stop requests and direct cleanup cannot
recapture or proceed to provider/exchange/publisher closure, even with the same
runtime or a clone sharing its guard. Three actual application/installed-SDK
regressions cover repaired same-runtime, runtime-removal and same-guard-clone
retries while preserving the original immediate admission fence. The affected
Windows source/application scope passed 123 (305 warnings). Exact correction
`53fe49cc09360e963cca6483fc578d7705c53eb2` passed
[run 47661222179](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47661222179):
261 deployment/797 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:76f7c058e80b529165ff83e91354185f7cc5d117be9173a915bc1238f03a3765`,
not a deployed registry manifest; no trading container was started.
The coordinator independently accepted the failed-first-capture correction,
clearing the coupled historical/cache/aggregator front-half review blocker.
That acceptance does not establish all-source/store or backup/receipt readiness.

The next SQLite primitive retains native thread-affine connections and their
cursors in all six store classes. Terminal registration seals before its
bounded lock wait; candidate registration that races sealing is refused and
the unpublished candidate is closed. Closure preflights every retained owner,
active SQL/native-backup call and pending transaction before disposing the
set. Foreign owners must actually dispose their own handles; native thread
affinity is not disabled. Held cursors close with the connection. Legacy
rollback-on-close and failed native disposal stay unverified after handle
repair. Native backup retains both managed source and target during its
progress callbacks. Unsupported custom cursor factories/blob handles and
database deserialization are refused rather than counted as tracked work.
Journal fingerprint workers dispose a newly opened thread-local writable
connection on success or failure, preserving an existing caller connection.

There are 34 new actual-store/native-adoption cases. The combined native
runtime scope passed 831/no skips (605 warnings plus the existing fixture
deprecation), explicit pytest exit 0. Exact committed CI and independent
review were pending for this primitive. Exact revision
`1cd65a0565f6f6872df691a1fa3bb3df2bb0520c` subsequently passed
[run 47661748091](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47661748091):
261 deployment/831 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:edaa8af7edbf78502242350abb7ab6a3699c41edee0f9bf5b401cfc7ac6a7646`,
not a deployed registry manifest; no trading container was started.
The coordinator found a direct managed-cursor lifetime gap: constructing
`ManagedSQLiteCursor(connection)` bypassed the connection's cursor set, so
its native WAL reader could survive `sqlite3_close_v2` despite Python closed
flags. Registration now occurs at the cursor's native constructor boundary,
and managed cursor/connection rebinding is refused. The actual held-reader
regression demonstrates successful independent TRUNCATE checkpoint only
after terminal disposal; the retained data remains intact.

The next application linkage freezes original store/registry/path/binding and
publisher/outbox owners at first stop and rejects substitutions before SDK
closure. After final owning-IB projections and the actual publisher joins,
every present registered set is preflighted before any is disposed. Foreign
handles and pending transactions refuse whole-set closure without rollback
or disposal of other sets; foreign handles remain with their actual owners.
Read-only post-closure inventory hashes schema and every retained table/row,
including unknown history, blobs and WITHOUT ROWID tables. Known local-only
metadata, unverified publication sources and unsupported tables remain
distinct; missing stores and unidentified trade/metric rows are explicit.
Adopted readback checks the actual SQLite candidate, including restored-root
and restored-file substitutions, and closes failed candidates without writes.
Closed-journal fingerprinting requires the registered set closed and never
reopens a writable connection. Final broker currentness is rechecked after
inventory before recording registered-set completion.
Strict trade reconciliation now uses only retained nonempty trade/account
identities; legacy numeric-row export behavior and all rows remain unchanged.
Neither empty unidentified counts nor inventory/joins establish delivery.

The added application/inventory/cursor/legacy scope has 21 cases, bringing
the native runtime scope to 852/no skips (621 warnings plus the existing
fixture deprecation), explicit pytest exit 0. Affected Windows checks passed
297 with eight native-only skips (322 warnings). Final affected native
source/store/application/publisher checks passed 305/no skips (333 warnings
plus fixture deprecation), exit 0, after the explicit unidentified-row counts.
Exact linkage/correction revision
`67e39ffda325e96e191b95021ab4b83df4052c9c` passed
[run 47663718573](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47663718573):
261 deployment/852 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:aa187dc887052e39f5a1cbba7a5813eeec9454b7da5b45a032e55e343f95a894`,
not a deployed registry manifest; no trading container was started.
Independent scoped review remains pending. Registered-set
closure and structural inventory are not all external writer/reader closure,
complete source-to-outbox coverage, strict delivery, WAL/SHM consistency or
consistent bot/private Gateway backup and stop-receipt proof.
No main promotion, resource/private/source/broker/host action, valuation/replay
waiver or arming approval is implied.

The coordinator independently accepted the supported direct-managed-cursor
correction, including native reader disposal and rebinding refusal. Bounded
application/inventory linkage remained pending a source codec correction:
valid native SQLite REAL positive/negative infinity in unknown historical
tables reached finite-only JSON encoding and raised instead of being inventoried.
The inventory now explicitly encodes nonfinite native REAL values as signed
source-digest tags, without changing strict publisher payload validation or
rewriting any row. Six actual-store regressions preserve both signs, stable
digests, distinct one-sign hashes, sealed writer registration and independent
read-only readback. Actual SDK/application coverage retains these unknown
tables as unsupported/unverified, not publishable. Initial affected Windows
checks passed 180 with eight native-only skips; corresponding native checks
passed 188/no skips, explicit exit 0. Exact committed CI and independent
correction review remained pending at that local checkpoint. Exact correction
`5f5c22f7bdcb53205ab619f3ce474e8e1c5b2497` subsequently passed
[run 47665395158](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47665395158):
261 deployment/858 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:a07fb7ba7f9dbc43d3aa2331a2f337513dff01e10458ce711e389ba62035c92d`,
not a deployed registry manifest; no trading container was started.
The coordinator independently accepted the native REAL correction and its
bounded frozen-owner/registered-set/closed-inventory linkage. This does not establish complete external
writer/source closure, publication/replay, consistent backup, stop receipts
or any operational acceptance.

The next publisher boundary seals the actual final sink, joins existing loop,
flush and destination-child work, repairs its frozen supplied trade/metric/
price/dashboard readers, then performs a final bounded flush before registered
store disposal. It uses the configured shutdown wait and existing five-batch
cooldown limit. Cancellation/timeout retains the original finalization worker;
failed source capture cannot recapture after repair. All typed source envelopes
validate before enqueue; malformed suffixes preserve zero enqueue/version
effects and sticky failure. Final reconciliation does not automatically revive
an unchanged dead letter. Legacy enqueue/export behavior and explicit metric
maintenance remain unchanged.

Flush work retains its original monotonic deadline across queue waiting and
stale-claim reset, with bounded destination awaits and explicit timeout failure
history. Destination children cannot join their own terminal closure. Supplied
reader counts, strict acknowledgement classifications, retryable/publishing/
dead-letter/unverified rows remain distinct; complete source coverage is still
unverified. Native cold-outbox replay preserves payload, allocated version,
failure history and a single immutable successor lineage. This is outbox replay,
not full CAD/account replay or consistent backup. Actual owning-SDK/application
coverage repairs missing price/metric enqueues after final projections;
synthetic acknowledgements are not a live service test. The elapsed-bar source
test now checks its durable failed publication when its synthetic destination
refuses transport, rather than incorrectly expecting an untouched pending row.

Thirteen new publisher cases bring the full native runtime scope to
871/no skips (621 warnings plus the existing fixture deprecation), explicit
exit 0. Initial affected Windows checks passed 292/eight native-only skips
before the final failed-capture case and elapsed-bar assertion adjustment.
Final affected Windows source/store/application/publisher checks passed
329 with eight native-only skips (324 warnings).
Exact publisher-boundary revision
`91e80ca40372fcda61c3e8b2c83ebe189fc0fa21` passed
[run 47667471687](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47667471687):
261 deployment/871 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:01de0430082e4b3019eb59b289f10723d4cfa802ebde5a8bdfc568cf208c0b36`,
not a deployed registry manifest; no trading container was started.
Independent scoped review remains pending. This does
not resolve the existing SDK-before-backup ordering, nonflat management,
complete external writer/source coverage, consistent bot/Gateway snapshot,
stop receipt/controller, currency/replay or any operational gate.

Scoped review of `91e80ca` found a normal-loop timeout regression: its new
external bounded flush wait could expire before the owned destination timeout
finished cancelling/persisting its retryable failure. The resulting retained-
worker exception escaped `_run`, permanently invalidating a loop whose child
writers had actually joined. The correction shares the same retained flush
factory but lets the ordinary loop join its owned budgeted worker directly.
External callers retain bounded join waits; genuinely cancelled/failed workers
still invalidate terminal closure. An actual `start()`/`_run` regression uses
the unchanged real 30-second budget and synthetic unresponsive Supabase JSON
transport, then proves durable TimeoutError history, subsequent strict recovery
and terminal finalization without changing the event/version/lineage. No clock
or publisher method is substituted in this case.

The next supplied-envelope evidence layer reuses one retained outbox read
transaction to bind captured typed source envelopes to complete native event
IDs, derived immutable successor IDs, payloads, operations and allocated
versions before crediting acknowledgements. It covers both retained outbox
rows and pruned ledger evidence. Source mismatches, foreign logical aliases,
missing legacy bindings and remote-stale outcomes stay unverified; no version
or provenance is manufactured from status/watermarks. The final publisher
reads each supplied reader once and keeps these captured envelopes for its
evidence report. This does not bind the source reads to a complete consistent
bot/Gateway snapshot or establish all external writer/source coverage.

Seventeen added correction/binding cases bring the full native runtime scope
to 888/no skips (621 warnings plus the existing fixture deprecation), explicit
exit 0. Final affected Windows checks passed 346/eight native-only skips
(324 warnings). Exact correction/binding revision
`297a203a4f6860f93d10e6aec8b80c3c799ccc0f` passed
[run 47669233774](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47669233774):
261 deployment/888 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:dc7f422741fb8c28fcf74389aea7e72133aaf954e919f7bb9c659afcd5294313`,
not a deployed registry manifest; no trading container was started.
Independent scoped correction review remains pending.
The prior `91e80ca` boundary is not accepted until the normal-loop correction
is independently reviewed. Nonflat management, SDK-after-backup ordering,
consistent private backup, receipt/controller and currency/operational gates
remain unfinished.

The coordinator independently accepted the `297a203` normal-loop correction,
including its actual real-30-second timeout/recovery/finalization execution and
exact CI evidence. This clears the earlier bounded final-source/publisher
blocker, not the newly added supplied-envelope layer. Its review reproduced
a distinct alias: an original ID already shaped like `trade:original::successor::1`
could be relabelled in the ledger as source `trade:original`, successor 1,
without changing any event payload/version/acknowledgement. Derived name
equality did not prove that original source identity.

New enqueues now independently retain an original-logical-ID, allocated
successor/event/version and payload-hash digest, copied unchanged into the
ledger. Supplied-source credit requires that independent binding as well as
the full immutable event acknowledgement. Missing historical digests remain
NULL/unverified; schema upgrades and reopen do not backfill them from names,
statuses or watermarks. Eight actual destination/outbox regressions cover the
successor-shaped original-ID alias before/after pruning, legitimate successors
of both ordinary and successor-shaped originals, and missing lineage across
reopen. Focused Windows publisher/storage checks passed 178 (21 warnings).
Exact original-lineage correction
`b1f4236c3d8f839c9ef92640a4ea3c3ebb2745ea` passed
[run 47670517633](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47670517633):
261 deployment/896 runtime, no skips (one/29 warnings), shell syntax,
ShellCheck, dummy-secret Compose and the full build-only runtime image.
The offline image ID was
`sha256:451d27feceaf3a3b8e6a737de4d82574b20238d5a99775d49e388e38b7bc3405`,
not a deployed registry manifest; no trading container was started.
Independent alias-correction review remains pending.
This is supplied-envelope provenance, not complete source/snapshot or any
operational acceptance.

The coordinator subsequently independently accepted `b1f4236`, including all
eight actual destination/outbox cases and exact CI evidence. This clears the
bounded supplied-envelope alias layer without changing global acknowledgements
or inventing historical provenance.

The next stop boundary separates immediate, permanent opening-authority
revocation from irreversible runtime/read/source closure. The actual original
cold-adopted main body remains active in management-only mode until fresh
positions, complete all-client orders and journal reconciliation are flat and
settled. It reuses the existing data/cache/exit cycle and same-session recovery,
without opening signals/resting entries, readmission, new E0 or stop-specific
venue cancellation/flattening. First-stop capture additionally retains the
original risk manager, E0 snapshot identity/content/path, executor/order manager
and strategy; replacements or changed snapshot content cannot earn new owner
credit. Before irreversible cleanup another fresh flat/settled preflight is
required. A stop without a running original main body cannot manufacture a new
management loop or dispose unsafe live sources.

Entry fencing has its own retained worker. Caller interruption retains the
same durable work; cancelled/failed/self-joining workers remain unverified.
Admission already awaiting owner verification or completing its transaction
cannot undo the permanent entry fence. The existing terminal SDK, publication
and registered-store boundaries remain separate. Ordinary cooldown/report
completion and complete source-to-snapshot coverage are not established by
this management lane; SDK-before-backup ordering remains unresolved.

Twenty-two added cases cover installed-SDK/in-memory-transport exit/protective
transmissions after entry fencing, original main-body management while
positions/PendingCancel orders remain, preflight refusal for unsafe/unknown
visibility or unresolved commissions before source sealing, real data/cache/exit-monitor
continuity without opening signals, original management/E0 substitutions,
admission handoffs and retained fence failure/cancellation/self-join behavior.
No live broker or service was contacted. Final affected Windows runtime/source/
fence checks passed 263 with 53 native-only skips (372 warnings); full native
runtime passed 918/no skips (662 warnings), explicit exit 0. Committed
`1c6c0a3c3eb1384d5f1a029489ee0d8997dfd760` passed exact
[Deploy Guardrails 47672950245](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47672950245):
261 deployment checks (1 warning) and 918 runtime checks (34 warnings), no
skips; shell syntax, ShellCheck, dummy-secret Compose validation and the actual
build-only image passed. Image
`sha256:60568f7958e2bb5ac65885422f941c6af3d5f4bee535d7a0f67ead1972fdeac0`
was built, not deployed or started. Independent management-stop review remains
pending. This is not complete
daily reporting, consistent private backup, receipt/controller, CAD/replay,
main/resource/private/source/broker/host or arming acceptance.

The coordinator identified a coupled wakeup gap in `1c6c0a3`: entry-only stop
left terminal shutdown clear, while pre-stop main-body waits still watched
only the terminal event. A stop during warmup/market-idle/cooldown waits could
exhaust the join budget before fresh reconciliation. This was independently
reproduced with the committed wait coroutine, not a live incident.
The correction wakes pre-stop waits on either event, including normal-cycle
error backoff when stop was requested before that backoff began. Once the
management branch is active, its cadence/error backoff and retained REST polls
still watch terminal shutdown only, avoiding a permanently set stop-event spin.
The five-minute cooldown duration is unchanged; its processing sleep uses the
same interruptible main-body helper. That helper disposes its owned event
waiters on wakeup, timeout or caller cancellation.

Fifteen additional cases cover actual active main-body warmup, both
market-closed idle branches, cooldown processing and normal-cycle failure
handoffs, each flat/nonflat, plus preserved management/poll cadence and event
waiter disposal. They use installed SDK/in-memory transport and actual waits
of 30 seconds or more (10-second error backoff), not a manually released
trading-cycle surrogate. Synthetic broker observations prove prompt
reconciliation, management continuity and flat cleanup without a live source.
Affected Windows checks passed 174 with 52 native-only skips (375 warnings);
the full native runtime selector passed 933/no skips (697 warnings).
Committed correction `0fdac56c0ad756adce7cccdc5df3aa46a8db935c` passed exact
[Deploy Guardrails 47674701512](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47674701512):
261 deployment checks (1 warning) and 933 runtime checks (34 warnings), no
skips; shell syntax, ShellCheck, dummy-secret Compose validation and the actual
build-only image passed. Image
`sha256:f6df5eac462844cd366a8fc78e1cef40f04d7e48df3fe81623afc9a3fa2ad9e3`
was not deployed or started. Combined management-stop review remains pending.
No complete daily reporting, backup/receipt/source coverage, currency or
operational gate is cleared by this wakeup correction.

The coordinator subsequently independently accepted `0fdac56`, clearing the
bounded admission-only/original-management-stop review from `1c6c0a3`.
That acceptance includes inspected exact-CI actual SDK/main wait cases and
independently executed helper wake/disposal/cadence diagnostics, not a local
SDK/main/live-source session or general failure-recovery guarantee.

The next bounded source boundary retains the original cooldown manager and
report-work scope at first stop. Actual Azure elapsed cooldown requests stop
reconciliation instead of invoking its legacy generic provider disconnect.
After fresh flatness the original management body joins parity/history/replay
thread work, file and metric persistence, bounded publication flush and
retention maintenance, then performs another fresh broker recheck. Late
exposure can return that still-original body to management; direct cleanup
without a body refuses an unsafe recheck before runtime/read/source sealing.
Reporting finalization is retained across caller cancellation/timeout, and
genuinely cancelled/failed/self-joining work remains unverified. Azure file,
metric, flush and maintenance writer failures are sticky, while ordinary
legacy optional-report behavior is preserved.

Reporting uses the immutable Azure session date across midnight. Existing
CAD/unknown-E0 replay errors are recorded without invoking a USD simulation.
Report joining, missing/unavailable reports, latest-final-projection coverage,
strict publication and complete source coverage remain distinct. Synthetic
acknowledgements in these tests do not prove live remote delivery. Local report
files are not a consistent recovery snapshot, and report joins do not include
all external writers, risk/fence/log/deployment or Gateway durable-state sources.
SDK-after-backup ordering, consistent private backup, receipt/controller and
all currency/main/resource/private/source/broker/host/session/arming gates
remain unfinished.

Seventeen added cases cover actual report/thread/file/metric/outbox paths,
caller interruption, genuine cancellation/self-join, writer failures, original
manager/work substitutions, immutable report date/CAD refusal and actual
application report/recheck-before-sealing order. Broker responses and destination
acknowledgements are synthetic; no live source or service was contacted.
Affected Windows checks passed 243 with 52 native-only skips (409 warnings).
The expanded native runtime selector passed 1006/no skips (731 warnings),
explicit native exit 0. Committed
`7870587af4d43884438c50f865e2dcedca2e7e92` passed exact
[Deploy Guardrails 47675950263](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47675950263):
261 deployment checks (1 warning), 1006 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose validation and the actual
build-only image passed. Image
`sha256:a8cb10d1ff41af9b9acee5788e98acc0508de9c51a1dd12a48423d7c716f707e`
was not deployed or started. A further actual-main regression verifies that
exposure first observed after retained reporting returns the same body to
management with readers still available, then flat cleanup joins the same
report finalizer without rerunning it; its Windows check passed.
Supplementary `2344bbdf8aae7b0b5be03b8db23e385faca98135` passed exact
[Deploy Guardrails 47676402310](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47676402310):
261 deployment checks (1 warning), 1007 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose and the actual build-only image
passed. Image
`sha256:74c1c82804fb8f5c5da55c2d96c39c9dafcbaf7c26ba5c8b8d8afe2fd6dd98b5`
was not deployed or started. Independent reporting-boundary review remains
pending; none of the separate source/snapshot or operational gates is cleared.

The next raw-source check reproduced a separate `DailyFence.transaction()`
candidate-authority gap at `2344bbd` (unchanged in canonical-only `68d9318`).
Using actual committed `DailyFence`, isolated valid checkpointed WAL databases
and a temporary native `sqlite3.connect` root substitution restored before
return, the lexical transaction read the foreign synthetic `probe` row while
the retained original pathname device/inode still matched. Its connection
closed afterward. This is a helper-level native source diagnostic, not an
application/admission, live broker or host execution. Temporary databases were
cleaned; no private data or service was involved.

The separately accepted six-store SQLite candidate authority does not extend
to this raw fence path. Bind the actual fence candidate before schema,
transaction or evidence access and prove source disposal independently before
crediting complete snapshot coverage. Correction and exact validation remain
pending; reporting/management scoped evidence does not clear this raw-source
boundary.

Coordinator review blocked the reporting boundary at `2344bbd`: the actual
cooldown flush still used legacy source reconciliation before strict terminal
finalization. Its independently reproduced effects were automatic publication
of an unchanged dead-letter successor and fabrication of `trade:1` from a
historical row whose trade/account identities were NULL. Later terminal checks
could not undo those publication effects. This is a synthetic helper/destination/
native-store reproduction, not a live incident.

Azure reporting now reuses the all-before-any strict source validator with
unchanged-dead-letter revival explicitly disabled. Supplied operational metrics
join the existing trade/price/dashboard readers; present unsupported readers
are refused, not silently omitted. Strict trade reconstruction preserves
unidentified rows without allocating fabricated publication identities.
Reconciliation receives the immutable original session date across midnight;
all-history readers still preserve historical rows and their own timestamps.
Legacy cooldown and explicit-maintenance retry defaults remain unchanged.
Six actual cooldown/final-report, native TradeStore/outbox and Supabase-destination
cases cover retained dead letters, legacy retry, NULL identities, malformed
typed suffixes across two readers with zero enqueue/watermark/HTTP effects,
sticky failure and retained-source/date/metric publication controls.
Focused Windows publisher/report/cooldown checks passed 238 (46 warnings).
The complete native CI runtime selector passed 1013/no skips (735 warnings),
explicit exit 0. Correction
`9de6e5c1993fee8b18e2b1633655343a6b9afe4c` passed exact
[Deploy Guardrails 47678399032](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47678399032):
261 deployment checks (1 warning), 1013 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose and the actual build-only image
passed. Image
`sha256:89caae3a5ea7520e944e262c0505a1ec3c5f2fcf9c1a8f5edb69e2f7a62f7f4c`
was not deployed or started. Independent correction review remains pending.
This does not clear the separate raw DailyFence, complete source/external-writer/
snapshot, SDK-after-backup, private backup/receipt/controller, CAD/replay or
operational gates. Nothing was deployed or started.

The coordinator independently executed all six exact `9de6e5c` cases and
inspected exact CI, confirming the fixed-runtime legacy-reconciliation
correction. Retained reporting still remains blocked: its actual parity-history
await can temporarily remove/replace the live runtime, causing a later report
flush to select legacy classification; restoring the original runtime inside
a synthetic acknowledgement hides that change from outer joins. The reproduced
dead-letter successor publication is helper/report-worker evidence, not a
whole admitted main/SDK session. Bind terminal classification, session and
writer strictness to the original retained context and check at side-effect
boundaries; this correction is pending separately from raw-source work.

The raw DailyFence correction now carries the actual retained SQLite file/root
binding into every native candidate before PRAGMA, schema or transaction
access. It reuses the reviewed native main-file authority and managed
cursor/connection registry rather than adding pathname-only checks.
The only permitted missing-fence creation is an exclusive, 0600,
descriptor-relative first-boot file under the verified persistent parent,
synced before native adoption. Unexpected existing files and restored foreign
parent candidates are refused before schema writes. Failed creations remain
explicit and unverified rather than deleting an unknown file.

Lexical transactions dispose their actual registered owner-thread handles and
held managed cursors; runtime close joins retained fence work before sealing
new registration. First stop retains the original fence/guard linkage,
registry, path and binding across joins, and a replacement during retained
close cannot earn source credit. Closed inventory uses read-only native
candidate authority. Legacy creation/admission defaults are preserved.
Thirteen new cases cover actual inherited schema/transaction restored-root
ABA, descriptor-relative first creation during a restored-root swap,
unadopted-file/foreign-parent refusal, owner-thread native disposal and held
cursor/TRUNCATE readback, foreign-owner refusal, five installed-SDK/application
fence substitutions and retained-close substitution. The schema-candidate
disposal check runs on its original worker thread, so a foreign-thread affinity
error is not misreported as closed-handle evidence.

Affected Windows lifecycle/application checks passed 257 with 58 native-only
skips (391 warnings). The full native runtime selector passed 1026/no skips
(745 warnings), explicit exit 0. Committed/exact-CI evidence and independent
raw-source review were pending at that local checkpoint. Committed
`e7a61421030e3f05eb318da5a9051ca6868e8b4f` passed exact
[Deploy Guardrails 47680234796](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47680234796):
261 deployment checks (1 warning), 1026 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose and actual build-only image
`sha256:c4faf24e54480af78694b2c4c18e8bfc3422cb7367392eb89eb355b9239a8101`
passed. No container was deployed or started. Independent raw-source review
was pending at that checkpoint. The coordinator subsequently read all thirteen
implementation/test cases, independently executed the exact native
cursor/TRUNCATE/inventory and foreign-owner/owner-side-disposal cases, and
personally inspected the exact CI. The bounded raw-source correction is
accepted. This is main-file candidate/registered
fence-source integration, not complete WAL/SHM or external-writer/source/
snapshot, reporting-context, SDK-after-backup, consistent private backup,
receipt/controller, CAD/replay or operational acceptance. No trading container
or live source was started.

The retained reporting correction now freezes the original Azure runtime,
identity/session, work, config/database path, ruleset/exchange, publisher,
supplied readers and report/maintenance callbacks before starting its worker.
Classification cannot become legacy when the live runtime is removed.
Checks after real history/replay/notification awaits and at actual file,
metric/outbox, source flush and retention boundaries mark the original work
failed on substitution. Restoring the original runtime cannot earn terminal
credit; failed first capture is latched without recapture/reset. Actual
`record_parity_report` accepts the retained context check at each writer
boundary while preserving ordinary callers and non-Azure optional reporting.
Original finalizer cancellation remains distinguishable from source failure.

Five new cases cover actual application/installed-SDK cleanup with history-await
runtime removal or same-session replacement and attempted restoration inside
real Supabase acknowledgement, actual native file/metric writer mutation,
and failed first capture followed by identity repair. Forbidden successor
enqueue/HTTP and owning SDK/publisher cleanup remain absent; dead-letter
payload/version/failure history is preserved, and restoration leaves report
closure unverified. These are synthetic transport/history/destination cases,
not a live admitted session or a guarantee against arbitrary in-process
tampering. Affected Windows publication/report/application checks passed 422
with 57 native-only skips (424 warnings). Native/exact-CI evidence and independent
retained-context review were pending at that Windows checkpoint. The complete
native runtime selector subsequently passed 1031/no skips (755 warnings),
explicit exit 0. Committed/exact-CI evidence and independent retained-context
review were pending at that local checkpoint. Committed
`d85bb0cfab0f66973cdce8f74ac5b9f16acba874` passed exact
[Deploy Guardrails 47681564022](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47681564022):
261 deployment checks (1 warning), 1031 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose and actual build-only image
`sha256:59d5444028d6e610c62ccb14504a13b22d65536cde3799467c36f3eee0f9d6a8`
passed. No container was deployed or started. Independent retained-context
review was pending at that checkpoint. The coordinator independently reran the
actual history-await runtime-removal/same-session replacement reproductions and
the three exact writer/capture-repair cases, read actual application/installed-SDK
substitutions and personally inspected exact CI. The bounded retained reporting
correction and its strict-repair prerequisites are accepted. This does not
claim independent local SDK-session execution, parity/latest-final-projection
or notification delivery. Complete
source/snapshot/external-writer, SDK-after-backup, private backup/receipt/
controller and all currency/operational gates remain separate and unfinished.

The next bounded source-inventory addition includes the original closed
DailyFence separately from the six publishing stores. Its class and registered
closure are checked before those store sets are disposed. The read-only native
inventory retains schema and every table digest; known lifecycle rows are
local-only and unknown history stays unsupported/unverified. A missing fence
is explicit, and an unbound fence cannot acquire native-binding provenance.
Neither contributes publication credit or complete-source/snapshot proof.
Three new actual application/installed-SDK cases cover unbound/native-bound
fence readback with both nonfinite REAL signs, stable unknown-history digests,
no publication, terminal writer refusal and unsupported-class refusal before
other store disposal. An existing actual SDK control checks missing-fence
classification. Focused Windows checks passed 13 with one native-only skip
(49 warnings). The native runtime scope with expanded whole-health-file
selection passed 1061/no skips (814 warnings), explicit exit 0; this is broader
than the CI's three selected health node IDs. Final focused native checks
passed 14/no skips (52 warnings), explicit exit 0. Committed
`7a57c9f6e8909522b539ed36214b5045e2135ffb` passed exact
[Deploy Guardrails 47683335471](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47683335471):
261 deployment checks (1 warning), 1034 runtime checks (34 warnings), no skips;
shell syntax, ShellCheck, dummy-secret Compose and actual build-only image
`sha256:89dbd153c8880fc6cd3d9df7b88236e5af62a484f1c0fd6c84121afc560cc50a`
passed. No container was deployed or started. Independent inventory review
was pending at that checkpoint. The coordinator subsequently executed the
unbound actual application/installed-SDK/native-SQLite inventory and unsupported
owner cases, read the native-bound variant through exact CI and accepted the
bounded closed-fence application inventory. The broader local 1061-check scope
is not substituted for exact CI's 1034. Risk/report/cache/log/deployment/
Gateway and external-writer coverage, SDK-after-backup ordering, consistent
private backups/receipts/controller and currency/operational gates remain
unfinished. No service, private source, broker or host was accessed.

The next bounded native-file diagnostic used the actual committed helpers at
`bd10bbe465843584bcba6f82a4338f9ee4f5186f` and isolated synthetic files. Default
readers accepted foreign descriptors after root restoration, including identical
bytes. A write could credit a foreign parent flush or a native rename into a
foreign destination whose original destination already contained identical
bytes. Failed-write cleanup could delete an unknown staging replacement,
including through a restored foreign root. The nine selected new native cases
produced seven failures and two passing restricted-reader controls before
correction. One of the seven was a positive original-parent rename control:
the old pathname-only rename failed conservatively during the root swap.
Two actual unchanged `PortfolioRiskManager` consumer cases also failed against
the committed old helpers: identical foreign JSON incorrectly proved persisted
E0, and foreign-parent recovery flush incorrectly reused E0. These were native
file operations and synthetic state, not a live risk/broker/session probe.
Windows Git supplied the committed source to a fresh native process because
this Windows worktree's metadata path cannot be resolved by native WSL Git.

The correction binds named/opened file identity before and after every read,
including unrestricted default reads. Descriptor and pathname size/mtime/ctime
versions are compared against their own initial metadata, not across APIs.
An intermediate cross-API comparison caused two real Windows E0 regressions:
native descriptor ctime followed last write while pathname ctime retained
creation time. API-local version comparisons resolved them without skipping
Windows readback checks. Atomic writes retain and check the original parent
descriptor before staging, at descriptor-relative rename/directory flush and
through final readback. The destination must retain the actual staged inode,
regular single-link 0600 mode and exact bytes/version. Cleanup uses the retained
parent and preserves an unknown replacement rather than deleting it.
The existing native release in-place mutation fixture now advances mtime
explicitly: replacing `+00:00` with `Z` and changing JSON spacing can preserve
length and a coarse filesystem timestamp. This does not add signing,
double-read or arbitrary same-metadata tamper guarantees.

Final native file/release/all-risk consumers passed 111/no skips (44 warnings),
explicit exit 0, including all 23 file-helper cases and both actual E0 cases.
Final Windows consumers passed 75 with 36 native-only skips (44 warnings).
The exact updated native runtime selector, retaining all three health node IDs
and adding the two E0 cases, passed 1036/no skips (761 warnings), explicit exit 0.
Windows deployment checks passed 194 with 76 native-only skips. The full local
native deployment attempt was not green: 252 passed and 18 failed, comprising
nine Windows-worktree Git metadata failures, eight unavailable WSL Docker
Compose parser cases and one unchanged Blob stream fixture under cached SDK
12.31.1 instead of the declared 12.30.3 (which the Windows checks used).
Committed exact CI, its declared dependencies/build-only image and independent
durable-file review remain pending. This closes neither independent recovered
root authority nor risk/log/Gateway/external writers, complete snapshots,
SDK-after-backup, private backup/receipt/controller, CAD/replay or operational
gates. Nothing was deployed, started or armed.

Committed `7743bf8ef9e9a64648522ed015625bc98587fdfb` subsequently passed exact
[Deploy Guardrails 47686842481](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47686842481),
personally inspected completed/success: 270 deployment checks (1 warning),
1036 runtime checks (34 warnings), no skips. Shell syntax, ShellCheck,
dummy-secret Compose and actual build-only image
`sha256:3f48f563d8d4d3831baec55ea5a0b28a0b55f5fd77772735b4e2a494cd969d9b`
passed using the declared CI dependencies. This does not erase or substitute
for the local native tooling/SDK failures above. No trading container was started and no
resource, broker, private source, host or arming action occurred.

The coordinator subsequently independently accepted `7743bf8`, rerunning all
nine exact native helper cases on POSIX and inspecting the E0 consumer cases
in exact CI (not independently executing those consumers locally). Canonical
evidence-only `1ae1e74cd20646f518396903f50c57be0fa36891` was verified.
Acceptance is within-call actual file/parent/rename/flush/readback and safe
cleanup, not recovered-root authority across calls, risk-writer closure,
complete sources/snapshots, SDK-after-backup or any operational gate.

The next bounded risk-state extension is under validation. It reuses
`OwnedSourceWork`, freezes constructor mode/work/thread/context and counts
known state calls. Native mutation remains on the original thread. The first
full diagnostic exposed a real introduced regression: Azure admission performs
E0 readback inside its owned executor, which the initial all-thread guard
refused (60 failed/1060 passed, including coupled fixture issues). Admission
now retains that same worker in both runtime and risk work; only state readback
is allowed there, never state mutation. Untracked threads cannot borrow the
authority. The ordinary fixture now constructs durable mode explicitly, rather
than changing ownership after construction, and the valuation retry control
uses the actual broker-equity field, not an ignored attribute.

Known IO failure, failed readback and source substitution remain sticky against
later writes/restoration; controlled missing-NLV rejection without state IO can
recover. A bounded close or cancelled caller retains the original worker and
close task until actual completion. Application stop extends the existing
risk/E0 capture with original source work/thread/context/lock/mode, checks it
across joins, preflights failed risk before local/SDK disposal and joins the
state writer after existing terminal SDK projections. A preliminary SDK test
incorrectly expected a retained cleanup task when rejection happened before
task creation; correction explicitly latches the original risk work and proves
restoration cannot authorize SDK disposal or terminal credit.

Focused native reader/risk/admission controls passed 99/no skips; final Windows
risk and actual installed-SDK source cases passed 92/5 native-only skips.
Final expanded exact native runtime passed 1131/no skips (794 local warnings,
exit 0), preserving the three exact health nodes. Committed declared-dependency
CI/build-only image and independent review remain pending. Risk inventory labels known writer
joining separately from unverified file inventory, latest final projection and
complete source coverage. `prepare_valuation` and all risk/FX readers are not
certified by this state primitive. The existing SDK-before-backup order is
explicitly still unfinished, not changed or credited by this extension.
No main promotion, resource/private/source/broker/host/session or arming action
occurred.

Committed `839f5284e18145d889d5b04ca7ff14378bb4c5eb` passed exact
[Deploy Guardrails 47691646106](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47691646106),
personally inspected completed/success at that SHA: 270 deployment checks
(1 warning), 1131 runtime checks (34 warnings), no skips. Shell syntax,
ShellCheck, dummy-secret Compose and the actual build-only image
`sha256:bcec87b01af3c890e22a08103ea9569bc0a9b027437ef62a092d622d0d75dbf0`
passed using declared CI dependencies. The 30 new cases cover bounded known
risk state/readback and six actual application/installed-SDK controls, not a
complete admitted live session. Independent bounded review remains pending;
file/root/final-projection/source coverage, SDK-after-backup/private consistent
backup/receipt/controller and currency/operational gates remain unfinished.
Nothing was deployed, started or armed.

The coordinator subsequently independently accepted `839f528`, executing
27 exact state/application cases and inspecting the three native IO/thread
cases plus original off-loop admission coupling through exact CI. The exact
47691646106 run and canonical-only
`d2f3a91253efa5fa15db7553c922159e97b3a2af` were personally verified.
Acceptance remains known risk-state/readback joining and original application
ownership, not file/root/projection/source completeness or any operational gate.

The next bounded native diagnostic at `d2f3a91` confirmed the already-excluded
recovered-root gap: actual risk verification accepted an identical-byte foreign
directory for the entire call, although the runtime retained the original root
descriptor. Restoring the root allowed known writer closure; neither history
changed. This does not revoke the accepted within-call file or known-writer
scopes.

The new `DurableFileBinding` borrows original runtime root/parent handles for the
single reviewed inherited risk file. Initial readback checks the recovered
native signature; later reads and restricted exclusive staging use the actual
original parent descriptor. Root/parent/candidate checks surround IO, rename and
readback. A post-flush staging replacement, including identical bytes, refuses
before native rename and preserves original state plus unknown staging. Runtime
initialization refuses a missing inherited file; risk/application ownership
retains the exact original binding. After known writer joining, file inventory
records the rooted bytes' size/hash and local-only role; projection and complete
source/publication coverage remain explicitly unverified.

The first full integration check was 2 failed/1138 passed: the new SDK fixture
used its existing semantic writer's unrestricted file, and the old initialization
fixture supplied no recovered risk binding. Corrected controls use actual
restricted native IO and a recovered binding on POSIX while preserving a
separate Windows semantic control. The native constructor receives production
UID1000; tests substitute only their actual process UID, which is not production
UID/transfer commissioning. A foreign-root SDK preflight refuses disposal and
restoration cannot credit the retained failed cleanup task. Identical binding
replacement also latches original-source refusal.

Final focused helper/risk/actual runtime and installed-SDK controls passed
142/no skips (63 local warnings); corresponding Windows controls passed
97/45 native-only skips (58 warnings). An earlier combined helper/runtime
revision passed 1173/no skips before the last four added ownership/SDK cases.
Final complete native runtime selectors plus the 32 durable-file helper cases
passed 1177/no skips (802 local warnings, exit 0), preserving the three exact
health nodes. At that point, exact committed CI/build and independent review
remained pending.
The previous local full-deployment 252/18 tooling/SDK failures
are not replaced by targeted results. This is one rooted known risk-file
boundary, not all risk/FX/cache/log/Gateway/external writers or readers,
complete sidecars/tree/snapshot, latest projection, signing or arbitrary-tamper
evidence. Existing SDK-before-backup, private bot/Gateway backup/receipt/controller,
CAD commissioning/replay, main promotion and specific operational approvals
remain unfinished. No live service/source/broker/host/resource/private/session
or arming action occurred.

Committed `7ca63699fc70e0a6c15a49a9f8e0d51a841b8130` passed exact
[Deploy Guardrails 47695137013](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47695137013),
personally inspected completed/success at that SHA: 279 deployment checks
(1 warning), 1145 runtime checks (34 warnings), no skips. Shell syntax,
ShellCheck, dummy-secret Compose and the actual full build-only image
`sha256:c57c5cca0c72baadf987c6e28ec70e3f8e6680236980d4210eca75b2c6402dd6`
passed using declared CI dependencies. The 23 added cases cover one rooted risk
file and directly coupled helper/initialization/application ownership behavior;
stage totals include existing cases and are not summed as new tests.
Independent bounded review remains pending. No complete source/sidecar/snapshot,
latest-projection, SDK-after-backup, private bot/Gateway backup/receipt/controller,
currency or operational gate is credited by this result.

The coordinator subsequently independently accepted `7ca6369`, reading the full
helper/risk/actual-SDK/factory/initialization diffs and executing all nine exact
native rooted-file helper cases. Native consumers were inspected through exact
CI, not independently rerun locally. Exact 47695137013 and canonical-only
`11d8e6fac4c382445f359ad18ba2d13c2b729b3b` were personally verified. This accepts
one recovered risk file, its borrowed original root/parent authority, first
signature, missing-file refusal and known writer-joined local-only byte inventory.
Production UID1000 and transfer commissioning are not waived. All broader
source/tree/sidecar/snapshot/projection, SDK-after-backup, private backup/receipt/
controller, currency and operational gates remain separate and unfinished.

The next bounded source stage covers known indicator-state persistence.
Committed shared-engine `_save_state`/`_load_state` used optional pathname pickle
IO with logged fallbacks; application stop did not capture the engine/backend.
An actual application/installed-SDK diagnostic with a real shared-engine writer
was not refused before entering retained cleanup (the new refusal test timed out
at the original revision). This is the already-unverified source boundary,
not revocation of prior bounded closure or whole-session evidence.

The shared engine now accepts a storage-only `IndicatorStateStore` protocol
without importing execution/provider policy. Default behavior and calculations
are unchanged; selected backend/directory ownership cannot switch to legacy IO.
Selected storage owns directory creation without a second legacy pathname mkdir.
Azure selects `OwnedIndicatorStateStore`, reusing `OwnedSourceWork` and native
durable-file helpers. It retains original constructor directory/thread/work and
native parent descriptors; bounded regular-file readback and restricted atomic
staging preserve existing pickle state. Missing indicator files remain legitimate
unseeded state, unlike the mandatory inherited risk file. Corrupt/unsupported
history and IO failures are explicit and sticky after repair.

Application first stop captures engine/state-dictionary/backend/work/thread/
directory authority and checks it across joins. Unowned/failed state writers
refuse before SDK disposal. Known indicator calls and their owned directory
handles join after historical/aggregation producers and before existing SDK
closure. Self-join, timeout/cancelled callers, untracked threads, foreign
constructor parents, owner restoration and actual SDK source controls retain
failure/ownership rather than inventing terminal credit.
Actual handle-disposal failure also marks the original source failed; retrying
the retained close cannot turn incomplete disposal into closure evidence.

This source owns its constructor namespace, not authenticated recovered-file
provenance. `DurableFileBinding.initial_signature=None` explicitly denotes that
distinction: initial recovery readback and strict risk construction refuse it.
No zero/default signature is invented. Indicator file inventory, recovered-source
coverage and latest projection stay unverified. Production construction passes
UID1000; native factory tests substitute only the test process UID. No permission
or commissioning waiver, all-reader/global-tree/snapshot guarantee, pickle
untrusted-input/signing claim or backup-before-SDK guarantee follows.

Initial focused native source/shared-engine/initialization checks passed
63/no skips; Windows shared/initialization controls passed 14/no skips. Expanded
runtime/shared selectors passed 1174/no skips (812 local warnings, exit 0)
before the final two missing-signature helper/risk cases. Final affected Windows
helper/risk/source/shared/initialization controls passed 141/58 native-only skips
(92 warnings). Final native selectors plus 33 helper checks passed 1208/no skips
(812 warnings, exit 0). Subsequent coupled handle-disposal/directory-IO controls
passed in the final native source/shared scope: 67/no skips (86 warnings);
the final portable shared scope passed 13/no skips (6 warnings).
Persisted implementation:
`c296c071b3ab004096e08a16e9a81925c97cf789`.
Personally inspected exact Deploy Guardrails
[47698599375](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47698599375):
completed/success at that full head, 280 deployment and 1177 runtime checks,
no skips (1/34 warnings), shell syntax, ShellCheck and dummy-secret Compose.
Actual full build-only runtime image:
`sha256:1a7682829fcba6b83427716bf47cbacb47cac21fd3b6fcc07a5e7e367fd21e92`.
No container was started. Independent bounded review remains pending.
The runtime workflow now explicitly selects the existing shared
engine cases plus the new backend controls; increases are not all new tests.
Prior incompatible local deployment failures and all complete-source, private
bot/Gateway snapshot/backup/receipt/controller, CAD/replay and operational gates
remain separate and unfinished. No live service/source/broker/host/resource/
private/session or arming action occurred.

The coordinator independently inspected exact `c296c071` CI and canonical-only
`88867e53e02b32a0c797c8a4e49ae88af9f5135d`, and passed all 13 exact shared-engine
controls (9 existing/default plus 4 backend cases). The known native-handle stage
is **not accepted**: actual native backend/helper reproduction replaced the live
`_handles` with a fresh ordinary `ExitStack`, then both close/assert returned
while both original root/parent descriptors remained open. Original-stack
positive control closed them and pickle history stayed unchanged. This is a
confirmed omitted original-disposer binding, not a whole-application/SDK session
or general arbitrary-tamper claim; prior rooted-risk acceptance is unchanged.

The correction freezes the constructor's actual `ExitStack`, registers/disposes
through that original owner, checks live/original disposer identity before and
after joins and captures it in the original application stop owner. Substitution
before or during native joining marks the original source failed before disposal;
restoration cannot acquire closure credit. Native controls verify both original
FD identities remain available after refusal and both actually close in the
positive case. Actual installed-SDK/application control rejects substitution
before transport cleanup and retains the source failure after restoration.

The new during-join control also exposed a coupled completed-worker spin in
`OwnedSourceWork._join`: awaiting already-completed shielded workers did not yield
to queued removal callbacks. The initial native baseline showed a refusal
failure and did not complete (stopped); the bounded follow-up exited 124 with
actual `_join` faulthandler evidence. Joining now directly reconciles completed
tasks/futures with its existing callbacks before awaiting remaining work,
preserving failed/cancelled writer refusal. Corrected native disposer/actual-SDK
controls passed 7/no skips (34 warnings), then complete selected source/data
controls passed 93/no skips (88 warnings, exit 0). Corresponding Windows scope
passed 73/20 native-only skips (67 warnings). Persisted correction:
`0cb9587bd4a8463207b0f1c551c208d931b5dfc3`.
Personally inspected exact Deploy Guardrails
[47700919986](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47700919986):
completed/success at that full head, 280 deployment and 1180 runtime checks,
no skips (1/34 warnings), shell syntax/ShellCheck/dummy-secret Compose and
actual full build-only image:
`sha256:ac0860e39b2dcd118f9a630725ceee7182ca490845a2e3aee3ac44f9791a4cee`.
No image started; independent re-review remains pending.
Separate recovery-root work is uncommitted;
no extension to complete source/tree/sidecar/snapshot, backup-before-SDK, private
bot/Gateway backup/receipt/controller, CAD/replay or operational gates follows.

The coordinator subsequently independently accepted `0cb9587` and the bounded
indicator persistence/application stage with its original-disposer/coupled-join
correction. It executed six exact native backend refusal/joining/self-seal cases
plus the original-disposer positive: both original FDs actually closed
positively, refusal preserved both identities/history, restoration could not
earn closure and real retained joining did not spin. Actual application/SDK
handles control was read and inspected in exact CI, not independently rerun
locally. Exact 47700919986 and canonical-only `a6261f45` were personally verified;
the earlier 13 shared-engine/default/backend controls remain applicable.
Acceptance is known selected-backend persistence/native-handle joining,
original application/disposer ownership and completed-worker reconciliation
only. Recovered indicator provenance/inventory/latest projection, complete
external source/tree/sidecar/snapshot, arbitrary tamper/pickle trust/signing,
SDK-after-backup/private backup/receipt/controller, CAD/replay and operational
gates remain separate and unfinished. The new recovery-root work below is
excluded from this acceptance.

The next bounded source prerequisite addresses native recovery-tree authority.
At `a6261f45`, two new native actual `AzureSessionRuntime.prepare` controls
accepted byte-identical foreign `logs/trading-bot` and `deployment` roots when
the originals were restored after file hashing. `_verify_recovery` traversed/
fingerprinted pathnames without its previously opened root descriptors, then
`assert_pre_store_current` rechecked root identities and only the six required
SQLite file signatures. Restored nonstore roots could therefore receive
incorrect original-root readback credit. Both baseline controls failed their
expected-refusal assertions; synthetic history was preserved. This is native
bootstrap/helper evidence with synthetic cloud binding/storage, not an admitted
application/SDK session or a revoked prior scoped risk-file acceptance.

Traversal now borrows the original complete root descriptor map, freezes that
map/declaration across the call, opens actual child directories relative to
their original parents and verifies named/opened directory identities. Files
open relative to those retained parent descriptors and compare actual candidate
signatures before reading; identical-byte foreign files cannot earn checksum
credit. Original root/parent authority is rechecked at readback boundaries.
Directory/file counts are bounded, cross-filesystem/alias/special sources refuse,
and all directory memberships plus file signatures are checked after all hashes.
Only the fully verified map updates `_files`; a later failure preserves history
without partial verified-file credit. Borrowed roots retain their runtime lifetime;
all newly opened file/directory handles dispose lexically, including foreign
candidates. Unreadable traversal is an explicit lifecycle refusal, not skipped
history or a fresh journal.

Focused native original-adoption/root/membership/file-mutation/directory-candidate/
bounded-empty-tree controls passed 14/no skips (25 warnings). Initial whole-module
validation had 2 failures/171 passes: the old fence candidate fixture injected at
the newly earlier directory opening, and a pathname-only permission fixture could
not accept a descriptor. Both fixtures now target their original boundary:
first-fence injection arms only on `_prepare_fence`, and inaccessible-directory
injection identifies the actual FD and expects explicit lifecycle refusal.
Whole native module then passed 173/no skips (240 warnings); final different/
identical-byte actual file-candidate controls bring the final native module to
175/no skips (240 warnings, exit 0). Windows whole-module controls passed
104/69 native-only skips (174 warnings), before those final two native-only
candidate cases. All unknown/new/different history remains preserved.

Persisted implementation:
`a4bfe4a1c61422f70bcef3658458367c9d61fa32`.
Personally inspected exact Deploy Guardrails
[47702132831](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47702132831):
completed/success at that full head, 280 deployment and 1188 runtime checks,
no skips (1/34 warnings), shell syntax/ShellCheck/dummy-secret Compose and
actual full build-only image:
`sha256:65e9a90d71abc7f40af35c176fdcf4dac43a41f925dbdc0fc0fca51661e015a4`.
No image started. This implementation targets
within-call original native recovery-root/tree/candidate/readback authority only,
not recovered authority across every consumer/call, complete source/sidecar/
external-writer/reader inventory, latest-final projection, signing or arbitrary
tamper, actual shutdown snapshot production, backup-before-SDK/private bot+
Gateway backup/receipt/controller, CAD/replay or any operational gate. No main
promotion, resources, private/source/broker/host/session or arming action occurred.

Independent review of `a4bfe4a` found an acquired file-candidate leak before
`os.fdopen` entered its context manager. With a real foreign directory FD
returned for an original named regular file, actual wrapper construction raised
EISDIR and left the acquired FD open. The parent independently reproduced this
using native fingerprint/signature/directory helpers, not a complete application
or broker session; earlier eight cases were inspected through exact CI.
The stage is **not accepted**, despite its successful exact run.

Both added native directory-as-file and wrapper-construction failure controls
initially failed actual `fstat`-must-refuse assertions. Fingerprinting now registers
the acquired descriptor in its original lexical stack immediately after open,
validates the actual candidate before wrapping, and constructs a non-owning
`closefd=False` wrapper. The original stack closes exactly once on validation,
wrapper or readback failure and positive readback. Native affected scope:
5 passed/no skips; complete native module: 177 passed/no skips (240 warnings);
Windows complete module: 104 passed/73 native-only skips (174 warnings).
Original files/foreign directories remain unchanged and original parent handles
stay usable. Correction persisted at
`1f9dad8e7f84271b80c728e8f58ef632cadfff3f`; personally inspected exact
[47704040051](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47704040051):
completed/success at that full head, 280 deployment/1190 runtime/no skips
(1/34 warnings), shell/ShellCheck/dummy-secret Compose and full build-only image
`sha256:f9c3b8ba6dd263abf7044788b9889ab0697082ab5f9af6b1d7b4406d8a0478ee`.
No image started; independent re-review remains pending.
Separate known-logging work is paused outside this revision; its initial
application bypass and unfinished controls do not extend source closure credit.

The parent independently accepts the bounded original recovery-root/tree/
candidate/readback stage with acquired-file correction at `1f9dad8`, after
executing both exact native refusal cases and an additional original-parent
positive. Actual acquired FDs close once, original signature/size/hash/history
remain intact and borrowed parent handles remain usable; no wrapper ownership
transfer occurs. The earlier eight native prepare cases were read and inspected
through exact CI, not independently rerun locally. Parent personally inspected
exact `47704040051` and canonical-only `3e160a41e78997c50a6858091480943cef61a048`.
Acceptance does not extend to every cross-call consumer, complete external
writer/reader/sidecar/snapshot/latest projection, signing/arbitrary tamper,
snapshot production, SDK-after-backup/private backup/receipt/controller,
CAD/replay or any operational gate. The original EISDIR leak remains historical.

The next bounded source stage handles actual file logging. At `8195ed0`, an
actual application/installed-SDK/in-memory-transport driver supplied a real
legacy append `FileHandler`; shutdown reached SDK disposal with that unowned
source still open. This baseline failed the expected refusal assertion. It is
synthetic session/broker reconciliation plus actual native file and installed
SDK lifecycle evidence, not a complete admitted session or live source action.

Explicit CLI Azure initialization now selects `OwnedLoggingSource`, preserving
ordinary non-Azure setup. The existing configuration creates its selected
owned rotating handler inside the factory, after global old-handler cleanup.
JSON, console output, 10-MB rotation and five backups remain unchanged.
Original handler/work/thread-local/count-lock/configuration/stream-reference/
disposal-lock and file-route ownership are retained. Counted synchronous IO
includes actual thread emit and rotation; the original shielded work joins after
caller timeout/cancellation. Native stream disposal requires the original stream
closed and descriptor EBADF, not a mutable closed flag. IO/disposal/owner failures
are sticky; restoration cannot earn closure. Invalid close inputs do not detach
routes or close handles. The original application captures and rechecks these
owners across joins. A retained original-context guard checks routes/application
during actual waiting and before/after native disposal, not only after an await.

Terminal file routes detach without removing console diagnostics. Unknown
attached file handlers, stream/disposer/lock/source/context changes and failed
writers refuse before SDK cleanup; late cached owned emits/opens cannot reopen
the sealed handler. Known handler joining occurs before SDK disposal, but the
existing broader SDK-before-private-backup order is **still unresolved**.
Inventory reports `joined_known_logging_calls` with file inventory, recovered
source coverage and final projection unverified; absent source ownership remains
`missing_unverified`. This is not recovered log namespace/permissions/durability,
arbitrary-tamper, unregistered/external logger/writer or complete-snapshot credit.
Failure diagnostics through unknown external routes are not verified source
coverage and must not be mistaken for a globally sealed logging system.

Initial uncommitted logging controls exposed an undefined stream-token variable
and an overly strict comparison that rejected legitimate added console capture
handlers. The typo was corrected; retained route comparison now covers actual
file handlers without suppressing console additions. One intermediate unknown
route test received ordinary failure diagnostics in its deliberately attached
foreign file handler; the test sets that unknown route to CRITICAL to isolate
the original pending INFO writer rather than claim suppression of global
diagnostics. Both unsupported route detection and original handle retention
remain exercised. Interim native 255/Windows 162 with 93 native-only skips are
separate from final original-disposer/failed-disposal/input controls.
Final focused scope: 24 passed/no skips; full native source/bootstrap/logging
configuration scope: 258 passed/no skips (319 warnings); Windows: 165 passed/
93 native-only skips (233 warnings). Implementation persisted at
`26db568534437c39840b230bca4fef7354cc4200`; personally inspected exact
[47705813410](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47705813410):
completed/success at that full head, 280 deployment/1214 runtime/no skips
(1/34 warnings), shell/ShellCheck/dummy-secret Compose and actual full build-only
image `sha256:542eb6fbe57b8b817419c4fc2a2caa859784285ae294b2ecffdc54c78b66b314`.
No image started. Runtime growth includes selecting four existing ordinary
logging configuration tests, not only new cases. Independent bounded logging
review remains pending. No operational action or broader migration gate
is completed by these checks.

Coupled self-review at `26db568` reproduced missing immediate IO error visibility
with `logging.raiseExceptions=False`: actual failed stream writes still marked
the source unverified, but standard `handleError` emitted no diagnostic (one
failure/one pass across the two actual-write modes). Owned logging now emits a
constant redacted stderr notice regardless of standard verbosity before retaining
the existing detailed error behavior. No record contents/private configuration
are added to that notice. Original source joining/IO failure classification is
unchanged. Final affected native and Windows scopes each pass 25/no skips
(38/37 warnings); the prior exact `47705813410` remains evidence for `26db568`,
not this follow-up. Exact committed correction CI/build/review remains pending.

Visibility follow-up persisted at `186ba77dc40e1d3ce447aaa1e7df26ca65d17fdb`.
The implementer personally inspected exact
[47706802370](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47706802370):
completed/success at that full head, 280 deployment/1215 runtime/no skips
(1/34 warnings), shell/ShellCheck/dummy-secret Compose and full build-only image
`sha256:b3099556184357977d7a8d239a908a0e54017ca4ad551c27b4b075ab4bc04f83`.
No image started. The parent independently executed both actual-stream-write
verbosity controls and five AST-extracted logging configuration methods: seven
native passes, not a complete pytest fixture/application/session execution.
That review's first CI inspection was still in progress; the completed result
above is the implementer's later inspection.

**Known logging joining is not independently accepted.** At `26db568` the parent
reproduced a real complete-call race using actual `asyncio.to_thread(handle)`,
native write/flush/fstat/close and an event holding only the return from the
original trailing fstat. `_operation` had already removed the call from its count,
so source closure closed the original descriptor and granted closure while its
real writer future still waited in the final ownership guard. Releasing that
guard then caused sticky ownership failure. The visibility correction leaves
this race unchanged. This is known native handler/helper evidence, not a whole
application/SDK/session failure independently executed by the parent.

The correction registers calls before entry guards and retains registration
through final ownership/failure classification under the original handler lock.
The count lock protects validation/admission/sealing without native IO.
Closing polls the actual admitted count without taking the handler lock while a
call remains pending. Native stream guards at owned IO boundaries remain covered
by the call registration, including valid nested rollover. Failure is recorded
before decrement; invalid negative/Boolean/string counts refuse before native
write, and restoring the count cannot erase their failure.

Four entry/exit-by-success/injected-EIO controls execute real native metadata
and, for exit, real stream write and flush. The exit gate selects the original
outer operation guard, not a nested flush guard caught by standard `emit`.
Against the actual committed `186ba77` backend loaded in an isolated test process,
all four fail the expected no-closure assertion; no workspace source was reverted.
The corrected controls retain the original live FD and withheld closure until
the real call finishes; success then closes with EBADF, while injected guard
failure preserves the original FD/history and remains sticky after restoration.
The test joins the original retained caller during cleanup, including failure,
rather than leave an unobserved exception to leak diagnostics into later tests.

An initial expanded run had one native assertion failure because its exit gate
selected nested flush rather than final call classification. That gate was
corrected. An intermediate portable full run failed waiting for the exit event;
its four-case rerun passed but exposed an unobserved retained-caller exception.
Cleanup now observes the original caller. These diagnostics are distinct from
the final native source/bootstrap/logging configuration scope: 266 passed/
no skips (319 warnings); Windows: 173 passed/93 native-only skips (233 warnings).
These full scopes include existing installed-SDK/application controls; the seven
new guard/count cases are handler/helper controls, not a new whole-session
reproduction. Exact committed correction CI and independent re-review remain
pending. Recovered logging provenance/inventory/latest projection, complete
external writer/reader/sidecar/tree-to-snapshot coverage, private backup before
SDK closure, bot/Gateway backup/receipts/controller, CAD/replay and every
main/resource/private/source/broker/host/session/arming gate remain unfinished.
No operational action.

Complete-call correction persisted at
`aa10cb5acff400a9f7e4634857f10d63e8e618ed`. The implementer personally inspected
exact [47708437764](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47708437764):
completed/success at that full head, 280 deployment/1222 runtime/no skips
(1/34 warnings), shell/ShellCheck/dummy-secret Compose and full build-only image
`sha256:b9bbaafa4882c281ec168005c71948c0288638ac0981979d2a0a3a93229b5101`.
No image started. Runtime growth is the seven new guard/count cases; the prior
visibility/default/shared-engine scopes remain separate. Independent logging
re-review is pending; exact CI does not itself grant stage acceptance, recovered
source/snapshot/backup proof or any operational gate.

The parent now independently accepts the bounded known-logging call/native-
handle/route/disposer/original application-ownership correction at `aa10cb5`,
including `186ba77` visibility. It independently executes all four exact guard
controls against committed `186ba77` (four expected refusal assertions fail),
then those four plus three invalid-count controls and the actual rotation/
console/native closure/late-call positive on `aa10cb5` (eight native passes).
Actual AST-loaded fixture/test/helper bodies are not whole-module decorator
dispatch or a new independent application/SDK/session failure. Original
callers/threads/FDs/routes/history are cleaned. The parent personally inspects
both exact `47708437764` and `47706802370`, and verifies canonical-only `396d3a4`.
Acceptance excludes recovered logging namespace/permissions/durability/
provenance/inventory/latest projection, unknown external handlers/readers/
writers, complete source/sidecar/tree/snapshot, signing/tamper, backup-before-SDK/
private bot+Gateway backup/receipts/controller, CAD/replay and operational gates.

The next bounded source extension carries known indicator recovery into actual
initialization. Successful native recovery verification retains directory
identities alongside file signatures. The indicator binding reuses the already
verified risk file's local-parent/data-root descriptor lineage without reading
risk policy into shared calculations. It validates original directory membership
and known file readbacks before returning metadata; unsupported/nested/unadopted
history is preserved and refused. Source construction duplicates that original
local-parent descriptor, retains the expected indicator-directory identity and
borrows the runtime root/parent lifetime. A verified absence permits exclusive
relative directory creation and original-parent fsync; an intervening directory
or failed flush cannot be adopted on retry.

Known recovered indicator files consume their verified signature on first load
or first save. Different/identical-byte replacements, missing known files and
unadopted existing keys refuse before read/overwrite and remain sticky after
repair. Missing new keys may seed; ordinary shared/default behavior is unchanged.
Native parent guards remain registered through entry/exit classification,
including actual-fstat self-joining refusal before native handle disposal.
The actual application freezes the original recovery object and initialized-key
owner; substitution/restoration refuses before installed-SDK disposal.
These are initial-file/parent/call ownership boundaries, not all subsequent
external file mutations, pickle trust/signing, latest projection, complete file/
source inventory or snapshot/backup acceptance.

Eight first-IO controls fail when the actual `396d3a4` load/save method bodies are
substituted into the new recovery constructor/owner implementation in an isolated
native process. This intentionally isolates the previous first-IO behavior;
it is **not** an executed whole original-head/application baseline. No workspace
source is reverted. The complete new native source/bootstrap/logging/shared-
indicator scope passes 303/no skips (323 warnings); Windows passes 186/
117 native-only skips (233 warnings). Existing 13 shared-engine/default/backend
cases are included, not all new cases. The stage adds 24 native cases covering
first read/write, root/dup/borrowed lifetime, directory creation/flush,
entry/exit self-joining, actual recovery metadata factory and two installed-SDK
owner controls. The final two directory-failure controls are in the complete
scope, beyond the prior 45-case focused run. Production UID1000 is asserted before
test-process UID substitution; the portable initialization fixture is metadata/
mock semantics, not native persistence commissioning.
Exact [CI47711018443](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47711018443)
completed successfully at full revision
`007078def4f24c4154936d67f0ea57d6171ea814`: 280 deployment checks/
1 warning and 1246 runtime checks/34 warnings, no skips. Shell syntax,
ShellCheck, dummy-secret Compose validation and the full build-only image passed:
`sha256:6629fcdd1f6c7d28dc6bea83068e2e416fad8ecfbc7cb2848f389cc8f1c4665f`.
The image was not started. The coordinator subsequently accepted this bounded
stage and verified canonical-only `bf6ceabeb24aade92091cc21b7574d065c1b01d9`.
It independently executed all 16 native backend cases and all eight prior-method
refusal failures, using exact committed helper/test bodies and the actual shared
state declaration, not whole-module bootstrap/SDK/scientific imports or decorator
dispatch. Six factory/two SDK owner controls and the production-UID initializer
remain read/exact-CI evidence. CI and this acceptance do not establish complete
source, private backup or operational acceptance.
Complete source/inventory/snapshot, private backup before SDK, receipts/controller,
CAD/replay and all main/resource/private/source/broker/host/session/arming gates
remain unfinished. No operational action.

The next bounded extension retains the actual native read/write file signatures
and known bytes through the durable helpers; the existing bytes/digest APIs remain
unchanged. A single original read-only executor is registered before sealing and
joined before indicator handle disposal. It reads through the original directory
descriptors, matches known files against recovered or owned-IO evidence, rechecks
earlier candidates/membership and retains immutable metadata from that actual
joined task. It does not unpickle unknown history or grant state-write authority.
Known files are `local_only`; unknown files/directories/FIFOs remain
`unsupported_unverified` rather than publication or completeness evidence.
Unbound sources remain explicitly unverified.

Timeout/caller cancellation retains the original worker and original join,
without early descriptor closure. Source/application/record-owner checks continue
while joining and before disposal; substitution, genuine readback failure or
unregistered executor use remains sticky after restoration. Actual installed-SDK/
application controls gate the return from real native reads: original metadata
joins before SDK disposal; original-runtime/record-map changes refuse first.
Returned inventory dictionaries cannot mutate the retained tuple metadata.

Fourteen new native cases cover those boundaries, including equal/different-byte
replacement, missing/observably mutated owned files, earlier-candidate mutation
after a later real read, unknown FIFO preservation, interrupted joining, denied
writer/unregistered-worker authority and original SDK/application ownership.
The earlier-candidate control explicitly changes native mtime after a real write;
this is observable metadata/readback evidence, not arbitrary-tamper detection.
An initial missing renamed-helper test hook and metadata-observability assertion
were corrected; a later native run's one error-message compatibility assertion
was corrected without weakening sticky refusal. Final native source/bootstrap/
logging/shared-indicator plus 33 existing durable-helper checks pass 350/no skips
(331 warnings); Windows source scope passes 186/131 native-only skips
(233 warnings). These are separate scopes; existing cases are not all new tests.
Exact [CI47713241203](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47713241203)
completed successfully at full revision
`95de428699b847afbee0ec1e9930b4c7e0dcca16`: 280 deployment checks/
1 warning and 1260 runtime checks/34 warnings, no skips. Shell syntax,
ShellCheck, dummy-secret Compose validation and the full build-only image passed:
`sha256:34446ae63472c4124f73cf6c2a89a48b3c54944874cdd3623ed7c3f9581bb80f`.
No image was started. Independent bounded inventory review remains pending.
That review was explicitly held after a coupled known-IO continuity diagnostic.
On the actual committed `95de428` implementation, eight new native load/save
controls fail the expected refusal: after an owned save, equal/different valid
pickle replacements, missing known history and observable same-inode mutation
can refresh load evidence or be overwritten by save before inventory runs.
These are actual committed backend/fixture calls with only new test parameters;
not a hybrid constructor or whole original-head/application execution.
The coordinator independently reproduced all eight failures on the actual
committed source. Seven subsequently complete actual close/assertion and
native-bound `local_only` inventory with refreshed/normalized evidence; only
the missing-load case returns `None` and later inventory refuses. This confirms
false record-chain credit, not only missing early error. Its independent
10 original native inventory and 33 actual durable-helper passes are separate
from those eight intentional failures and the read/exact-CI application cases.

The correction validates recovered sources' prior known signature/hash before
every later read/decode or save/overwrite, not only the initial call or final
inventory. It retains original known evidence across refusal, distinguishes
new absent keys from missing known history and leaves constructor-only unbound
defaults unchanged. All eight native controls now pass with original/foreign
history and sticky restoration intact. Final native source/bootstrap/logging/
shared-indicator plus 33 existing durable helpers passes 358/no skips
(331 warnings); Windows passes 186/139 native-only skips (233 warnings).
There are eight new pre-IO controls beyond the original 14 inventory cases,
not 358 new tests. Corrected exact
[CI47714468892](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47714468892)
completed successfully at full revision
`067c25e2b86c5cbc3ffb6e04491a72345c8f0069`: 280 deployment checks/
1 warning and 1268 runtime checks/34 warnings, no skips. Shell syntax,
ShellCheck, dummy-secret Compose and the full build-only image passed:
`sha256:5491e8d4e523766eceb6e8ae61ade158f86057e305817d90ca40049879502c8e`.
No image was started. The coordinator accepted the bounded correction at
`067c25e2b86c5cbc3ffb6e04491a72345c8f0069`, including the `95de428`
prerequisites, and verified canonical-only `223ccdacc6991612efed7a10f150a6f9a9476f66`.
It independently repeated all eight actual committed `95de428` failures with
unmodified constructor/source and byte-identical work/durable/shared prerequisites.
It independently passed 67 exact native cases on the correction: 34 source cases
(18 inventory/continuity plus 16 prior initial-recovery cases) and 33 durable
helpers. Those runs used actual selected fixtures/functions/parameters and the
original qualified shared state declaration, not whole-module bootstrap/SDK
imports or decorator dispatch. Four actual SDK/application cases remain
read/exact-CI evidence. Independent helper execution, child native/Windows scopes
and exact CI remain distinct; the earlier green CI did not cover the correction.
This is within-join known indicator-file inventory, not subsequent snapshot-time
immutability, latest projection, complete external reader/writer/source/sidecar
coverage or a consistent snapshot producer. Recovered logging/cache/deployment/
Gateway inventory, private bot/Gateway backup before SDK, receipts/controller,
CAD/replay and every operational gate remain unfinished. No operational action.

The next logging-parent diagnostic remains outside the reviewed indicator
revision. Against the actual committed logging/source/work implementation,
interpose only the original filename's real native open: temporarily rename the
original parent aside, open an identical-byte foreign parent's candidate, then
restore both trees. Construction remembers that foreign descriptor; a real
handler write reaches the foreign tree while original history remains intact.
Actual source close/assertion then succeeds without sticky failure and closes
that descriptor with native EBADF. The original-parent positive writes its
correct named file and joins normally. Both controls use synthetic native files,
actual open/write/flush/close and original routes; temporary trees/handles/routes
were cleaned. This is a constructor/namespace ownership gap, not an executed
whole bootstrap/application/SDK failure or arbitrary-tamper certification.
At that diagnostic revision logging used pathname directory creation/open/rotation.
Recovered namespace/permissions/durability/inventory remained unverified; the
bounded correction below does not establish recovered provenance. No broker/source/
host/resource/private action.

The logging-parent correction owns the constructor's original POSIX parent
descriptor, native identity/UID and original `ExitStack` disposer. Original parent
guards precede append/exclusive file creation, and opening/remove/rename/standard
rotation use the retained parent descriptor. Original named/open candidate checks
refuse wrong-kind, foreign inode, hardlink, UID or writable-by-others candidates;
validation and injected wrapper failures dispose the acquired native descriptors.
Restored temporary pathname swaps around actual native open/rename affect only
the original anchored tree, not the foreign history. Persistent parent swaps
refuse before writing; restoration cannot earn closure.

Application stop captures original directory/disposer references and checks them
while joining and before disposal. Actual pending-writer ownership changes refuse
before SDK closure; original stream/parent FDs remain usable until intended cleanup.
A positive join closes both with native EBADF. Original parent-disposal failure
retains failure even after retry/restoration. Private rotation helpers refuse
unregistered/disposed calls before native mutation. The accepted count-lock
admission/sealing boundary remains structural, without native IO; complete
entry/body/final-guard registration and original async joining are preserved.
Windows retains its existing pathname handler implementation.

Thirteen added cases cover five native acquisition/validation/wrapper boundaries,
two restored-parent open/rename positives, persistent-parent refusal, original
disposer substitution/disposal failure, two actual SDK owner substitutions and
one during-join disposer substitution with a real pending thread writer.
The first focused native run was 2 failed/34 passed/1 teardown error: a too-narrow
sticky-refusal message assertion and test cleanup accidentally closing the
restored original parent disposer. Cleanup now retains/closes only the actual
replacement disposer; no refusal or native closure assertion was weakened.
Final focused native logging checks pass 44/no skips (42 warnings); Windows
passes 34/10 native-only skips (41 warnings). Full native source/bootstrap/
logging/shared-indicator plus 33 existing durable helpers passes 371/no skips
(337 warnings); Windows source scope passes 189/149 native-only skips
(239 warnings). These are 13 added cases, not 371 new tests. Earlier initial
31-native and 33-Windows/10-skips checks remain separate diagnostic scopes.
Exact [CI47716621738](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47716621738)
completed successfully at full revision
`73aacb0ce29ba4b42c1f8befba99091ba6f19039`: 280 deployment checks/
1 warning and 1281 runtime checks/34 warnings, no skips. Shell syntax,
ShellCheck, dummy-secret Compose and the full build-only image passed:
`sha256:80adba90a5082d3bad64870be8673defbe163f494b9155050023eb1a17eda1a5`.
No image was started. The coordinator accepted the bounded constructor-parent
stage at `73aacb0ce29ba4b42c1f8befba99091ba6f19039` and verified
canonical-only `880718f4f3825c993c66ced1998f36782d8245ff`. It independently
reproduced the prior `223ccd` constructor-parent foreign-write/known-closure
diagnostic and original-parent positive with actual native IO. It independently
passed 20 exact native cases: all 10 new helper cases and 10 existing rotation/
console, timeout/cancel, entry/exit success/EIO and invalid-count controls,
using actual fixture/request/parameter dispatch, not whole-module SDK/bootstrap.
Its initial runner double-fixture mkdir setup error was corrected with one
activation; the final 20 passes are not a product failure. Three new actual SDK
owner/disposer cases remain read/exact-CI evidence. Child native/Windows/focused
scopes, independent native execution and personally inspected exact CI remain
distinct. This acceptance does not include the recovered-logging work below.

This stage binds a constructor-owned parent only. Existing logging configuration
still creates directories by pathname before selected construction; no original
recovered log-root lineage, complete file inventory/projection, fsync durability
or authenticated provenance is claimed. Native wrapper-failure controls do not
certify arbitrary substituted wrappers or concurrent external mutation.
Unknown external handlers/readers/writers, complete source/sidecar/tree-to-snapshot,
consistent private bot/Gateway backup before SDK, receipts/controller, CAD/replay
and all operational gates remain unfinished. No image, resource, private/source/
broker/host/session or arming action.

The separate next-stage recovered-log diagnostic remains outside that revision's
implementation and acceptance. Execute actual `AzureSessionRuntime.prepare`
against the synthetic verified-recovery fixture, then call the actual selected
logging factory as the current CLI does, without passing recovery authority.
An intact positive and four changed candidates were exercised: foreign recovered
root, foreign production subdirectory, and equal/different-byte active-file
replacement after preparation. Every changed case writes to the new candidate
and completes actual known-source close/assertion without sticky failure; the
original prepared descriptor/history remains intact. The source still labels
recovered provenance/inventory unverified; this is missing recovered-root/file
binding, not newly granted verified-recovery inventory or a whole CLI/SDK failure.
Native 5-case diagnostic passes after correcting a missing imported test fixture
(initially two setup errors, no diagnostic execution). Actual source/parent/
borrowed-root FDs, routes and temporary native histories were cleaned.
This is reported preparation/factory evidence, not independent review or a
recovered-logging implementation. No operational action.

The current batch extends only original recovered logging root/parent/first-file
authority and selected CLI/factory/application integration. `bind_logging()`
retains the original verified log-root descriptor, initial directory identity
and immutable known-file signatures. It rechecks immediate namespace membership
and original known-file native readback rather than adopting a new candidate.
Root-level development logs and one direct environment directory are supported;
other directories are explicitly refused. Before configuring file routes the CLI
obtains that binding; binding failure closes bootstrap work without calling the
logging factory or orchestrator.

The factory delegates namespace construction to the selected handler. No
pre-factory pathname mkdir occurs for bound logging; legacy/unbound creation and
standard JSON/console/rotation defaults are preserved. The constructor opens or
duplicates through the borrowed original root, owns its directory handle and
checks initial active-file signature before append. Missing known history,
equal/different replacements or an unadopted file refuse without writing.
An absent active log may exclusively seed. A genuinely absent environment
directory may exclusively initialize under the original root with mode0700 and
parent fsync; existing unadopted directories cannot be normalized or retried as
fresh history. Owned FDs close on refusal or positive joining, while the original
borrowed recovery root remains usable.

Application shutdown freezes the original recovery binding. Two actual SDK
controls use a normally constructed native bound handler and refuse replaced
recovery ownership before disposal, including during a real pending writer.
Windows retains separate unbound owner controls, not native recovery evidence.
Production binding construction asserts UID1000 before substituting only the
native test-process UID in fixtures; this is not commissioning or a UID waiver.
Existing logging-state restoration is shared with the native factory tests so
configuration/route changes do not leak into other tests.

Twenty added cases cover 10 actual preparation/factory initial-root/directory/
file/namespace boundaries, four constructor first-file refusals, three original
borrowed-root acquisition/FD-lifetime controls, two application recovery-owner
controls and one CLI pre-factory refusal. Native focused logging/CLI passes
72/no skips (46 warnings). Final full native source/bootstrap/logging/shared-
indicator plus 33 existing durable helpers passes 391/no skips (341 warnings);
Windows source scope passes 192/166 native-only skips (243 warnings).
These are 20 added cases, not 391 new tests. Exact
[CI47718445978](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47718445978)
completed successfully at full revision
`57bc810c9404f7ba5dfb8dc909319f28a0813faf`: 280 deployment checks/
1 warning and 1301 runtime checks/34 warnings, no skips. Shell syntax,
ShellCheck, dummy-secret Compose and the full build-only image passed:
`sha256:299e8ce6ce2752cc2b4c8aac815781f820dabaaf38a188c6be88f9854ff5e221`.
No image was started. A client watch socket failed; direct REST run/job state
and the actual full log confirmed this success without rerunning the workflow.
The coordinator subsequently accepted source `57bc810c9404f7ba5dfb8dc909319f28a0813faf`
and canonical handoff `0e1f5898ef22a9e0112283670628430845a03a66` after the
requested one proportionate integrated review. Complete current-task runtime,
binding, handler, factory, CLI, application-owner and all 20 added-case diffs
were read, and exact CI was personally inspected. Six ordinary native smoke
controls passed through the actual committed consumer/factory: retained active
log, new active log, new directory, identical replacement refusal, missing-known
history refusal and unchanged legacy defaults. This used a temporary process-
UID binding, not independent whole prepare/CLI/SDK/production-UID execution.
Existing complete application evidence remains read/exact-CI evidence. This
closes only B3 initial recovered-log integration; previous bounded acceptances
and their explicit limits remain unchanged.

This is initial recovered log binding, not subsequent external-file record
continuity, complete logging inventory/latest projection, fsync log durability,
signed/arbitrary-tamper provenance or complete tree/snapshot coverage. Complete
cache/deployment/Gateway/external source coverage, consistent private bot/Gateway
backup before SDK, receipt/controller integration, CAD/replay and all operational
gates remain unfinished. At this batch's committed handoff implementation/audits
stopped for one integrated coordinator review and the frozen finite launch-
blocker list. After acceptance the coordinator selected the integrated B3
completion batch below. This changes workflow only, not safety or main/resource/
private/source/broker/host/session/arming permissions.

### Historical B3 backup-ordering blocker at 6a1063b (2026-12-06)

**Historical, explicitly superseded by approved v1.1 above:** at this checkpoint
the batch was implementation-blocked and the accepted source remained
`57bc810c9404f7ba5dfb8dc909319f28a0813faf`; the following is a bounded read-only
integration trace, not a new runtime implementation, fault-test campaign,
private Gateway inspection or operational observation.

The configured Compose Gateway persists `state/tws_settings` at
`/home/ibgateway/tws_settings`, while the actual Azure recovery roots currently
cover only bot data, bot logs and deployment state. `VerifiedRecoverySets.commit`
checks/uploads a caller-supplied consistent snapshot; it does not produce one.
The actual adapter persists execution/commission callbacks while connected.
`close_owner()` seals and joins its producers, then observes SDK transport
closure. The orchestrator currently closes that SDK before risk-state closure,
final publication and registered store closure. Neither inserting a backup
await into this order nor hashing/copying the live Gateway tree establishes
the required restorable bot/Gateway-inclusive backup before final SDK teardown.

The public [IBC command dispatcher](https://github.com/IbcAlpha/IBC/blob/master/src/ibcalpha/ibc/CommandDispatcher.java)
was inspected at file blob `9e78e5bbc298e28c99404dcaabaa0db027c00308`.
It provides no SAVE/completed-checkpoint command; STOP exits the Gateway and
PAUSE takes a restart/logout path, not a filesystem freeze. The public
[settings saver](https://github.com/IbcAlpha/IBC/blob/master/src/ibcalpha/ibc/TwsSettingsSaver.java),
blob `16abdd46ec10e2c5a2555d385ac0b73fd53fa53e`, schedules a menu action without
acknowledged completion, durability or writer quiescence. This is current public
IBC source evidence, not verification of the pinned image or proof that no
other supported checkpoint mechanism exists. Docker pause alone would not
prove that Java buffers and multi-file settings form a completed checkpoint.

**Launch impact and smallest decision:** retain the existing B3 requirement
until either a supported completed Gateway checkpoint/known-writer quiescence
mechanism is established, or the user explicitly amends the full-set ordering.
The recommended practical amendment is a verified pre-stop bot recovery
checkpoint, fresh flat/settled reconciliation and actual joined/drained
bot-before-Gateway stop, followed by a complete stopped-writer bot/Gateway
recovery set verified and uploaded
**before any success receipt or deallocation**. Failed backup/stop still
preserves disks and history, alerts, leaves the VM allocated and never permits
automatic resumption; a failed stop does not establish that either or both
services stopped. This recommendation is not an approved policy, an
available command or permission to stop either process.

The integrated batch has not implemented fixed complete inventory, snapshot
production, stop receipts or their consumer. Required histories, Supabase
identities/outbox/dead letters, credential exclusions, existing CAD commissioning/
full replay and B1/B2/B4/B5/B6 gates remain mandatory. No logs/source gaps are
silently deferred or relabeled verified. The coordinator is routing this
specific B3 amendment to the user; hold runtime/ordering changes and do not
repeat the question. The original requirement remains until explicit user
amendment. No additional ownership stage, main promotion, resource/private/
source/broker/host/session/arming action or new image followed.

### Integrated B3 stopped-writer implementation (2026-12-06)

**Committed offline handoff; subsequent bounded acceptance is recorded below.**
Runtime/test/runbook source is
`28325a250c1cd6122339bf10534a159460c77f05` (parent historical blocker
`6a1063b6f4d1dc857924f455e4a888eec1661b05`).
The approved amendment is implemented as one configured-inventory/stop/backup
batch using the existing runtime, original SDK/source owners, publisher and
private recovery helpers. `shutdown_snapshot.py` captures all configured bot
data/file logs/deployment history and classified Gateway settings. All seven
required databases, including the immutable daily fence, use complete integrity
checks and SQLite online backup to consolidate committed WAL; ordinary files
have local checksum readback. Unknown databases, unsafe paths, missing histories
or unclassified Gateway files refuse without repair/deletion.

Prepared runtime cleanup creates a separately named provisional `checkpoints/`
set before final SDK closure; final `sets/` adoption/pruning never credits it.
Original fresh all-account/all-client flat/settled/journal/generation checks
remain immediately before disconnect. Actual source/risk/publisher/store joining
then records the identity-bound application chain. Failed/unidentified
publication, dead letters or unverified versions refuse success; durable
pending/failed outbox evidence remains replayable, not labelled delivered.
Constructor-only runtime cleanup earns no application record.

Reviewed `deploy.sh azure-stop` checks the pinned prepared containers/boot/mount/
owner, requests bot SIGINT without forced kill, verifies its exit and original
chain/checkpoint, stops Gateway only afterward and verifies both stopped.
It holds the runtime lock through the final tree/SQLite capture, both bounded
stopped Docker log captures, upload and complete readback. Required deployment
history must already resolve into the verified disk. Deadline checks also run
through hashing/upload/readback progress; the application deadline begins at
the first stop request and receipt expiry cannot extend the host deadline.

The success Blob also requires a durable local committed barrier. Any failed
stop/publication/readback records `deployment/azure-stop-failed.json`, which
blocks automatic startup and later receipt confirmation. A potentially uploaded
receipt whose readback failed is **not usable**: B4's claim requires the fresh
read-only `deploy.sh azure-stop-check` original guest/backup/no-failure barrier.
Claims are immutable in `control`, held under the owner lease, with renewed
owner/expiry/guest checks. They request no ARM action and cannot bypass later
controller/ambiguous-result reconciliation.

Gateway classification/cold-login restoration is a trusted **root-reviewed
operator commissioning attestation**, not filename-based content certification.
The host requires exact non-secret files, pinned image and the digest of the
commissioned restore evidence described in the host README. No credential file
is archived; unknown/credential-bearing files or unproven restore remain
unsupported and block the path. No private Gateway evidence was inspected or
commissioned here. Existing private/bootstrap/restore approvals remain required.
Before upload, known active approved credential bytes are refused in bot/Gateway/
database/files/container logs, including chunk boundaries. Complete version-
pinned Key Vault retrieval supplies the host exclusions without stale files or
printing values. This is not universal encoded/opaque-secret certification.

Personally inspected exact
[Deploy Guardrails47737004660](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47737004660)
completed/success at the full source revision, both jobs and every step:
**325 deployment checks / 1304 runtime checks / no skips**, with1/34 warnings.
Bash syntax, ShellCheck and dummy Compose config passed; the complete build-only
image is `sha256:c165b9325913519b7dadf2eb5435f76736a0a9b2adf6412ef020cb6b4535edf5`.
No image was started. Guardrails actually installed Blob12.30.3.

Local scopes remain separate: final focused native **74 passed**, including45
host/snapshot/claim controls,26 recovery controls and3 integrated original SDK
checkpoint/closure controls; the earlier wider native run was271 passes/1 failure
(one unchanged transport fixture fails on cached Blob12.31.1's extra `.response`
access).
That cache run is not retroactively green. Before the final added mount case,
Windows deployment was201 passes/123 native-only skips; CLI signal controls4
passed. Bash syntax passed locally; local ShellCheck was unavailable and is
credited only to actual exact CI. New host controls use real temporary SQLite/
files plus synthetic Docker/cloud boundaries; the new integrated SDK controls
retain actual original transport/owners but synthetic broker replies and a
prepared-test binding, not whole private preparation or a live session.
Earlier import/fixture failures were corrected without weakening database/risk
requirements; historical accepted57bc810 evidence remains distinct.

At that handoff the **B3/B4 code boundary**, not deployment, was ready for the
single integrated review, with no next implementation/audit stage started.
B4's runnable controller, ARM reconciliation, successful stop-command result,
pause and independent failure/heartbeat alerts remained pending; redacted host
output did not prove delivered alerts. B5 raw scanner/security/cost/preflight/
what-if/commissioning and B1/B2/B6 including CAD commissioning/full replay
remained open; the subsequent bounded review/gate is recorded next.

### Integrated B3 acceptance and finite B4 scope gate (2026-12-06)

The coordinator accepted bounded **offline B3 v1.1** at
`28325a250c1cd6122339bf10534a159460c77f05` after the one complete17-file
net-task/caller review, finding no new B3 blocker or ownership campaign.
Canonical-only `655f5426e7139b46a7bcb2cc2b8f06ae157cb7b4` preserves the exact
source CI above. The coordinator independently inspected that run/jobs/steps/
logs and reran all45 committed host/snapshot/receipt plus26 recovery controls
on native WSL: **71 passes/no skips**. Its initial path/package/cwd/import
collection failures were runner setup, corrected without source/test changes.
The3 new actual-SDK controls were read/exact-CI-supported, not independently
rerun there. This does not commission production UID/private Gateway/live SDK
or waive B3's recorded operational/caller gates, CAD/replay or any permission.

The next authorized code scope is **one frozen B4 controller/daily-host batch**:
same calendar/DST/full-day policy, ownership/receipt lease and claim, successful
completed stop command, lost-response/ARM reconciliation, pause/no automatic
resume and independent heartbeat/failure alerts. Daily restore must adopt the
exact bot/Gateway set and preserve/reconcile receipt/control/deploy history
written after its final manifest; a changed disk cannot pretend it already
matches that earlier snapshot. No next native-provenance/refactor campaign.

Before runtime/role edits, read-only source/documentation review found a
**B4/B5 permission-contract gate**. `infra/modules/paper.bicep` defines the
controller role at298-318 and assigns it only to the VM at319-327. Its actions
are VM read, instance-view read, start, Action Run Command and deallocate.
[Action Run Command REST](https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/run-command)
documents202 Accepted with a polling `Location` under subscription/
`providers/Microsoft.Compute/locations/.../operations/...`, outside that VM.
[ARM asynchronous tracking](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/async-operations#permission-for-tracking-async-status)
explicitly requires sufficient resource-group-level permission for tracking,
not merely resource-only permission to start an operation.

This is a documented scope mismatch, **not a reproduced managed-identity403**.
The current REST page rendered API2026-04-01 even when requested2024-11-01;
pinned-version/actual least-privilege compatibility remains unverified. No
live permission probe, resource or role change occurred. A202, power state,
receipt Blob or guest-state assertion cannot replace the required successful
completed stop-command result. No controller completion was fabricated.

The coordinator subsequently independently confirmed the VM-only assignment
and both documentation statements. Its read-only
`az provider operation show --namespace Microsoft.Compute` identified the
registered **`Microsoft.Compute/locations/operations/read`** action
(`isDataAction=false`), and Managed `runCommands/read/write` alternatives.
This is the coordinator's provider-operation evidence, not a new local/live
permission test or a granted role.

At `96f5894bc196925785f18113c5cb94366d491f58`, the coordinator was routing **one user decision**: add only that async-status
read action separately at the dedicated resource group, retaining all execute/
start/deallocate rights at the single VM. This is a proposed code/IaC amendment,
not approval or a live assignment. Effective least-privilege endpoint/scope
validation remains commissioning-gated; no automatic escalation, blanket
Contributor or resource/role change is permitted. Controller/affected RBAC
implementation is held pending that answer, without a duplicate question,
another audit or replacing newer canonical evidence.
No new audit stage, main promotion, resource/private/source/broker/host/session/
arming action or started image occurred. That pending code/IaC decision is
superseded by the explicit user approval recorded below; its no-live-probe
and minimum-scope commissioning limitations remain.

### Integrated B4 candidate and narrow user approval (2026-12-06)

The user selected the sole form decision: add **only**
`Microsoft.Compute/locations/operations/read` separately at the dedicated
Strategy Lab resource group in code/IaC. VM read/instance-view/start/Action
Run Command/deallocate remain assigned only at the selected VM. No blanket
Reader/Contributor, subscription grant, additional action, Managed Run Command
switch or live assignment is approved. The template/approved-plan supplemental
role records implement this exception. Actual Automation MI access to the
selected Compute `2024-11-01` endpoint at this minimum scope remains a
commissioning gate; insufficient access fails without escalation.

The single B4 batch adds `azure_controller.py`, `azure_resume.py` and the
reviewed `deploy.sh azure-resume`/`azure-session-check` paths, reusing B3's
runtime, calendar, owner, snapshot and receipt contracts. It leases dispatch
state, persists immutable mutation intent, never retries POST, skips early
closes, checks DST-aware boot windows and distinguishes initialization from
entry/broker readiness. Future-admission/cost pause is not permission for
unsafe shutdown. Stop output must be successfully completed; a receipt Blob,
202 or power state cannot replace it. Owner lease keepalive covers slow guest
confirmation without recursion; after sole deallocation transmission it tracks
ownership without another guest command. Status-only completion requires the
actual result at the pinned Location. Unknown/lost mutations remain sticky,
with read-only power observation but no automatic adoption, replay or resume.

Daily preparation verifies mount, images, approved credentials, owner/grant
and the original deadline. It stages/readbacks the exact adopted seven-database
bot/Gateway/log set, refuses current-day fence replay, and archives all original
configured roots including receipt/control/deploy history written after the
final manifest. It never merges late writes into that manifest's hash claims.
Scheduled restore reconciles the prior local receipt with the adopted set.
Gateway starts before bot, without pull/build, with repeated owner/window/
deadline checks and a sticky attempt marker. Partial failure preserves original,
staged and archived histories. The root-reviewed wrapper publishes the
read-only actual-boot binding; UID-1000 children perform recovery/start.

Local integrated validation: **113 native Linux lifecycle controls/no skips**
with one existing pytest-asyncio warning, including all45 accepted B3 host
and26 recovery controls plus42 new B4 controller/restore/start/streamed-storage
cases. **100 Windows controller/Git/input controls** pass separately. These
are controlled Azure/guest boundaries, real temporary SQLite/files and actual
source functions, not production UID/private Gateway/live Automation/Supabase
or a complete deployed application/session. Scheduled receipt checks use the
actual process UID in the fixture; no UID-1000 commissioning is inferred.
Initial Windows native-directory-fsync fixture errors, two misplaced fixture
assertions and WSL's inability to read Windows worktree Git metadata were
runner/fixture issues corrected with native lifecycle and Windows Git scopes.
The initially nested Bicep role declaration was fixed; final `az bicep build`
and shell syntax pass. No dependency was installed or image/container started.

Actual Checkov3.4.14 output is source **49 passed/0 failed/6 resource-local
skips**, raw ARM **45 passed/6 failed/0 skips**, zero parsing errors and29 ARM
resources. Raw failures remain exactly `CKV_AZURE_93`, `50`, `35`, `59`, `43`,
`206` on the documented disk/VM/storage resources. The source suppressions
do not waive them; no severity is invented and **B5 security gate remains
unpassed**. The independent Monitor query recognizes redacted `SL_FAILURE`
alongside missing heartbeat/failed jobs, but actual table/schema, delivery and
heartbeat-only commissioning remain pending.

Committed source is **`b1f6a80b1625c4ee8e96b456ba796644855ecb14`**,
parent `96f5894bc196925785f18113c5cb94366d491f58`, an18-file integrated
batch (2,031 additions/43 removals). Personally inspected the exact
[Deploy Guardrails run47744353754](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47744353754),
full head SHA, both jobs and every step: **367 deployment/1,304 runtime
checks, no skips**, with1/34 warnings. Shell syntax, ShellCheck and actual
dummy Compose config pass. Guardrails actually installed Blob **12.30.3**;
the quieter runtime dependency installation is not a separately observed
version claim. The full build-only image is
`sha256:74c20e7612e06761b03dbc13a173de2a6f35881613250c3ae6f41f6cb23a7c65`.
No image/container was started. Session artifacts retain exact logs, step
metadata, scanner outputs and compiled Bicep. Final local source113 native
controls still pass after restricted streaming creation and durable archive/
directory flushes; Windows100 is complementary and overlaps controller cases.

The committed batch now awaits only the coordinator's one integrated review;
the evidence update is canonical/projects-only, not a new audit/code stage.
It is not main promotion, resource creation, role
assignment, private import/source stop, login, deployment or unattended arming.
Actual Automation source/dependencies/policy packaging, root/sudoers setup,
minimum-scope endpoint, private Gateway/backup/CAD/full replay, honest refreshed
cost/preflight/additive what-if and three complete eligible sessions retain
their existing B1-B6 gates. Stop at this batch's committed handoff; no new
fine-grained ownership audit or implementation stage is selected.

Existing bot notifications
cover intraday failures, but do not replace cloud-controller monitoring.
Alert on unknown shutdown, backup failure and still-allocated state.
Email is the initial independent channel; no SMS or public webhook secret is
required. A runbook notifying its own failure is useful but not independent.
Any ingestion cap/retention choice must not silently disable this safety signal.

| Stage | Exit evidence |
| --- | --- |
| Design review | Final policy/terms/budget accepted; quota/capacity left explicitly unverified until authorized preflight |
| Offline lifecycle work | Resume, admission fence, fresh shutdown receipt and fault tests; full-day-only calendar handling; no broker/VM actions |
| IaC/controller preparation | Approved design; Bicep under `infra/`, schema/security validation and additive what-if; real price/quota/network checks with permission |
| Cold Azure preparation | Separately approved resource creation; build/cache reviewed main images, verify mount/boot/restore/monitoring without paper login |
| Exclusive-host cutover | Fresh source/account checks; separately approve Oracle `stop`, consistent private transfer and Azure start; verify Oracle stopped before login |
| Manual daily shakedown | Three complete five-symbol sessions including daily cold login, EOD, cooldown, durable backup and safe stop/deallocation |
| Scheduled-operation arming | Explicit operator approval for the exact lifecycle policy; test controller-only dry runs, then observe scheduled starts/stops |

Oracle remains intact. If Azure fails before login, keep it unarmed; do not
automatically revive Oracle. Failback requires fresh broker reconciliation,
exclusive ownership and private transfer of the **newest** Azure state after
verified Azure stop. Never roll back to the old Oracle journal after new fills.
Routine deployment still reaches the host only through reviewed `main` and
the [deployment skill](../../../.claude/skills/deploy-trading-bot/SKILL.md).
Daily operation must not pull/build changing images; updates are separate
approved maintenance outside protected hours.

Tests must cover DST transitions, holidays/early-close skip, missing calendar,
duplicate/overlapping jobs, lease loss, missed/late boot, absent data mount,
wrong account/client/revision, failed E0, disconnects, positions/partial fills/
PendingCancel, late callbacks after fencing, journal/report/outbox/backup
failure, stale/replayed receipts, stop failure, ARM timeout, missing cloud
heartbeat, Key Vault denial/unavailability/expired versions/partial retrieval,
credential boot ordering/redaction, Supabase outage/replay/dead letters,
cost overrun and restore/failback. Simulated broker/ARM failures
must be exercised before any real scheduled trading.

Implementation/deployment tasks are on the
[execution roadmap](../../taskboard/execution-quality.md) and the explicit
records below. More RAM can remove one constraint; only complete-session
evidence establishes improved collection.

### Tracked work

```taskboard-task
{"id":"execution-azure-design-review","title":"Review the scheduled Azure paper-test design","project":"execution-quality","status":"done","milestone":"Daily collection design","note":"User accepted the design and requested end-to-end preparation after squashing backtest work into main. Confirmed scheduled D2as_v5, two SSDs, existing Supabase, Key Vault secrets/private account ID, non-secret host configuration and individual paper testing. Current preflight is authorized; creation/private import/cutover/arming still have specific approval gates.","acceptance":"Explicitly accept daily-start/full-day-only safety, Supabase/outbox recovery and Key Vault bootstrap/rotation policies, credit-use eligibility, budget and staged authorization boundaries; retain unresolved provisioning checks as gates.","reviewed":"2026-12-05","depends_on":[],"refs":["azure-scheduled-paper-design","execution-roadmap","gateway-evidence"]}
```

```taskboard-task
{"id":"reliability-azure-lifecycle","title":"Implement guarded daily resume and shutdown receipts","project":"live-reliability","status":"waiting","milestone":"Safe daily lifecycle","note":"Completed dfaca74 main squash untouched. Prior bounded root/risk/indicator/logging acceptances and failures, user-approved stopped_writer_backup v1.1 and historical6a1063b blocker remain in canonical evidence. Bounded offline B3 source28325a250c1cd6122339bf10534a159460c77f05 accepted after one17-file/caller review; independent71 native cases and exact47737004660 success325/1304/no skips/build-only remain separate from local74 and earlier cached Blob12.31.1 run271/1 unchanged fixture failure. B4 sourceb1f6a80b1625c4ee8e96b456ba796644855ecb14 accepted after one18-file/caller review; exact47744353754 success367/1304/no skips/build-only and coordinator113 native controls remain distinct/overlapping evidence. User-selected FunctionsPython3.12 replaces retired Automation3.10 in B5 preparation; VM execution and dedicated-RG status-only read are unchanged. Exact restore preserves late receipt/control/deploy history and refuses current-day reset; failures never auto-resume. Waiting for existing production UID/private Gateway/live SDK/MI/alerts, CAD freshness/full mixed replay and B1-B6 commissioning/permissions, not another ownership audit. No main/resource/private/source/broker/host/session/arming action.","acceptance":"Offline fault tests prove immutable resume, mount/identity/calendar checks, configured paper-account visibility and explicit regular/bracket/OCA order binding, all-or-nothing Key Vault retrieval/configuration precedence/redaction/reboot ordering, SOFTWARE_USD risk with immutable native/current-FX evidence and honest replay/report labels, durable admission fencing, fresh pre-disconnect broker reconciliation, identity-bound Supabase acknowledgements/outbox replay/dead-letter handling, provisional bot checkpoint followed by actual ordered stop and verified complete stopped-writer backup before successful receipt/deallocation, and receipt expiry/replay/fresh guest rejection without touching a broker or VM.","reviewed":"2026-12-06","depends_on":["execution-azure-design-review"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"cicd-azure-controller","title":"Implement and fault-test the external lifecycle controller","project":"deployment-cicd","status":"waiting","milestone":"Idempotent cloud scheduling","note":"Bounded offline B3 source28325a2 and B4 sourceb1f6a80b1625c4ee8e96b456ba796644855ecb14 accepted after their single integrated reviews. Exact47744353754 success367deployment/1304runtime/no skips/1+34warnings/build-only74c20e and independent113 native controls remain recorded, not new live execution. User approved only dedicated-RG Microsoft.Compute/locations/operations/read separately from single-VM execution and external FunctionsPython3.12 instead of retired Automation3.10. B5 timer/native package/identity adapter reuses accepted calendar/lease/receipt/ARM/no-POST-replay/deadlines; initial timer disabled and heartbeat-only. Completed stop is still required, exact restore preserves late receipt/control history and no failure auto-resumes. Waiting for actual minimum-scope MI/private package activation, independent FunctionAppLogs/query/email commissioning and original lifecycle/CAD gates. No cloud job, host/private/broker/source/main/resource action or arming.","acceptance":"Simulated ARM/storage tests cover lease ownership, DST/calendar/early-close skip, duplicate jobs, late start, receipt claims, timeout reconciliation, pause/cost policy and missing-heartbeat alerts; job runtime and root-capable Run Command permissions are bounded.","reviewed":"2026-12-06","depends_on":["execution-azure-design-review","reliability-azure-lifecycle"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-infrastructure","title":"Prepare and validate the bounded Azure infrastructure","project":"deployment-cicd","status":"waiting","milestone":"Infrastructure readiness","note":"Accepted B3/B4/correctedB5/publication exactsource/CI evidence unchanged;10risks/five static dispositions/full38bindingaccessregister/genuineinputs/actual39createonlywhatif retained. Parentc6df17b documentation synchronized without dropping c4budget assumptions/history. Approved metadata253401630initialbytes notconsistentbackup/growth/targetidentity;no further source collection. Conditional49.85510080USD underretained50:3sessions24h+12commission+12extra=48VMh;1552Functions600s;2GBlogs;256decimalGB-month;100Kwrites/500Kreads;34GBegress;KV/email/3USDcontingency. Assumptions1GiBseed+4growth,40recoverycopiesat5GiB+16hostpackage=216GiB;local48GiB/OS42GiB,notcaps/local14retention;history/safe-stop priority. User quota correction:skip supportprecreation prerequisite;actualFlexquota/config via appDiagnoseandSolve during specifically approved unarmedcommissioning BEFOREcontrollerreliance;NoData notzero/pass,contactMicrosoft onlyconcreteerror,noescalation. Conditionalrequired/stillunregisteredApp permission unchanged;150USDcredit not50forecastincrease. Userrelease_to_main=true authorizes readyPR/mainmerge afterdocs/normalchecks only;actualPR/check/mergeSHA goinhandoff. Waiting for exactcoldresource/IAM andactualMI/activation/root/mount/restore/independentalerts commissioning,notanotheraudit. Private/CADfullreplay/cutover/session/armingapprovals unchanged;no cloud/provider/resource/IAM/private/source/broker/startaction.","acceptance":"Secure Bicep passes build/security checks and approved additive what-if; verify prices/terms/names/quota/image, Key Vault RBAC/soft delete/purge protection/subnet firewall/audit, no secret values in artifacts, existing Supabase reference and monitoring query without resource creation. Honest Azure estimate stays below $50, with actual Flex quota/configuration checked during specifically approved unarmed commissioning before controller reliance.","reviewed":"2026-12-07","depends_on":["execution-azure-design-review"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"execution-azure-prepare","title":"Prepare the Azure VM without starting paper trading","project":"execution-quality","status":"waiting","milestone":"Cold destination preparation","note":"Await offline gates and separate creation/secret-import approvals. Preserve Oracle and existing Supabase; no paper login/private source transfer during preparation.","acceptance":"Approved resources and pinned reviewed-main images exist; privately populate Key Vault and verify metadata-only least-privilege retrieval/failure/redaction, correct mount/ownership, reboot and non-trading restore evidence, unarmed schedule, priced alerts and clean preflight; stop before broker login.","reviewed":"2026-12-05","depends_on":["reliability-azure-lifecycle","cicd-azure-controller","cicd-azure-infrastructure"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-azure-cutover","title":"Move paper ownership to Azure while retaining Oracle","project":"execution-quality","status":"waiting","milestone":"Exclusive host cutover","note":"Await destination readiness and separate approvals for source stop, complete consistent private-state transfer and destination startup. Old account-flat/liveness observations are not current evidence.","acceptance":"Fresh source/account checks, verified approved Oracle stop, integrity-checked complete journals/identity restoration and separately approved Azure paper start establish one active owner without deleting Oracle or losing execution history.","reviewed":"2026-12-05","depends_on":["execution-azure-prepare"],"refs":["azure-scheduled-paper-design","gateway-evidence","laptop-paper-handoff"]}
```

```taskboard-task
{"id":"execution-azure-shakedown","title":"Observe three complete daily-cold-start Azure sessions","project":"execution-quality","status":"waiting","milestone":"Forward collection readiness","note":"Not observed. Keep five symbols/full-day risk settings and existing Supabase identity; skip half-days initially. More compute and liveness do not close upstream/parity incidents.","acceptance":"Retain three consecutive complete eligible sessions with approved Key Vault bootstrap, cold login, warm-up/E0, fresh data, reconciled fills/commissions/benchmarks, verified Supabase persistence and explained outbox backlog, EOD/cooldown, recovery backup, guarded stop and deallocation; explain every exclusion.","reviewed":"2026-12-05","depends_on":["execution-azure-cutover"],"refs":["azure-scheduled-paper-design","portfolio-paper","gateway-evidence"]}
```

```taskboard-task
{"id":"reliability-azure-arming","title":"Approve and verify scheduled daily operation","project":"live-reliability","status":"waiting","milestone":"Unattended collection authorization","note":"No schedule is armed. Manual shakedown, complete failure evidence and explicit operator authorization for the exact lifecycle policy are prerequisites; no automatic Oracle failover.","acceptance":"Operator approves the named VM/account/release, calendar/boot/shutdown/failure/budget policy and maintenance boundaries; controller dry runs and observed scheduled starts/safe stops prove monitoring and pause work. Retain the actual observed release and costs.","reviewed":"2026-12-05","depends_on":["execution-azure-shakedown"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

## Sources

- [VM billing states](https://learn.microsoft.com/en-us/azure/virtual-machines/states-billing)
- [App Service plan billing](https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans#how-much-does-my-app-service-plan-cost)
- [App Service sidecars](https://learn.microsoft.com/en-us/azure/app-service/configure-sidecar)
- [App Service custom-container storage](https://learn.microsoft.com/en-us/azure/app-service/configure-custom-container)
- [Automation schedules and DST](https://learn.microsoft.com/en-us/azure/automation/shared-resources/schedules)
- [Automation managed identity](https://learn.microsoft.com/en-us/azure/automation/enable-managed-identity-for-automation)
- [Automation pricing](https://azure.microsoft.com/en-us/pricing/details/automation/)
- [Action Run Command restrictions](https://learn.microsoft.com/en-us/azure/virtual-machines/linux/run-command)
- [Automation job diagnostics and alerts](https://learn.microsoft.com/en-us/azure/automation/automation-manage-send-joblogs-log-analytics)
- [VM WAF guidance](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/virtual-machines)
- [Blob WAF guidance](https://learn.microsoft.com/en-us/azure/well-architected/service-guides/azure-blob-storage)
- [Key Vault RBAC and secret-reading roles](https://learn.microsoft.com/en-us/azure/key-vault/general/rbac-guide)
- [Key Vault soft delete and purge protection](https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview)
- [Key Vault firewall and subnet service endpoints](https://learn.microsoft.com/en-us/azure/key-vault/general/network-security)
- [Key Vault pricing](https://azure.microsoft.com/en-us/pricing/details/key-vault/)
- [Resource naming rules](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/resource-name-rules)
- [Azure budget limitations](https://learn.microsoft.com/en-us/azure/cost-management-billing/costs/tutorial-acm-create-budgets)
- [Visual Studio credit terms](https://azure.microsoft.com/en-us/pricing/member-offers/credit-for-visual-studio-subscribers/)
- [Public Retail Prices API](https://prices.azure.com/api/retail/prices)
