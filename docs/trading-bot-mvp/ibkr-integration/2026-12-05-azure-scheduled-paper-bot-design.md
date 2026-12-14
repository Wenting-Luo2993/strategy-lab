<!-- taskboard
{"id":"azure-scheduled-paper-design","title":"Scheduled Azure paper-trading VM and safe shutdown design","projects":["execution-quality","live-reliability","deployment-cicd"],"status":"current","kind":"plan","reviewed":"2026-12-14"}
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
The operator source candidate is committed at
`0444c88787cc792efc7ad2a83c0da36cd9b8fcb2`; the user-directed accepted-policy
wording correction is `5a8638c6680e433cc0d0bca4fd1ec954d00453ed`.
None of the 19 installed immutable helper sources, installer or dependency
specification changes. This is an offline candidate, not an installed/released
operator tool or commissioned VM. Focused synthetic tests cover the explicit
adapter, credentials/target/session authority, unsafe start window, observation,
ordered receipt-backed shutdown, uncertain operations and unchanged core
bounded retries. No real Azure credentials, private resources, boot/login,
trade or Oracle operation supplied this candidate's evidence.

Validation on Windows/Python3.12: the selected controller/operator, Functions
and host-package test files passed **86 tests**, with **37 existing native
Linux package/root-host cases skipped**. The controller/operator file alone
has 60 passing cases with no native skips. The absent Functions test SDK and
its transitive packages were restored only in a disposable session directory,
not the shared Python installation or repository dependency specification.
Taskboard validation/regeneration passed. All 19 helper files, installer and
dependency specification were compared against the base and remained unchanged;
native host installation/migration and actual cloud authentication/operation
were not qualified by this candidate's run.

For this supervised paper-only MVP, Functions/Flex/publication, a scheduler,
automated-alert/automated-DR qualification, three-session qualification and an
independent historical CAD simulator are deferred, rather than prerequisites
added to this candidate. Genuine identity/ownership, the single original
VM/account and exclusive login, real session/deadline, persistent UUID/UID1000
mount, exact release/image, native account/E0/FX inputs, durable history/usable
complete backup and bot-before-Gateway stop still apply.
The user has accepted observed-total CAD semantics for supervised paper-account
slippage samples. Those semantics still require reviewed implementation and real
entry-admission checks; this launcher candidate does not change or activate CAD
code, and healthy CAD inputs remain entry-blocked in this checkout. No unfinished
CAD sibling edits are included.

The canonical continuation and project registry below are integrated only from
the parent's committed document snapshot
`675580a05292c6096b08710273686e0680f82240`, not its application worktree.
That snapshot preserves the later actual release/host history and selected
supervised-MVP dependencies; the prior released-source plan remains historical
evidence in the exact a5 Git snapshot above. The operator implementation/test
history and procedure remain intact. Parent separately confirmed token-free
Windows direct `az.CMD` invocation and compatible cached subscription/public-cloud/
enabled-user context; no token request or live-permission proof followed from
that check, and no workstation workaround is needed.

## Cross-device continuation: start here

**User-selected first release: supervised paper-trading MVP.**
The user explicitly selected **"Switch to the supervised paper-trading MVP and
defer unattended features."** This replaces the earlier first-launch critical
path, not its historical evidence or the future unattended design.
The session Plan now has six remaining MVP tasks; the former tasks are
archived, not falsely marked done.

The MVP is actual signal-driven paper orders on the correct account, one active
host, unchanged five symbols/numerical limits, secure credentials, durable
journals/logs, an explicit CAD/USD risk contract, operator supervision and verified
ordered shutdown. Functions/Flex/publication, scheduling/arming, independent
automated-alert qualification, automated disaster-recovery commissioning,
three-session qualification and independent historical CAD parity are deferred.
They must not remain hidden prerequisites to the first supervised run.
Underlying permissions required by the chosen manual route, basic persistence,
real ownership, broker/account/FX/E0/risk checks and that route's required
backup/stop protections are not waived.

The user clarified the immediate goal: **collect actual paper-account
fill/benchmark/timing data for slippage analysis**, choosing all recommended
options. This is paper execution evidence, not proof of real-market fills or
profitability; no forced trade is needed to manufacture a sample.

The retained `azure_controller.py` CLI obtains only managed-identity credentials;
the separately named operator adapter and its verified offline evidence are
recorded above. The host wrapper still requires genuine root/cloud session
authority. Neither the `operator_session` field nor the offline candidate is a
commissioned standalone launch. A Functions deployment is not required merely
to retain the host's ownership/session safety checks.

Layout [PR7](https://github.com/Wenting-Luo2993/strategy-lab/pull/7) is now
**merged**, separately approved at exact accepted head
`d4e4a259057607b92102f6598f28cc16f9f7286e`, base a50, at
`2026-12-14T03:47:27Z`. Actual main is
`a5ce5ebf88a103f300ef8c139a85f46581fda320`.
The ordinary [PR run](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49206309939)
passed all three applicable jobs. Parent independently read exact head/base,
the premerge OPEN/CLEAN/MERGEABLE state, no auto-merge and three completed
SUCCESS checks. The user then explicitly approved ordinary merge, no deployment.
The child used the exact-head guard with no bypass/auto-merge/branch deletion;
merge parents are exactly a50/d4 and merge/accepted-head tree is
`d96377c139c995633e6d7b266935e12e01bfac99`. Parent independently verified
the actual remote main and merge object. Automatic postmerge
[push run](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49207757054)
was still in progress at the child's first postmerge read; no passed postmerge
result was claimed at that checkpoint. The subsequent parent read confirmed
that existing run completed successfully on exact merged a5ce5ebf, with all
three jobs (`guardrails`, `azure-host-package`, `azure-runtime`) successful.
This is source-validation evidence, not actual host/runtime acceptance.

All 19 immutable helper source blobs, installer and host dependency specification
are unchanged across this layout-only source delta. This comparison does not
relabel the installed a50 helper or prove actual host acceptance, but does not
introduce another source helper migration requirement. The existing VM helper,
images, private inputs and last verified deallocated state remain unchanged;
code release is not deployment.

**Autopilot continuation:** the user requested autonomous completion of the
supervised MVP. The minimal offline operator-route candidate was committed by
fresh-default-main session `c33da4f4-4d25-4f40-a564-7a16e7b67232`, with exact
source and test evidence above; it has no
push/PR/merge/cloud/host/private/login/start/trading authority. The parent
explained the CAD observed-total risk choice, including both false-positive
and false-negative loss actions and unchanged configured ownership-safe
halt/flatten. The user was initially unavailable, then explicitly selected
**"everything go with your recommended option"** and the paper-slippage goal.
Broker-observed whole-account native CAD/current-FX software-USD semantics,
unknown embedded-mark age/error and the unchanged configured ownership-safe
loss response are now accepted for this supervised-paper MVP. This does not
make the current CAD fence entry-capable: the offline candidate is assigned to
fresh-default-main session `3198a43d-1be6-4897-b62a-354d44139daf`. It retains
supported response completion/availability and existing causal FX limits,
without inventing a mark-age guarantee or arbitrary TTL. Both candidates need
actual validation/review/release and real session checks before admission.
Specific live-batch approvals and operator presence are not inferred.
No new operational observations replace the earlier actual VM deallocation
evidence, and no secret re-entry is needed.

The CAD proposal/replay specification is ready in the retained session-only
`parallel-currency-a50/cad-supervised-admission-proposal.json`. Its original
unapproved status is preserved as historical proposal evidence; the later
explicit decision above governs the bounded candidate. No VM start, credential
retrieval, broker login or trading was authorized by that offline-policy question.

The existing application already retains per-execution fill price/quantity/time/
currency, correction revisions and commission/currency, plus versioned
side/order-type-aware benchmarks and decision/submission times. Existing
operational metrics preserve partial fills and omit invalid benchmark slippage.
The parent ran the existing focused `slippage or benchmark or commission or
correction` selector across broker, operational-data, IB exchange and parity
tests: **17 passed, zero skipped, 146 deselected**, 26 warnings. Evidence:
session-only `parallel-currency-a50/mvp-slippage-capture-evidence.json` and XML.
This used the a50 export; Git source comparison confirms the layout delta did
not change any `vibe` file and the approved merge tree equals its tested head.
CAD full-account replay remains honestly unsupported; cooldown saves bars and
error evidence, while raw execution/benchmark capture does not depend on
successful historical parity. No actual broker fill or slippage was observed.

**Parallel launch preparation, December 14 UTC; no startup authorization.**
The user requested parallel agent-owned work targeting a three-to-four-hour
preparation window. That is not a verified launch estimate or permission to
start the VM, retrieve credentials, publish a controller or admit entries.
The source findings below use exact released main
`a50f79defc425c74ad01bb7495a1dd74f4cec9ef`, not this historical application branch.

- **Runtime-layout compatibility is now a reproduced source prerequisite.**
  A disposable native Linux Git fixture with the released ignore rules shows
  that the required secrets symlink makes both tracked examples appear deleted;
  data/log/state/secrets links also appear as untracked paths. Preserving copies
  elsewhere does not make the checkout clean. Moving the tracked examples outside
  runtime inputs and ignoring the exact directory-or-symlink paths preserves
  cleanliness across generation promotion while still detecting actual tracked
  edits in the synthetic proof. The minimal source correction is locally committed
  as `d4e4a259057607b92102f6598f28cc16f9f7286e` on the separate fresh-main
  `Azure runtime layout fix` branch, based exactly on a50. The eight-path net
  change preserves both template byte streams, relocates them to `examples`,
  updates references and anchored ignores, and adds focused regression coverage.
  The child reports four native Ubuntu3.12 Git/filesystem regressions passing
  without skips; focused Windows checks passed48 with one explicit symlink
  privilege skip. The parent independently reproduced the old conflict and
  corrected-layout cleanliness in its own disposable native fixture. No guard,
  Compose behavior, image, helper, risk or account default changed. Ordinary
  review/release remains pending. Subsequent authorized PR/CI acceptance is
  recorded above; no main or host mutation is claimed. Do not bypass preflight
  or apply the live layout first.
- **CAD new-entry admission needs an explicit reviewed policy/implementation.**
  Released `portfolio_risk.py` and the IB adapter intentionally reject new
  CAD-base entries even with valid FX/valuation evidence; the warmup regression
  explicitly expects healthy/equity-ready but entry-not-ready. Fresh observations
  at boot alone therefore cannot make unchanged a50 trade this account.
  Focused exact-release offline checks passed 219 cases, with 12 existing
  Windows native-filesystem skips; the additional nine synthetic integration
  cases are not a completed full-account acceptance. An observed-total contract
  and bounded account/cash/FX replay are being prepared without changing guards.
  Fresh conversion FX does not prove freshness of marks embedded in broker
  totals. B2 does not by itself mandate a new historical portfolio simulator;
  unsupported independent CAD full-account parity remains separately recorded
  before unattended arming.
- **Flex memory quota remains unknown, not failed/zero/unlimited.**
  At `2026-12-14T03:23:30Z`, the documented Microsoft.Web East US
  locations/usages read returned 67 instance-unit records, no pagination and
  no Flex-memory record. The CLI quota result likewise did not expose one.
  Preserve the user's no-support-prerequisite decision: do not reopen a portal,
  provider-registration, support-ticket or quota-increase campaign. Actual
  service-specific quota verification remains during separately approved unarmed
  commissioning before controller reliance; these reads do not constitute it.

Bounded evidence is retained in session artifacts `azure-layout-a50`
(`git-layout-result.json` and the synthetic reproduction),
`parallel-currency-a50` (`result.json`, exact-release tests and clarification),
and `parallel-flex-quota` (`locations-usages-evidence.json`). No secret/private
broker values were used. Only read-only quota metadata was queried in Azure.
The last verified VM deallocation remains the `02:31:16.9033993Z` observation
below; this preparation is not a new live VM health check or a completed session.
The session Plan contains only remaining launch work and preserves these
prerequisites rather than silently treating released code as CAD-entry-enabled.

**Approved private-manifest staging complete, December 14 02:31 UTC.**
The user explicitly approved the bounded staging/layout-inspection batch after
the configuration-reference/ARM-history and compute/daemon disclosures below.
Fresh original VM/disks/identity, reviewed main and disabled-controller checks
preceded one temporary start. The actual native installed validator accepted
the exact **943-byte / `d6efc7ff...`** manifest; root-owned mode **0600**
staging and byte readback completed **02:30:09.509587 UTC** in the new
root-private `/var/lib/strategy-lab-private-config/<full a50f79d SHA>` journal.
This preparation copy is **not** an installed daily policy or readable
deployment-user credential manifest. No secret values were requested.

The actual metadata inspection established that persistent `data`, `logs`,
`state`, `runtime`, bot/Gateway subdirectories and deployment data/log/state
links are **absent**, not damaged or lost. The deployment `secrets` path is
the original UID/GID1000 mode0755 directory containing only the two tracked
example templates. No links or template files were changed. Consequently the
released hydrator's mount/layout/symlink prerequisites are **not yet met**;
do not invoke it, treat staging as hydration, replace tracked templates
ad hoc, or ignore a dirty-source preflight. The next agent-owned preparation is
a source-backed, template-preserving initial runtime-layout procedure; determine
any actual source compatibility change before seeking its separate live approval.
Full daily/root-cloud identity/calendar/session/first-install policy remains
separate; no placeholder owner/grant was created.

Current/legacy helpers, clean checkout, templates, all image tags including
the preserved old production-local tag, private state and zero-container/
producer/policy/bootstrap conditions were verified unchanged. Fresh source,
controller and exact original VM checks preceded safe deallocation, verified
**2026-12-14T02:31:16.9033993Z**. This staging approval is consumed; no
hydration, credential retrieval, runtime-link creation, image activation,
bot/Gateway/controller/broker/Oracle/account action or arming occurred.
An initial local runner initialization error (`PSScriptRoot` inside
`Invoke-Expression`) stopped before any cloud action or intent; the corrected
explicit script-root binding was validated before the single actual batch.
No live mutation was replayed. Bounded actual metadata/result is retained in
session stage `azure-config-stage-a50f79d`; raw configuration references and
payload remain in the protected operator input area, not Git/chat/Library.

**Local private configuration prepared, December 14 02:24 UTC.** Following
the user's continuation request, a create-only credential manifest was assembled
inside the existing operator-private input area, with inheritance disabled and
access limited to the operator, SYSTEM and local Administrators. It reuses the
seven retained explicit vault-version references and saved HTTPS endpoint.
The released `a50f79d` validator accepted explicit CAD base, empty account-wide
model, unchanged five symbols / 5m and 1d dashboard collection, enabled existing
Supabase persistence and matching reporting/operational endpoints. No account
numbers or secret values were read or displayed.

The private manifest is **943 bytes**, SHA256
`d6efc7ff1a7c0477806df6bc7e416946789b5359dc0b5227f8aeac59b9a8e3c4`;
the exact released validator SHA256 is
`fe349a047f6898ec04cfd20480dad4de8ac5d826d8b952458ffe53aaef124ea0`.
Only a bounded redacted result is retained in session evidence. The manifest,
version references and endpoint are not in Git/chat/Library. Existing private
inputs were not overwritten. Original December 8 metadata establishes the
retained version selection, **not fresh activation or actual secret retrieval**.
No new cloud/host action occurred; no manifest was installed, settings/runtime
policy fingerprint claimed, first-install authorization/session/grant fabricated,
Functions package prepared, private hydration or broker/service startup invoked.

**Next proposed approval boundary, not yet approved/executed:** temporarily
start only the existing intended VM, after fresh original identity/disks/MI/
controller/reviewed-main/inactivity checks, stage this exact validated manifest
in a new root-private preparation location and inspect the actual data/runtime/
deployment-link layout. Compare native manifest bytes/validator and metadata
readback, preserve all original source/templates/private state/images, and
deallocate after successful fresh nonproducing verification. Configuration/
version references, but **not secret values**, would traverse Azure Run Command
and may be retained in ARM history; disclose this before approval along with
compute charges and possible existing-daemon autostart. This is not permission
to retrieve vault values, hydrate credentials, create runtime links, install
daily/root-cloud owner policies, repoint the old production-local image tag,
start containers/broker, publish/enable Functions or arm schedules. Unexpected
state/errors/uncertain operations preserve the allocated host and evidence
without mutation replay. Actual layout findings determine the subsequent
bounded hydration procedure; do not assume prerequisites or bypass checks.

**Latest verified frontier, December 14 02:09 UTC: the specifically approved
image-only preparation is complete; the original VM is deallocated.**
Fresh original VM/image/disks/managed identity, restricted-hours, live main,
disabled timer/heartbeat-only and zero-published-function checks preceded the
temporary start at **02:05:32 UTC**. The guest verified the approved data UUID,
UID/GID/mode and capacity, clean deploy-user main, exact reviewed build/control
bytes, unchanged committed helper and preserved legacy tree, absent private
policy/bootstrap/credentials and no application containers/producers/listening
broker ports before building. The reviewed Dockerfile ran **build-only** as
the deploy user with `SOURCE_REVISION` set to the full main SHA.

| Actual existing-host image evidence | Verified value |
| --- | --- |
| Reviewed main and OCI revision label | `a50f79defc425c74ad01bb7495a1dd74f4cec9ef` |
| New nonoverwriting release tag | `strategy-lab-trading-bot:a50f79defc425c74ad01bb7495a1dd74f4cec9ef` |
| Actual immutable local image ID | `sha256:4591802fbaba10b46ed11e0e9a511b64350619e2714d06da634128467e9629b4` |
| Image size / platform / runtime user | **285,640,223 bytes / linux amd64 / trading** |
| Build and complete nonproducing readback | **2026-12-14T02:07:51.579177Z** |
| Verified original VM deallocated | **2026-12-14T02:09:08.7898425Z** |
| Separate fresh exact-VM identity/deallocated read | **2026-12-14T02:09:32.0923279Z** |

All prior image IDs/tags, the old immutable helper release/private state and
the installed current helper tree remained unchanged. In particular,
`strategy-lab-trading-bot:local` deliberately still identifies the old
`053ce752` image. **The new release image is prepared, not deployed or bound
to Compose.** Fresh post-build source, controller, nonproducing and exact VM
checks preceded the approved deallocation. Available OS filesystem space was
**58,137,227,264 bytes** after the build; old images were not pruned.
Create-only intent, private build log and completed result remain under
`/var/lib/strategy-lab-image-preparation/<full a50f79d SHA>`.
No no-argument resume, application container creation/start, Gateway pull/start,
private policy/hydration, controller publication/timer change, broker/account/
Oracle action or arming occurred. This exact image-only approval is consumed.

**Next boundary:** prepare/review the genuine operator-private configuration
and root/cloud clean-first-install binding using the existing saved seven vault
entries, private HTTPS input, CAD base and unchanged independent reporting
mapping, now with the actual prepared image ID above. Do not request secret
re-entry or invent a final placeholder policy/package/grant. Private hydration,
image activation and unarmed commissioning require their separately bounded
approvals; a new release tag alone does not update the production-local tag.
Actual Functions quota/MI/activation/privacy and independently delivered alerts,
fresh exclusive broker evidence, native CAD/decision-time FX/E0/full mixed replay,
complete backup/safe stop, **0/3 eligible sessions** and separate unattended
arming remain open. No repeat accepted-code audit or generic quota campaign.

**Guided operator review, December 14 UTC / December 13 North America:** the
user requested guided intervention and privately confirmed the intended paper
account, no stock positions, no working/attached/conditional orders, and no
pending settlement. The user independently confirmed the actual account
**Base Currency remains CAD**, not merely a cash-holding/display currency,
and confirmed the previously saved paper-account and independent unchanged
dashboard-account mappings. No account numbers, balances, credentials or
screenshots were collected; no saved secret re-entry or vault access change
was requested.

These are **operator attestations**, not actual API account/all-client-order/
execution-commission settlement, identity/generation/owner, native CAD
freshness, decision-time FX, warmup E0 or mixed-replay commissioning evidence.
They do not authorize a broker login, order action, account reset, currency
conversion or trading session. Main remains `a50f79d` on the fresh remote
read; no new VM/guest/controller/account action occurred during these checks.

**Next proposed step: separately approved build-only image preparation.**
The helper/checkout migration is complete, but the cached bot image remains
the old release. The proposed batch temporarily starts only the existing
intended VM after fresh identity/disk/mount/UID/controller/main/inactivity
guards, builds the reviewed-main bot Dockerfile under a new release-specific
tag, pins its actual image ID/revision, preserves the old images/private state
and safely deallocates after verified nonproducing readback. Compute/storage
charges and possible existing-daemon autostart must be disclosed. It does
not invoke `deploy.sh bot`, Compose startup, no-argument resume, image pruning,
private policy/hydration, controller publication, broker/Oracle/account
actions or arming. Unknown state/errors/uncertain operations preserve
evidence and the allocated host; no blind mutation replay. This new batch
was **not yet approved or executed** at the initial checkpoint.

**Subsequent specific approval:** the user selected **approve** for exactly
this existing-VM image-only batch, including temporary compute/storage charges,
possible existing-daemon autostart, new nonoverwriting full-release image tag,
old-image/private-state preservation and verified nonproducing deallocation.
This does not authorize service startup or private commissioning. The original
`strategy-lab-trading-bot:local` tag must remain unchanged at the old image:
preparing a new release-tagged image does not bind or activate Compose.
The create-only local/root intent and private build logs prevent blind replay
after a failed or uncertain response. No actual new VM start/build has occurred
at this approval-record checkpoint.

A read-only quota CLI script returned App Service SKU-count records, not the
required Functions Flex regional memory quota; its wildcard invalid usage is
not headroom evidence. The earlier portal search was already exhausted.
Opening the existing quota tab did not establish a new observation, and no
repeated sign-in/filter/support/request/provider change is needed for this
image-only step. Actual Flex quota remains a before-controller-reliance gate;
do not confuse generic counts or prior provisioning with that acceptance.

**Latest verified frontier, December 13 02:52 UTC: the approved native
host-helper migration is complete and the VM is deallocated.** The existing
destination was temporarily started at **02:47:15 UTC**, after fresh original
VM/image/disks/managed-identity, restricted-hours and disabled-controller
checks. No new VM/resource, reboot, formatting, IAM or networking change
occurred. Actual native preparation completed **02:48:14 UTC**, supported
migration/readback **02:51:09 UTC**, and fresh verified deallocation
**02:52:39 UTC**.

The deploy-user checkout and root helper now match reviewed main
**`a50f79defc425c74ad01bb7495a1dd74f4cec9ef`**. The old immutable `053ce752`
release, its private state/original preparation bundle and the exact original
sudoers grant were retained. The fixed root wrapper now points to the new
release; no-argument resume was **never invoked**. Actual Ubuntu 24.04 /
Python **3.12.3**, deploy UID/GID **1000**, the approved persistent data UUID,
zero containers/producers, and absent daily policy/bootstrap were verified.
The cached bot/Gateway images were not built, pulled or started in this
batch; the cached bot image remains last observed at `053ce752`.

| Actual native artifact/result | Verified value |
| --- | --- |
| Finite source / retained native wheels | **19 source files / 12 original approved wheels** |
| Complete bundle size | **6,845,730 bytes** |
| Prepared manifest SHA256 | `2e2ab7bc7ee6613676ab1d718c9ad4c01fba0ca606eae2f686c2697568daeeda` |
| Prepared complete bundle-tree SHA256 | `c370ca76ac5507235e26f347a220789d0cc81ecf761f8adb432b935ff8266950` |
| Preserved old installed-tree SHA256 | `42c269d9f02929109acae8b11fb4dad6c7a99bc9b80f5c63e8811f534a443f5e` |
| Committed new installed-tree SHA256 | `e4c9cecc74f5691bb4c3c50864d49981b535bfec5b27855534633e9262b54aaa` |

The coordinator independently compared actual prepared source/control identity
with reviewed Git objects and pinned the complete artifact before invoking
the unchanged released installer with explicit legacy SHA and the known
original `6d527198...` lock authority. The retained twelve-wheel closure
was reused, not replaced by new dependency downloads. The actual installer
then passed trusted reconstruction/byte comparison of the original installed
venv/package and native ensurepip compatibility, offline new installation,
pipcheck and imports. This closes the earlier **actual old-artifact/runtime
compatibility** gate, not merely the public-wheel CI approximation.

The actual durable migration record is **committed** with the expected
old/new identities and target tree. Readback verified unchanged old tree and
sudoers, new root-owned wrapper/launcher/source, shell/visudo validation and
argument rejection before Python. Isolated helper/SDK/native imports came
from the installed release: Blob **12.30.3**, cryptography/native extension
**51.0.1**. Fresh nonproducing, source, controller and original VM guards
preceded the approved deallocation; fresh exact VM readback confirmed
deallocated. Complete root-private intents/results/artifacts/logs remain under
`/var/lib/strategy-lab-host-migration/<a50f79d full SHA>` and the installed
migration journal, while `/var/lib/strategy-lab-runtime-install` remains
preserved. The specific temporary-start/migration approval is **consumed**,
not standing permission for further starts, private commissioning or trading.

**Next boundary:** operator-private configuration/account-readiness review
and a separately approved unarmed commissioning batch. Genuine private
policy/hydration, the matching new reviewed-main bot image, actual Functions/
MI/independent delivered alerts/quota, CAD/FX/E0/full mixed replay, complete
backup/safe-stop evidence and **0/3 eligible sessions** remain. The operator
reported the reset posted; this is not fresh account/flatness/orders/settlement/
ownership/E0/FX evidence. No secrets were entered/read, private policy created,
Functions published/timer enabled, broker login or account/order/Oracle action,
bot/Gateway start, eligible session or unattended arming occurred. Oracle import
remains deferred; its disk and published historical records are untouched.

**Verified release frontier, December 13 01:42 UTC:** the user-authorized
supported host migration is **released to main**, not installed or
commissioned. [PR #6](https://github.com/Wenting-Luo2993/strategy-lab/pull/6)
merged at **2026-12-13T01:42:01Z**. The coordinator independently verified
live PR state, every applicable check and job step, actual native log
summaries, merge objects, accepted ancestry and exact remote refs.

| Migration release identity | Verified value |
| --- | --- |
| Previous main / first parent | `d0b750f55439bcb1f914a847af3c31d194200ac6` |
| Accepted final feature / second parent | `f3e4c90b74ae7500725ca0076de668c5e1792caa` |
| Merge / actual remote main | **`a50f79defc425c74ad01bb7495a1dd74f4cec9ef`** |
| Merge and accepted feature tree, identical | `eff4119e08581f5a4ed250f09d132016a6e659c6` |
| Accepted implementation ancestor | `7f3051319cde635158b8e0cfc04dc442bb24f74b` |

The normal exact-head
[PR run 49051947128](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49051947128)
completed successfully in all three jobs: native host **49 passed, no skips**;
runtime **1330 passed, no skips**; deployment **457 passed, 37 explicit native
skips**. The host job separately passed the Functions selector **4 passed /
10 deselected**, actual packaged imports and candidate-install refusal. The
native legacy migration step used disposable root-owned test paths, not the
Azure installation. The runtime image was built, never started. Existing
source-level acceptance `49001341864` remains separate. The release session
reports an ordinary exact-head guarded merge without admin/bypass, auto-merge,
assessment, source changes or branch deletion; the feature remains at `f3e4c90`.

The automatic
[main push run 49052470027](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49052470027)
was **in progress** at the independent post-merge read, at exact merge `a50f79d`.
Do not claim post-merge success or dispatch a redundant acceptance campaign.
This supersedes the pending migration-release status below, not the retained
historical clean-install release evidence.

**Next human boundary: approve the exact non-trading native host batch.**
The actual installed helper/checkout was last observed at `053ce752`; actual
legacy private wheelhouse/runtime compatibility and root handover are still
unverified. The batch would temporarily start only the existing intended Azure
VM, incurring compute charges; its existing Docker daemon may auto-start.
Fresh identity/disk/UID/mount, controller inactivity, absent daily policy and
bootstrap (including aliases), and no producing workload must be established.
Use only a clean native deploy-user fast-forward to reviewed main `a50f79d`.
Prepare an actual native installable bundle in a new root-private journal and
independently compare its finite source/control/native-wheel/lock/tree identity
before running the released supported installer:

```sh
cd /opt/strategy-lab
sudo /usr/bin/python3.12 -B deploy/ibkr-docker/install_azure_host.py \
  --bundle "$BUNDLE" \
  --release-sha a50f79defc425c74ad01bb7495a1dd74f4cec9ef \
  --migrate-from 053ce752f1a0ef21d15436724a46e71013ab3ce0 \
  --previous-lock-sha256 6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae
```

`BUNDLE` must be the actual independently verified native bundle, not an old
bundle, feature artifact or CI candidate. The original lock authority is
already known; no new secret/hash input is needed. Preserve the old immutable
release, root controls, private original bundle/state and all failure records.
Only complete unchanged `ready`/`committed` migration records support reviewed
same-command reconciliation; never force a partial retry, delete/rename
controls, rebuild over partial state or automatically roll back.

Verify installed source, wrapper/launcher, native imports and argument refusal
without invoking no-argument resume. Deallocate only after complete successful
readback and fresh verified nonproducing state; unexpected workloads, errors or
uncertain responses preserve evidence and the allocated host for review.
This proposed batch does not authorize private policy/hydration, Functions
publication/timers, bot/Gateway start/login, account/order/reset actions, Oracle,
new resources/IAM/network, disk formatting, reboot or unattended arming.
**Subsequent specific approval:** the user selected **approve this exact
existing-VM non-trading migration batch**. No VM start or guest mutation had
occurred at the initial approval/preparation checkpoint. Fresh read-only
destination GUID/image/disk/deallocated-state checks matched the original
approved VM. Controller settings remained disabled/heartbeat-only; the
supported explicit count query confirmed **zero published functions** at
**December 13 02:40 UTC**. An initial local PowerShell empty-array guard
incorrectly stopped before any start; explicit `length(@)` established the
actual empty list without relaxing the inactivity condition.

The ordinary main run `49052470027` is now **completed success**, all three
jobs at exact `a50f79d`; this supersedes its earlier pending observation.
Independent public Git maps cover **19 new / 18 legacy source files**.
The new finite-source digest is
`faed2f9588e6cf69e6340304f2f0212d1c6f8c6f8103998176f73a683d5a46aa`;
released installer/preparer hashes and local shell/Python/PowerShell syntax
were verified before start. The actual native preparation will reuse only
the retained original twelve-wheel closure after verifying the independently
approved original lock, not download unreviewed replacements. Preparation
and migration have separate durable intents and artifact identity readback;
unknown/partial results remain refused and preserved.

Approval includes only the stated temporary start/compute/daemon-autostart
boundary, genuine verified native bundle, supported legacy migration,
preserved state, controlled readback and safe nonproducing deallocation.
Private configuration, broker/service/controller/Oracle/account/arming
exclusions remain unchanged. Actual guest/runtime compatibility and migration
are **not yet established** at this checkpoint. Genuine CAD/FX/E0,
private/MI/alert/backup/safe-stop commissioning and **0/3 eligible sessions**
remain distinct.

**Handoff resumed December 12 UTC / December 11 North America.** The user did
not continue from the laptop and has resumed work on this PC. Either device is
an operator and development workstation, **not a new trading host**. Azure
remains the selected destination; do not revive the historical PC/WSL
deployment plan.

**Current frontier, user decision December 9 01:43 UTC:** the user **accepted
the new-history boundary** and selected a clean Azure installation. Oracle
recovery and automatic inherited-carryover closure are **no longer launch
prerequisites**. Preserve the stopped source/disk and published Supabase history;
do not retry Oracle or erase old history. A supported explicit first-install
path is now **implemented, accepted offline and merged to main**, as pinned
below; it is **not installed, deployed or commissioned**.
**Update December 9 02:11 UTC:** the operator reports the paper-balance reset
request was received but remains **pending execution**, expected next day.
Request acceptance is not completion, flatness or a new equity baseline.
Offline implementation can continue; actual admission must wait for the chosen
reset to post and fresh broker/account checks. No account action by the agent.
Actual account reconciliation and commissioning remain open. The subsequent
release is recorded below; the December 9 pending-reset report is historical.
Clean-install code **`f861baf196b5f17ded696424abc9b17e8752ba50`** passed
[native run 48211727098](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48211727098).
Its docs-only successor **`2f667fc2a07301b2e9ac9cbc8e342be546fc556b`**
is the verified remote feature head. Prior carryover `297dbe7` acceptance is
preserved separately, not reused as clean-install credit.

**Resumption, December 12 UTC:** fresh remote reads confirmed coordination
`cf5f041`, clean-install head `2f667fc` and released main `053ce752` unchanged.
Native run `48211727098` still reports success at exact code `f861baf`.
Azure instance view at **05:40:25 UTC** again showed **PowerState/deallocated**;
controller flags and guest state were not refreshed. No power mutation occurred.
The user now **confirms the chosen reset has posted**. This supersedes the
pending operator status above, not the need for fresh actual-account
positions/orders/settlement, effective reset details and new E0/FX proof.
No private account observation or account action was performed.

The user explicitly approved **opening the clean-first-install release PR and
merging after applicable checks pass**. The existing runtime session opened
[PR #5](https://github.com/Wenting-Luo2993/strategy-lab/pull/5), exact feature
head `2f667fc`, targeting main. Initial independent GitHub read found native
[PR run 48937783907](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48937783907)
with `guardrails` and `azure-host-package` successful and `azure-runtime` still
running. No merge was claimed at that initial checkpoint, pushed as `bb2202c`.
The code-release result below supersedes that pending state; the approval
included no VM, bot, Gateway, account or unattended-arming action.

**Verified release, December 12 05:48:55 UTC:** PR #5 is **merged**. The
coordinator independently read live PR/check metadata, actual PR log summaries,
GitHub commit objects and exact remote refs:

| Release identity | Verified value |
| --- | --- |
| Previous main / first merge parent | `053ce752f1a0ef21d15436724a46e71013ab3ce0` |
| Released feature head / second merge parent | `2f667fc2a07301b2e9ac9cbc8e342be546fc556b` |
| Merge and actual remote main | **`d0b750f55439bcb1f914a847af3c31d194200ac6`** |
| Main and feature tree, identical | `e5e325af85f4e011587a9097588490c58c6779a2` |
| Successful PR workflow | `48937783907`, event `pull_request`, exact head `2f667fc`, completed **05:47:56 UTC** |

All three applicable PR jobs passed: runtime **1330 passed, no skips,
34 warnings**; deployment **457 passed, 4 skipped, 1 warning**; host package
**4 passed, 10 deselected, 1 warning**, with real packaged imports and
candidate-install refusal. The runtime image was built, never started;
its actual PR log records digest
`sha256:4c7c45e4a6104c7987caf1ad8706e08e9a38b189fb94d2e414ac4fed4725753a`.
The merge preserves tested-code `f861baf` ancestry and all four feature
commits; the feature branch remains at `2f667fc`. The runtime session reports
using an exact-head matched normal merge without admin bypass, auto-merge or
branch deletion, and its worktree remains clean. No implementation or feature
documentation was changed for this release.

The ordinary automatic
[main push run 48938221618](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48938221618)
targets exact merge `d0b750f`; on the first independent post-merge read its
package/guardrail jobs passed and runtime was still running. This is separate
from the successful pre-merge PR acceptance; no post-merge success was claimed
on that read. No new workflow was dispatched.

**Deployment-blocker refresh, December 12 16:39 UTC:** exact remote main still
matches `d0b750f`; the retained feature remains `2f667fc`. The coordinator
re-read the ordinary main push run `48938221618`: it is now **completed success**
at exact merge SHA, with all three native jobs successful. This closes the
previously pending post-merge CI state; no code-release/CI blocker remains.
The read-only Azure instance view at **16:39:01 UTC** again confirms
**PowerState/deallocated**. No guest, controller flags, Oracle or account
state was refreshed, and no cloud mutation occurred. Local Azure CLI
authentication succeeded; the app's disconnected Microsoft account is not
evidence that this CLI access is blocked.

The immediate **installation** blocker remains the supported migration of
the existing root helper described below. The separate **trading/scheduling**
gates remain genuine private policy/hydration and Functions/MI/alert
commissioning, fresh exclusive flat/order-free/settled account and CAD/FX/risk
admission, and real backup/safe-stop evidence. The operator's posted-reset
confirmation is retained, not a substitute for those checks. Oracle import
is not a launch blocker under the selected history boundary.

**Released does not mean installed:** native root helper, deploy checkout and
cached bot image still have their last observed `053ce752` installation
identity. No host install/migration, private hydration, cloud/Oracle/IBKR
action, account reset, VM/container/Gateway start, trading session or arming
occurred during this release.

**Next host boundary:** the installed helper is still release `053ce752`.
The accepted initial-only `install_azure_host.py` explicitly refuses if the
release, fixed root wrapper or sudoers rule already exists, reporting
`Existing helper installation requires separately reviewed migration`.
An ordinary fresh install therefore cannot upgrade this existing host. A
supported separately reviewed migration is required before installing the new
release; do not remove/rename controls, bypass the refusal or invoke resume as
an installation check. This is a concrete deployment prerequisite, not a
reason to repeat the accepted clean-genesis code review or require Oracle data.

**Migration implementation was completed offline** at the code/documentation
pins below and has now been released through PR #6, as recorded above.
This closes the unsupported-procedure engineering and code-release gaps, not
actual installation. The next human boundary is separate approval of the
exact non-trading host-install batch at reviewed main `a50f79d`.

### Owned unblock work: December 12 continuation

The user directed completion of the technical blockers **until human
involvement is needed**. The coordinator owns implementation, validation,
nonsecret commissioning preparation and portable checkpoints. The operator
owns required private interactions/reviews and specific live installation/
start approvals. No new secrets, Oracle recovery or account reset is requested.
This continuation does not authorize bypassing production, private publication,
account/owner/risk or permanent-arming gates.

An isolated main-based **Azure host migration** session
(`4ec29914-9d3b-4d62-a40b-5e7d909f0bc1`,
`wenting-luo2993-azure-host-migration`) is implementing the bounded **offline**
correction from actual main `d0b750f`. Its scoped design uses explicit
`--migrate-from` with the full legacy SHA, validates the known uncommissioned
`053ce752` release/package/controls, preserves old release/state and provides
recoverable wrapper handover. It refuses existing daily policy or bootstrap
binding, including aliases; **install private daily policy only after the
separately approved migration**. This is not a commissioned-host hot upgrade.
No implementation acceptance, published code SHA, release or real migration
is claimed at this initial design checkpoint. The implementation session owns
only its source/tests/operator contract; this coordinator owns operational
handoff/registry. Neither writes the other's checkout.

**Published migration WIP checkpoint, December 12 UTC:**
**`5d5355b74e97f00b2657d7518cc6c4545b19bfe0`** on
`origin/wenting-luo2993-azure-host-migration`, independently matched to the
actual remote head by the coordinator. Main remains `d0b750f`; this one-commit
delta changes only the installer, its existing host-package test file and the
existing Deploy Guardrails workflow. It is **not accepted, released or
installed**. Operator documentation/final evidence is still forthcoming.
The actual existing-workflow
[native run 49000199542](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49000199542)
is `workflow_dispatch` at exact `5d5355b`; on the first independent read
guardrails passed while host-package/runtime jobs were still running.
No second workflow/run or generic source audit was started by the coordinator.

The implementer reports retry is deliberately bounded to the same command
after a complete durable ready stage or atomic wrapper handover. A partial
package/preparing intent remains preserved and refused for operator review,
never erased or rebuilt over. This is the recorded WIP contract, not final
native or operational recovery acceptance. No host/cloud/private/account
operation, PR/main promotion, install or startup occurred.

**Native WIP failure and correction retained, December 12 UTC:** the coordinator
verified run `49000199542` at `5d5355b` completed **failure** in the native
host-package job: **6 failed / 37 passed / 1 warning**. Guardrail and runtime
jobs succeeded. The six failures include the actual legacy053 migration and
interrupted-handover cases; that initial checkpoint is **not acceptance**.
The implementer reproduced a new verifier defect in inline compiled-code
marshal reference flags, not evidence that the genuine legacy artifact is bad.
The correction retains a code object before serialization, without decoding/
executing legacy bytecode or weakening the comparison; this cause/correction
is implementer-reported pending final native validation.

Correction **`2bec46143eac250a1fbf3e83fbbdff8715d7ead7`** is independently
matched to the actual migration remote. Its
[native run 49000663579](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49000663579)
is at that exact head; first read showed guardrails passed and package/runtime
still running. The original host-only **12-wheel** legacy fixture is also
being tightened instead of using the Functions 15-wheel closure. Neither this
pending run nor later unvalidated fixture changes are credited as accepted.
Main remains `d0b750f`; no private input, real host action, release or install
occurred. Preserve the failed run and test evidence rather than retrying the
same broken implementation or blaming the production artifact.

**Final verified offline migration acceptance, December 12 17:08:31 UTC:**
the coordinator independently matched accepted code
**`7f3051319cde635158b8e0cfc04dc442bb24f74b`** and its completed
[native run 49001341864](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49001341864).
All three jobs and their actual steps succeeded. The final published
documentation successor **`f3e4c90b74ae7500725ca0076de668c5e1792caa`** is
the verified migration remote head, with accepted code as its direct parent.
Its complete delta changes only the existing deployment README and reliability
contract. Main remains **`d0b750f`**; no migration PR/release exists yet.

| Actual native evidence | Result |
| --- | --- |
| Native host-package / historical053 installer-to-new-artifact cases | **49 passed, no skips, 1 warning**; real old host-only 12-wheel closure and short/long native install paths, mismatch/preservation/preparation/interrupted handover/retry cases. |
| Deployment guardrails | **457 passed, 37 explicit skips, 1 warning**; 32 native/root migration cases, one CPython3.12 bytecode case and four native Functions controls are exercised in the separate host job, not credited as passes here. |
| Runtime / broker guardrails | **1330 passed, no skips, 34 warnings**. |
| Earlier Functions package selector in the same native job | **4 passed, 10 deselected, 1 warning**, plus actual packaged imports/candidate-install refusal. |

The build-only runtime image, never started, is
`sha256:1db05f727f327f6d9d4dc674c747edcab5f699bc9b66d577fdec792c1facfda6`.
The coordinator read the bounded new installer/state-transition delta, actual
legacy/native refusal/retry tests, workflow changes and final
[operator procedure](https://github.com/Wenting-Luo2993/strategy-lab/blob/f3e4c90b74ae7500725ca0076de668c5e1792caa/deploy/ibkr-docker/README.md#explicit-uncommissioned-legacy053-helper-migration).
That integrated review established no blocking finding; it is not another
generic clean-genesis audit or a second test campaign.

The intermediate corrected `2bec461` / `49000663579` and host-only-fixture
`d54e3f6` / `49000880577` both failed the host job (**5 failed / 42 passed**).
They are historical, not acceptance. In addition to marshal reference flags,
native verification exposed path-length-dependent pip wrappers; the trusted
reconstruction now matches native path length before comparing normalized
path bytes. No code/package comparison was waived. Final short/long real
installer cases passed. The
[published reliability contract](https://github.com/Wenting-Luo2993/strategy-lab/blob/f3e4c90b74ae7500725ca0076de668c5e1792caa/docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#explicit-legacy053-host-helper-migration)
retains exact commands, failures, Windows supporting **16 passed / 33 skips**
and the failed/cleaned disposable WSL validation attempt (missing ensurepip/
pytest). The worker reports a clean retained feature worktree, taskboard
**5 projects / 53 tasks / 18 documents** and successful diff check.

The supported operator command uses the existing known original lock pin,
explicit legacy full SHA and an actual newly released main/native bundle.
No commissioned daily policy/bootstrap may exist. Old immutable release,
sudoers/private state remain preserved. Only complete unchanged `ready` or
`committed` records permit the identical-command reconciliation; `preparing`,
partial, `.new`, unknown or tampered artifacts require preserved operator
review. There is no force/delete/control-renaming/automatic rollback path.
Never invoke no-argument resume to check installation.

**User-authorized next step:** the user selected **open the migration PR and
merge after applicable checks pass**. The existing coordinated migration
session is executing that bounded code release from final head `f3e4c90`;
no new PR URL or merged revision is established at this checkpoint. Preserve
normal exact-head checks, accepted ancestry and the feature branch; no
assessment, bypass or production authorization is implied. Then prepare the
exact reviewed-main non-trading native host migration batch for separate live
approval.
The actual legacy artifact/interpreter/ensurepip compatibility and root
handover still need real evidence; native CI uses genuine public wheels, not
the private installed wheelhouse. No actual host/private/cloud/Oracle/IBKR
action, reset, VM/container/Gateway start, deployment, session or arming
occurred. Genuine private policy/identity/hydration/Functions/MI/alerts/CAD/
E0/FX/backup/safe-stop and **0/3 eligible sessions** remain.

**Independent nonsecret commissioning preflight, 16:44 UTC onward:** fresh
ARM read confirms the existing Functions app is Linux/Python **3.12**, **512 MB**,
max **one**, no always-ready instances, system-assigned identity and private
dedicated-package managed-identity storage. HTTPS remains required and public
network access disabled. The actual settings remain
`AzureWebJobs.PaperLifecycle.Disabled=true` and
`SL_CONTROLLER_MODE=heartbeat-only`. The corrected supported
`functionapp function list` returns **no functions**. Platform site state
`Running` is not a published controller, heartbeat, VM/broker job or trading
readiness. Existing scoped controller role assignments were read back; this
does not establish Functions-MI execution/denial, delivered alerts or quota.
No setting, token, package, timer, identity or resource was changed.

Initial CLI `functionapp show` projected nested properties as null; the ARM
`properties` read corrected that query without assuming configuration loss.
The initial unsupported `list-functions` spelling was corrected to
`functionapp function list`. A regional Microsoft.Web `GET .../usages` returned
**405 MethodNotAllowed**, not exhausted quota. The supported CLI command list
and public documentation lookup did not establish an actual regional-memory
usage record. Regional Flex quota remains an explicit **before-reliance**
commissioning gate, not a demand for generic support/resource creation or a
claimed pass from generic resource counts. No quota request/change occurred.

The remaining bounded order is: finish/test/push the supported migration,
prepare its reviewed release, obtain the exact non-trading host-install batch
approval and migrate before private daily policy; then privately review genuine
seven-version credential/configuration, actual settings/ruleset/calendar,
new lineage/owner/session bindings and build identity. Use the existing
all-or-nothing hydration and noncandidate native builders. Do not prepare a
final-looking Functions ZIP from placeholder policy or fabricate a grant/E0.
The existing `publish_azure_functions.py` defaults to an offline plan; actual
publication is operator-only in a private unrecorded terminal after its
specific approval. Keep the timer disabled and controller unarmed through
package/privacy/identity/diagnostics and independently delivered-alert
commissioning. Fresh actual account/E0/CAD/FX and stopped-writer backup/safe-stop
proof precede an approved eligible first session; **0/3** observations and
separate permanent arming remain.

**Legacy migration authority is already retained:** the original installer
did not preserve `manifest.json` in the installed release. The migration design
therefore also requires `--previous-lock-sha256`, independently pinned to the
**original preparation bundle's `requirements.lock`**, not newly hashed current
installed bytes. This coordinator's approved December 8 installation record
already pins **`6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae`**.
That nonsecret value was sent to the migration session. Do not ask the user to
reconstruct/re-enter it or mistake the separate source/manifest/hash-map digests
for that lock. Later approved native preflight must match the retained original
bundle and actual installed release to this reviewed evidence; no private
bundle was read on this PC.

**Live aggregate-only monitoring check, December 12 16:50 UTC:** actual
`bounded-job-diagnostics` retains enabled `FunctionAppLogs` to
`log-strategylab-paper-eus`; the configured paper action group is enabled with
one email receiver, whose address was not displayed. A data-plane query against
the actual selected app returned **259 platform log rows over seven days,
zero `SL_HEARTBEAT` rows, zero `SL_FAILURE` rows and no last heartbeat**.
Only counts/timestamps were requested; no raw messages/private account values
were exposed. This proves actual log-query/table access and retained platform
ingestion, **not controller execution or absence/failure delivery**.

The exact released table-first 90-minute absence/failure predicate was evaluated
read-only through Log Analytics and returned **one matching absence row**.
This removes the earlier missing/unknown table/query prerequisite; it does not
prove scheduled-query-rule API creation, startup, heartbeat emission or alert
receipt. Actual ARM rule enumeration returns **zero scheduled query rules** in
the dedicated group. Keep the existing alert gated until separately approved
heartbeat-only publication/diagnostics and actual delivery commissioning.
No alert, email test, package, function, timer or cloud resource was created.
The first query failed because local CLI lacked `log-analytics`; after that
missing-dependency error the extension was installed and the exact aggregate
query succeeded. The scheduled-rule CLI also lacked an extension; a supported
ARM read confirmed rule absence instead, without installing more tools.

### Remote sources of truth

| Purpose | Branch or source | How to continue |
| --- | --- | --- |
| Current decisions, actual operations and this handoff | `origin/wenting-luo2993-backtest-continuation` | Read this file from its latest remote revision. This coordination branch contains older application files; do not implement or deploy Azure runtime changes from its working tree. |
| Clean-first-install runtime and operator contract | `origin/wenting-luo2993-azure-clean-first-start`, retained head `2f667fc2a07301b2e9ac9cbc8e342be546fc556b` | Accepted offline code is its parent `f861baf196b5f17ded696424abc9b17e8752ba50`; the successor changes only both READMEs and the reliability spec. Merged through PR #5 with identical tree and preserved ancestry. Runtime work uses this released source/main, not older coordination application files. |
| Prior carryover integration, deferred | `origin/wenting-luo2993-azure-carryover-recovery` | Preserve tested code `297dbe7` and docs `8441e429`; automatic adoption is not required for the selected stock-flat clean-start route. Do not merge this whole feature merely to seed blank stores. |
| Released source | `origin/main` at `d0b750f55439bcb1f914a847af3c31d194200ac6` | Verified normal PR #5 merge of accepted clean-first-install source. Recheck actual main before building/installing; no feature-branch deployment. |
| Last installed host source | `053ce752f1a0ef21d15436724a46e71013ab3ce0` | Existing native helper/checkout/image were not updated by the GitHub merge. Supported reviewed migration is the next deployment prerequisite. |
| Supported host migration, offline accepted / unreleased | `origin/wenting-luo2993-azure-host-migration` at `f3e4c90b74ae7500725ca0076de668c5e1792caa` | Accepted code parent `7f3051319cde635158b8e0cfc04dc442bb24f74b`, native `49001341864`; successor changes only README/reliability evidence. Prepare its reviewed release before actual native migration. Preserve this branch; do not deploy feature source or older WIP. |
| Mandatory operational/documentation rules | `.claude/skills/deploy-trading-bot/SKILL.md`, `.claude/skills/document-project-work/SKILL.md`, `docs/taskboard/README.md` | Keep normal deployment, private-input, market-time and taskboard boundaries. Historical approvals in this document do not certify new runtime state. |

The coordination, prior carryover and clean-first-install branches are remote,
not PC-only. Resolve current heads before continuation; exact tested code and
docs-only successors remain different evidence.
The first verified carryover
checkpoint is **`10b34dfbbf3bfbdb5ecef84ef1fa32c94abf8968`**, based on released
main. It contains three synthetic refusal regressions and two documentation
updates, **no production Python behavior change**. The parent inspected that
three-file diff; the implementer reported **58 selected checks passed, 294
deselected, no skips**, including the three new cases. Its initial test-fixture
clock error was corrected without changing runtime guards. That result proves
retained refusal behavior, not a working automatic-close path.

Recorded commands for that checkpoint, run in the **carryover worktree**, not
the older coordination worktree:

```powershell
python -B -m pytest -q -p no:cacheprovider vibe\tests\trading_bot\test_azure_session.py -k cold_owner_cannot_infer_position_origin --tb=short
```

Result: **3 passed, 197 deselected, 22 warnings**. The wider selected command was:

```powershell
python -B -m pytest -q -p no:cacheprovider vibe\tests\trading_bot\test_azure_session.py vibe\tests\trading_bot\test_interactive_brokers_api.py vibe\tests\trading_bot\test_daily_lifecycle.py -k 'cold_owner_cannot_infer or initialization_reconciliation_does_not or actual_initialization_rejects or inherited_working_entry_is_not or owned_intraday_exposure_recovers or recovery_faults_never_restore or connection_loss_revokes or final_sdk_recheck or unsafe_preflight or first_stop_preserves_original_management or fresh_shutdown_blocks or shutdown_queries_fail_closed or own_completed_request or nonflat_terminal_request or admission_requires_own_fresh' --tb=short
```

Result: **58 passed, 294 deselected, 69 warnings, no skips**. These are the
implementer's recorded results, not a second run by the coordinator. The first
new-fixture attempt had two failures/one pass from a mocked datetime type; the
test-only frozen subclass correction preceded these passing results. The
checkpoint's taskboard check/build reported **5 projects, 52 tasks, 18
documents**, versus **51 tasks** on the coordination branch before importing
its additive attribution task. Regeneration is branch-specific.

**Intermediate published implementation checkpoint (2026-12-09 00:19 UTC):**
`251e1fa6e7166bd1b3da8abce863902ab5244594` on the carryover branch, independently
matched to its actual remote head by the coordinator. This retains `10b34df`
and adds **incomplete, non-release WIP**, not a reviewed or deployed correction.
The ten-file checkpoint includes the private-confirmation/exit-only integration,
synthetic tests and its existing
[code-contract frontier and commands](https://github.com/Wenting-Luo2993/strategy-lab/blob/251e1fa6e7166bd1b3da8abce863902ab5244594/docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#private-confirmation-implementation-checkpoint-not-release-ready).

The implementer reports **14 synthetic confirmation/real-adapter/executor
close/refusal cases** and **32 selected existing invariant cases** passing.
The coordinator verified publication and read the checkpoint documentation,
not the unfinished runtime implementation or an independent test rerun. Its
private review/confirmation uses the existing container `/tmp` tmpfs,
root-owned read-only confirmation and finite process/owner/session/broker
generation binding; it adds no service/IAM/secret/mount. This is the recorded
WIP contract, not final security or operational acceptance.

**Incomplete at `251e1fa`:** partial fills, pending cancellation, retries/restarts,
final SDK permission hardening, the complete operator-private review procedure
and coupled regression acceptance. Those were the carryover branch's remaining
tasks at that checkpoint; see the completed implementation below.
No real review/confirmation/input, source transfer, broker/cloud action,
PR, main change, release or deployment was performed. The next agent must not
deploy this checkpoint, create a real confirmation from synthetic fixtures or
treat a changed process/generation as authorized by an old confirmation.

**Latest published implementation (2026-12-09 00:43 UTC):**
`297dbe720367c3f96a87cf6dab774a19608d9ee4`, independently matched to the
carryover branch's actual remote head; live main remained `053ce752`.
The implementer reports the bounded **offline implementation complete**, with
the initial evidence and incomplete WIP retained in history. This does **not**
mean release-ready, deployed or commissioned. The coordinator read the bounded
production delta, its existing replay/task scopes and the private-review
procedure; that bounded review established no blocking finding. Native
offline acceptance subsequently completed as recorded below.

The final local combined command is recorded in the code branch's existing
[private-review procedure and evidence](https://github.com/Wenting-Luo2993/strategy-lab/blob/297dbe720367c3f96a87cf6dab774a19608d9ee4/docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#private-confirmation-implementation-and-real-review-procedure).
It covers `test_azure_session.py`, `test_daily_lifecycle.py`,
`test_interactive_brokers_api.py`, `test_execution.py` and
`test_resting_stop_entry.py`: **420 passed, 93 native-POSIX cases skipped,
236 warnings on Windows**, no failures. The skipped cases are not passes.
Partial/pending cancellation, late/ambiguous acknowledgement, retry/restart,
residual reprotection, upstream/socket loss and same-day recovery now have
reported local coverage; actual private inputs and broker behavior remain
unobserved.

Important supported-contract limits for continuation:

- The **entire initial carryover day is exit-only**, even after closure.
  No new-entry/full-session admission is earned and that day is not one of the
  three complete validation sessions.
- Selected old orders need supported prior-session durable `sl:` identities,
  roles and permanent-ID lifetimes. Broker-only/role-less old orders remain
  blocked. No actual source history establishes whether this prerequisite
  passes; do not infer failure or success before the private recovery.
- A confirmed close is never automatically cancelled/resubmitted on timeout
  or a partial fill. A reconciled residual may receive one original-price
  protective attempt, not a second market close. An ambiguous send after
  legitimate protective cancellation can leave uncertain protection; preserve
  the alert/evidence and do not invent a successful fallback.
- Private proof cannot survive process/owner/generation/connectivity changes
  or expiry. Normal boot/history/identity gates still apply to a new review.
  Original E0/FX/risk and whole-account flat/settled shutdown remain required.

**Native offline acceptance completed, 2026-12-09 00:49:41 UTC:** the coordinator
dispatched the unchanged
existing **Deploy Guardrails** workflow on this exact feature head:
[run 48198955436](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48198955436),
event `workflow_dispatch`, head `297dbe720367c3f96a87cf6dab774a19608d9ee4`.
The source workflow supports manual dispatch; ordinary pushes to a non-main
feature branch do not trigger it. This is the normal offline shell/Compose/
Python/native-host-package/runtime-test/image-build workflow, **never a service
start or cloud deployment**; no new workflow or probe infrastructure was added.
The first run-list query was empty during indexing, but dispatch returned the
run URL and subsequent metadata confirmed the exact run; it was not dispatched
twice.

Initial metadata showed the first two jobs passing while the runtime job was
still building/testing. The bounded watcher subsequently exited successfully;
the coordinator inspected the completed exact-head metadata, all step
conclusions, real log summaries and the workflow source at `297dbe7` (not the
older workflow in the coordination checkout). **All three jobs succeeded:**

| Job | Actual native evidence |
| --- | --- |
| `azure-runtime`, Python 3.11 | **1346 passed, no skips, 34 warnings**. Includes all five files in the Windows command above, with native POSIX cases executed rather than credited as skips. Actual Docker runtime image built, never started. |
| `guardrails` | **438 passed, 4 skipped, 1 warning**; shell/ShellCheck/dummy-secret Compose checks passed. The four skips explicitly delegate Linux Python 3.12 package controls to the separate packaging job. |
| `azure-host-package`, Ubuntu 24.04 / Python 3.12 | **4 passed, 10 deselected, 1 warning**, plus locked packaged imports, actual candidate artifact construction and the negative candidate-install gate. No host install or service/cloud call. |

This closes the recorded **offline native test/package acceptance**, not
actual mounted/private file controls, supported real source history, actual
approval or market-open closure. Do not repeat the same accepted code review
or dispatch another run merely because work moves to the laptop. Later code
changes need appropriately scoped fresh acceptance; a documentation-only
descendant does not change the tested implementation SHA.
No PR, main promotion, Azure/Oracle/broker action, real private confirmation
or deployment occurred during this stage.

**Portable code-branch documentation checkpoint:**
`8441e4299a6e87e2b1e60df2c031dcf4e7876d94`, independently matched to the
remote carryover branch. Its direct parent is tested implementation `297dbe7`;
the coordinator verified the complete intervening diff changes only the bot
README and reliability product spec. Both record this native outcome and the
remaining real gates; their existing attribution task remains waiting.
The child reported its worktree clean and taskboard check/build successful
(5 projects, 52 tasks, 18 documents), then stopped at this checkpoint.
The tested code remains **`297dbe720367c3f96a87cf6dab774a19608d9ee4`**;
do not relabel CI as having tested the newer docs-only commit.
Released remote main was rechecked unchanged at `053ce752`.

Resolve the latest remote heads before continuing; `10b34df` is an evidence
checkpoint, `251e1fa` is incomplete WIP and `297dbe7` is native offline-accepted
implementation awaiting release/operational acceptance, not a promise any
remains the newest revision. Treat later commits according to their recorded
validation status, never as release approval. Local uncommitted edits and
running agent processes do not travel
through Git. Do not merge this older coordination branch wholesale into the
runtime branch; transfer only reviewed, relevant documentation changes when
needed.

### Latest decision and implementation frontier

**Current direction:** the user has accepted a new execution/performance
period requiring a freshly verified stock-flat/order-free broker boundary. This replaces
the initial Oracle-import/automatic-carryover requirement, not the same bot,
strategy, five symbols, risk/currency checks, single ownership or safe-stop
rules. The following carryover investigation is retained historical evidence;
it must not be reintroduced as a clean-launch prerequisite.

The user previously wanted the **same bot**, unchanged strategy, five-symbol scope, risk
limits and history. Only bot-owned stock carryovers and associated orders may
be closed automatically at regular market open; unknown ownership blocks and
unrelated holdings/FX cash remain untouched. Requiring manual liquidation is
not the selected solution.

The bounded source check found that retained order identities/current net
quantities alone do not certify position origin through downtime. This is a
supported-contract limitation, **not evidence that actual Oracle history is
incomplete**. After that finding, the user explicitly selected **initial private
exact-cutover confirmation**, rather than reconstructing an authoritative
opening inventory and complete execution coverage.

That narrow trusted confirmation and first-owner exit-only flow was implemented
and native offline-accepted at the revision above. Its then-next steps were
actual supported source recovery, private attribution, reviewed-main release
and operational acceptance. Those carryover-specific steps are now deferred,
not clean-launch prerequisites or a new speculative implementation cycle.
The eventual operator must privately review the **actual** account, stock
contracts, quantities and associated order lifetimes; confirmation must bind to
fresh state and the intended owner/broker generation. The choice of approach is
**not** an actual position review, a generated approval or authority to submit
orders now. Changed/stale/foreign state blocks; do not invent ownership, reuse a
stale confirmation or quietly weaken the entry fence.

The implementation session on the PC was instructed to continue on its existing
branch and publish meaningful checkpoints. At `10b34df` the new runtime path
was **unimplemented**; `251e1fa` was partial WIP and `297dbe7` is the completed,
native offline-accepted implementation awaiting release/operational acceptance. Consult
later branch notes for current state. Preserve original E0/decision-time FX/risk/calendar,
same-session recovery, protective orders, idempotent partial-fill/retry handling
and shared flat-and-settled shutdown/backup/deallocation checks. Offline
implementation, reviewed-main release, installation and observed operation
remain separate milestones.

### Actual operational checkpoint

| Area | Latest recorded evidence and limitation |
| --- | --- |
| Azure VM | Fresh **2026-12-12 05:40:25 UTC** read-only instance view: `vm-strategylab-paper-eus` in `rg-strategylab-paper-eus` is **PowerState/deallocated**; no VM mutation occurred. Earlier December 9 observations remain historical; the successful CLI projection is `instanceView.statuses`. |
| Controller | Fresh December 12 nonsecret reads retain disabled timer / `heartbeat-only`, Linux3.12/512MB/max1/noAlwaysReady, system-assigned private package storage, HTTPS and disabled ingress. Supported function list returns empty. Scoped role assignments read back, not MI execution/alert proof. Platform site `Running` is not a published controller. No package/publication/activation or trading job performed. |
| Code release | Clean-first-install PR #5 merged **December 12 05:48:55 UTC**, verified remote main `d0b750f`; all three PR jobs in `48937783907` succeeded at actual head `2f667fc`. Main tree equals feature tree. This updates GitHub source only, not the installed host. |
| Destination preparation | Cold resources/IAM, data mount, native reviewed-source host helper, seven vault entries, actual bot image and pinned Gateway image, and scoped VM-MI positive/negative checks completed as recorded below. No destination bot/Gateway container or broker start has occurred. |
| Oracle and account | Last Oracle native UI showed **Stopped** after the operator's Start returned HTTP 500 **InternalError / Out of host capacity**; not refreshed on December 12. No retry. User accepted fresh Azure history and now **confirms the chosen cash reset posted**. Actual account/effective amount/currency/time, positions/orders/settlement and new E0/FX remain unverified. No agent reset, liquidation, cancellation/adoption or trading action. |
| Private input | Existing Supabase HTTPS endpoint saved and shape-validated **December 8 23:05:26 UTC** without displaying it. Root private policy/configuration/hydration is not installed. Do not request the seven vault values again. |
| Remaining operational gates | Separately reviewed migration of the existing initial-only host helper to released main, genuine private genesis authorization and final host settings/ruleset/calendar/hydration/mount/failure checks; operator-private Functions publication, actual quota/MI/activation and delivered alerts; fresh exclusive paper-account flat/order-free/settled proof, reset details and CAD/full mixed-currency replay/admission. Initial Oracle import/carryover attribution is deferred; subsequent complete recovery/backup is not waived. |
| Observation and budget | **0/3 complete eligible Azure sessions**; permanent unattended arming separate. Conditional **$49.85510080** launch forecast is not a cap or a guaranteed schedule. Preserve history and unsafe-stop priority; disks/IP remain billable. |

Task-scoped commissioning/cutover and controlled Oracle recovery are already
user-authorized; do not restart generic permission, quota/support, installation
or accepted-code audit loops. Private operator publication, possible IBKR
verification and actual alert receipt still require the human when reached.
No late ORB catch-up, fabricated clocks/grants, new symbols or real-money trading.

**Earlier Oracle access clarification, December 9 UTC:** after initially selecting
SSH-only access, the user confirmed that Oracle Cloud Console can also be
opened on the PC. The coordinator opened its public sign-in page; private
operator sign-in and an actual source console connection are still pending.
No Oracle power, connection-resource, key, network or guest change occurred.
SSH remains disconnected and does not itself provide pre-boot control.

The next operator action is to sign in privately and open the stopped source
instance's details, **without Start/Reboot**. Inspect its actual image/platform
and console options before selecting a recovery method. Oracle's supported
[Cloud Shell serial-console procedure](https://docs.oracle.com/en-us/iaas/Content/Compute/References/serialconsole.htm#creating-instance-connection-cloud-shell)
is under **OS Management / Resources -> Console connection -> Launch Cloud
Shell connection**. It automatically creates a console connection and
temporary key; the agent does not need the operator's VM private key.
This procedure has not yet been executed or shown available for this instance.
Do not delete an existing console connection, grant permissions, change the
VM's SSH credentials or boot it merely to force an unavailable option.
A separately supported local-console connection requires operator-owned private
key handling and specific approval before any agent creates access.
An attached console
alone does not prove that the next boot cannot autostart application services;
establish the actual nonproducing recovery path before starting it.

**Subsequent actual console inspection, December 9 UTC:** the operator signed
in privately and opened the source instance. Read-only inspection confirmed
**Stopped**, shape `VM.Standard.E2.1.Micro`, 1 OCPU / 1 GB, UEFI64,
paravirtualized boot/data volumes and Secure Boot disabled. The actual
distribution/bootloader and guest startup coverage remain unverified.

Under **OS Management -> Console connection**, **Launch Cloud Shell connection**
is disabled; its cause has not been established. **Create local connection**
is enabled. The coordinator opened that preparation panel only, following the
supported local alternative in the Oracle reference. It defaults to generating
a console key pair and requires private-key download before **Create console
connection** enables. The agent downloaded/read no key, submitted no creation,
and changed no permission, guest setting or VM power state. Do not interpret
the disabled Cloud Shell button as proof of a particular IAM/region/state cause.

The next step at that checkpoint was a supported diagnostic console with the
operator handling its private key privately. This is separate from changing the
VM's ordinary SSH keys, authorizing a recovery boot or proving that application
autostart is prevented. That attempt failed as recorded below.

**Actual local-console refusal, December 9 UTC:** the operator attempted
creation and reported the API error, independently confirmed in the native UI:

> Cannot create an instance console connection for a stopped instance detached
> from a hypervisor

The remainder directs starting the instance to reconnect it to a hypervisor,
then restarting for debugging, and explains that long-stopped instances may be
detached. **Do not follow that normal-start suggestion:** preventing the old
bot/Gateway from autostarting is precisely the unresolved prerequisite.
This rules out the proposed pre-boot-console route for this actual state.
The agent did not retry creation through another tool, download/read a key or
start the VM. After closing the failed preparation panel, the console table
explicitly showed **no console connection**. Any key downloaded privately by
the operator is not an established console credential and must stay out of Git.

Further read-only inspection found the original **47 GB boot volume Attached**
and **no attached data/block volumes**. The selected root compartment's San Jose
instance list contained **one instance total**, the stopped Always Free source;
there is no existing helper in that inspected list. This does not inventory
other compartments/regions or establish total unused storage/capacity.

**Proposed fallback, not yet approved or executed:** keep the original VM off,
use one clean stock-image helper in the **same availability domain**, and attach
a **clone** of the original boot volume as a data disk, never as the helper's
boot disk. No bot/Gateway installation or broker credentials are needed on the
helper. Never boot the copied bot disk or reboot a helper with unresolved
source/clone filesystem-identity ambiguity.

Oracle documents [boot-volume cloning](https://docs.oracle.com/en-us/iaas/Content/Block/Tasks/create-clone-bv-boot-volume.htm)
as a same-region/availability-domain/tenant point-in-time deep copy and
[boot-volume data attachment](https://docs.oracle.com/en-us/iaas/Content/Block/Tasks/attach-compute-boot-volume-attachment.htm)
for offline recovery. Preserve the original and account for crash consistency:
do not assume that mounting an unclean filesystem without journal recovery
shows every durable record. Any required filesystem recovery belongs on the
copy, never the original, before validating/copying the complete durable trees
and SQLite WAL/SHM evidence. Do not execute code or export credentials from the
copied filesystem.

This fallback needs approval for the helper/copy and private operator SSH
handling. Check the actual **Always Free eligibility, home region, existing
boot/block allocations and available capacity** before any creation.
[Oracle's published allowance](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
includes up to two E2.1.Micro instances and 200 GB combined boot/block storage
in the home region; that is not proof this account can allocate them now or
that a generic cost estimate is zero. No paid upgrade/resource, new IAM,
deletion or normal source boot is authorized by this proposal. Once a clean
helper is available, make the source copy rather than allocating a stranded
copy first; retain explicit cleanup/restore evidence for any actual resources.

**Superseding operational decision, 2026-12-09 01:28 UTC:** the user cancelled
the helper/copy approval form and proposed starting the original VM, connecting
over SSH and exporting. The coordinator acknowledged that requiring a
zero-autostart helper was more restrictive than a controlled recovery requires.
Market closure reduces ordinary strategy activity but does not guarantee no
broker connection, order cancellation/queuing or local journal writes.

After that explanation, the user explicitly approved **one controlled
off-hours start of the original Oracle VM**, accepting that existing containers
may autostart and connect to IBKR. This approval is not permission to bypass
ownership, risk or shutdown guards, force-stop an unsafe process, change code
or submit orders against an unseen inventory. The helper/copy proposal is
**not selected or authorized**, and no such resource was created.

The earlier blanket no-normal-boot instructions describe the abandoned
zero-autostart route, **not the newly approved controlled-start mode**.
Never describe this new mode as read-only or guaranteed nonproducing.
At **2026-12-09 01:28:05 UTC / December 8 20:28:05 ET**, a fresh read-only check
verified Azure `vm-strategylab-paper-eus` **PowerState/deallocated** and confirmed
the clock was outside weekday 09:25-16:05 ET. Controller flags were not read;
no Azure start/activation occurred.

Native Chrome navigation reached the correct source detail page and freshly
confirmed **Stopped** with **Start** available. The committing Start clicks
were interrupted by physical user input. Fresh observation after the attempts
still showed **Stopped**; **no completed agent Start or Running state was
observed**. Yield to the operator rather than competing for Chrome: the next
step **at that checkpoint** was for the operator to complete the approved Start once, wait for
**Running**, then connect their own SSH terminal as `ubuntu` and
`cd /opt/strategy-lab`. Reuse terminal canvas `oracle-storage-metadata`;
the agent has not acquired/read an SSH key. Do not infer guest or broker
readiness from the cloud Running label.

Use read-only stack/source/broker checks first; obtain the required fresh
broker review and action approval before stopping writers through the supported
harness. Export complete durable state consistently, not live-copy individual
SQLite files while writers continue. Record the actual power/stack result next;
an interrupted or uncertain Start must be inspected, never blindly repeated.

**Subsequent operator start failure and clean-start question, December 9
01:36 UTC:** the operator attempted Start and reported HTTP 500:

```json
{"code":"InternalError","message":"Out of host capacity."}
```

Fresh read-only native inspection after the report still showed the correct
Oracle instance **Stopped** with Start available. The error concerns host
allocation, not evidence that the original disk/data was deleted or corrupted.
No SSH, export, guest/broker activity or successful start is verified.
The one approved attempt has now been taken by the operator; **do not retry
automatically**, create the unselected helper/copy or delete any source resource.

The user asked whether Oracle data recovery can be skipped and Azure run fresh.
**This is a scope question, not a selected clean-start decision.** A new
execution/performance history can be designed independently of Oracle recovery,
while leaving the original instance/disk untouched for later recovery. It is
not the same as continuing the old journal and cannot claim uninterrupted
execution, risk-state or unpublished-outbox/reporting continuity. Existing
published Supabase history must remain intact and distinguishable from the new
period; do not overwrite it or manufacture missing history.

The clean boundary must include a fresh complete broker reconciliation:
**no open stock positions, no working orders and no unresolved executions**
in the selected paper account, with Oracle still inactive. Existing FX cash
need not be erased, but normal currency/equity/risk checks still apply.
Starting with empty local files does not remove IBKR-held positions/orders.
If carryovers remain, the blank bot must not infer ownership, cancel/adopt them,
or open overlapping exposure. Their resolution needs a separately agreed
supported route; the previous automatic-close requirement is not silently
waived and no manual liquidation/account reset is authorized by this question.

Source inspection, not a runtime experiment, confirms this is **not currently
a turn-on-with-empty-directories option**. Released `053ce752` and tested
`297dbe7` retain authenticated recovery adoption and inherited-store checks:
`deploy/ibkr-docker/azure_resume.py` restores an exact adopted set;
`vibe/trading_bot/core/azure_session.py` verifies it and
`assert_pre_store_current()` refuses a missing inherited durable store with
**"a fresh journal is forbidden"**. A clean installation therefore needs an
explicit supported initialization/identity boundary and appropriate acceptance,
not disabled checks, a fabricated recovery set or deleting fences/journals/E0.
No such implementation or deployment was performed.

Even if a clean start is selected, existing host-policy/private hydration,
controller publication/quota/MI/alert, currency/risk and eligible-session
commissioning gates remain. No claim is made that choosing this route makes
Azure ready for the next open. **0/3 complete validation sessions** still stands.
Next agree whether to retain migration/automatic carryover continuity or begin
a genuinely new period from a verified clean broker boundary; leave both
trading hosts unchanged while that direction is unresolved.

**Subsequent confirmed direction, December 9 01:43 UTC:** the user agreed to
the history boundary and offered to reset paper balance for a cleaner start.
The choice is now **clean Azure first installation**, not still an unresolved
migration choice. Oracle recovery can be pursued separately later; retain its
original instance/disk and published Supabase history. Do not start/delete
Oracle, treat old account exposure as adopted, or keep automatic carryover
recovery as a launch prerequisite. The prior carryover implementation and
its acceptance remain useful preserved work, not the active launch dependency.

Balance reset is **optional and operator-owned**, not needed to authorize
writing the offline initializer. No amount has been selected, no request has
been submitted and no reset/position close/cancellation has been observed.
Do not change base currency, erase FX cash, scale risk or interpret the offer
as permission to operate the account.
The [official IBKR Client Portal guide](https://www.ibkrguides.com/clientportal/accountmanagementforpapertradingaccount.htm#reset)
explicitly states **resetting does not close existing positions**.
Its [regular-account FAQ](https://www.interactivebrokers.com/support/faq/content/reset-dollar-amount-paper-trading-32644862)
says requests should be submitted before **16:00 EST** to take effect next
business day. The user is already past that cutoff; do not promise an immediate
reset or its effect by the next market open. Verify the actual broker-reported
amount, currency and completed status if the operator chooses this option.

Before any entries, obtain a fresh complete actual-account reconciliation of
stock-flat inventory, no working orders and no unresolved executions, under
the correct paper account/client/connection generation and exclusive owner.
A reset confirmation, screenshot or operator statement alone is not the runtime
broker proof. Any remaining holdings/orders block the clean route; do not
silently liquidate, cancel, classify them as unrelated or bypass the gate.
The new period's normal warm-up establishes its actual equity/FX baseline;
never reset an existing session's E0 or daily fence to gain admission.

The coordinator started **Azure clean first start** in its own main-based
worktree, session `1946f268-519c-450a-b09a-711e12ca020c`, initially assigned
`wenting-luo2993-redesigned-system`. The worker must verify its actual clean
base and publish meaningful feature checkpoints, then report exact remote/code/
docs SHA and acceptance. **At assignment there is no verified remote checkpoint
or completed implementation.** Do not read/write its worktree from this older
coordination checkout; use its reports and eventual verified remote revisions.

The offline objective is a minimal explicitly authorized genesis/identity
boundary integrated with current host/controller/owner/store lifecycle:
initialize the real required stores default-closed, preserve old reporting,
refuse nonvirgin/ambiguous/replayed initialization and keep normal recovery
default. Missing/corrupt recovery must never select fresh initialization.
Subsequent backup/restore, partial/crash handling, broker/risk/FX/session entry
and flat-settled ordered stop/deallocation rules remain unchanged.
No new cloud service/IAM/resource, live private input, reset, broker/cloud start
or release is part of this offline assignment. Actual commissioning and
**0/3 full eligible sessions** remain separate.

**Operator reset request pending, December 9 02:11 UTC:** the operator now
reports having submitted the paper-balance reset; the request was received but
will execute next day. This supersedes the earlier "not submitted" observation,
not the clean-history choice. The exact broker-effective time, chosen amount/
currency and completion have **not** been independently verified.

Continue the bounded offline first-install implementation; do not wait on the
reset to write/test code. Before any real first-session admission, verify that
the chosen reset has actually posted, then reconcile the actual account,
positions, working orders and executions and establish the new period's normal
warm-up equity/FX baseline. Do not initialize trading against the old balance,
assume request acceptance is completion, promise a particular market open,
or later rebase an already-admitted session to accommodate the reset.
No need to re-request or retry the reset or the failed Oracle start.
The worker's published operator contract now incorporates this pending-reset
gate. That is documentation acceptance, not proof the reset has posted.

**Clean-first-install offline acceptance, December 9 UTC:** the coordinator
verified actual remote main is still
`053ce752f1a0ef21d15436724a46e71013ab3ce0` and the clean-install feature head is
**`2f667fc2a07301b2e9ac9cbc8e342be546fc556b`**. Its direct parent is accepted
code **`f861baf196b5f17ded696424abc9b17e8752ba50`**; the complete intervening
diff changes only the bot README, deployment README and reliability spec.
The new branch is **`origin/wenting-luo2993-azure-clean-first-start`**, not its
initial app-generated name. The worker reports its worktree clean and has
stopped at this pushed checkpoint; no background trading/service was started.

The coordinator read the bounded integrated production delta, the actual
first-install/normal-restore and broker refusal tests, and the
[operator procedure](https://github.com/Wenting-Luo2993/strategy-lab/blob/2f667fc2a07301b2e9ac9cbc8e342be546fc556b/vibe/trading_bot/README.md#explicit-new-history-first-install).
That review established no blocking finding. Identical reviewed root/cloud
authorization binds the new lineage/namespace, selected account, unchanged
reporting identity, client201, policy/release/image and owner generation/session/
grant. Create-only cloud claims and durable local intent/start/commit records
initialize the real six stores, existing fence and risk schema default-closed,
without fabricated recovery or E0. Existing actual-account flat/settled,
generation, owner and entry guards remain before management/entry producers.
Prior-period fills remain settlement evidence, not new performance replay.
Normal complete recovery retains genesis and is still the default; missing
recovery never selects fresh initialization.

The full first-install-to-normal-restore test exposed a coupled SQLite backup
issue: a copied WAL-mode header caused read-only restore to create unmanifested
sidecars. Only **backup copies** are now sealed in standalone DELETE mode before
hashing; source databases/rows and exact-set guards are not reset or weakened.
The native test goes through actual seven-database/Gateway/log snapshot,
manifest, host archive/promotion and subsequent normal runtime.

The coordinator independently inspected the exact-head metadata, all job/step
outcomes, actual log summaries and source workflow for
[Deploy Guardrails run 48211727098](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48211727098),
completed **2026-12-09 02:20:38 UTC**, event `workflow_dispatch`, code `f861baf`:

| Job | Verified native outcome |
| --- | --- |
| `azure-runtime` | **1330 passed, no skips, 34 warnings**. Actual image built, never started: `sha256:9aa7ca3b3c486a7fcd7c5513fe75836f3412adb0cd3c53012046b8c472ca3f9f`. |
| `guardrails` | **457 passed, 4 skipped, 1 warning**, with successful shell, ShellCheck and dummy-secret Compose checks. Packaging controls run separately. |
| `azure-host-package` | **4 passed, 10 deselected, 1 warning**, plus real Python3.12 packaged imports and candidate-install refusal; no host install or service/cloud call. |

Earlier code/run `754fff7`/`48209647294` had two runtime failures;
`3b3c815`/`48210559814` had five. Neither is acceptance. Their fixture corrections,
the real backup-copy fix, exact commands and supporting Windows/WSL results
remain in the
[published reliability contract](https://github.com/Wenting-Luo2993/strategy-lab/blob/2f667fc2a07301b2e9ac9cbc8e342be546fc556b/docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#new-history-first-install-contract-december-9).
Windows **190 passed / 179 native skips** and the narrow WSL backup reproduction
are supporting evidence, not native substitutes. The worker's broader local
deployment collection lacked `azure.functions`; native deployment CI supplied
that environment. Its taskboard check/build reports **5 projects/52 tasks/18
documents**, versus this coordination branch's **51 tasks**; do not confuse
branch-specific task records or credit the docs successor with code CI.

**Next frontier:** reviewed-main release of the accepted clean-install code,
then genuine root/package/UID/mount/image/private configuration, independent
alert/MI and controller/Functions commissioning. Verify the selected reset has
actually posted before first-session equity/FX and fresh correct-account/client/
generation/exclusive-owner stock-flat/no-orders/settled proof. CAD observed-total
freshness/full mixed-currency replay remains uncommissioned; choosing genesis
does not bypass it. Classify new Gateway settings and verify complete stopped-
writer backup and bot-before-Gateway stop before trusting daily recovery.
No new PR/main promotion, installation, reset, private/cloud/Oracle/IBKR action,
container/service start or eligible Azure session occurred in this work.
**0/3 full eligible sessions** and separate permanent-arming approval remain.
Do not restart the accepted offline review merely because devices change.

### What Git does not transfer

- **Authentication:** sign into Azure privately on the laptop and verify the
  approved subscription. Do not copy token caches or put credentials in Git/chat.
  Oracle access must use the operator's own securely available key or supported
  private console access; agents do not acquire/read the private key.
- **PC-private inputs:** the protected operation directory under the PC's
  `%LOCALAPPDATA%\StrategyLab\AzureInputs` contains local private input/metadata,
  including `host-endpoint-input.json`. The operator may transfer needed files
  through their own encrypted device-to-device channel, not this public
  repository. Otherwise reconstruct metadata from fresh approved Azure reads
  and collect only missing nontransferable input privately. Adapt local pointers
  to the new device; do not assume PC absolute paths work on the laptop.
- **Session artifacts:** local SQL, `plan.md`, terminal/browser tabs, raw logs,
  private ARM exports and one-off completed scripts are not the handoff source
  of truth. Sanitized outcomes, hashes, dates and canonical source locations are
  recorded here. Cloud disks/root intent journals persist independently of the
  PC; missing required proof must be re-established, not guessed from prose.
  Never blindly replay a consumed installation/preparation intent or reset it.
- **Runtime/package inputs:** rebuild or inspect from the actual reviewed Git
  revision and existing native tooling. Do not substitute Windows-built wheels,
  placeholder settings, a candidate ZIP, empty journals or fake history.
  Actual position snapshots, confirmations, SAS URLs and private publication
  material stay private and are never checkpointed into Git.

Before handing control to the laptop, stop PC work cleanly after its latest
checkpoint is pushed. Do not let two agents concurrently commission the same
cloud/account state. Stopping the PC does **not** stop cloud resources; refresh
actual state before acting. Recreate local tools as needed, not cloud resources
or the seven vault entries merely because the operator changed devices.

### Checkpoint rule for the rest of this work

At each meaningful implementation/operation/decision checkpoint, record the
exact source revision, nonsecret procedure, observed result including failures
and corrections, validation performed, remaining blockers and next action.
Keep planned, locally implemented, released, installed and operationally observed
states distinct. Commit focused changes, push the appropriate feature branch
and verify its actual remote SHA. Label incomplete/untested WIP explicitly;
never force-push, include unrelated dirty files or publish sensitive artifacts.
The carryover branch maintains its implementation frontier; this coordination
branch maintains operational decisions and the device handoff.

Suggested laptop kickoff:

```text
Continue the existing Azure paper-bot work. Fetch the latest
wenting-luo2993-backtest-continuation branch. First read
"Cross-device continuation: start here" in
docs\trading-bot-mvp\ibkr-integration\2026-12-05-azure-scheduled-paper-bot-design.md
on that branch, then resolve the recorded clean-first-install runtime branch
and verified published checkpoint. The user accepted a new history period;
Oracle import/automatic carryover recovery is not a launch prerequisite.
Keep the prior carryover branch as evidence, not the active runtime task.
Preserve the recorded approvals, private-input and trading safety boundaries.
Refresh actual state and keep meaningful checkpoints documented and pushed.
```

## Current execution plan (updated 2026-12-09 UTC)

The user requested an execution-focused plan rather than an accumulated
research queue. Research/dashboard expansion, experiment reruns and runner
optimization are **deferred**, not complete and not Azure launch prerequisites.
The old PC/laptop cutover is historical; Azure is the only selected destination.

| Order | Work | Current state and exit |
| --- | --- | --- |
| 1 | Finish the approved private-publication preparation | Complete offline at `dbc12f6e`; live publication remains an operator-only private-terminal step and has not occurred. |
| 2 | Accept that committed change once | Complete: one bounded seven-file review, independently inspected exact CI and 45 local focused controls. No blocking finding; accepted B3/B4/B5 not reopened. |
| 3 | Close the finite offline release gates | Access, inputs, 39-create-only preview, static dispositions and source-backed budget planning complete. Three-session forecast $49.85510080 is conditional, not a billing cap. User approved skipping support and moving actual Flex quota verification into unarmed commissioning before controller reliance; no quota pass claimed. |
| 4 | Obtain approval and commission an unarmed Azure destination | Cold/foundation/native host installation and private seven-target vault entry complete. After-close batch built the actual main053ce752 bot image, prefetched the exact pinned Gateway and passed scoped VM-MI Blob allow/deny and vault-metadata checks at 21:24:51 UTC. VM deallocated21:25:38, freshly reconfirmed21:27:11; zero containers, timer disabled/heartbeat-only. No secret values requested. Pinned private host configuration/hydration, actual Functions quota/MI/activation, complete private restore and delivered monitoring remain open. |
| 5 | Migrate installed helper to released clean installation, then commission exclusive account/risk ownership | PR #5 merged to main `d0b750f` after exact-head native PR run `48937783907` succeeded; source tree/parents/remote main verified. Host remains installed `053ce752`; initial installer refuses existing controls, so supported reviewed migration is next. User confirms reset posted; fresh actual account/reset details, stock-flat/no-orders/settled/E0/FX proof remain. Oracle import/carryover is deferred. Existing host/controller/CAD/full replay and stop/backup gates remain; no install/start or eligible session occurred. |
| 6 | Observe three complete eligible sessions, then explicitly arm | **0 of 3 observed** on Azure; no unattended operation is armed. |

B3, B4 and corrected B5 code are **accepted offline**, not three passed
operational launch buckets. The publication policy and offline preparation are
accepted; actual activation remains uncommissioned. The current conservative
launch-month scenario below is **$49.85510080 for three eligible sessions**,
including commissioning/failure allowances and worst-duration scheduled
Functions runs. Its measured seed and explicit growth/copy assumptions are
documented; future bounds and actual commissioning remain unverified. Earlier
$49.08/22-session and $50.28/23-session estimates remain historical pricing
evidence, not current guaranteed admissions under the selected $50 envelope.
An overall completion percentage would conflate code, approvals and unobserved
operation; report these concrete milestones instead.

The user subsequently authorized task-scoped end-to-end commissioning and the
first eligible paper session, including controlled source recovery. Earlier
installation/import-only permission limits below describe their historical
batches, not a reason to request routine Azure permission again. This is not
authority for unrelated subscription changes, real-money trading, implicit
inherited-position/order cancellation, history resets or permanent unattended
arming. Private operator-only publication and actual operational proofs still
apply. The after-close non-trading result below does not start a new
implementation, research or audit campaign.
Preserve the existing task IDs, accepted evidence and B1-B6
exit criteria below. Necessary mixed-currency replay is an existing engineering
acceptance gate, not permission for new strategy research or data acquisition.

## Frozen launch blockers (2026-12-06)

**User-directed scope freeze, version 1.1:** work only on the six blockers
below. The original freeze waited for recovered logging root/parent/first-active-
file binding and its CLI/factory/application-owner integration. That task is now
accepted at source `57bc810c9404f7ba5dfb8dc909319f28a0813faf` after one
proportionate integrated review; it is not deployed. The integrated B3 offline
state/backup/shutdown and B4 controller/daily-host batches are now accepted
below, not new ownership audits or completed operational launch gates.
Version 1.1 changed only B3's backup ordering, explicitly approved below.
**December 9 initial-install amendment:** the user subsequently accepted a new
Azure history period. B1/B3/B6 therefore permit an explicit supported clean
genesis instead of requiring Oracle import for the first installation, provided
the real paper account is stock-flat/order-free/reconciled and the new lineage
is explicit. This does not waive ongoing B3 preservation/complete backups,
normal recovery, B2 currency/risk, B4 safe stop or any other operational gate.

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
| B3 | Recoverable state and truthful ordered shutdown | Finish a practical inventory of the configured bot/Gateway stores and actual write sources needed for restore. Preserve journals, risk/indicator state, logs and Supabase identities/outbox history. Create a verified provisional pre-stop bot checkpoint; freshly reconcile flat/settled exposure, actually drain/join and stop bot before Gateway, and verify both stopped. Then capture, verify and upload the complete stopped-writer bot/Gateway recovery set before any successful receipt/deallocation. Any failed or uncertain step preserves history, alerts, leaves allocated and prevents automatic resumption. Existing record: `reliability-azure-lifecycle`. |
| B4 | Safe external scheduling and deallocation | The existing controller handles calendar/DST, duplicate or late jobs, ownership loss, exact-session/boot/revision receipt expiry/replay, and ambiguous ARM results. Deallocate only from verified safe-stop evidence; otherwise alert and leave allocated. Independent failure/heartbeat alerts and pause work. A budget is not authority for unsafe shutdown. Existing record: `cicd-azure-controller`. |
| B5 | Bounded, secure and cost-reviewed Azure preparation | Accepted IaC/code unchanged; static/access/input/preview/budget planning complete. User approved no support prerequisite: verify actual Flex quota during specifically approved unarmed commissioning, before controller reliance. Reviewed-main/resource/IAM approvals and actual MI/activation/restore/monitoring proof remain. Three-session $49.85510080 is conditional, not a cap. Preserve trust boundaries, Supabase, all history and safe-stop priority. Existing records: `cicd-azure-infrastructure`, `execution-azure-prepare`. |
| B6 | Approved exclusive cutover and observed operation | For the selected clean installation, retain actual Oracle-inactive evidence and privately configure the reviewed genesis, then freshly verify the stock-flat/order-free/reconciled paper account before approved destination admission. No implicit cancellation/liquidation/adoption or history deletion. Preserve all new history and normal recovery; never run both hosts or automatically fail back. Retain three complete eligible sessions with reconciliation, persistence, EOD/backup/stop/deallocation evidence, then obtain explicit unattended-arming approval. Existing records: `execution-azure-cutover`, `execution-azure-shakedown`, `reliability-azure-arming`. |

These are six acceptance buckets, **not six new duplicated task records**.
Existing task IDs, historical failures, accepted fixes and retained regression
tests remain intact. Code preparation, unarmed provisioning, paper entry and
unattended arming are different milestones: a later operational observation is
not a prerequisite for writing code, and an offline pass is not permission to
trade. Live commissioning and private actions retain their existing approvals.

### Approved B3 ordering amendment

The user explicitly selected `stopped_writer_backup` in the coordinator's
December 6 decision. This **supersedes** the original version-1 condition that
the full bot/Gateway recovery set must precede final SDK teardown. No reliable
completed live Gateway checkpoint has been established; public IBC inspection
is not pinned-image/private Gateway commissioning or proof that none exists.

The revised order is a verified provisional bot checkpoint, fresh flat/settled
checks and entry fence, actual joined/drained bot-before-Gateway stop, verified
both-stopped state, then a complete stopped-writer backup verified/uploaded
before any expiring success receipt or deallocation. The provisional checkpoint
does not certify the final set or capture callbacks that finish later.
The receipt attests the recorded safe-stop chain and final backup, **not**
a fresh live account observation after disconnect. Preserve pre-disconnect
freshness/generation checks; do not extend deadlines or relabel old observations.

Any checkpoint, drain, reconciliation, stop, backup, verification, upload or
deadline failure retains disks/history, alerts and leaves the VM allocated,
without a success receipt or automatic resumption. A partial/failed stop does
not prove both services stopped. Credential exclusions, concrete source/data/
order protection, CAD/replay and B1/B2/B4/B5/B6 requirements remain unchanged.
This approves design/code only, not a live Oracle stop, private import,
broker login, resource creation, main promotion or unattended arming.

### Integrated B3 review outcome

The coordinator accepted the bounded offline B3 v1.1 implementation at
`28325a250c1cd6122339bf10534a159460c77f05` after one integrated review of the
complete 17-file task and its application/host/recovery callers. The child
canonical handoff is `655f5426e7139b46a7bcb2cc2b8f06ae157cb7b4`; source-to-handoff
changes are documentation only. Its richer historical evidence remains in
that branch and is not replaced by this coordinator record.

The coordinator independently inspected the exact
[CI run 47737004660](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47737004660),
both jobs and every step, with **325 deployment / 1304 runtime checks, no skips,
1/34 warnings**, installed Blob 12.30.3 and build-only image
`sha256:c165b9325913519b7dadf2eb5435f76736a0a9b2adf6412ef020cb6b4535edf5`.
No image was started. All 45 committed host/snapshot/receipt cases plus 26
existing recovery cases were independently rerun on native WSL:
**71 passed, no skips**. Initial path/package/archive collection errors were
runner setup, corrected without changing source or tests. Actual SDK controls
were read and supported by exact CI, not independently rerun locally; synthetic
host/cloud boundaries and process-UID substitution are not private commissioning.

Accepted scope is the provisional checkpoint, retained fresh pre-disconnect
barrier, joined application stop, verified bot-before-Gateway host stop,
configured full stopped-writer snapshot/readback and expiring receipt/guest
barrier. No new B3 code blocker or ownership campaign was selected.
Gateway non-secret classification/cold restoration, actual caller integration
and independent delivered alerts remain commissioning/B4 requirements.
This is **offline code acceptance, not B3 launch completion or Azure deployment**.

Following that review, the selected batch was frozen B4: daily host/controller integration,
calendar/idempotency, ownership, successful stop-command and lost-response/ARM
reconciliation, pause and independent heartbeat/failure alerts. Preserve and
reconcile post-backup local receipt/control history during truthful next-start
adoption; do not erase it or pretend a changed disk matches the final set.
One integrated handoff/review is required, not per-helper audits. B1/B2/B5/B6,
CAD commissioning/full replay and all operational approvals remain unchanged.

### Approved B4 operation-status read amendment

The user explicitly approved the sole `approve_async_status_read` decision:
**code/IaC only**, add a separate custom read-only grant containing exactly
`Microsoft.Compute/locations/operations/read` at the dedicated Strategy Lab
resource group. All existing command-execution/start/deallocation rights remain
at the single VM. No blanket Contributor/Reader, subscription scope, additional
action or Managed Run Command switch is approved.

The current VM-only role cannot satisfy Microsoft's documented resource-group
async tracking contract. A `202 Accepted` is not completed stop-command evidence.
The coordinator independently verified the action name and `isDataAction=false`
using public Compute provider-operation metadata. The
[async permission guidance](https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/async-operations#permission-for-tracking-async-status)
requires resource-group-level tracking; the
[Action Run Command reference](https://learn.microsoft.com/en-us/rest/api/compute/virtual-machines/run-command)
shows a location-scoped status URL. The requested 2024-11-01 documentation
redirected to 2026-04-01: this is not pinned-version execution evidence or an
independently reproduced managed-identity 403.

The proposal recorded as pending in child canonical `96f5894` and coordinator
session state is now superseded by this explicit approval. This resumed the
same single frozen B4 batch. Actual identity access to the selected pinned endpoint
at the minimum scope must still be commissioned; insufficient access fails
closed and requires a new decision, not automatic permission escalation.
No live role assignment, resource creation, main promotion, private/broker/host
action or arming follows from this amendment.

### Integrated B4 offline review outcome

The coordinator accepted source
`b1f6a80b1625c4ee8e96b456ba796644855ecb14` after one integrated review of the
18-file controller/daily-host batch and its bootstrap, mount, credential,
shutdown and receipt callers. Canonical handoff
`643f745a45d7f4ecc9d35cd6e266d78838058ba9` changes only the existing design and
projects registry after that source. No blocking defect or new ownership audit
was selected; B3's bounded acceptance remains intact.

The coordinator independently inspected the exact
[CI run 47744353754](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47744353754):
full source SHA, both jobs and every step, **367 deployment / 1304 runtime
passes, no skips, 1/34 warnings**, shell syntax, ShellCheck, dummy Compose,
installed Blob 12.30.3 and build-only image
`sha256:74c20e7612e06761b03dbc13a173de2a6f35881613250c3ae6f41f6cb23a7c65`.
No image was started. Independently reran all four committed controller,
daily-resume, guarded-stop and recovery test files on native WSL:
**113 passed, no skips**, including 42 new B4 and 71 retained B3 cases.
The first runner exposed a Windows cryptography-wheel/native-Linux import
mismatch; selecting the existing native cryptography fixed the runner without
source/test changes or dependency installation. The final run used Blob
12.30.3. The child's overlapping Windows100 scope remains separate, not
independent coordinator evidence.

Acceptance covers bounded calendar/dispatch/intents, no POST replay, completed
stop-command and exact receipt/guest prerequisites, owner-lease tracking,
pinned status/Location result reads, pause and uncertain-result handling,
exact restored state with retained late local history, and ordered daily
startup without pull/build. Initialization is not entry or broker readiness.
These tests use controlled cloud/guest/UID boundaries and real temporary
SQLite/files; they do not commission the actual host, private Gateway, managed
identity, Automation packaging, alerts, account/FX or full-account replay.

The next selected batch is **B5 offline release readiness**, not another B4
review: resolve the existing six scanner findings under the retained security
gate, finish supported controller/dependency/policy and host-install packaging,
and refresh authorized read-only cost/preflight/additive what-if evidence.
The reported source49/0/6-skips and rawARM45/6/0-skips are not a passing security
gate. Actual endpoint/host/diagnostics/alert commissioning, CAD freshness/full
replay, private restoration, reviewed-main promotion and all creation/private/
source-stop/destination-start/arming approvals remain open. No Azure resource,
role assignment, cloud job, broker login or host action occurred.

### Approved B5 controller-runtime amendment

The selected Python controller has a concrete hosting-maintenance conflict,
not a new trading-code defect or ownership audit. The coordinator independently
read Microsoft's current
[Automation runbook types](https://learn.microsoft.com/en-us/azure/automation/automation-runbook-types)
and [runtime retirement policy](https://learn.microsoft.com/en-us/azure/automation/automation-runtime-retirement-policy).
Cloud Python is listed as 3.10; Automation support ends at community or base-OS
end-of-support, and retired runtimes receive no security updates. Python's
[authoritative lifecycle](https://devguide.python.org/versions/) lists 3.10 as
end-of-life on **2026-10-01**. Continued ability to run a retired environment is
not security-maintenance evidence. No cloud runtime was probed or vulnerability
severity inferred.

The user selected **Azure Functions with supported Python 3.12** in the runtime
decision form. This approves **design/code/IaC for the external controller only**,
retaining most reviewed controller code and all bot/VM/disk/receipt safeguards.
It supersedes Automation Python 3.10 packaging, not the accepted B3/B4 behavior.
Microsoft
[lists Python 3.12 as GA through October 2028](https://learn.microsoft.com/en-us/azure/azure-functions/supported-languages);
the [Flex Consumption plan](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan)
supports scale-to-zero with optional always-ready instances defaulting to zero.
The hosting amendment is approved, but the Functions plan/SKU, subscription/
region availability, package/runtime behavior, timer adapter, exact host/storage/
identity permissions, diagnostics, independent alerts and complete costs still
need B5 validation. Product capability is not deployment or managed-identity
evidence. Preserve VM-only execution and the separately approved dedicated-RG
operation-status read scope; do not silently broaden them.

Retaining Automation with a PowerShell 7.6 port or waiting for maintained
Automation Python were alternatives, not selected decisions. No EOL-runtime
risk acceptance, resource creation, live role assignment, cloud job, main
promotion, private/source/broker/host action or arming was approved. Continue
the existing bounded B5 batch, including host preparation, the six scanner
findings and authorized read-only cost/preflight work. Actual additive what-if
still needs genuine alert-recipient/public-SSH-key inputs. Preserve B1-B6 and
one integrated committed handoff/review; no new ownership campaign.

### Initial B5 review finding (closed by correction below)

The coordinator reviewed the committed 21-file B5 batch at
`a6537c4cd793fcc41cdb0d5e54500ba6d3cd96cf`; final
`b8970db1b8db77588f84f5ae99f2e489c833a9db` changes only canonical documentation,
projects and the infrastructure README. The review used committed objects,
not the implementer's live checkout, and found **one code-blocking package
validation defect**, not another ownership or trading-code campaign.

`prepare_azure_functions.py` installs the generated `requirements.lock`,
but shared host preparation checks only the Blob 12.30.3 direct pin. The
coordinator reproduced that actual lock generator accepting Functions 1.25.0
while committed Functions requirements specify 1.26.0. The builder's `-I`
import check still sees global site-packages; an ambient SDK can mask a missing
or wrong artifact dependency. A prebuilt `remoteBuild=false` package must not
claim its direct requirements were validated through that fallback.
The smallest correction is to verify the pinned SDK in the artifact and
exclude ambient packages from its import check, with focused missing/wrong/
masking regressions. That correction was assigned within this same B5 batch.

The original exact
[CI 47751988465](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47751988465)
remains successful: full source SHA, all three jobs and 27 step states were
independently inspected, including relevant execution logs. Its actual package
contains Functions 1.26.0 and Blob 12.30.3; native hash install, pipcheck,
ZIP roots/exclusions, decorator/import and candidate-install refusal passed.
Deployment/runtime tests report 393/1304 passes, no skips, 1/34 warnings.
The build-only image is
`sha256:3f6e2d8fcd4e60305d7ffdfcd67cb4a4e55984541484e64d8665009bc279b1d3`;
it was not started. The bad-input defect does not retroactively invalidate
that good artifact. The coordinator independently reran 68 native controls
without skips and separately 50 Windows controls with 18 native-only skips.
Missing SDK/transitive dependency collection failures were corrected only
in a session-local dependency target; no source was changed. Independent
Bicep compilation passed, with only an available-upgrade advisory.

No other code-blocking finding was selected. B3/B4 acceptance remains intact;
B5 acceptance awaits this one corrected source and its exact final CI, not a
new full audit. The child-reported source Checkov 67/9/6 and raw ARM 63/15/0
still retain unresolved findings and unknown severity, **not a security pass**.
FC1 provider/regional-memory quota, private OAuth OneDeploy publication,
genuine operator key/recipient/additive what-if and real host/MI/diagnostics/
query/email commissioning remain gated. The reported conditional estimate is
$49.08 for 22 eight-hour sessions but $50.28 for 23 under the same assumptions;
unknown growth and extra allocation are not bounded by that quote or the
budget. No resource, role, job, main, private/source/broker/host/start or
arming action occurred or was approved by this review.

### Corrected B5 offline code acceptance

The coordinator accepts corrected source
`38e100ef8feaede15468d562f57e198cd47591db` after the one integrated B5 review
and its sole focused correction. Final
`ab2b163575ef30a15ab30471e614feb89a8234b6` changes only canonical documentation
and projects. The builder now derives the direct SDK pin from committed
requirements, requires it in the artifact lock before pip, verifies installed
metadata/module containment and imports with `-I -S` and explicit artifact
paths. Shared host-only wheel validation and IaC remain unchanged.

The coordinator independently passed all **14 Functions controls on native
Linux/Python 3.12**, without skips, including four regressions exercising a real
ambient 1.26.0 SDK. These tests use synthetic wheel metadata and simulated pip
completion, not actual bad-wheel installation. An initial missing-pip-tooling
path was corrected using the located existing pure pip tooling and an owned
temporary venv only; no source or shared package was changed.

Exact
[CI 47922852254](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47922852254)
was independently inspected at the full corrected SHA: all three jobs,
27 step states and relevant execution logs. Guardrails report 393 passes/
four explicit Linux-3.12-only skips/one warning; those same four controls
pass in the native 3.12 packaging job without skips. That job also performs
the real exact-1.26.0 hash install, pipcheck, strict artifact import, ZIP
inspection and candidate-install refusal. Runtime reports 1304 passes without
skips, with 34 warnings. The build-only image is
`sha256:777ed1ea8032e7d7bd6d4a7a9068cb2cd4941da76000098e2b18f7dc8ea16a03`;
it was not started. Original B5 CI and the earlier independent 68-case scope
remain separate, overlapping evidence; B3/B4 acceptance is unchanged.

**This closes the offline code review, not B5 launch readiness or Phase 6.**
Security findings, FC1 provider/quota, private OAuth OneDeploy activation,
genuine operator key/recipient/additive what-if, complete cost and actual
host/MI/independent-alert commissioning remain open. The next bounded action
within B5 is source-backed, read-only resolution of the already-recorded
private publication route, or one finite policy decision if unsupported.
No workaround, SAS/public ingress, extra network spend, live assignment,
publication/job, main/resource/private/source/broker/host/start or arming
operation follows from this acceptance. No new code audit is selected.

### Approved B5 private-publication preparation exception

The bounded route investigation found that
[ARM package deployment is a service-side pull](https://learn.microsoft.com/en-us/azure/azure-functions/functions-deployment-technologies#secured-virtual-networks),
not client push to SCM. Public app ingress need not be opened for that reason.
However, the documented
[OneDeploy package source](https://learn.microsoft.com/en-us/azure/azure-functions/functions-infrastructure-as-code?pivots=flex-consumption-plan#deployment-package)
does not establish which credential authenticates a separate private OAuth
`packageUri`. Destination-container managed identity is not source-fetch proof;
this is an unverified contract, not demonstrated Azure rejection.

The user selected **design and offline preparation of one user-delegation SAS
exception**, instead of holding the OAuth-only route pending Microsoft support.
The eventual URL is HTTPS, read-only, scoped to exactly one reviewed
`released-package.zip`, and valid for **at most 15 minutes** with no automatic
renewal/authority extension. Keep the container private/nonanonymous,
`allowSharedKeyAccess=false`, app ingress disabled and destination MI/runtime/
VM roles unchanged. This supersedes only the prior prohibition on preparing
this specific SAS route, not operational approval gates.

Microsoft documents
[Entra-signed user-delegation SAS](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-blob-user-delegation-sas-create-cli)
and [permits it when Shared Key is disabled](https://learn.microsoft.com/en-us/azure/storage/common/shared-key-authorization-prevent#understand-how-disallowing-shared-key-affects-sas-tokens).
Any needed delegation-key permission is operator-only at the dedicated
Functions storage account; package read/upload permissions stay at the source
container and publication/read rights at the selected app. Verify exact
minimum rights separately; do not grant publication to the runtime controller,
use account keys, or add broad subscription roles.

The URL is a **bearer secret disclosed to ARM/the deployment service**. Prepare
private, redacted operator handling; do not print it to chat, Git, artifacts,
command lines or logs. Secure parameters alone do not prove resource-provider/
history/log secrecy. No SAS generation or private-value inspection occurred.
Exact Flex activation, expiry behavior and terminal status still need approved
commissioning; direct Blob upload is not activation and timeout is not success.
No new fixed-charge resource is proposed, but actual request/byte costs are
unmeasured, not a refreshed unconditional quote.

The existing implementer may prepare only the smallest operator procedure/tool
and directly required tests/docs within B5. No live token, IAM/provider/resource
change, upload/publication/job, public ingress/private-network spend,
main/private/source/broker/host/start or arming action is authorized.
Preserve accepted B3/B4/corrected-B5 code and remaining security/quota/what-if/
cost/CAD/host/independent-alert gates; no new audit campaign.

### Bounded publication-preparation acceptance

The coordinator accepted **offline preparation only** at source
`dbc12f6e0443ca57ecede85a3a73c161e71f1e2f`, final canonical
`205df197a01bed5863fa5bef5c83055ad986875f`, after one review of the seven-file
delta. Final source-to-handoff changes are canonical/project evidence only.
Accepted runtime, host/Functions builders, wheel locks and IaC are unchanged.
No code-blocking finding or further code audit was selected.

The workstation helper defaults to offline clean-reviewed-main/package-hash
preparation. Its future operator-only path binds a nonoverwriting uploaded
snapshot and full readback hash to one read-only HTTPS SAS within the original
15-minute attempt, including upload time; it does not extend authority, retry
publication or switch routes. The non-secret attempt journal precedes cloud
effects. Exact-ID runtime status, unknown/lost responses and late read-only
reconciliation are distinct from successful upload/build and from commissioned
operation. Private redacted bearer handling and service-history/log limits are
explicit; no actual secret or Azure authentication was exercised.

The coordinator independently inspected the full SHA, all three jobs and
27 step states plus relevant logs for
[CI 47928132856](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47928132856):
**438 deployment checks**, four explicit Linux-3.12-only skips in that job,
the same four cases executed/passed in native packaging, and **1304 runtime
checks** with no runtime skips. Python warnings are 1/1/34 respectively;
Node action deprecation annotations are separate. Native dependency hash
installation/pipcheck, strict artifact import, ZIP/candidate controls and
build-only image `sha256:4cc1492ab78ac500c0ff085dcffeeb6e16179c1e35c2de25405a939d1cc5435d`
were observed; no image was started.

The coordinator separately ran all **45 publication cases on Windows
Python 3.12 with actual Blob 12.30.3: passed, no skips**. These overlap CI,
not additional launch credit. SDK signing uses synthetic delegation-key bytes;
service responses/CLI identities are controlled fixtures. Initial collection
failed because the isolated archive omitted retained helper imports; adding
the exact committed import closure resolved this without source/test edits or
dependency installation. Exact-ID status fields match the documented
[deployment-status API](https://learn.microsoft.com/en-us/rest/api/appservice/web-apps/get-production-site-deployment-status?view=rest-appservice-2024-11-01);
actual Flex response-to-ID correlation and least-privilege rights remain gates.

Next is one consolidated disposition of the **existing** B5 release gates:
security findings, FC1 quota/provider, genuine public-key/recipient inputs and
additive what-if, budget/growth and the exact subsequent approval/commissioning
sequence. This acceptance does not pass Phase 6/security, authorize real token
issuance/upload/publication/IAM/provider/resource/main/private/source/broker/
host/start/arming, or waive CAD/full replay and delivered-alert evidence.
Azure remains undeployed, with zero of three eligible sessions observed.

### Consolidated release decisions and storage clarification

The implementer's documentation-only
[packet at `83f9462`](https://github.com/Wenting-Luo2993/strategy-lab/blob/83f9462fa8303e0f2379b74e6069558eaa5ae52a/docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#consolidated-release-decision-packet-2026-12-07)
maps all 15 retained raw scanner instances to resources, actual predicates and
controls. It adds no new code defect, scan, test, CI or cloud operation.
The user accepted these **ten scoped design-risk dispositions**:

| Selected resource/control | Accepted instances and residual risk |
| --- | --- |
| Data disk: platform-managed keys, with host encryption | Disk `CKV_AZURE_93`; not customer-managed-key protection |
| Single VM: scoped root-capable Run Command | VM `CKV_AZURE_50`; controller compromise can expose VM secrets |
| Both storage accounts: authenticated public endpoints | `CKV_AZURE_35` and `59` on each account; private data authorization is not private networking |
| Both storage accounts: Standard LRS | `CKV_AZURE_206` on each; no regional disaster recovery |
| Functions plan/app: non-HA controller | Plan `CKV_AZURE_225` and app `212`; no redundant workers/always-ready guarantee |

This is not a scanner pass, blanket waiver or security/Phase-6 completion.
The two computed-name `43` checks and the app's mTLS `17`, legacy FTP `78`
and health-check `213` checks retain their explicit applicability and actual
commissioning requirements. Global name availability and delivered independent
monitoring are not established by static properties.

The user retained the **$50 monthly Azure forecast ceiling**. The conditional
22-session $49.08 estimate is not a guaranteed allowance; 23 sessions already
exceed it at $50.28, before unmeasured growth/commissioning. Reduce planned
sessions/hours or pause future admissions when the complete forecast cannot
fit. Do not prune required history, remove monitoring or force unsafe shutdown.

The user separately approved **Microsoft.App registration only if confirmed
required and still unregistered**, plus actual FC1 capacity confirmation.
No quota increase, resource/IAM creation or hosting change is approved.
Fresh read-only checks found Web registered and App unregistered.
[Microsoft's Flex guidance](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan#considerations)
requires App for VNet integration and says portal/Functions-CLI creation
enforces registration. The selected no-VNet ARM route is not proved to require
it by that statement alone; do not silently broaden the conditional permission.
No registration has been performed. Default published quota is not evidence
of this subscription's actual regional capacity.

The user also asked how storage is authenticated and whether only the VM can
access it. The selected
[Entra/OAuth managed-identity model](https://learn.microsoft.com/en-us/azure/storage/blobs/authorize-access-azure-active-directory)
has these **intended** data grants, not commissioned role-assignment evidence:

| Identity | Data scope |
| --- | --- |
| VM managed identity | Reader on `control`; Blob Data Contributor (read/write/delete capability) on `receipts` and `backups` |
| Functions managed identity | Blob Data Contributor on `control`, Reader on `receipts`, no backup-container grant; Blob Data Owner on the separate Functions host/package account |
| Separately approved publication operator | Dedicated source upload/read/delegation-key and app publication rights only as approved; one reviewed snapshot can use the approved <=15-minute read-only bearer SAS |

Anonymous access and account-key authorization stay disabled; TLS and RBAC
check each request. The SAS exception is a bearer capability, not a VM-bound
credential. Actual inherited/admin permissions still need scoped verification.
VM-only authorization would break the external controller and Functions host.
Network-only access from a VM subnet is a different firewall/VNet/private-
endpoint decision that must also accommodate Functions and publication;
it is not implemented or authorized by this question. No networking, RBAC,
IaC, token, resource, source/broker/start or arming action follows.

### Azure resource access-control register (2026-12-07)

The user accepted the explained authenticated-public storage model and asked
that **every Azure resource's access control be documented** before continuing.
This register records the selected design, not new grants, a live access audit
or permission to create resources. Its source is the accepted
[resource-group template](https://github.com/Wenting-Luo2993/strategy-lab/blob/83f9462fa8303e0f2379b74e6069558eaa5ae52a/infra/main.bicep)
and [resource module](https://github.com/Wenting-Luo2993/strategy-lab/blob/83f9462fa8303e0f2379b74e6069558eaa5ae52a/infra/modules/paper.bicep).
Backticked short names below are their Bicep resource/assignment symbols.
Both system-assigned identities are distinct. Network reachability, Azure
control-plane roles, data-plane roles and guest/root access are different
boundaries; inherited roles and actual endpoint behavior remain unverified.

**Cold-deployment observation, 2026-12-08:** the approved operation below
created these resources and read back all 10 declared runtime assignments,
both custom-role permission sets/assignable scopes and selected network,
storage, VM and Functions settings. This updates the earlier no-creation
snapshot; it is not an inherited-access audit or successful identity/guest/
endpoint/alert commissioning. No new permission follows from this register.

#### Resource and network boundaries

| Resource(s) | Intended access and restrictions |
| --- | --- |
| Dedicated resource group `group`, module deployment `paper` | `rg-strategylab-paper-eus`; separately approved deployment operator creates/configures only the reviewed additive resources. No runtime resource-group Contributor/Owner grant. The controller's sole group-scoped exception is the operation-status read below. Actual bootstrap/deployment/role-assignment permissions must be approved separately; this table assigns none. |
| Virtual network `vnet`, VM subnet `subnet` | `10.42.0.0/24`, VM subnet `/26`; subnet NSG and Key Vault service endpoint. Default outbound access is disabled, with explicit outbound connectivity through the VM public IP. No Functions VNet integration or private endpoint is created. Runtime identities have no network-management role. |
| Network security group `nsg` | Deny all inbound except optional, explicitly supplied operator public IPv4 `/32` on TCP 22. No application, broker API or VNC port is opened. Existing default outbound rules are not an outbound destination allowlist. |
| Public IPv4 `ip`, NIC `nic` | Standard static IPv4 attached to this VM; NIC IP forwarding disabled. The IP supplies reachability, not authentication; NSG plus SSH key checks still apply. Neither runtime identity can reconfigure these resources through its assigned roles. |
| VM `vm` | `vm-strategylab-paper-eus`; operator public-key SSH only, password authentication disabled, optional SSH ingress as above. Controller gets only the five VM-scoped actions below. VM Agent/Run Command is root-capable. Guest deploy-user/root, mount permissions and approved helper behavior must be commissioned separately. |
| VM-generated OS disk, data disk `disk` | Two 64-GiB platform-key Standard SSDs; VM deletion detaches rather than deletes both. Data disk explicitly denies network export/public access; the OS disk does not have that explicit standalone setting in this template. Mounted data remains accessible to guest root, including root-capable Run Command; neither runtime identity gets a separate disk-management role. Host encryption is not CMK or protection from root. |
| Key Vault `vault` | Entra RBAC, not access policies; VM Secrets User grant below. Public endpoint with default-deny firewall, no trusted-service bypass, only the VM subnet service endpoint plus optional approved operator `/32`. The operator additionally needs separately approved data rights for private import; network access alone grants no secret access. Soft delete/purge protection do not prevent an authorized secret read. |
| Recovery/control storage `storage`, Blob service `blobs` | `stslpaper{suffix}`; HTTPS/TLS 1.2, anonymous access and Shared Key disabled, public authenticated network endpoint with default Allow/no bypass. Local users/SFTP and cross-tenant replication explicitly disabled. Versioning and seven-day blob/container soft delete; no age-based recovery pruning. RBAC is split by container below, not account-wide runtime access. |
| Containers `containers`: `control`, `receipts`, `backups` | Each has `publicAccess=None`; exact identity grants below. Contributor includes delete capability: backups/versions are not immutable/WORM merely because application policy preserves history. The controller has no direct backup-container grant. |
| Functions storage `functionStorage`, Blob service `functionBlobs`, container `functionPackage` | Separate `stslfunc{suffix}` account and private `packages` container; public authenticated endpoint, HTTPS/TLS 1.2, no anonymous/Shared Key access, seven-day soft delete. No SFTP/local-user resource is provisioned. Native host metadata/locks and packages share this account, not the recovery account. Functions has account-scoped Blob Data Owner; the VM has no grant here. See its broader delegation capability below. |
| Functions hosting plan `functionPlan` | Linux FC1, no runtime plan-management grant; separately approved deployment operator only. Max-one/512-MB/no-always-ready settings belong to the app and do not provide HA. |
| Functions app `controllerApp` | Separate system-assigned identity; public ingress disabled, HTTPS/TLS 1.2, no HTTP-trigger endpoint in the reviewed timer package. Timer disabled and default mode heartbeat-only. No runtime ARM app-configuration, code-publication or role-assignment grant; host/package storage write authority is a different boundary. Actual ingress isolation and package activation remain commissioning gates. |
| Basic-publishing policies `functionScmPublishing`, `functionFtpPublishing` | Both `allow=false`; no SCM/FTP basic credentials are enabled. This does not claim that all Entra-authorized ARM deployment operations are disabled. Future publication is the separately approved operator workflow, not public SCM push. |
| Log Analytics `workspace` | Local auth disabled, 30-day retention; receives selected platform diagnostics and workspace-based App Insights. No runtime workspace query/admin grant is assigned. Operator query access must be approved/verified separately. No private ingestion/query network endpoint is configured; do not describe the workspace as network-private. Never send credentials, SAS URLs or raw private account exports into logs. |
| App Insights `functionInsights` | Workspace-based, local auth disabled, Entra-authenticated ingestion; Functions gets component-scoped Monitoring Metrics Publisher below. An ingestion connection string is not a role grant or authorization for querying logs. |
| Diagnostics `controllerDiagnostics`, `vaultDiagnostics` | Azure platform routes `FunctionAppLogs` and Key Vault `AuditEvent` to the selected workspace. These settings are not new runtime reader/admin roles. Actual delivery/table availability must be verified; configuring a destination is not proof of receipt. |
| Email action group `alerts` | Azure Monitor delivers to the genuine operator recipient supplied privately as a secure parameter. No runtime role to edit receivers/action groups. Recipient values do not belong in this document, Git or tool output; actual delivered independent notification remains required. |
| Conditional query alert `heartbeat` | Absent by default. Separately approve creation only after the actual diagnostic table/query is commissioned; Azure Monitor evaluates the workspace query and invokes `alerts`. Neither runtime identity is granted rule-management rights. Empty-table/absence/failure delivery must work without the VM/controller; trading remains unarmed. |
| Resource-group budget `budget` | $50 monthly Cost budget, operator email notifications at $30/$40/$45/$50; no runtime edit grant. Azure Cost Management notification is not a billing cap, entry admission mechanism or authority to force unsafe shutdown. |

#### Exact runtime role assignments

These are the complete assignments declared by the selected module, not proof
that inherited subscription/group permissions are absent. Built-in role names
retain their full Azure capabilities, rather than only the helper's intended use.

| Resource scope | Principal and role | Assignment symbol |
| --- | --- | --- |
| This Key Vault | VM: **Key Vault Secrets User**, covering secrets in this vault, not one named secret; no Functions direct vault grant | `vaultReader` |
| Recovery `control` container | Functions: **Storage Blob Data Contributor**; VM: **Storage Blob Data Reader** | `controllerControl`, `vmControlReader` |
| Recovery `receipts` container | VM: **Storage Blob Data Contributor**; Functions: **Storage Blob Data Reader** | `vmPersistence` (index 1), `controllerReceipts` |
| Recovery `backups` container | VM: **Storage Blob Data Contributor**; no Functions direct grant | `vmPersistence` (index 2) |
| Entire separate Functions storage account | Functions: **Storage Blob Data Owner**, including container/blob administration, data/ACL operations and user-delegation-key generation; no VM grant | `functionHostStorage` |
| This App Insights component | Functions: **Monitoring Metrics Publisher**; not a workspace query/reader grant | `functionMetrics` |
| This single VM | Functions: custom `vmControllerRole`, assigned only at VM scope | `controllerVm` |
| This dedicated resource group | Functions: custom `asyncStatusRole`, exactly `Microsoft.Compute/locations/operations/read`; no other group reads or writes | `controllerAsyncStatus` |

`vmControllerRole` contains exactly these control-plane actions, with no
data actions, wildcard, create/delete/resize, role assignment or extension-write:

```text
Microsoft.Compute/virtualMachines/read
Microsoft.Compute/virtualMachines/instanceView/read
Microsoft.Compute/virtualMachines/start/action
Microsoft.Compute/virtualMachines/runCommand/action
Microsoft.Compute/virtualMachines/deallocate/action
```

Both custom role **definitions** (`vmControllerRole`, `asyncStatusRole`) have
the dedicated group as assignable scope; that is not an assignment across
the group. `controllerVm` is VM-only; `controllerAsyncStatus` is group-scoped.
Container-scoped Reader/Contributor grants do not authorize an account-level
delegation-key request. In contrast, the Functions **account-scoped Owner**
grant does: its public built-in definition explicitly includes
`Microsoft.Storage/storageAccounts/blobServices/generateUserDelegationKey/action`.
The operator-only publication rule is therefore a workflow/ARM-permission
boundary, **not an IAM prohibition on the Functions identity minting SAS for
its own host account**. The helper's 15-minute limit is not an account-wide
credential-issuance limit. No narrower replacement role is silently claimed.
Owner also permits modifying its host/package blobs; do not describe package
storage as an integrity boundary against that same Functions identity.

Likewise, no direct Functions Key Vault/backup role does not isolate those
secrets/data from a compromised controller: root-capable VM commands can act
through the VM's guest/files/identity. These are documented existing trust
boundaries, not new grants or another implementation/audit stage.

#### Operator and commissioning boundaries

Provisioning, role definitions/assignments, private Key Vault import, log
queries, optional SSH, package publication and recovery remain **separate
operator permissions and approvals**, not standing runtime roles. Do not
silently use subscription Contributor/Owner, grant a runtime identity publisher
rights, or treat a developer's existing inherited access as reviewed.

The proposed publisher needs delegation-key generation at only the dedicated
Functions storage account, read/upload at only its package source container,
and publication/exact-status access at only the chosen app. No account keys
or subscription-wide data rights. Minimum working ARM/status permissions,
actual assignments and ARM/history/log privacy still require commissioning.
The eventual snapshot SAS is HTTPS/read-only, exact-reviewed-package scoped,
at most 15 minutes under the operator helper, and a bearer secret disclosed
to the deployment service; it is not VM-bound or permission to write/publish.
No token or package upload/publication has occurred.

Before operational reliance, record actual principals/scopes and relevant
inherited access without credential values; verify intended access, expected
denials and independent alert delivery in the existing unarmed commissioning
batch. Do not claim a live authorization test from this source inventory.
Existing Supabase/Oracle/broker credentials and access are retained external
dependencies, not new Azure grants or a second trading database.

The separately approved December 8 host-foundation batch added `ubuntu` to
the guest `docker` group. **Docker daemon access is root-equivalent guest
authority**, not an unprivileged convenience. Actual Docker client/server and
empty-container/image queries as `ubuntu` succeeded before and after the
approved reboot. The foundation did not change Azure IAM or authorize the
separate resume wrapper/sudoers entry. The subsequent explicitly approved
runtime installation below installed that specific no-argument entry.
Sudo listing also exposed an **other `NOPASSWD: ALL` grant**; no other sudoers
entry was changed. The new helper-specific restriction is not a claim that
the operator has only that effective privilege or is isolated from root.
The existing Docker root-equivalent access also remains.

#### Bounded preflight continuation

A read-only Azure quota-tool check for this subscription/East US returned
`Microsoft.Web/serverfarms` and `Microsoft.Web/sites`, each `limit=0`,
`used=0`, described as **No Limit**. These generic resource-type counts are
**not** FC1 regional-memory quota, available execution capacity or allocation
proof. That gate remains explicit; no repeated generic check or resource
creation is a substitute for an actual Flex quota observation.
Public built-in-role metadata separately confirmed the Owner delegation action
documented above; no role assignments, secrets or private account state were read.
The next step at that observation was the existing genuine-input/additive-
preview workflow, completed below rather than with the synthetic example.
Actual provider registration stays conditional; all creation and live-operation
approvals, final security dispositions and the complete under-$50 forecast remain.

#### Genuine-input validation and actual additive preview (2026-12-07)

The operator completed local entry of a dedicated Azure public key and the
alert/budget recipient. Private-key/passphrase contents were never opened by
the agent; recipient/parameter contents were not displayed or committed.
The parameter JSON and full cloud response stay in the operator's local input
directory, outside Git and session Library artifacts. SSH/operator-IP ingress
remains denied and the heartbeat query alert remains omitted.

The **exact committed `83f9462` validator passed** on these genuine inputs.
The accepted subscription template compiled without a source diagnostic.
Its compiled SHA-256 is
`1bc9d2732d1c2da97f6ca0c7938215c096386914f7d0e94ca6accd4c151fec4e`.
The actual Azure **read-only** subscription what-if
`sl-paper-preflight-20261207t234705z` returned exit 0 / `Succeeded`:

| Observed preview result | Count |
| --- | --- |
| Planned creates, including resource/role objects | 39 |
| Existing-resource modifications or deletions | 0 |
| Changes outside `rg-strategylab-paper-eus` | 0 |
| Other change types, including ignored/unsupported changes | 0 |

Every returned resource ID and change type was checked, not just the headline
status. Full private-response SHA-256:
`19435ba880765105903a98437389dfc822e725676d7ea7452109dfea45d59fcc`.
Read-only global-name probes returned available for both computed storage
names and the Key Vault name. This completes those name-availability
prerequisites at the observation time, **not a name reservation**, scanner
rerun or security/Phase-6 pass.

A subsequent read confirmed the dedicated resource group **does not exist**;
Microsoft.App remains **NotRegistered**. The other selected provider
registrations, including `microsoft.insights`, are registered. No provider,
resource or role was created, and no package, private import, broker login,
host start, main promotion or arming operation occurred.

Successful what-if does **not** prove FC1 regional-memory capacity or allocation,
future managed-identity endpoint authorization, package activation, restored
history, diagnostic/independent-email delivery or CAD/replay acceptance.
The subsequent bounded result below closes static security applicability,
not actual operating controls. Actual FC1 memory and the source-backed
under-$50 forecast remain precreation gates. Resource creation and each later
operational action still require specific approvals; do not keep treating
genuine inputs/additive preview as missing or reopen accepted code reviews.

### Authorized release promotion completed (2026-12-08 UTC)

The user explicitly approved the existing Azure release PR **and merge** after
documentation synchronization and normal release checks, not cloud operations.
The existing implementer's docs-only `233f913b7d1117fc644b81ad3b5d8dc29c0f338a`
synchronized the per-resource access register, genuine-input/actual-preview
evidence and quota correction while retaining the detailed budget/acceptance
history; no accepted implementation/IaC/builders/wheels changed.

[Release PR #4](https://github.com/Wenting-Luo2993/strategy-lab/pull/4)
was squash-merged at **2026-12-08 02:49:05 UTC** to
**`053ce752f1a0ef21d15436724a46e71013ab3ce0`**, parent `dfaca74d`.
The coordinator independently fetched live main, checked GitHub's MERGED
state/exact head and merge SHA, and verified the released PR head and main
have the identical full tree `df4bc4ee0bd91f98000dde65ef0a550f49f02511`.
Original source-commit ancestry is not expected after squash.

Actual [PR CI47973237976](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47973237976)
and [main CI47973873520](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/47973873520)
both completed successfully on their exact respective head SHAs.
The implementer inspected all3jobs/27steps and relevant logs, including native
artifact checks/runtime tests and build-only images; the coordinator separately
verified live run identities/conclusions. No manual audit/scan/CI rerun, bypass,
branch deletion, application start or automatic production deployment occurred.

**Then-next approval, now completed below:** one cold additive deployment from this pinned main into the
dedicated group, with documented identities/roles/network trust unchanged.
Revalidate genuine inputs and fresh create-only what-if without displaying
private values; any unexpected scope/change stops. Actual VM creation boots
Ubuntu and incurs charges; it is not permission to install/start the paper
stack. A separate exact-action approval will specify whether to deallocate
only that new, still-unconfigured VM after read-only verification, retaining
disks/IP and their charges. Controller publication/jobs, host/private imports,
Oracle changes, broker login, cutover and arming remain excluded.

### Approved cold Azure deployment completed (2026-12-08 UTC)

The user explicitly selected `approve_cold_creation=true`: one reviewed
39-object deployment from released main
`053ce752f1a0ef21d15436724a46e71013ab3ce0` into
`rg-strategylab-paper-eus`, including the documented MI/RBAC, budget/email
configuration, new VM boot/charges and deallocation of only that new,
verified still-unconfigured VM. This was not application, private-import,
controller-job, Oracle, broker or arming permission.

The exact released IaC was exported into session staging, not deployed from
the feature branch. Private parameters were validated and snapshotted without
displaying their values. Bicep compiled to the previously accepted SHA256
`1bc9d2732d1c2da97f6ca0c7938215c096386914f7d0e94ca6accd4c151fec4e`;
live main and template/input identities were rechecked before submission.
The expected enabled subscription and initially absent dedicated group were
confirmed. Required providers were registered; storage/vault names were
available at observation. ARM validation succeeded. Both fresh previews,
including the final immutable-input preview, succeeded with **39 Create,
0 Modify/Delete/other and 0 outside the dedicated group**.

Subscription deployment **`sl-paper-cold-20261208t030103z`** was submitted
at **03:05:16 UTC** and returned **Succeeded at 03:07:29 UTC**.
Subscription/nested-group operation records provide successful evidence for
all 39 preview objects. No fallback SKU, region, hosting, template, quota
increase or provider registration was used. **Microsoft.App remained
NotRegistered after the successful non-VNet ARM deployment.** This is evidence
for this actual route, not a promise about other creation tools or VNet routes.

| Cold readback | Observed result |
| --- | --- |
| New VM identity/image | Created 03:06:22 UTC from pinned Canonical Ubuntu 24.04 server `24.04.202612030`, D2as_v5; no VM extensions/gallery applications and no guest bootstrap/Run Command in the deployed template. No guest command or application installation was performed. |
| VM security and retained disks | Encryption at host, Trusted Launch, Secure Boot and vTPM enabled; two 64-GiB StandardSSD_LRS disks retained. Mount/filesystem/UID/free-space/restore behavior is not commissioned. |
| Approved VM end state | Only this verified new, unconfigured VM was deallocated. `PowerState/deallocated` observed at 03:09:36 UTC and reconfirmed at 03:16:23 UTC. This was not a trading safe-stop/receipt exercise. |
| Runtime identities and grants | Distinct VM/Functions system identities; all 10 declared assignments match the intended principals, exact resource/container scopes and roles. Both custom definitions' complete action sets and sole dedicated-group assignable scope read back. No inherited-access or actual MI execution proof claimed. |
| Custom-role ARM identifiers | Azure canonicalizes the two custom-role definition references into the subscription's `roleDefinitions` namespace, retaining the same GUIDs. Actual assignable scope remains only the dedicated group; the lifecycle assignment remains VM-only and async-status assignment group-only. This is not a subscription-wide assignment or added permission. |
| Functions hosting/configuration | Actual Linux FC1, Python 3.12, 512 MB, max one, zero always-ready. Exact `AzureWebJobs.PaperLifecycle.Disabled=true`, mode `heartbeat-only`, managed-identity host storage. No controller package uploaded/published or job invoked. |
| Ingress/publishing/TLS | App ingress disabled; HTTPS required; actual site/SCM TLS minimum 1.2; SCM and FTP basic-publishing policies both `allow=false`. Actual endpoint-denial/activation behavior remains uncommissioned. |
| Storage/vault/network | Both accounts reject Shared Key/anonymous Blob access and require HTTPS/TLS 1.2. Vault uses RBAC, default-deny/no-bypass firewall, one approved subnet and no IP rules. NSG has zero custom inbound allow rules; no SSH or application ingress was added. |
| Monitoring/budget | Planned monitoring, action group and budget have successful deployment-operation evidence. No independent notification, diagnostic table/query, missing-heartbeat alert or billing-cap proof follows. Conditional heartbeat query rule remains absent. |

Two local readback guards initially stopped on tooling representation, not
cloud control failures: PowerShell's wrapped JSON array, then native CLI
quoting of a dotted settings key. Saved responses/exact-key selection resolved
them without a configuration change. Comparing custom-role IDs also required
the documented canonical-ID distinction above; GUIDs, actual scopes, complete
permissions and principals were then checked, not ignored.

**Cold infrastructure is created; the trading migration is not complete.**
The VM incurs no allocated-compute charge while deallocated, but retained
disks/public IPv4 and other used services remain billable. The conditional
**$49.85510080** launch-month forecast is unchanged, not an actual bill or cap.
No destructive cleanup/pruning, private Key Vault import, bot/Gateway install,
package/token/publication, controller invocation, Oracle/source transfer,
broker login, trading or arming occurred. Raw CLI/private-input evidence
remains operator-private outside Git/Library; only sanitized observations are
recorded here. Accepted source and CI evidence were not rerun or changed.

**Boundary at this cold handoff (subsequent approval below):** separately authorize the existing unarmed commissioning
scope before any VM restart/guest work, private import or publication/job.
Actual Flex memory quota/configuration before controller reliance, inherited
access/MI positive-and-denied operations, mount/root/UID, complete restoration,
activation/privacy and independently delivered failure/absence alerts remain
open. CAD/native-total freshness/full mixed-currency replay, exclusive cutover,
**0/3 complete Azure sessions** and explicit unattended arming remain unchanged.

### Approved unarmed guest inspection completed (2026-12-08 UTC)

After the user approved beginning unarmed commissioning, the separate
`approve_guest_inspection=true` decision authorized exactly one start of
`vm-strategylab-paper-eus`, bounded metadata-only guest inventory through
operator Azure Run Command, and deallocation after confirming the destination
was still unconfigured. Compute charges while allocated were explicit.
Installation, disk formatting, credential access, role changes, controller
invocation and Oracle/broker activity were excluded.

The local metadata script passed syntax checks without execution. Fresh
preflight confirmed the expected deallocated VM/data-disk attachment outside
the restricted market window. The start intent was recorded at **03:33:46 UTC**;
one operator/root `RunShellScript` invocation returned successful platform
status and its complete bounded JSON markers. Guest observation was
**03:34:17 UTC**:

| Guest metadata | Actual observation |
| --- | --- |
| OS and interpreter | Ubuntu 24.04; Python 3.12.3. No application/prerequisite installation was performed. |
| Deploy user | `ubuntu` UID 1000/GID 1000; this is identity metadata, not an installed runtime/permissions pass. |
| OS filesystem | Root ext4; 65,445,814,272 total filesystem bytes and **63,465,099,264 available bytes** (about 59.11 GiB free). This is a point-in-time destination observation, not a future usage bound. |
| New data disk | Azure SCSI LUN 0 resolves to a distinct 68,719,476,736-byte block device (64 GiB), with no reported partition, filesystem or mount. No formatting/mounting occurred; usable data-filesystem capacity remains unmeasured. The transient `/dev/sd*` name is not a persistent device identity. |
| Existing prerequisites | Git, sudo, Python 3.12, `visudo` and `runuser` present. Python venv/pip, Docker Engine/Compose and Java not installed/detected by the selected package/tool checks. |
| Application markers | All six selected bot/host/config/root-wrapper/Docker/runtime paths absent. No checkout, Docker daemon/container or trading application was installed/started by this batch. These bounded checks are not a complete filesystem/process audit. |

With the expected unconfigured guard and blank/unmounted data-disk checks
satisfied, the same approved VM was deallocated. Fresh instance-view readback
confirmed **`PowerState/deallocated` at 03:35:06 UTC**. Retained disks/IP remain
billable. This was an operator action against an unconfigured destination,
**not** a Functions managed-identity test, trading safe-stop/receipt exercise,
restore, controller invocation or completed unarmed commissioning. Azure
guest-agent Run Command handling can leave platform cache/execution records;
it is not application installation.

The compact script/hash, timestamps and sanitized inventory are retained in
session artifacts; raw Azure responses remain operator-private outside
Git/Library. Released main, accepted application/IaC/builders and CI were not
changed or rerun. No credentials/file contents from runtime stores, private
import, token/upload/publication, source stop/transfer, broker login/order or
arming occurred.

**Boundary after this inspection (subsequent approval below):** obtain specific approval for non-trading host
foundation work before another start: initialize only the reverified blank
data disk, UUID-mount it and install the missing prerequisites. That approval
must describe persistent guest changes and any guest privilege grant; it does
not follow from this consumed inspection approval. The released host bundle/
root-wrapper/sudoers installation, private configuration/restore and controller
publication/invocations retain their own exact scope/approval requirements.
App-specific Flex quota remains unobserved, not zero/pass; the portal
diagnostic navigation did not expose a quota record. It is still required
before controller reliance, not a reason to repeat generic quota/support
queries or block independent host work. Actual mounted capacity/ownership,
MI positive-and-denied operations, activation/privacy, delivered independent
alerts, CAD/full replay, exclusive cutover, **0/3 sessions** and explicit arming
remain open.

### Approved non-trading host foundation completed (2026-12-08 UTC)

The user separately selected `approve_host_foundation=true`: start the same
new destination, reverify/format only its blank 64-GiB data disk, UUID-mount
it at `/srv/strategy-lab`, install Ubuntu-packaged Docker/Compose and Python
venv, grant `ubuntu` root-equivalent Docker access, reboot once to verify the
mount and deallocate. Compute charges, persistent guest changes and an empty
Docker daemon starting were explicit. Bot/Gateway installation/start, the
resume root-helper/sudoers, credentials/private import, controller publication/
jobs, Oracle, broker login and arming were excluded.

An initial local guard stopped **before any start** because the VM model
omitted disk sizes. Reading the actual managed-disk resources established both
64-GiB StandardSSD_LRS sizes/attachments; no guard was waived or cloud setting
changed. Fresh VM GUID/image/SKU/disk identities and deallocated power state
matched the approved destination. Inside the guest, LUN 0 was separately
verified writable, unmounted, without partitions/filesystem/signatures and
not backing the OS before formatting. Existing/partial setup would stop,
not replay formatting or delete history.

Start intent was **03:54:26 UTC**. The pre-reboot result completed at
**03:55:53 UTC**; one approved reboot was submitted at **03:56:12 UTC**.
Post-reboot observation at **03:58:03 UTC** verified:

| Foundation result | Actual observation |
| --- | --- |
| Persistent data mount | ext4 at `/srv/strategy-lab`; exact new UUID and UID/GID 1000 match before/after a changed boot ID. Fstab uses UUID with `defaults,nofail,nodev,nosuid`; mount root mode 0750. |
| Data capacity | 67,049,664,512 total filesystem bytes; **63,596,892,160 available bytes** (about 59.23 GiB). This exceeds the existing planned 48-GiB local footprint at this empty-filesystem observation, not after future restored history/growth. |
| OS capacity | 65,445,814,272 total filesystem bytes; **62,741,794,816 available bytes** (about 58.43 GiB). Total filesystem capacity exceeds the existing planned 42-GiB OS footprint; future images/packages/temporary usage still need comparison. |
| Prerequisites | Docker client/server **29.1.3**, Compose **2.40.3+ds1-0ubuntu1~24.04.1**. Python 3.12 venv creation and its isolated pip invocation succeeded; the temporary smoke environment was removed. No global-pip or released-runtime installation claim. |
| Guest privilege and absence checks | `ubuntu` Docker group membership and actual daemon queries as that user succeeded before/after reboot. **Zero containers and zero images**; selected trading checkout/config/resume-helper paths absent. No bot/Gateway install or login occurred. |

Fresh instance-view readback confirmed **`PowerState/deallocated` at
03:59:04 UTC**. Retained disks/IP remain billable. Root-private setup intent,
format/mount records, pre/post-reboot results, original fstab and package log
remain in `/var/lib/strategy-lab-foundation`; no credentials were requested or
printed. Compact scripts/hashes/results are retained in session artifacts;
raw control-plane evidence remains operator-private outside Git/Library.
No accepted application/IaC/builders/wheels or CI were changed/rerun.

**Boundary after foundation (subsequent approval below):** prepare the genuine clean reviewed-main installable
host bundle and obtain the exact runtime-installation approval, including the
restricted root resume wrapper/sudoers grant, before installing it. No fake
Git metadata or noninstallable CI candidate. This foundation approval is now
consumed, not standing VM/reboot/guest authority. UUID persistence on this
reboot is not the application's missing/wrong-mount refusal test, completed
private restore or safe-stop proof. Actual Flex quota before controller
reliance, runtime-MI positive/denied access, activation/privacy, independent
delivered alerts, CAD/full replay, exclusive cutover, **0/3 sessions** and
unattended arming remain open. No new Oracle metadata collection, audit,
generic quota/support loop, credential/source transfer or controller job is
selected by this result.

### Approved reviewed-main host runtime installed (2026-12-08 UTC)

The user explicitly approved installation after the handoff named the reviewed
runtime bundle and restricted root helper. This authorized the initial
operator installation, not credentials/private import, an actual no-argument
resume, controller publication/invocation, source/Oracle changes, broker login
or arming. Fresh identity/image/SKU/disk and deallocated-state checks preceded
the approved VM start intent at **05:10:56 UTC**.

The repository was verified **public**, and live main was still
`053ce752f1a0ef21d15436724a46e71013ab3ce0`. A genuine native Git clone on the
destination, not an archive, fabricated Git metadata, feature checkout or CI
candidate, established actual clean `main == origin/main` at that release.
No SSH, GitHub credential, private upload, SAS, new resource/network/IAM or
Microsoft.App registration was needed. Ubuntu 24.04/Python 3.12.3/x86_64 built
the finite host bundle with the **unchanged released preparer**; it completed
at **05:11:52 UTC**.

The coordinator compared all **18 source hashes** against an independently
calculated map from actual reviewed-main Git objects, plus the installer/
preparer/direct-requirements hashes. Native/pure wheel tags, the Blob 12.30.3
pin and all 12 transitive wheel hashes were locked by the accepted preparer.
The exact **6,836,389-byte** bundle was pinned before installation:

| Artifact identity | SHA256 |
| --- | --- |
| Finite source-map digest | `2f664d3aebc61158db9d4cb041bf2254859253c36820b5717b9500409da06fee` |
| Manifest bytes | `411e7c4ce85ddf27636fa557094cf9838e369fc882d1d6ca08332ee1dca24d52` |
| Complete bundle file-hash map | `084f75766faf09b158d73f19578ae05074b685f2ee444bda7be1b65256820025` |
| Hash-locked requirements bytes | `6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae` |

The **unchanged released installer** then installed
`/opt/strategy-lab-host/releases/053ce752f1a0ef21d15436724a46e71013ab3ce0`
offline with `--no-index --require-hashes`, verified source against actual
Git and passed pipcheck/imports. The actual installation result at
**05:13:19 UTC** also established:

- The exact root-owned fixed wrapper at
  `/usr/local/sbin/strategy-lab-azure-resume` and helper-specific sudoers file
  at `/etc/sudoers.d/strategy-lab-azure-resume` match released bytes/permissions;
  visudo and shell syntax passed. The wrapper rejected an argument with exit
  2 **before Python**. Its actual no-argument start path was **not invoked**.
- Additional isolated `-I -S` imports used only explicit installed source/
  site-package paths: helper modules came from the release; Blob **12.30.3**,
  cryptography **51.0.1** and the native Rust extension came from its pinned
  venv, not ambient packages.
- The source checkout was assigned to deploy UID/GID 1000; actual `ubuntu`
  Git checks still showed clean `main == origin/main` at the reviewed SHA.
  Sudo authorization was listed without invoking resume. Other existing
  `NOPASSWD: ALL` and Docker-root authority were observed, not revoked or
  represented as a new least-privilege boundary.
- **Zero containers and zero images**; private daily policy/bootstrap paths
  absent. Data available bytes stayed **63,596,892,160**; OS available bytes
  were **62,606,741,504** (about 58.31 GiB). No empty replacement journals or
  fake restoration evidence were created.

Fresh instance-view readback confirmed **`PowerState/deallocated` at
05:14:15 UTC**. Retained disks/IP remain billable. Actual source, wheel lock/
bundle, installation journal and logs are preserved root-private under
`/var/lib/strategy-lab-runtime-install`; the deploy checkout is user-owned,
while the installed release/wrapper/rule remain root-owned. Compact identity/
result/script records remain session artifacts; raw Azure exports stay
operator-private outside Git/Library. No accepted source, IaC, builder, wheel
contract or CI was changed/rerun.

**Installation is complete; operational commissioning is not yet complete.**
The next boundary is operator-private configuration and its scoped
access/recovery/alert rehearsal, not another installation/code/audit batch.
Actual Flex quota before controller reliance, managed-identity positive/
denied operations, private complete-set restore, policy/activation/privacy
and independently delivered failure/absence alerts still need their own
evidence. Controller publication/test invocations, source ownership/cutover,
CAD/full replay, **0/3 complete sessions** and unattended arming are not
authorized or passed by this installation. The installation approval is
consumed; do not invoke resume just to demonstrate installation.

### Operator-private vault import completed (2026-12-08 UTC)

The user separately approved guided private entry of the seven existing
runtime secret targets. The narrowly scoped permission allowed a temporary
current operator IPv4 `/32` and, only if needed, a temporary **Key Vault
Secrets Officer** assignment for the signed-in operator on this vault alone.
It did not authorize broader roles, credential rotation, overwriting existing
entries, SSH/VM starts, Oracle changes, broker login, controller activation or
arming. The operator used their own private portal window, not the shared
browser, and confirmed **all seven entered and temporary access removed**.

The coordinator subsequently verified **metadata only through ARM**, not the
data-plane secret-value API. Three bounded metadata pages completed at
**05:53:00 UTC**, covering exactly the seven required names with enabled,
not-future/not-expired current-version references:
`ib-username`, `ib-password`, `ib-account`, `dashboard-account`,
`supabase-service-key`, `discord-webhook` and `metrics-anon-key`.
Version identifiers and raw metadata remain operator-private outside
Git/Library; no secret values were requested or displayed. The ARM
[management model](https://github.com/Azure/azure-rest-api-specs/blob/dc6d6b20eef61d11208d2ea9925f66e37f5f4a0c/specification/keyvault/resource-manager/Microsoft.KeyVault/KeyVault/models.tsp)
explicitly states that its secret `value` is never returned.

Actual access readback showed **RBAC enabled, default Deny, bypass None,
zero IP rules, one subnet rule, one direct vault assignment and zero direct
Secrets Officer assignments**. This verifies the selected access pattern
after cleanup, not absence of inherited operator privileges or runtime
managed-identity authorization. Local CLI argument/Windows command-wrapper
continuation issues were corrected without changing Azure permissions;
pagination retained the exact management host/resource boundary.

**The private-entry step is complete, not complete host configuration.**
The observed references are inputs for a later version-pinned manifest, not
an installed/approved manifest, proof of correct values, successful VM
hydration or preservation of the reporting-account mapping. Root-owned host
policy/configuration, actual MI allow/deny and activation checks, private
complete-set recovery and delivered failure/absence alerts remain open.
There was no agent cloud mutation, VM/Oracle/broker/controller operation,
source transfer or arming. The last VM-state observation remains the earlier
05:14:15 UTC deallocation; this metadata batch did not start or inspect the
guest. The one-time import permission is consumed, not standing access or
approval for another import/rotation.

### After-close non-trading images and VM-MI checks (2026-12-08 UTC)

The user authorized task-scoped commissioning while preserving the existing
risk, history, privacy and single-owner boundaries. One scheduled after-close
batch ran against the existing destination only. Fresh live `main` remained
`053ce752f1a0ef21d15436724a46e71013ab3ce0`; the actual VM/disk identities,
deallocated baseline and disabled/heartbeat-only controller matched. Guest
guards rechecked clean deploy-user `main`, the installed root-owned finite
18-source runtime, wrapper/launcher/specific sudoers rule, exact data UUID,
ownership and capacity. No resume wrapper was invoked.

Start intent was **21:19:14 UTC**. The guest completed at **21:24:51 UTC**,
after using the released CI's non-starting `docker build` pattern with the
actual `SOURCE_REVISION`, source Dockerfile and Docker ignore rules. It then
prefetched the released Gateway digest, without creating an application
container:

| Artifact | Actual retained identity |
| --- | --- |
| Bot image | `sha256:a133e407bd936fc7d0cdcbc1d06ff8e45e8652c86724bf36a54cb11e21dca5f3`; 285,630,657 bytes; Linux/amd64, user `trading`, revision label matches full main053ce752 |
| Gateway image | `ghcr.io/gnzsnz/ib-gateway:10.50.1f@sha256:1e2236804ac949b789197c225a048c0c891c9958f948c87166226e5b647ff581`; 497,881,894 bytes; Linux/amd64, actual repository digest matches |
| Actual VM SDK | Installed artifact's Blob **12.30.3**, imported from the explicit finite runtime paths, not a global SDK or developer credential |

These are real local images, not running services or observed bot behavior.
Three local image IDs were counted after the build/prefetch; **zero containers**
and **zero broker listening ports** were observed. No application credentials,
private policy or bootstrap were installed.

The same native VM identity performed these actual scoped operations:

| Probe | Observed result |
| --- | --- |
| Paper-storage `control` container properties and bounded namespace listing | Allowed |
| `receipts` nonsecret commissioning Blob create and exact byte readback | Allowed |
| `backups` nonsecret commissioning Blob create and exact byte readback | Allowed |
| A uniquely named `control` Blob write | HTTP 403, `AuthorizationPermissionMismatch` |
| Dedicated Functions-storage `packages` container read | HTTP 403, `AuthorizationPermissionMismatch` |
| Key Vault **list metadata only** | Exact seven expected names, all enabled; no secret-value request |

The two small probe Blobs remain in their unique `commissioning/` namespace.
They are **not** a shutdown receipt, an execution journal, a valid recovery
manifest, a snapshot or a complete database backup. No history was deleted or
pruned. No secret value, token or version identifier was returned to chat,
Git or Library. Listing metadata does not prove actual version-pinned secret
retrieval, correct values, all-or-nothing hydration or reporting-ID mapping.
These VM checks also do not establish Functions-MI execution or overall
operator privilege isolation; the previously observed sudoALL/Docker-root
rights remain unchanged.

Known-complete command output and a fresh nonproducing check preceded the
single deallocation. Final deallocated state was verified at
**21:25:38 UTC**, then independently re-read at **21:27:11 UTC**. The controller
still had its timer disabled and mode `heartbeat-only`. OS available space was
**58,222,948,352 bytes (54.2243 GiB)**; data available remained
**63,596,892,160 bytes (59.2292 GiB)**. The start-intent to deallocation-
verification interval was **6.39 minutes**, an observation envelope rather
than a metered bill; it consumes the existing commissioning allowance.
No new cloud resource or role was created.

Root-private intent/completion records and build logs are retained under
`/var/lib/strategy-lab-unarmed-prep-20261208`. Sanitized session evidence is
`nontrading-preparation-context.json` and `nontrading-preparation-result.json`,
with the exact guest/driver script hashes. Raw ARM metadata/diagnostics remain
operator-private. The one-time conversation schedule is consumed; no automatic
continuation, application start or trading timer is armed.

**Remaining frontier:** privately supply the existing Supabase HTTPS endpoint,
finalize actual settings/ruleset/calendar and version-pinned host policies,
hydrate through the reviewed mechanism, restore and reconcile the complete
source history, and finish actual Functions quota/MI/private activation,
failure/absence delivery and CAD/full mixed-currency acceptance. The final
Functions builder requires the real validated policy; no placeholder policy,
candidate or installable-looking final ZIP was produced.

Controlled Oracle recovery still needs an established operator connection;
a normal power-on may restart old `unless-stopped` containers and is not a
safe substitute. In exact main, `warmup.py` explicitly excludes a new Azure
owner from legacy carryover auto-flattening; the cold broker assertion requires
a fresh **flat-and-settled** account/orders/journal observation. Do not rely on
Azure warmup to resolve inherited exposure, confuse same-Azure-session
management recovery with source adoption, or cancel protection implicitly.
No Oracle boot, private transfer, broker login/order, controller publication/job,
paper session or unattended arming occurred in this batch. The three-session
count remains **0/3**.

### Operator return and existing-bot carryover requirement (2026-12-08 UTC)

The user subsequently saved the existing Supabase HTTPS endpoint with the
private collector. Actual local validation at **23:05:26 UTC** confirmed the
expected schema and HTTPS project-root shape, without credentials, query or
fragment. The URL was not displayed and no vault values were requested. This
resolves the endpoint-input item above, not host policy installation, private
hydration, reporting-identity readback or Functions publication.

The user confirms Oracle is still stopped and paper positions and/or working
orders remain. They expect **the existing bot**, not a replacement, to close
its carryovers automatically at market open. Asked to define the scope, they
selected **only the existing bot's five-symbol stock positions and associated
orders; unknown ownership blocks automation; unrelated holdings and FX cash
remain untouched**. This supersedes waiting for a manual-flatten decision.
It is not authority for blanket account liquidation, cancelling unknown
protection or submitting orders before recovery/reconciliation.

The released `053ce752` source does not yet satisfy that expectation:
`warmup.py:114-137` excludes a new Azure owner from the existing non-Azure
carryover path, while `azure_session.py:575-596` requires a fresh cold broker
observation and `interactive_brokers.py:1755-1761` requires it to be flat and
settled. "Legacy" in the earlier explanation meant this same bot's non-Azure
startup path, not a separate bot or a request to replace the execution engine.

A bounded **offline Azure integration correction is in progress** from the
reviewed main source in an isolated worktree. It must restore/reconcile real
durable provenance, permit only correctly attributed carryover management,
coordinate the associated protective/working orders, and keep new entries
fenced until every existing admission condition passes. Preserve original
E0/decision-time FX/risk/calendar semantics, same-session recovery and shared
flat-and-settled shutdown/deallocation checks. Symbol membership alone is not
proof of bot ownership; missing or ambiguous history must not be guessed away.
This is a user-directed B1/B6 correction, not a generic accepted-code review
campaign or a new strategy. The unchanged five-symbol scope and risk limits
remain in force.

No corrected revision has been released or deployed, and no actual journal
restoration or broker ownership/closure proof follows from assigning the work.
The latest Azure VM observation remains **22:59:44 UTC, deallocated**; no fresh
cloud observation, Oracle boot, private transfer, broker/container start or
order action occurred in this return handoff. Source access/history recovery,
remaining private host configuration and actual operational commissioning
remain open. The next eligible full session is not guaranteed; **0/3 observed**.

### User-approved quota gate correction (2026-12-08 UTC)

The user accepted skipping Help + support rather than treating an empty
generic My quotas search as a mandatory support-ticket prerequisite.
[Microsoft's Flex quota documentation](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan#regional-subscription-memory-quotas)
states that memory quota constrains execution/scaling/deployments but new apps
can still be created, and identifies the app's **Diagnose and solve problems ->
Flex Consumption Quota** tool. Published defaults are not this subscription's
measured entitlement or a capacity reservation.

**Selected gate:** after specifically approved cold creation, verify actual
regional quota/configuration in the existing unarmed commissioning batch
**before controller reliance**. Stop on concrete quota, offer/eligibility or
provider errors; escalate only that actual problem. No automatic quota increase,
registration, broader hosting, paid support or probe deployment. The existing
conditional Microsoft.App permission is unchanged. No support question/ticket
was sent; the initial question remains unsent. This is a gate correction,
not new research, a quota pass or waiver of operational proof.

The user's available **$150 monthly credit** pays eligible charges; it is not
compute quota and does not silently replace the selected **$50 forecast**
policy. Retain the $49.85510080 conditional three-session scenario, explicit
growth/copy assumptions, preserve-history priority and admission reforecast.

A GitHub fetch **before the separately authorized release promotion above**
confirmed `origin/main` was
`dfaca74d6b75db7c92d1fbe68d4703d81e55ac81`: accepted Azure packaging/publication
commits are not ancestors. There is no open PR from
`wenting-luo2993-azure-paper-deployment`; its latest reviewed documentation head
is `c4bdb191eb04b3f186fbd9977465ac1b10a71d7a`.
At that observation, the **next permission was release PR/main promotion**,
now completed above, followed by exact
additive cold-resource/IAM approval. No feature-branch deployment, main update,
resource/provider/IAM mutation, private import, publication/job, Oracle stop,
broker login or arming has occurred. Prior code/CI/security acceptances remain
closed; no new implementation/audit stage is selected.

### Source-backed budget planning closure (2026-12-08 UTC)

Reviewed the existing implementer's documentation-only
`c4bdb191eb04b3f186fbd9977465ac1b10a71d7a` from fetched committed objects.
The supplied source observations below are the completed input; no additional
source collection, research, code/audit batch or cloud/price lookup occurred.
Independent decimal arithmetic confirmed the copy/unit conversions, each
cost component, headroom and sensitivity. **Budget preparation is complete
at planning level, not actual commissioning or guaranteed billing.**

| Planning basis | Explicit assumption, not a measured or enforced limit |
| --- | --- |
| Initial whole set/history | Round measured 253,401,630 bytes up to **1 GiB**, leaving 820,340,194 bytes initial slack for target-only stores/unlisted-history uncertainty. Unknown external history remains unknown, not zero. |
| Whole-set future growth | Add **4 GiB**: 1 for commissioning and 1 per each of three sessions. Price **every full-copy slot at 5 GiB**, regardless of when created; this is not an observed daily growth rate. |
| Live cloud recovery copies | **28 slots**: 6 for three provisional/final pairs, 16 for eight additional manual/commissioning/reconciliation snapshot-producing pairs, 6 for inherited/partial/unknown/restore overhead. The 64 manual Functions invocation allowance includes those eight snapshot-producing attempts; other invocations are assumed non-snapshot work, not all calls producing zero copies. |
| Older/soft-deleted residuals | **12 additional 5-GiB slots for the full month**, without expiry credit. These 40 total slots are a scenario, not deletion authority for a 41st copy. |
| Host/package/source-snapshot/state/byte overhead | **16 GiB additional**, separate from recovery copies. |
| Local data-disk peak | **8 x 5 GiB + 8 GiB other = 48 GiB**: active1, daily archives3, restore/checkpoint/final staging2, retained failed/interrupted workspaces2. Nominal64GiB is not measured usable capacity. There is no local14-copy retention. |
| Separate OS-disk peak | **32 GiB base/images/helper/venv/wheels + 10 GiB temporary copies = 42 GiB** versus nominal64GiB. Allowing staging on both disks is conservative placement uncertainty, not claimed actual duplication. |

Cloud planning bytes are `(28+12)*5GiB+16GiB =216GiB =
231,928,233,984 bytes =231.928233984 decimal GB`, leaving24.071766016GB
within the priced **256 decimal GB-month**. Every copy is charged all month:
no compression, deduplication, deletion,14-session pruning, expired soft-delete
or free-grant credit. Preserve provisional/partial/unknown/late control history.
The existing14-completed-session rule is not a local retention or byte cap.
Restore archives and failed staging may accumulate beyond these assumptions.

The approved reduce-hours/admissions policy permits a smaller **48 allocated
VM-hour** scenario:24session +12unarmed commission/boot/restore +12extra
allocation/failure reconciliation. Increase charged-egress reserve to
**34 decimal GB**: six5GiB downloads plus1GiB other are33.285996544GB,
without claiming all same-region reads incur Internet egress.
Keep100K writes/list and500K reads/other,2GB logs,10K Key Vault operations
and1000 emails. Component counts/host traffic can exceed those assumptions;
the accepted1024-component maximum is not an operation-request cap.

| Full launch-month component, retained rates only | USD |
| --- | ---: |
| Two E6 disks +744h retained IPv4 | 13.32000000 |
| VM48h x0.086 | 4.12800000 |
| Both E6 transaction caps,48h x2 x162400 x0.002/10000 | 3.11808000 |
| All1488scheduled +64manual Functions runs, each512MB/600s, plus executions | 12.10622080 |
| Log alert/resource | 0.55000000 |
| Combined diagnostics2GB | 4.60000000 |
| Combined Blob256GB-month +100K writes/list +500K reads/other | 6.02480000 |
| Key Vault/emails0.05 +34GB egress x0.087 | 3.00800000 |
| Additional contingency included once | 3.00000000 |
| **Source-based planning forecast, rounded $49.86** | **49.85510080** |

Only **$0.14489920 unallocated headroom** remains. The included$3 contingency
and12 failure-allocation hours are not extra money to count twice.
Another8 allocated hours at VM/both-disk transaction-cap rates add$1.20768,
giving$51.06278080 before explicit reserve reallocation. Supabase is separate.
No guarantee of three sessions/48hours or maximum future size is claimed.

At the **already-gated unarmed commissioning**, compare actual inherited/adopted
inventory, retained copies, usable local/OS space, temporary packages, logs,
operations and transfer meters with this envelope before paper reliance.
Reforecast before later admissions or additional snapshot-producing/retry work.
This is not another Oracle collection stage. If required preserved history,
growth or failure allocation exceeds the assumption, the forecast fails:
report the finite overrun and pause future work, never prune history, force
unsafe deallocation, extend controller deadlines or automatically resume.

**Historical support-draft lane, superseded by the user-approved gate correction:**
actual FC1 memory/configuration/provider
confirmation. The user authorized preparation of a Microsoft portal request
**for review only**; no submission, support purchase, quota increase or
registration. Initial permitted background navigation did not open support
and screenshot capture was unavailable. The user then opened **Help + support**;
its **Create a support request** opens a **Support + troubleshooting** question
panel. The exact confirmation question was entered there and its complete
text verified in the returned UI state. **Go was not clicked.** This is prepared
initial-question text, not a submitted inquiry, saved case or created support
ticket. No contact details, private account export or diagnostics were attached.
Resource creation and all later operational approvals remain separate.

### B5 bounded readiness: two external inputs (historical 2026-12-07)

This preserves the earlier78fa5f3 snapshot. Its source request is now completed
and its$48.97478080/56h/10GB scenario is superseded by the planning closure
above. FC1 and operational approvals remain open; do not request the source
report again.

Reviewed the implementer's documentation-only
[handoff `78fa5f3`](https://github.com/Wenting-Luo2993/strategy-lab/blob/78fa5f3c5eb84453038781a25fbe4a6245cbba74/docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#b5-bounded-readiness-result-2026-12-07)
from fetched committed objects, not its live checkout. Only its canonical
document and projects registry changed. The coordinator independently
recomputed the cost components and sensitivities below using decimal
arithmetic. Accepted code/IaC, scans and exact-source CI were reused, not rerun
or reopened. The worker has stopped at this handoff; no further code/research
batch is active.

**Static applicability is complete; operational security is not.** Together
with the ten user-accepted risks, these five retained raw instances now have
specific static dispositions:

| Instance | Static disposition | Later actual evidence still required |
| --- | --- | --- |
| Recovery storage `CKV_AZURE_43` | Computed-name false positive: `stslpaper` plus eight lowercase-alphanumeric characters gives 17 valid characters; actual name was available in the recorded preview preflight. | Availability is not reservation; creation still separately approved. |
| Functions storage `CKV_AZURE_43` | Same false positive: `stslfunc` plus eight characters gives 16 valid characters; actual name was available. | Same point-in-time boundary. |
| Controller `CKV_AZURE_17` | Incoming HTTP mTLS predicate is inapplicable to the sole timer binding with disabled app ingress, HTTPS-only and TLS 1.2. | Actual app/SCM denial and deployed trigger/configuration before reliance. |
| Controller `CKV_AZURE_78` | Legacy `ftpsState` predicate mismatches Flex; native FTP/SCM basic-publishing policies both set `allow=false`, and Flex does not support FTP. | Deployed policies/expected denials; package activation is separate. |
| Controller `CKV_AZURE_213` | Unsupported App Service health-path mechanism is replaced by the selected independent timer absence/failure monitoring, not a fictional HTTP health URL. | Actual ingestion/table/query and empty/absent/failed/late/paused-unarmed cases with independently delivered alerts remain OPEN. |

This is not five new risk waivers or a scanner suppression. Retained raw
Checkov 3.4.14 results remain 63 pass / 15 fail / 0 skip, source 67 / 9 / 6,
both exit 1 with null failed-severity metadata. No new passing scan, invented
severity or completed Phase-6 operating-security pass is claimed. Preserve
the resource access register, including Functions Owner delegation-key/package
writes and indirect root-controller access to VM secrets/history.

**Conditional launch-month envelope, not yet source-backed or approved.**
Use retained USD East US price rows, no refreshed quote or free grants.
Plan only three eligible eight-hour sessions, plus 16 hours unarmed
commissioning/boot/restore and 16 extra allocated hours for failure
reconciliation: **56 VM hours total**, not a runtime guarantee.
Charge both disks and IPv4 for all 31 days. Price every one of 1,488 scheduled
plus 64 manual/commissioning Functions invocations at 600 seconds/512 MB;
this does not extend the controller's existing <=570-second authority.

| Category and planning allowance | USD |
| --- | ---: |
| Both E6 disks, 2 x 4.80; IPv4, 744 h x 0.005 | 13.32000000 |
| VM, 56 h x 0.086 | 4.81600000 |
| Both disk transaction caps, 56 h x 2 x 162,400 ops/h x 0.002/10,000 | 3.63776000 |
| FC1, 1,552 x 600 s x 0.5 GB x 0.000026/GB-s, plus 0.40/million invocations | 12.10622080 |
| 15-minute log alert plus one resource | 0.55000000 |
| Combined diagnostics ingestion, 2 GB x 2.30 | 4.60000000 |
| Combined cloud storage, 256 GB-month x 0.0208; 100K writes/list x 0.05/10K and 500K reads/other x 0.004/10K | 6.02480000 |
| Key Vault 10K operations/email 1K, 0.05; egress 10 GB x 0.087 | 0.92000000 |
| Additional ancillary growth/usage contingency, included once | 3.00000000 |
| **Conditional total** | **48.97478080** |

Headroom is **$1.02521920**, not another $3 plus another 16 hours: both reserves
are already included. Another eight allocated hours including disk-operation
caps gives $50.18246080; an extra 1 GB of logs alone gives $51.27478080;
another 100 GB-month of storage alone gives $51.05478080.
These are sensitivities, not approved overruns.

The 256 GB-month must bound all retained adopted/final/provisional/partial/
unknown recovery objects, restore/test copies, package snapshots, Functions
host storage and soft-delete residuals, not just three new backups. Local
active data, full archives and staging must fit the existing 64-GiB data disk.
The older 182,547,698-byte observation does not establish current totals,
growth or restoration headroom. Unknown growth/copies are not zero. Supabase
stays separate. Reduce future admissions or pause if the complete bound cannot
fit; do not delete required history, change retention or force unsafe shutdown.
This is an initial launch-month scenario, not a 22-session operating promise.

**External input 1 - source budget basis; operator, after specific approval.**
The specifically approved collection has now been performed; see the dated
observation below. The following scope is retained as its authorization record,
not another request to collect source data.

One operator-run read-only aggregate metadata report in the existing Oracle
terminal over the configured B3 bot data/required-log and Gateway settings/log
roots, plus existing backup manifests only. Return a timestamp and:

- Aggregate bytes/file count including present DB/WAL/SHM files; the whole
  configured Gateway tree can conservatively bound its size without reading
  secrets. Note absent target stores rather than assuming all seven exist.
- Total retained archive/checkpoint/partial/unknown history bytes.
- Largest daily increase from existing available metadata, with dates and
  coverage; otherwise explicitly unknown, without starting a new study.
- Available filesystem bytes for active data, local staging and archives.

No file contents, credentials, account IDs/raw listings, new backup/checkpoint,
broker request/login, source stop or private-file inspection by the agent.
Live sizes are budgeting evidence, not a consistent backup. Combine the
aggregates with the existing recovery-copy/retention procedure and package
sizes. If even fixed required history cannot fit, report that finite
incompatibility with the $50 policy; no pruning/disk/ceiling amendment is
authorized. Reconcile actual cloud consumption during later approved unarmed
commissioning before paper admission; safe-stop failures may exceed reserves.

**External input 2 - actual FC1 capacity; subscription operator/Microsoft.**
The authorized portal fallback has now been inspected without finding a Flex
memory record; see below. Microsoft confirmation, not another generic quota
query or sign-in, is the remaining external route.

Obtain one authoritative portal memory-quota record or Microsoft confirmation
for the existing subscription, privately:

> Confirm East US Functions Flex regional subscription-memory quota name/unit,
> limit, current consumed/reserved amount, remaining headroom and observation
> time/reference. Does it admit one Linux FC1/Python 3.12 app, 512 MB, max 1,
> zero always-ready instances using non-VNet ARM/Bicep? State its actual
> quota/reservation requirement, not an assumed 512-MB increment. Is
> Microsoft.App registration required for this exact route? Confirmation only:
> no quota increase, probe resource or provider registration is requested.

If no actual portal memory record is available, obtain that same Microsoft
answer rather than repeating generic counts or researching undocumented
endpoints. Region listings, generic Web "No Limit" and successful what-if do
not prove memory headroom; quota confirmation is not a capacity reservation.
Conditional App permission applies only after necessity is confirmed and a
fresh status still shows unregistered. No registration has occurred.

**Creation remains NO-GO pending these inputs and the existing separate
approvals.** Actual destination MI, ingress/publishing denials, package
activation, mount/root/restore and delivered cloud monitoring cannot be
proved against nonexistent resources. Static disposition precedes specifically
approved unarmed creation; actual control commissioning precedes reliance/
paper admission/arming. This is not a live pass or silent gate move.
CAD/native-total freshness/full mixed replay, private imports, exclusive
source stop/consistent transfer, destination paper login, three complete
eligible sessions (currently 0/3) and explicit arming remain unchanged.

### Operator metadata and portal observations (2026-12-07)

The user approved one operator-run source metadata report, then separately
approved `sudo -n` solely to complete metadata traversal of the already
verified bot-data directory after a permission error. The operator established
SSH as the existing deploy user. Commands ran through that terminal, not an
agent-owned SSH key. No source file contents, credentials, broker requests,
new backup/checkpoint, ownership/permission changes or stop/restart occurred.

The report first verified the three expected public Compose mount bindings.
At **2026-12-08 01:44:19 UTC**, logs/Gateway/legacy history were measured;
bot data returned one `EACCES` and the report correctly exited 1.
The narrowly approved bot-data-only completion at **01:47:02 UTC** exited 0,
with no metadata errors, skipped symlinks or special files:

| Observed source | Logical bytes | Regular files | Qualification |
| --- | ---: | ---: | --- |
| Bot data | 164,840,037 | 96 | Completion replaces only the earlier incomplete subtotal; 9 DB and 16 WAL/SHM files by filename extension, not seven-target-store identity proof. |
| Bot logs | 60,657,018 | 6 | First observation. |
| Whole configured Gateway settings tree | 18,409,706 | 46 | Conservative size only; no non-secret classification or restore proof. |
| Known legacy backup location | 9,494,869 | 1 | One existing archive. |
| Compose `backups` candidate | N/A | N/A | Absent at observation; not proof that no other external history exists. |

The active three roots total **243,906,761 bytes**; including known legacy
history gives **253,401,630 bytes (241.66 MiB)**. The shared source filesystem
had 15,437,115,392 available bytes out of 48,274,628,608 at the first
observation. This is source headroom, not commissioned destination headroom.
The observations are not simultaneous or a consistent backup.
The increase from the incomplete bot subtotal is **not a growth measurement**.
Historical daily growth and other external history remain explicitly
unverified, not zero; no new monitoring/research stage or further source
collection is selected. Aggregate-only evidence is retained in the session.
The existing owner's completed copy/growth/local-staging planning result is
integrated above under the unchanged $50/reduced-admission/preserve-history
policy; no additional implementation batch is authorized.

The user initially authenticated only Azure CLI, then opened and authorized
checks in the signed-in shared portal. The actual **My quotas** UI was inspected
under its displayed existing-subscription filter, **App Service (Public
Preview)** provider, **All regions / Show all usage**. Searches for **`Flex`**
and **`memory`** each displayed **"No data to display for the selected filters."**
The informational **Total Regional VMs** banner is not a Functions memory
capacity confirmation. No memory limit, usage, headroom or exact-configuration
quota requirement was exposed; this does **not** mean zero quota or no quota
requirement. Browser inspection required the rendered cross-origin view;
no token/cookie inspection, hidden API, generic CLI quota rerun, quota request,
provider registration, resource/IAM change or support-ticket submission was
performed. Native interruptions were respected before continuing read-only
filtering. Authentication is complete; do not request sign-in again.

**Historical next action, superseded by the quota gate correction above:**
the precise Microsoft confirmation request above,
for the selected subscription and East US FC1 memory/configuration/provider
requirements. Drafting is not submission permission. No paid support purchase,
quota increase, probe resource or broader diagnostics/private attachments are
authorized. Resource creation remains NO-GO; the separate reviewed-main,
unarmed-commissioning and later source/broker/arming gates are unchanged.

### Review and stopping rule

Wait for the current task's committed handoff; do not pre-review its live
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

**Selected design: one D2as_v5 Linux VM, persistent Docker deployment, and an
external Azure Functions/Python 3.12 controller.** Start approximately one hour before
the exchange opens; deallocate only after verified session completion.
The approved **draft resource selection** is 2 sustained vCPUs / 8 GiB RAM,
two 64-GiB Standard SSDs, restricted networking, Functions, Blob storage and
small external monitoring. Functions hosting/permissions/cost validation remains
part of B5. The user chose a **strict $50 monthly estimate**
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
No Azure resources, scheduler, new runtime commands or shutdown permit have
been implemented. Oracle has not been stopped or freshly inspected.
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
    Controller["Azure Functions / Python 3.12<br/>Managed identity; bounded invocations"]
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
The controller is not an order-execution service and receives no trading secrets.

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
| External controller | Azure Functions/Python 3.12 with managed identity; hosting plan/SKU and required host/storage/package permissions await B5 validation; no controller on the sleeping VM |
| Supabase, existing | Retain the existing project, trading tables, publisher identity and dashboard integration; no replacement Azure database |
| Key Vault | Standard vault, Entra/RBAC, soft delete and purge protection; VM identity can read required credentials |
| Blob storage | StorageV2 Standard_LRS for coordination/recovery only, HTTPS/TLS 1.2+, anonymous/shared-key access disabled, identity-based access |
| Monitoring | Small PerGB2018 Log Analytics workspace, Functions controller diagnostics, independent scheduled-query alert and email action group; exact export/query contract awaits B5 validation |
| Budget | Dedicated resource-group $50 budget with alerts; **not a spending cap** |

Use names such as `vm-strategylab-paper-eus`, `func-strategylab-paper-eus`
and `stslpaper` plus an eight-character lowercase alphanumeric suffix.
Storage names are globally unique and limited to 24 characters; verify
availability at provisioning. The machine-readable resource draft, whose
Automation-specific entries await the approved B5 hosting revision, is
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

The controller identity gets a custom role scoped to **this VM only**: read VM
and instance state, start, invoke Action Run Command and deallocate.
The approved B4 code/IaC amendment adds only a separate
`Microsoft.Compute/locations/operations/read` grant at the dedicated resource
group for async status tracking, with actual effective access still unverified.
It adds no execution or other write authority outside this VM.
The controller has no VM create/delete/resize or role-assignment permission. Give separate
container-scoped Blob permissions for controller state, not backups.
The VM identity can write lifecycle receipts/backups but cannot deallocate
or grant roles. Define distinct `control`, `receipts` and `backups` containers;
only the controller can arm the active-owner record.
The owner lease is a cooperative fence, not proof that Oracle is stopped.

Use platform encryption at rest and HTTPS in transit. Customer-managed
disk/storage encryption keys, Bastion, NAT Gateway, private endpoints, ACR,
AKS and a second trading VM remain intentionally omitted.
Blob endpoints are network-public but **data is private and authenticated**;
the external controller needs access. This is a documented tradeoff, not a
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
The controller is given no Key Vault data-plane role and never transports secret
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
metadata without printing values. These adapters and tests are **not implemented**.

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

Two implementation prerequisites remain:

- Compose currently overrides `BROKER__IB_ACCOUNT_ID` explicitly. Its
  `environment` values take precedence over `env_file`, so hydrating Key Vault
  files alone cannot replace that value. Remove the private hard-coded override
  and verify the approved value actually reaches the bot without exposing it.
- `_to_ib_order` currently does not set the outbound IB order's actual `account`
  field. Connection/summary checks and internal account metadata are not complete
  order-account binding. Bind and verify regular market/limit/stop orders and all
  bracket/OCA parents/children in focused offline tests.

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

The Functions timer adapter must retain hourly dispatch at `:30` and the
weekday 09:15 checkpoint in `America/New_York`. Verify the selected plan's
timer/UTC behavior across DST rather than assuming local-timezone support or
fixed UTC offsets. The accepted controller's pinned calendar and dispatch
fences remain authoritative, including duplicate/late invocation handling.
Most invocations, including weekends/holidays, do nothing but emit a heartbeat;
neither cloud invocation nor VM start is an exact-time guarantee.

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

Never automatically start a missed session after its reviewed boot window.
A late boot/restart cannot make historical signals actionable or reset
one-attempt/daily-loss accounting. Entries require a fresh session admission
record, successful warm-up and existing strategy blockers cleared.
Without owner/state services, fail closed for **new entries**, while existing
broker-protected positions continue their approved management/EOD path.
No automatic intraday VM restart, image update or forced deallocation.

## Required runtime changes: not implemented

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
| Final stop receipt | Recorded fresh pre-disconnect reconciliation, writers drained/joined, bot stopped before Gateway and both verified stopped, complete stopped-writer backup verified/uploaded, single-use unexpired receipt; no claim of a new live broker observation after disconnect |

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
   Create and verify a provisional pre-stop bot recovery checkpoint. It is not
   the final full set, particularly while SDK callbacks or Gateway writers remain.
4. Recheck broker state immediately before stopping; reject intervening events,
   unknown visibility or identity changes. Retain that observation and its as-of
   time. Actually drain/join the bot and stop it before Gateway through the
   approved harness; verify both stopped and required writers terminated.
5. Capture the complete consistent stopped-writer bot/Gateway recovery set with
   manifest/checksums, preserving required history and credential exclusions.
   Verify its integrity and completed upload. Failure or an exceeded deadline
   blocks successful receipt/deallocation; retain the actual stop state and disks.
6. Record a single-use receipt bound to session date, VM resource ID and boot
   ID, release/config/calendar hash, owner generation, recorded broker observation,
   final journal/backup manifest, verified stop results, nonce and short expiry (proposed
   five minutes). Controller atomically claims it under the lease, checks
   expiry/identity/closed fence, then requests ARM deallocation. The receipt
   proves that stop/backup chain, not fresh broker state after disconnect.
7. Verify **Deallocated**, not just guest shutdown or Stopped/allocated.
   Reconcile delayed ARM completion. An expired receipt requires a fresh
   guarded verification, not extending its old expiry. Persist consumption
   and final power state so duplicate jobs cannot restart the same session.

A failed/unknown check leaves the VM allocated and alerts the operator; a cost
limit never authorizes unsafe shutdown. Protect this invariant against the
stop/deallocate race: durable fence remains closed, containers stay explicitly
stopped, and manual/automatic resume cannot bypass the owner generation.
Any manual interference invalidates the receipt.
Failure permits no automatic resumption. If stop partially failed, report which
services are actually stopped rather than claiming a complete stop.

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
and backup versions; proposed initial retention is 14 daily backups, plus
separately retained research evidence. Apply lifecycle rules to backups only,
never active leases/receipts. Archive or revise the budget before discarding
irreplaceable research data.

Target recovery point: last verified completed session; recovery time:
operator-led before a future session, **not guaranteed automatic failover**.
LRS and a single VM are not regional disaster protection. Test restore on an
isolated, non-trading destination, with entries disabled and no broker login.
Restore approved credential versions through Key Vault, not backup archives.
Stop/deallocate retains disks; configure disk
retention on VM deletion and review any resource-group deletion separately.

## Budget: estimate, not a hard cloud cap

The current three-session planning forecast is **$49.85510080**, rounded$49.86,
in **Source-backed budget planning closure** above. Source collection and the
finite copy/growth calculation are complete; assumptions are not measured
future bounds, enforced caps or actual commissioning.
The following baseline is historical, not a competing current forecast.

**Historical Automation baseline:** the table and job-minute calculations below
predate the approved Functions amendment. They preserve prior pricing evidence,
not a complete current quote. The $28.39 compute/disk/IP subtotal is unchanged;
Functions hosting, host/package storage, diagnostics and invocation costs require
a refreshed B5 estimate before provisioning. The $45.39 envelope and derivative
23-session estimate are not validated totals for the amended design.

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

## Monitoring and rollout gates

Cloud-side monitoring must survive a stopped VM and a failed/missing controller
invocation. Export bounded Functions invocation failures and structured
controller records to the workspace; verify actual tables and queries in B5.
Omit trading
secrets and raw account data. Emit a structured heartbeat even for a no-op,
and configure an independent scheduled-query alert for failed invocations
or stale/absent controller heartbeat. Handle the initially empty table and
log-ingestion delay explicitly; test a deliberately absent run.
Do not claim Activity Log alerts alone detect controller failures/absence.
Commission heartbeat-only cloud invocations before enabling the freshness alert;
these can run with power/trading actions unarmed. An unarmed controller still
emits no-op heartbeats, so pausing trading does not disable failure detection.

The 09:15 checkpoint checks host/mount/Gateway startup, not the existing
trading-readiness endpoint that can normally be 503 before warm-up.
Market-data freshness and E0 remain mandatory admission checks at warm-up.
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
{"id":"cicd-azure-runtime-layout-release","title":"Release the source-clean runtime layout fix","project":"deployment-cicd","status":"done","milestone":"Supervised paper MVP","note":"Separately user-approved ordinary PR7 merged2026-12-14T03:47:27Z. Main a5ce5ebf88a103f300ef8c139a85f46581fda320, parents exact a50/d4, tree d96377c139c995633e6d7b266935e12e01bfac99 equals accepted head. Parent independently verified remote main/merge object. PR49206309939 all3success; automatic postmerge49207757054 initiallyinprogress, subsequent parentread confirms all3success on actual merge. Source branch retained, no bypass/assessment/auto/deletion. All19 immutable-helper source blobs plus installer/dependency spec unchanged. No deployment/private/broker/start action.","acceptance":"Obtain explicit merge approval, retain ordinary exact-head CI/review evidence, merge without bypass and verify actual main/source identity before live layout. A release is not deployment or CAD admission.","reviewed":"2026-12-14","depends_on":["cicd-azure-migration-release"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"execution-azure-mvp-launcher","title":"Establish the minimal operator-controlled MVP launch route","project":"execution-quality","status":"review","milestone":"Supervised paper MVP","note":"Offline fresh-a5 operator source0444c887 and accepted-policy docs5a8638c verified: controller/operator60pass/no skips; selected regressions86pass/37 existing native skips. Explicit CLI-user adapter reuses guarded core, retains genuine exact unarmed grant, read-only observation and original ordered stop; all19 immutable helpers/installer/spec unchanged. Parent inspected adapter/tests; integrated source/release and real host/session checks remain distinct. No push/PR/merge/cloud/host/private/login/start/trading authority delegated.","acceptance":"One reviewed source-backed start/observe/stop route works without a published Functions app and retains actual VM/account/exclusivity/calendar/mount/image/owner/FX/risk checks, durable uncertain-response handling and ordered stop. Any source adapter requires focused tests and normal reviewed-main release. No operational authority inferred.","reviewed":"2026-12-14","depends_on":["execution-azure-design-review","cicd-azure-native-migration"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-azure-cad-admission","title":"Resolve supervised-paper CAD admission without a risk bypass","project":"execution-quality","status":"in_progress","milestone":"Supervised paper MVP","note":"After stale-mark/false-positive/negative loss explanation, user explicitly selected recommended broker-observed CAD/currentFX softwareUSD semantics and unchanged configured ownership-safe loss response for supervised paper. Unknown embedded-mark age/error remains acknowledged, no freshness guarantee/arbitrary TTL. Offline fresh-main candidate assigned to3198a43d-1be6-4897-b62a-354d44139daf; existing blanket fence still actual released behavior. Preserve numerical caps/five symbols, supported account-completion/availability and existing FX5s/10bps. Comprehensive synthetic integration spec, not new historical simulator. No live activation authority delegated.","acceptance":"Explicitly settle supervised-paper semantics and any bounded approved entry-blocked observations, actual response-availability/failure/loss-response policy and offline acceptance. Implement only that default-closed contract with unchanged numerical risk/five symbols, shared risk and broker checks, immutable evidence and focused synthetic portfolio coverage; normal review/CI/release before admission. Independent historical CAD parity remains deferred/unsupported, not falsely passed.","reviewed":"2026-12-14","depends_on":["execution-azure-design-review"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-azure-design-review","title":"Review the scheduled Azure paper-test design","project":"execution-quality","status":"done","milestone":"Daily collection design","note":"User accepted the design and requested end-to-end preparation after squashing backtest work into main. Confirmed scheduled D2as_v5, two SSDs, existing Supabase, Key Vault secrets/private account ID, non-secret host configuration and individual paper testing. Current preflight is authorized; creation/private import/cutover/arming still have specific approval gates.","acceptance":"Explicitly accept daily-start/full-day-only safety, Supabase/outbox recovery and Key Vault bootstrap/rotation policies, credit-use eligibility, budget and staged authorization boundaries; retain unresolved provisioning checks as gates.","reviewed":"2026-12-05","depends_on":[],"refs":["azure-scheduled-paper-design","execution-roadmap","gateway-evidence"]}
```

```taskboard-task
{"id":"reliability-azure-lifecycle","title":"Qualify the complete unattended daily lifecycle","project":"live-reliability","status":"backlog","milestone":"Deferred unattended operation","note":"User-selected supervised MVP defers full daily controller/recovery/monitoring qualification, not basic host ownership, persistence or safe-stop checks reused by the manual route. Historical accepted B3/B4, released clean-first-install/migration and actual installed-host evidence remain preserved above. Do not restore Functions/quota/full automated recovery as hidden first-MVP prerequisites. No unattended arming or complete eligible-session evidence is claimed; original sudoALL/Docker-root limitations remain.","acceptance":"Retain accepted immutable-resume/mount/identity/calendar, explicit account/order binding, all-or-nothing configuration, entry fencing, reconciliation and ordered backup/receipt evidence. Before later unattended operation, qualify genuine daily host/controller identity, complete normal recovery, independent monitoring and safe flat-settled stops with authentic sessions and no missing-store fallback or fabricated E0/FX. Existing protections required by the selected MVP route remain mandatory now.","reviewed":"2026-12-14","depends_on":["execution-azure-design-review"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"cicd-azure-controller","title":"Commission the external unattended lifecycle controller","project":"deployment-cicd","status":"backlog","milestone":"Deferred unattended operation","note":"User selected supervised MVP: Functions package/publication/activation, actual Flex quota, Functions-MI scoped allow/deny and independent automated diagnostic/absence/delivered-alert qualification are later work, not first-MVP prerequisites. Accepted B4/B5 code/native CI and historical FC1/settings/role/foundation evidence remain preserved; none proves runtime activation or identity. No controller package/job/schedule is commissioned by this scope change. Do not repeat accepted-code or portal campaigns.","acceptance":"Before future controller reliance, verify actual service-specific quota, exact private package activation/privacy, minimum-scoped identity execution, independent diagnostics/query/failure/absence alerts and bounded ARM/storage/runtime controls. No quota/provider/support changes, publication or scheduling without specific authority.","reviewed":"2026-12-14","depends_on":["execution-azure-design-review","reliability-azure-lifecycle"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-infrastructure","title":"Close remaining unattended infrastructure qualification","project":"deployment-cicd","status":"backlog","milestone":"Deferred unattended operation","note":"Actual39-object cold deployment and historical10assignments/two-definitions/settings evidence remain preserved above; resources are not being recreated. Remaining Flex quota/complete unattended commissioning is deferred by the user's supervised-MVP selection, not passed or a first-MVP dependency. Retain the no-support-prerequisite decision and unchanged conditional budget evidence; disks/IP remain retained/billable. No new resource, role, provider or policy action is authorized.","acceptance":"Before future external-controller reliance, close actual service-specific quota and remaining approved infrastructure/IAM execution evidence without claiming generic SKU counts, created roles or historical forecasts prove runtime readiness. Preserve original approved resource identities, privacy and budgets; selected MVP route still verifies its genuinely required access and original host/disk.","reviewed":"2026-12-14","depends_on":["execution-azure-design-review"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"execution-azure-prepare","title":"Prepare the host for the supervised paper MVP","project":"execution-quality","status":"waiting","milestone":"Supervised paper MVP","note":"Functions/quota/controller/automated-DR qualification excluded from first-launch chain. Existing helper migration, a50 image/private manifest and last verified December14T02:31:16Z deallocation retained, not new live proof. LayoutPR7 now releaseda5ce5ebf, both PR/main CIall3success. Manual-route and accepted-CAD offline candidates underway, not released/deployed. Reuse seven saved versions/endpoint; preserve source/private/history/oldimages, no secret re-entry. Prepare only specifically approved persistent layout/complete credentials/matching image/config and genuinely required manual-route permissions. No login/entry authority implicit.","acceptance":"After reviewed layout release and supported operator route, an explicitly approved bounded batch verifies intended host/disk/MI/UID/mount/source/helper, minimal template-preserving runtime layout, atomic restricted hydration and matching image/config fingerprints. Retain durable storage/basic recovery/safe-stop prerequisites without demanding the full unattended platform. Stop before broker login unless a separate bounded observation is specifically approved.","reviewed":"2026-12-14","depends_on":["cicd-azure-native-migration","cicd-azure-runtime-layout-release","execution-azure-mvp-launcher"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"cicd-azure-clean-release","title":"Release accepted clean-first-install code through main","project":"deployment-cicd","status":"done","milestone":"Reviewed clean-history release","note":"User-approved PR5 merged2026-12-12T05:48:55Z. Parent independently verified exact remote maind0b750f55439bcb1f914a847af3c31d194200ac6, parents053ce752/2f667fc and tree equality with accepted featurehead, preservingf861baf ancestry. Native PR48937783907 all3jobs success athead2f667fc, runtime1330/no skips; logs verified. Feature retained, no source changes or bypass reported. Automatic main push48938221618 separate, initially running. No cloud/install/service/account/arming action.","acceptance":"The accepted clean-first-install branch is merged to main after applicable PR checks pass; retain actual PR/head/base/merge identity and verify exact remote main. Preserve native code acceptance separately from docs-only successor and post-merge evidence. No production start or commissioning inferred.","reviewed":"2026-12-12","depends_on":[],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-host-migration","title":"Establish supported migration of the installed Azure helper","project":"deployment-cicd","status":"done","milestone":"Reviewed existing-host update","note":"Offline engineering acceptance only: verified code7f3051319cde635158b8e0cfc04dc442bb24f74b/native49001341864 all3success, nativehost49/no skips, runtime1330/no skips, guardrails457/37explicitnativeskips. Finaldocs-onlyf3e4c90b74ae7500725ca0076de668c5e1792caa remoteverified/directparent7f, onlyREADME+reliabilitydelta; bounded integrated review no blocking finding. Explicit legacy053/knownlock/nativepackage/controls checks, old release/private preservation, complete unchangedready/committedretry, partialpreparingrefusal. Initialinstallrefusal preserved; nohotupgrade/policybootstrapallowed. Main d0 unchanged, no PR/release/realmigration/VM/private/cloud/account/startaction. Next release and separately approved actual host migration.","acceptance":"A bounded reviewed supported migration procedure or implementation handles the actual existing installation, preserves prior release/private state and fail-closed controls, verifies the new reviewed-main artifact and installed wrapper/runtime, and defines failure recovery without invoking broker/startup. Production execution needs its specific approval and actual evidence.","reviewed":"2026-12-12","depends_on":["cicd-azure-clean-release"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-migration-release","title":"Release supported legacy host migration through main","project":"deployment-cicd","status":"done","milestone":"Reviewed migration release","note":"User-approved PR6 merged 2026-12-13T01:42:01Z. Independently verified actual remote main a50f79defc425c74ad01bb7495a1dd74f4cec9ef, parents d0+f3e4c90, tree eff4119 identical to accepted feature, source7f ancestry and retained feature. Exact-head normal PR49051947128 all3 jobs/steps succeeded; actual logs host49/no skips, runtime1330/no skips, guardrails457/37 native skips, Functions4/10 deselected plus imports/candidate refusal. Automatic main49052470027 in progress, not credited. No assessment/bypass/new implementation or host/private/account/install/start/arming action.","acceptance":"User-authorized migration PR merged through normal applicable checks, exact head/base/merge and remote main verified, accepted source ancestry/tree retained and final docs evidence distinguished from tested code. No feature deployment or production action inferred.","reviewed":"2026-12-13","depends_on":["cicd-azure-host-migration"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-native-migration","title":"Perform approved non-trading native host migration","project":"deployment-cicd","status":"done","milestone":"Actual installed-host update","note":"Specifically approved actual batch completed: original VM/image/disks/MI/controller/inactivity guards, temporary start02:47:15Z, native clean maina50 bundle02:48:14Z, actual released legacy053/known-lock migration/readback02:51:09Z, exact VM verified deallocated02:52:39Z. Actual19-source/12-original-wheel/6845730-byte bundle independently pinned manifest2e2ab7/treec370; original venv/package/native compatibility passed. Durable committed targete4c9cecc/oldtree42c269 unchanged, original sudoers/private state preserved, new root wrapper/launcher/source/nativeBlob12.30.3/crypto51.0.1/argument refusal verified, zero containers/producers/policybootstrap and no resume. No private configuration/broker/bot/Gateway/controller/Oracle/account/image/new-resource/format/reboot/arming action. Approval consumed, operational commissioning separate.","acceptance":"Specifically approved intended-host batch verifies actual identity/exclusive inactivity/UID/mount/cleanmain/legacyartifact/runtime/control/pin, builds and independently verifies native reviewed-main bundle, completes supported durable migration/readback with old state preserved, never invokes resume/start, and safely returns verified nonproducing destination to deallocated state. Any failure preserves evidence without forced retries, deletion or rollback.","reviewed":"2026-12-13","depends_on":["cicd-azure-migration-release"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"cicd-azure-main-image","title":"Prepare the matching reviewed-main bot image without startup","project":"deployment-cicd","status":"done","milestone":"Non-trading image preparation","note":"Specifically approved actual intended-VM batch passed December14: start02:05:32Z, actual reviewed maina50 full-release-tag build/readback02:07:51Z, exact original VM verified deallocated02:09:08Z and independently refreshed02:09:32Z. Image sha256:4591802fbaba10b46ed11e0e9a511b64350619e2714d06da634128467e9629b4,285640223bytes, correct OCI revision/linuxamd64/trading. Fresh identity/mount/UID/helper/source/controller/inactivity gates passed. Old images/tags including old053/local, immutable/helper/private state preserved; zero containers/producers/policybootstrap. Root intent/private log/result retained. No prune/Compose/deploy/resume/private hydration/controller/broker/Oracle/account/arming; approval consumed. Image prepared not activated.","acceptance":"Specifically approved intended-VM batch freshly verifies exact inactive baseline/controller/reviewed main/mount/helper, builds actual reviewed Dockerfile under a new nonoverwriting release tag with SOURCE_REVISION=a50f79defc425c74ad01bb7495a1dd74f4cec9ef, pins actual local image ID and revision, preserves old artifacts, verifies no application containers/producers/private policy/bootstrap and returns the original VM to verified deallocated state without startup. Failures/uncertain mutations retain evidence for review.","reviewed":"2026-12-14","depends_on":["cicd-azure-native-migration"],"refs":["azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"execution-azure-cutover","title":"Run and safely close the first supervised Azure paper session","project":"execution-quality","status":"waiting","milestone":"Supervised paper MVP","note":"Current user-selected first-release endpoint is actual unchanged five-symbol signal-driven paper operation under operator supervision, not full unattended collection. Source preparation and reviewed CAD contract/implementation precede exact session approval. Preserve Oracle/Supabase history and original private mappings, actual ownership/calendar/newhistory/E0/FX/risk checks. No Functions/Flex/scheduled-alert/fullhistorical-parity qualification is required for this first run. No entry, reset, cancellation, liquidation, broker login or VM start has been authorized by the scope decision.","acceptance":"With specific session/login/conditional-entry/stop approval, verify exclusive source inactivity and actual correct paper account/allclient flat/orders/reconciliation, genuine session/lineage, fresh data/native totals/decisionFX/E0 and unchanged limits. Observe actual strategy/orders when signaled, journals/logs/Supabase through EOD, then retain usable credential-excluding backup and required guarded bot-beforeGateway stop evidence and verified intended VM deallocation. Do not force a trade or claim an unexercised fill path; failures preserve history. No unattended arming is implied.","reviewed":"2026-12-14","depends_on":["execution-azure-prepare","execution-azure-cad-admission"],"refs":["azure-scheduled-paper-design","gateway-evidence","laptop-paper-handoff"]}
```

```taskboard-task
{"id":"execution-azure-shakedown","title":"Observe three complete daily-cold-start Azure sessions","project":"execution-quality","status":"backlog","milestone":"Deferred unattended qualification","note":"Not observed. User explicitly deferred three-session qualification from the first supervised MVP;0of3 is preserved, not treated as a first-run prerequisite. Keep five symbols/full-day risk settings and existing Supabase identity; skip half-days initially. More compute/liveness is not evidence of replay or complete sessions.","acceptance":"After the supervised MVP, retain three consecutive complete eligible sessions with approved Key Vault bootstrap, cold login, warm-up/E0, fresh data, reconciled fills/commissions/benchmarks, verified Supabase persistence and explained outbox backlog, EOD/cooldown, recovery backup, guarded stop and deallocation; explain every exclusion.","reviewed":"2026-12-14","depends_on":["execution-azure-cutover"],"refs":["azure-scheduled-paper-design","portfolio-paper","gateway-evidence"]}
```

```taskboard-task
{"id":"reliability-azure-arming","title":"Approve and verify scheduled daily operation","project":"live-reliability","status":"backlog","milestone":"Deferred unattended authorization","note":"No schedule is armed. User selected supervised MVP and deferred permanent scheduling/arming. Future manual shakedown, complete failure evidence and explicit operator authorization remain prerequisites; no automatic Oracle failover or inferred acceptance from MVP completion.","acceptance":"Before future unattended operation, operator approves named VM/account/release, calendar/boot/shutdown/failure/budget policy and maintenance boundaries; complete controller/identity/monitoring/recovery and observed scheduled starts/safe stops prove the policy. Retain actual observed release/costs, not just liveness.","reviewed":"2026-12-14","depends_on":["execution-azure-shakedown","cicd-azure-controller","cicd-azure-infrastructure"],"refs":["azure-scheduled-paper-design","gateway-evidence"]}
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
