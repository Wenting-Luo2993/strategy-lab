# IBKR Paper Trading Stack (Docker Compose)

This is the production deployment for the paper-trading bot. It runs two containers on one host:

| Service | Image | Role |
|---------|-------|------|
| `ib-gateway` | `ghcr.io/gnzsnz/ib-gateway:10.50.1f` (pinned by digest) | IB Gateway + IBC + Xvfb, auto-login, paper API |
| `trading-bot` | built from `vibe/trading_bot/Dockerfile` | Strategy, broker client, in-process Supabase `RemoteDataPublisher`, health API |

The bot connects to `ib-gateway:4004` over the Compose network. `4004` is the image's socat relay to the in-container paper API on `4002`. No IB port is published to the host. The bot health API is published on `127.0.0.1:8080` only.

Every host and every coding agent deploys the same way: merge to `main`, then run [`deploy.sh`](deploy.sh) on the host as the deploy user (no sudo). It preflights, pulls `main`, rebuilds, recreates, verifies and logs to `deploys.log`. Do not hand-type `docker compose`/`systemctl` commands for routine operations, and do not hand-install IB Gateway, IBC or a Python venv on a host. Coding agents follow the [`deploy-trading-bot` skill](../../.claude/skills/deploy-trading-bot/SKILL.md).

| Task | Command (from `/opt/strategy-lab`) |
|------|-------------------------------------|
| Health report (read-only) | `bash deploy/ibkr-docker/deploy.sh status` |
| Passive connection watch (read-only, Ctrl+C to stop) | `bash deploy/ibkr-docker/deploy.sh status --watch-connections` |
| Record passive evidence (approval required; foreground, Ctrl+C to stop) | `bash deploy/ibkr-docker/deploy.sh status --watch-connections --record-connections` |
| Preflight only | `bash deploy/ibkr-docker/deploy.sh check` |
| Ship a code change | `bash deploy/ibkr-docker/deploy.sh bot` |
| Gateway image/settings or IBKR password change | `bash deploy/ibkr-docker/deploy.sh gateway` |
| Undo the last bot deploy | `bash deploy/ibkr-docker/deploy.sh rollback-bot` |
| Pause this host without deleting containers/data | `bash deploy/ibkr-docker/deploy.sh stop` |
| Guarded Azure stop/backup, separately approved prepared main only | `bash deploy/ibkr-docker/deploy.sh azure-stop` |
| Read-only original guest/receipt confirmation | `bash deploy/ibkr-docker/deploy.sh azure-stop-check <session/nonce.json>` |
| Commissioned Azure exact-set daily start (current explicit grant required) | `bash deploy/ibkr-docker/deploy.sh azure-resume` |
| Read-only same-boot initialization checkpoint, not entry/broker readiness | `bash deploy/ibkr-docker/deploy.sh azure-session-check` |
| Retry reviewed dashboard metric conflicts (approval required) | `bash deploy/ibkr-docker/deploy.sh recover-dashboard-metrics` |

`deploy.sh` refuses to change anything Mon–Fri 09:25–16:05 ET unless `--allow-market-hours` is given, and prompts before changing production unless `--yes` is given.

For the proposed daily-start Azure destination, read the
[scheduled VM design](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md).
The user approved implementation/preflight in a fresh branch after the backtest
squash. The experimental runtime now implements checkpoint/stop evidence and
the guarded stopped-writer backup/receipt actions below. The bounded daily-host
launcher/external dispatcher now have offline implementations; reviewed-main
deployment, Automation packaging and operational commissioning remain unfinished.
Supabase persistence is retained; secrets/private
IDs, including the expected IB paper account, come from Key Vault and non-secret
values from reviewed host configuration. Compose account precedence and explicit
outbound IB account binding have focused offline coverage in this branch.
Specific Azure creation, private credential import, Oracle cutover and scheduler
arming remain separate approval gates.

### Capital/funding selection and protected account qualification

The [capital/funding design](../../docs/trading-bot-mvp/ibkr-integration/capital-and-funding-policy-design.md)
defines the startup `BROKER__CAPITAL_POLICY_V2_ENABLED`,
`BROKER__CAPITAL_PROFILE`, `BROKER__CAPITAL_FRACTION` and
`BROKER__FUNDING_POLICY` settings. Defaults preserve whole-account behavior.
Currency profiles require actual account-update equity, not currency cash.
Cash-only explicitly refuses today's unbounded market/stop entry routes.
No automatic FX, additional login or feature-flag entry authority exists.

The isolated commissioned probe now mounts only each phase's mode-0700,
UID1000 private directory and writes a bounded mode-0600
`account-capture.json`. Never print/copy raw captures or independent expected
amounts into logs, chat, source, taskboard or CI. The released
`vibe.trading_bot.core.account_capture` offline module supports
`--capture <private-file> --capabilities-only` and
`--capture <private-file> --expected <private-file>`; stdout is fixed
allowlisted metadata. The design records file protections, replay schema
and limitations. Actual capture/VM qualification remains separate from
source tests.

First-run commissioning still refuses existing history/owner/daily/bootstrap
controls. A later-session profile change instead requires the separate fixed
root selection `/etc/strategy-lab/azure-capital-requalification.json`, with
complete exact source/target identities/settings, paused unarmed owner,
verified full predecessor stop/backup, original stopped writers, unchanged
history, later session and an at-most-15-minute deadline. Only policy fields
and fresh same-account/policy CAD acceptance may change. The same supported
`azure-commission` no-argument wrapper emits a fresh target cold-login
**candidate**, not activation/adoption, a grant, owner change or E0.
First-install and requalification selections cannot coexist; abort remains
available. Existing independent root adoption and fresh unarmed operator
restore/reconciliation are mandatory. Never clear history, exclude settings
from their hash or reuse expired proof to make a switch succeed.

#### Missed first-ever operator session (unused runtime83 grant only)

This is a **selected-operator/root supervised maintenance transition**, not first-run
commissioning, capital-policy requalification, daily stop, or permission to
start trading. It applies only to the exact installed
`83aae1f7592e6973680a41ef103aba9bd670d862` helper/bot lineage with generation-one,
unarmed, unpaused, unused `operator_session` authority, `recovery:null`, and
the explicit new-history authorization. The earlier full session must have
closed; explicitly select the earliest later eligible full calendar session
whose 08:30 ET qualification/activation boundary has not passed. A missed
cutoff does not stop engineering: use the reviewed calendar to prepare the
next preparable session, skipping already-passed eligible days and closed
days. Never silently retarget an existing attempt. No Functions deployment
is required; midday startup and unattended operation remain separate,
deferred work.

The [source contract](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#unused-first-session-rollover)
records the gap and source-only acceptance. Any bootstrap, genesis intent
(including a partial file), journal/trading root, restore/start/failure history,
claim, dispatcher blob (even empty), pending/uncertain operation, receipt or
recovery set excludes this route. Do not remove any of these to qualify.
Only the exact authenticated December8 nontrading probe pair described below
is a supported historical object exception, not a daily receipt/backup.
Only original stopped commissioning containers and the exact separately named
configuration-only derivation container are allowed. A parked
pre-genesis host is **not** a completed daily stop/backup.

The sidecar preserves installed runtime83 source/image, original daily and
commission-abort wrappers, sudoers, all credential versions, account/dashboard
identities, calendar, ruleset, five symbols, whole-account CAD policy and every
numerical limit. Only the complete settings' explicit CAD acceptance
`session_date`, `accepted_at`, and `expires_at` change. Full settings/runtime
hashes change honestly. The same genesis lineage is retained, owner generation
advances to two, and a fresh grant replaces the unused old grant.

**Private review input:** root-owned mode-0600
`/etc/strategy-lab/azure-missed-first-session.json`. Never put it in Git/chat.
Its exact top-level keys are:

| Key | Required content |
| --- | --- |
| `selection` | Schema 1; fresh 32-hex `attempt_id` and `target_grant`; `expires_at` within 15 minutes; exact new `helper_release`; independently established `previous_tree_sha256` and `previous_lock_sha256`; complete `source_runtime`, `target_runtime`, `source_settings`, `target_settings`, exact persisted `source_owner`, explicit `target_session`. Optional `preparation` is exactly the authenticated artifact/retirement binding below. No fields excluded from hashes. |
| `commission` | Existing schema-1 bounded commissioning policy, same attempt/deadline, original source83/image/storage/VM/disk/calendar, `exclusive_paper_login_reviewed:true`. `credentials_manifest` is `/etc/strategy-lab/credentials-rollover-<attempt_id>.json`. |
| `files` | Raw SHA256 map for all six original root JSON documents: daily, stop, adopted evidence, deployment-readable credentials, daily's original credentials manifest, and original controller policy. Paths must be direct `/etc/strategy-lab/*.json` files. |
| `trees` | Existing retained-tree digests from `commissioning_history_digest`: data-root `commissioning`, `/var/lib/strategy-lab-session-preparation`, current `/var/lib/strategy-lab-commission` and **all** its archived attempt directories. Contents/modes/ownership remain bound. |
| `containers` | Exact name-to-`DockerHost.inspect` document map of **every** original stopped commissioning container, not just the accepted attempt, plus the exact separately root-bound `sl-first-settings-<attempt>` configuration container when derived below. No production/foreign container may be included. |
| `target_credentials` | Complete existing version-pinned credential manifest; only the dated CAD acceptance template changes, matching `target_settings` exactly (without the privately hydrated `account_id`). |
| `controller_policy_path` | Original root-reviewed controller policy JSON path; runtime must equal `source_runtime`. Retain its exact `job_seconds` (supervised policy uses 600). |
| `controller_policy` | Complete exact original controller policy at that path. The selected operator independently verifies this binding before cloud writes. |

The complete settings include private Supabase/webhook fields: never print
them, reconstruct them manually, copy them through ARM stdout, or substitute a
redacted model. The supported **configuration-only review derivation** is:

1. On the existing operator workstation, in a directory whose ACL permits only
   the selected user (and required system administrators), run
   `python deploy/ibkr-docker/first_session_review.py --create-key <private-review-key.pem>`.
   Deliver **only** the generated `.pub` public key to the original guest.
   Never send the private key or Azure operator credentials to the VM.
2. After normal reviewed-main release and the separately approved clean-host
   source advance, root creates mode-0600
   `/etc/strategy-lab/azure-first-session-review-input.json`. Its exact keys are
   `schema:1`, fresh `attempt_id`, `expires_at` within 15 minutes,
   `helper_release`, independently verified `previous_tree_sha256` and
   `previous_lock_sha256`, explicit `target_session`, fresh `target_grant`,
   `controller_policy_path`, the explicitly reviewed
   `exclusive_paper_login_reviewed:true`, `operator_public_key` (complete PEM public-key
   string), and `target_acceptance` containing **only**
   `session_date`, `accepted_at`, `expires_at`. This is the operator's new dated
   acceptance; policy/account/caps are not supplied as editable replacements.
3. Root invokes the reviewed source with the original immutable83 interpreter:
   `/opt/strategy-lab-host/releases/83aae1f7592e6973680a41ef103aba9bd670d862/venv/bin/python -B deploy/ibkr-docker/first_session_review.py --build`.
   It verifies original VM/owner/controls/disk/quiescence and frozen image, then
   uses only a generated harness-controlled settings service:
   `network_mode:none`, read-only filesystem, UID1000, no capabilities, bounded
   resources/45-second interpreter alarm, no Docker logs, no Gateway/app
   entrypoint and no trading mounts. Inside the **unchanged image**, its real
   `AppSettings()` and `commission_probe.configuration` must reproduce the
   entire original runtime/settings hash. Only the three explicitly selected
   acceptance dates are replaced; the real model validates/serializes the
   complete target and computes its honest new runtime.
4. Both complete models and all source bindings are retained root-private under
   `/var/lib/strategy-lab-first-session-rollovers/review-<attempt>/`; the exact
   full review is written mode-0600 at the fixed policy path above. The stopped
   `sl-first-settings-<attempt>` container remains separately identified; it
   is **not** a broker login or either cold-login proof. The full review is
   encrypted with a fresh AES256-GCM key wrapped by RSA3072-OAEP to the operator
   public key. Only that ciphertext is uploaded create-only to
   `receipts/first-session-reviews/<attempt>.encrypted.json`, using the existing
   VM receipts Contributor permission; control remains Reader. The locally
   root-bound full-review/ciphertext hashes permit **only this exact object**
   and this exact stopped settings container through the subsequent gate.
   It is a review transport artifact, never a daily stop/recovery receipt.
5. On the original selected-user workstation, run
   `python deploy/ibkr-docker/first_session_review.py --download --storage <original-storage> --attempt <same-attempt> --subscription <original-subscription> --tenant <original-tenant> --principal-id <previously-selected-user-object-id> --private-key <private-review-key.pem> --output <private-local-review.json>`.
   It authenticates the same selected user, downloads only the exact ciphertext,
   verifies authenticated decryption/full checksum/selection, and writes the
   complete review directly to the protected local file without displaying
   any settings values. Retain all private/key/ciphertext evidence; no agent
   needs to inspect secret values or transport a plaintext credential export.

The original absolute 15-minute deadline covers derivation, preparation,
qualification and adoption; do not extend/rewrite it to repair partial progress.
Canonical model serialization may normalize `+00:00` to `Z`; template matching
compares those timestamps semantically without excluding anything from the
complete settings hash. Policy/credential templates must reflect the
operator's actual fresh explicit acceptance.
The existing read-only probe constructs full `AppSettings`, verifies their
hash, and checks the account, positions and orders; it does not invoke live
CAD risk admission. Qualification may therefore run before target-date
midnight. Actual startup/risk still requires the target ET date and unexpired
acceptance; this procedure does not waive that guard.

##### Preserved probes and an expired pre-derivation input

This source route is **not host acceptance or permission to operate**. Release
and exact-head/main CI, independent review, approved maintenance and real VM-MI
authentication still precede its use. The original source83/image, account,
owner/genesis lineage, financial policy, credentials and history stay unchanged.

The only supported retained probe path, in **each** of receipts and backups, is
`commissioning/nontrading-20261208-04450e1e2b3e88dd5433491e/probe.json`.
Both canonical UTF-8 compact sorted JSON bodies must be identical, at most
1024 bytes, with exactly `schema:1`, `kind:"non-trading-identity-probe"`,
`release_sha:"053ce752f1a0ef21d15436724a46e71013ab3ce0"`, that exact trailing-slash
prefix, and `utc`. Payload UTC and service creation/last-modified times must
fall inside the original December8 21:19:14.7906655Z--21:25:38.4084495Z interval
(the validator uses conservative inward microsecond bounds). Authentication
uses ETag-conditional bounded reads, stable properties and repeated complete
inventories. Added/deleted/changed/unequal objects, unknown names, authorization
failures and uncertain reads refuse. There is no `commissioning/` exemption,
permission change or false-empty fallback. The selected operator need not gain
backup-list permission: the root observer uses the existing VM managed identity.

Preserving the authenticated pair **in place** is the selected alternative.
Copy/verify/archive/delete would add writes, deletion authority, new identities
and interruption/reconciliation cases, while still needing all coupled guards
to recognize retained evidence. It is not implemented. Empty receipts/backups
remain supported. Later guards permit only this exact reviewed pair plus the
current root-hash-bound encrypted review object, never older review objects.

The original `/etc/strategy-lab/azure-credentials-readable.json` may legitimately
retain an earlier dated acceptance than daily's authoritative
`credentials_manifest`. Do **not** overwrite it, repin its hash or invoke
`--copy-reviewed-manifest` as a replacement operation. Observation/retirement,
private derivation and sidecar validation share one strict comparison: both
manifests must validate; both acceptance objects have exactly the four string
fields `policy`, `session_date`, `accepted_at`, `expires_at`; policy is exactly
`SUPERVISED_PAPER_OBSERVED_CAD_V1_UNBOUNDED_MARK_ERROR`; session dates are canonical
ISO dates and timestamps are timezone-aware with accepted-before-expiry.
Only those three date values may differ. Vault, every secret version, account/
currency/configuration and all other fields remain identical. Missing/extra/
malformed acceptance is refused, not treated as an older template.

Independently verify and retain **each** original raw hash, not equality of the
two complete documents. The complete review/retirement binds all six original
root files separately; a later date-only edit still violates its exact hash.
This comparison changes no file or current authority. The builder checks it
**before** creating any review directory, settings container, policy or encrypted
delivery. Target settings and authoritative dated acceptance still undergo the
existing full-model/runtime checks; this historical comparison is not admission
or permission to reuse expired acceptance. Only the existing separately reviewed
adoption transaction later stages target metadata after archiving original bytes.

Only an already expired, genuinely failed-**before-derivation** input can be
retired. The fixed original input must remain byte-identical; CONTROL must
contain only its original `operation.lock` and fully closed earlier retirement
records. There must be no review directory, settings container, rollover
workspace/policy, cloud phase/claim/dispatcher, bootstrap or trading/genesis/
recovery history. All original commissioning containers must be stopped and
independently match their protected baseline. No abort/reconcile action against
the original commissioning attempt is used.

Under separate approved outside-market maintenance, from the exact clean
reviewed-main checkout, use the original83 interpreter shown in derivation
step3 with these **separate** actions:

1. `first_session_review.py --observe-probes --helper-release <exact-main-sha>`
   authenticates both containers and emits only `SL_PROBE_BASELINE` metadata/
   hashes. Privately retain that exact manifest. A 403 is a blocker, not empty.
2. `first_session_review.py --observe-retirement --helper-release <exact-main-sha>`
   emits the current full private snapshot's digest in `SL_PREPARATION`.
   Independently compare original owner/controller, six policy hashes, all
   original trees/container identities and immutable83 bindings against the
   protected original baseline. The observation does not retire anything.
3. Preserve the actual failed output/context and original local selection in
   a protected, independently reviewed exact-byte evidence bundle (1--262144
   bytes). Deliver it root-owned0600 at
   `/etc/strategy-lab/azure-first-session-retirement-evidence-<expired-attempt-id>.bin`.
   Do not fabricate failure evidence, put private contents in stdout/Git, or
   replace the original input/selection. Never include operator tokens or
   private keys in the bundle. Root creates0600
   `/etc/strategy-lab/azure-first-session-retirement-review.json` with exactly
   `schema:1`, original `attempt_id`, exact current `helper_release`,
   `expires_at` future and at most ten minutes, `snapshot_sha256` from step2,
   raw `failure_evidence_sha256`, and
   `failure_observed_before_derivation:true`. Unknown failure location refuses.
4. With the specific retirement approval, invoke
   `first_session_review.py --retire-prederivation`. Under the original lock it
   authenticates/rechecks the snapshot and evidence, preserves exact original
   `input.json` and `failure-evidence.bin`, writes immutable `intent.json`,
   rechecks unchanged state and closes before its separate deadline with
   `closed.json`, all under
   `/var/lib/strategy-lab-first-session-rollovers/retirements/<expired-attempt>/`.
   Original owner/controller/input/commissioning/history are never rewritten.
   Retain the returned chain-head digest. Every original input ID/grant is
   retired, not extended; the unused genesis authority itself is not consumed.
   Partial/missing/malformed/branched journals block every successor. A lost
   response requires read-only verification of the exact retained closure;
   never retry retirement or remove a barrier.
5. Explicitly approve a **fresh** eligible target, different attempt ID/grant,
   original independent frozen83 tree/lock/controller bindings, new dated CAD
   acceptance and a genuinely new15-minute deadline. Create a new root0600 file
   `/etc/strategy-lab/azure-first-session-review-input-<fresh-attempt-id>.json`
   with the existing thin-input keys plus exactly:
   `preparation:{"schema":1,"previous_retirement_sha256":"<exact-closed-head>","artifacts":<step1-manifest>}`.
   The manifest has exactly `schema:1`, `profile:"nontrading053-20261208-v1"`,
   `receipts` and `backups`; each list is empty or contains the single exact
   object binding with `name`, `etag`, `version_id`, `size`, `sha256`.
   Paired lists must agree in count. The build reauthenticates actual objects,
   original policies/owner/controller/ETags/trees/containers and the complete
   retirement chain; a changed original binding is not requalified by retirement.
6. Invoke the original83 interpreter on the reviewed source with
   `first_session_review.py --build --input <exact-new-versioned-file>`, then
   follow the existing private-review/sidecar/qualify/adopt/release/activation
   sequence. A versioned input without a closed predecessor refuses.
   No implicit latest-input selector exists: bare `--build` still selects the
   unchanged original input and refuses its expired/retired authority.

Committed retirement is historical evidence, not renewable permission:
its ten-minute deadline is checked for its transaction, not re-applied to a
later explicitly approved fresh build. The new15-minute attempt and separate
activation retain their own real deadlines. For example, the unchanged
December16 owner may prepare December18 after December17's cutoff, if the
reviewed calendar makes December18 the next preparable full session and all
work completes before December18 08:30 ET. This does **not** permit a
December17 midday start; actual startup remains target-date08:30 <= ET <09:15.
Exhausted reviewed calendar coverage is a real blocker, not permission to
invent a business day or modify runtime83's calendar.

##### ARM polling is not mutation replay or guest completion

Before creating a fresh finite review, use separately accepted reviewed-main
source whose native ARM client supports the **actual returned** Compute
operation header. Never retry an accepted VM start/deallocate/Run Command POST
because polling failed, strip its signed query, substitute a new operation ID,
or extend the original review deadline. Preserve the private exact header,
request identity and failure journal; signed URL values must not enter chat,
Git or diagnostic stdout. Read-only reconciliation of original-resource power
does not establish guest qualification, a trading shutdown receipt or admission.

The client follows the original URL unchanged, authenticated only to
`https://management.azure.com`, the original subscription, and the exact
`Microsoft.Compute/locations/eastus/operations/<operation-id>` path. Both
profiles require singleton `api-version=2024-11-01`:

- Legacy: only that field and optional singleton `monitor=true`; operation ID
  is exactly32 hexadecimal characters or a canonical36-character GUID.
- Signed: exactly `p`, `api-version`, `t`, `c`, `s`, `h`, each once, with optional
  singleton `monitor=true` (at most seven fields). Operation ID
  and `p` are canonical GUIDs; `t` has1--19 decimal digits; each opaque `c/s/h`
  token has1--4096 unpadded base64url-alphabet characters. The entire URL is at
  most8192 ASCII characters. These are bounded client compatibility limits,
  not a claim that Microsoft documents these token fields or guarantees future
  certificate/signature lengths. No signature/token is decoded or rewritten.

Blank/duplicate/unknown/partial fields, encoded aliases, whitespace/controls,
fragments, foreign identities/regions/providers/APIs, malformed GUIDs,
userinfo/ports and oversized values refuse before authentication. Redirects
remain disabled. An unrecognized future service profile is a review blocker,
not permission to broaden the endpoint, query, identity or IAM.

An `Azure-AsyncOperation` response must carry its explicit operation `status`;
bare resource `provisioningState`, an empty tracking body, Failed/Canceled/
Cancelled or unknown completion is not success. New controller pending records
retain whether that header requires status; older records without this flag
default to requiring status, and malformed flags refuse. The separate
Location-only terminal200/204 route remains, but a guest command additionally
needs the actual successful REST component rows, no stderr and the exact
identity-bound stdout marker. A bare/CLI-only ProvisioningState row containing
literal `[stdout]`/`[stderr]` text is not that evidence. The only supported
native ProvisioningState profiles are the observed qualification envelope and
the exact root-emitter adopt/release contracts described below; other native
output forms remain unsupported. Caller failures retain
their durable pending/blocked or paused barriers; reconcile without repeating
the POST or pretending a new finite attempt repairs an uncertain old phase.
After a genuine202, both original tracking headers, accepted status and
status-kind metadata are persisted privately **before** either URL is
validated. An unknown primary or secondary profile therefore retains opaque
reconciliation evidence, not permission to authenticate it: every GET still
passes the complete URL gate before token acquisition. Never print these
private pending records or substitute a later noop's headers.
The [source evidence](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#signed-compute-polling-after-accepted-input-retirement)
preserves the earlier VM-only observation and the subsequent actual Run
Command Location observation separately from synthetic native qualification.
Existing target-date startup and maintenance
approval boundaries are unchanged.

For those bounded native rollover profiles, require exactly one row with only
`code=ProvisioningState/succeeded`, `displayStatus=Provisioning succeeded`,
`level=Info` and a string `message`; the top level is only `value` and optional
`status=Succeeded`. The complete message must match literal
`Enable succeeded: ` followed by LF, `[stdout]` followed by LF, exactly one
`SL_ROLLOVER <strict JSON>` line, an empty line, and `[stderr]` followed by its
final LF with no stderr/output after it. Only action`qualify` requires the
unchanged canonical175-byte commissioning banner and LF immediately before
the marker. Actions`adopt`/`release` require the marker alone, matching their
exact root emitters; a commissioning banner in either later phase refuses.
No other native action is supported. The caller still checks exact
review/action/schema/evidence for qualification, or exact target-owner and
controller-policy digests for adopt/release, before any authority CAS. Messages
are bounded to65536 UTF8 bytes. No substring search in arbitrary provisioning
messages, extra/mixed/duplicate rows, nonempty stderr, alternate controls,
truncation or extra stdout is accepted. Existing unique successful
StdOut/empty-StdErr component profiles remain supported.

The adopt/release profiles have synthetic native qualification against actual
root-method return/caller contracts and exact accepted-source emitters, not an
actual live phase observation. This parser does not reconcile or complete any
existing pending operation. Native daily/controller/activation frames remain
unsupported; their protocols were not extended for coverage. Never replay a
command to obtain a different envelope or infer end-to-end readiness.

New commissioning uses different Compose projects
`sl-commission-<attempt>-initial` and `sl-commission-<attempt>-restored`.
The existing four container names are unchanged. Compose identifies a service
by project/service, so changing only `container_name` in one shared project
would replace the initial pair during restored creation. Phase-specific
projects also keep their default networks separate; credentials, images,
read-only controls and broker policy are unchanged. Do not relabel or recreate
historical containers. A past candidate missing its initial pair still fails
the four-identity guard and is not repaired by this source correction.

##### Expired derived attempt with no root qualification intent

This is a **different finite route** from failed-before-derivation retirement.
Use only separately accepted reviewed-main source. It is not a replay, abort,
deadline extension, authority migration after trading, or permission to delete
an attempt. The original owner must still be generation1, unarmed, unused and
paused with its original controller; there must be exactly the original
rollover intent and pending qualify phase, no root attempt/workspace,
hydration/adoption/bootstrap/activation, no broker/trading process or scheduled
watchdog, and complete unchanged stopped container models and original files,
trees, helper83, image, account/configuration and genesis lineage.

**Hard prerequisite:** independently root-review the **original** completed
guest-agent execution packet. Script arrival, grant expiry, missing root intent,
stopped containers, a later successful noop and VM parking are not terminal
execution evidence. Preserve the native packet privately; do not guess a log
format or populate missing original tracking URLs from another command.

The root-reviewed terminal attestation has exactly these fields:
`schema`1, `attempt_id`, `review_sha`, `request_id`, `sequence`,
`vm_sha256` (`digest(original VM resource-ID string)`), original
`helper_release`, `script_sha256`, `script_bytes`, aware `started_at` and
`completed_at`, integer `exit_code`0--255, `evidence_sha256`, and
`independently_reviewed:true`. Request/review/helper/VM/script bindings must all
match the original pending execution. The supported native script-file profile
is the exact existing request script plus **one final LF**, not arbitrary
whitespace normalization. The observed original975e file is303bytes with
SHA`40188458e08a1f9bcf2a6648872aeeeacaa34f73f6bb873a9ab80bf0c0348d6d`;
that fingerprint alone does not establish completion. The1--262144-byte opaque
packet is bound by its exact raw SHA; independent root review must establish
its native sequence, original request correlation and terminal result.
The complete original selection must also validate immediately before its
original expiry. If that already crossed its preparation cutoff or dated
acceptance limit, this narrow route refuses; do not backdate the validation
clock or alter the original grant to make it fit.

The historical975e adapter also retained exactly
`sidecar-install-975e60348a7d308b4f76e95578100f8bfd7b77f8.log` and
`sidecar-install-original-python312-975e60348a7d308b4f76e95578100f8bfd7b77f8.log`
inside `CONTROL`. Only that exact pair may be newly enrolled for the original
975e attempt; the no-log route remains supported. Each must be an original
root-owned0600 regular single-link file, not a symlink or directory. Their
opaque raw SHA256 digests are part of the independently reviewed
`derived_local` snapshot and exact immutable closed/successor history.
Both stay in place; missing/changed/foreign evidence refuses observation or
closure/finalization/succession as appropriate. These logs do not establish
installation success, qualification or original guest completion. New installer
logs belong **outside CONTROL**: no future helper filename, suffix or prefix
exemption is supported for unbound new logs.

Changing batches below each require the existing separate approval. Invoke
root source commands from the exact clean accepted-main checkout with the
unchanged installed83 venv interpreter and `-B`, as for private derivation
above; do not install a helper or switch daily controls merely to close history.

1. With the original VM already in separately approved paused maintenance,
   root runs `first_session_review.py --observe-derived-closure --input <exact-expired-versioned-input> --helper-release <accepted-main-sha>`.
   It holds install/operation exclusion and obtains a fresh complete native
   snapshot. Preserve the returned snapshot/review digests.
2. Independently stage root0600
   `/etc/strategy-lab/azure-first-session-derived-closure-review.json` with
   exactly `schema`1, `attempt_id`, current closure `helper_release`,
   `expires_at` (at most ten minutes), `snapshot_sha256`, and `terminal`
   (the attestation above). Stage the exact packet as root0600
   `azure-first-session-derived-closure-evidence-<attempt_id>.bin` in that same
   protected directory. No asserted completion means **stop here**.
3. Root runs `first_session_review.py --close-derived --input <same-exact-input> --helper-release <same-main-sha>`.
   Rechecks precede the create-only schema2 retirement intent. Only the fixed
   old rollover policy and root-only sidecar-abort selector are durably renamed
   into `retirements/<old-id>/retained/`; original daily/commission-abort
   controls are unchanged. Versioned input, private review directory and its
   settings bind-mount paths, prepared/preparing records, quiescence proof,
   installed old sidecar, stopped settings container and encrypted delivery
   remain **in place**. An interrupted archive is sticky, never reconstructed
   or retried as virgin. Independently transfer the resulting private
   `retirements/<old-id>/ready.json` and its exact raw-byte SHA.
4. On the selected-user workstation, with the **original** private full review,
   run `azure_first_session_operator.py --review <original-private-review> --subscription <original-subscription> --tenant <original-tenant> --principal-id <same-selected-user> --action close-expired-derived --closure <private-ready.json> --closure-sha256 <independently-reviewed-raw-sha>`.
   No ARM request or guest replay is made. Under both existing authority
   leases, create-only `first-session-closures/<old-id>/` records retain the
   root selection and exact raw paused owner/controller, then ETag-CAS clears
   **only** their pauses. Original generation, dated grant, financial identity,
   unused authority and original intent/pending bytes remain unchanged.
   Partial CAS or uncertain readback stays sticky; never rerun to repair it.
5. Before that same closure deadline, root runs
   `first_session_review.py --finalize-derived-closure --input <same-exact-input> --helper-release <same-main-sha>`.
   It independently reauthenticates the exact completed cloud transaction,
   preserved originals and fresh quiescence before committing the closed
   record. Missing/expired/changed/partial state refuses a successor. This
   returns the new exact retirement head and cumulative `history` bindings.
6. Only then select a **new ID, grant and genuinely fresh deadline** in a new
   versioned input. Its `preparation` is schema2 with exactly
   `previous_retirement_sha256` (the new head), original `artifacts`, and the
   returned exact `history` object (`control`, `receipts`, `local`, `settings`).
   Do not relink directly to the earlier pre-derivation retirement. Existing
   observers, builder, root/operator phases and activation authenticate these
   closed objects by exact names/versions/bytes, never broad prefix exemptions.
   Follow private derivation and the normal sidecar sequence below, including
   a new reviewed-main helper bundle containing `first_session_closure.py`.
   Fresh read-only broker qualification, independent adoption, stopped
   activation and every pre-open/data/FX/E0/risk/supervision gate remain.

Closure creates no daily stop receipt, target authority, broker login, VM boot,
start or unattended capability. Maintenance parking remains separately approved.
Any actual root qualification intent or trading/recovery history requires its
normal supported route, not this closure. The original interrupted December18
pre-root attempt required its own genuinely proven terminal packet; its later
accepted closure is recorded in the canonical design.
The later post-root qualified/aborted attempt is **outside** this procedure:
its hydration, intent and workspace must never be hidden or removed to make
the pre-root absence checks pass. See the canonical design's
[post-qualification recovery contract](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#post-qualification-recovery-design-and-finite-source-contract).

**Finite qualified/aborted retirement: no actual-operation authorization.**
The prior source chain was released through PR25/main952d; the first actual
read-only original-input reconciliation exposed the separately bounded
[root-intent reader defect](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#native-root-intent-reader-correction-source-only).
That correction subsequently received independent source/docs acceptance and
PR26/main3c60 release. A separate source-only maintenance attempt then refused
the native commissioning `lifecycle.lock` because the postroot consumer wrongly
expected `operation.lock`. The narrowly scoped
[native lock correction](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#native-commissioning-lifecycle-lock-correction-source-only)
still requires independent source/docs acceptance and normal release before
any specifically approved new maintenance batch. Only the exact native
`active.json`, `aborted.json`, `lifecycle.lock` namespace is supported; the lock
must remain an unaliased root-owned, root-group, single-link regular0600 empty
file in its private0700 directory. Never rename an actual lock or accept both
spellings to pass a gate. The outer rollover `operation.lock` is unrelated.
Preserve both failed maintenance namespaces and their original contexts;
neither may be replayed, extended or repointed. The credential reader remains
limited to128KiB; only the full qualification intent (review plus original-file
snapshots) has a1MiB reader/writer contract, bound to the authenticated review
SHA and every original-file hash. Never trim, rewrite or replace an
old intent to fit a reader. No fresh full root snapshot or current account
proof follows from source tests. This is not the pre-root procedure above and
never makes the old candidate usable for trading.

The runtime parent follows the hydration producer's non-group/world-writable
layout rather than an invented exact0700 requirement: it must be a literal
UID1000:GID1000 directory with owner rwx and no special or group/world write
bits. Credential generations remain exact0700 and their files keep the exact
private modes. Apart from `credentials` and `.hydration.lock`, the reader
recognizes only the retained private `account-replay` diagnostic namespace.
Its exact0700 UID1000:GID1000 directories are release-qualified, with only the
producer's optional `initial/account-capture.json` and `expected.json` files.
Interrupted empty stages are retained, never treated as completed evidence.
Files remain private0600 regular single-link files, at most2MiB each; the
observation permits at most64 releases,16MiB total and30seconds. Two complete
same-read identity/content censuses must agree. Snapshots expose only an
aggregate digest, not replay filenames or financial contents; later addition,
removal or modification refuses. Unknown siblings, phases, files, aliases and
unsafe ownership/modes still refuse. Never delete or relocate historical
diagnostic evidence merely to pass this check.

The original bootstrap's optional `credentials/initial-empty` directory is
also retained, never selected or treated as a usable credential generation.
It must remain literal, empty, UID1000:GID1000, exact0700 and on the runtime
filesystem; two entry/identity checks reject races. Its presence is bound as
an empty entry in the credential-generation snapshot (within the64-entry
limit), so later addition or removal refuses, including against older
snapshots. Unknown names, partial real generations, populated placeholders,
aliases and unsafe metadata still refuse. Never delete this bootstrap
evidence or point active credentials back to it to pass retirement.

Snapshots also bind the parent's actual ownership and mode, so
later changes refuse. Older snapshots without this field retain their original
implicit0700 contract; comparison does not rewrite history. Namespace/type,
permission and entry-set refusals are distinct. Never chmod the original
runtime or alter credential bytes merely to satisfy retirement.

**Sealed pre-intent exception (e96 only).** The failed d433 observation
installed its helper but never wrote the observer's authorization or intent.
Its operation is spent, not resumable. The installed observer now checks for
actual adoption and activation artifacts separately from the **daily** gate:
the latter must still refuse an unactivated newer daily helper against the
frozen83 policy. The snapshot still verifies the original policy, wrappers,
trees, stopped containers, paused controls and absence of admission.

For this attempt only, the following substitutions in steps 2–4 are mandatory
after independent release review, integration rehearsal and fresh approval:

- Keep the original authority, terminal packet, abort wrapper, release and
  `safety-<old-id>/{installing,installed}.json` unchanged. The predecessor
  must match the pinned expired authority and abort bytes, installed tree,
  snapshot and original terminal. Extra files, a missing marker or any
  observation intent exclude this route. Never reconstruct the directory.
- Stage only a new root0600 `azure-first-session-retirement-successor.json`
  beside the original authority, with a different observation ID, a different
  reviewed-main release, a fresh snapshot and an issue time after expiry.
  Reuse the verified terminal **in place**, not the old observation authority.
- The same installer selects `safety-successor-<old-id>` and a separate
  `/usr/local/sbin/strategy-lab-retirement-successor-abort`. Use only
  `--first-session-retirement-successor-observe` on the new installed launcher.
  The new abort can stop its own identified observation even after expiry or
  drift of the old evidence; such drift still prevents closure. Neither
  selector authorizes a retry. Both directories remain in the closed history.
- The installer rechecks the exact authority and market window after frozen
  verification, rereading the selector after terminal and sealed-history checks
  before creating the one-use directory. A refusal after
  directory creation is still sticky. Both Gateway and probe starts recheck
  the window and credential validity under the lifecycle lock after slow
  reads. New observation `intent.json` and `completed.json` use schema 2
  and bind the same `installation_sha256` over both installation markers,
  including the installed tree digest. Never upgrade old evidence in place.
  Before archive, readiness and finalization, closure rechecks the original
  qualification and safety directories, the installed tree and absence of
  adoption, bootstrap or activation. Never forward a stale ready packet
  or repair a mismatch by rewriting a marker.

1. Retain the original successful qualifier's native terminal packet and
   independent exact request/script/helper/VM/time/exit attestation. Require the
   original native abort, expired unused G1 authority, both exact controls
   paused, all original/restored models stopped and initial pair genuinely
   absent; no adoption/staging/activation/bootstrap/session/trading/recovery.
   Root uses the original versioned input with
   `first_session_review.py --observe-qualified-closure --input <original-input> --helper-release <reviewed-main-sha>`
   to obtain the exact current snapshot, not an old flatness assertion.
2. Independently stage root0600
   `/etc/strategy-lab/azure-first-session-retirement-safety.json` with exactly
   schema1, purpose`retirement_safety_readonly_no_admission`, original
   `attempt_id`, genuinely new `observation_id`, reviewed `helper_release`,
   `issued_at`, `expires_at` (at most fifteen minutes), `snapshot_sha256`,
   original `terminal`, `terminal_evidence_sha256`, and
   `exclusive_paper_login_reviewed:true`. Stage the exact original raw packet
   as root0600 `azure-first-session-retirement-terminal-<old-id>.bin` beside it.
   This is independently granted retirement-only login authority, not a
   renewal of the old target/CAD template, trading permission or human presence.
3. Use the independently verified original native `/usr/bin/python3.12` and
   qualified installer dependency environment, not generic `python3`, for
   `install_azure_host.py --prepare-qualified-retirement-sidecar <original-input> --bundle <exact-bundle> --release-sha <reviewed-main-sha>`.
   The supported installer verifies the frozen83 tree with that interpreter,
   builds the normal exact-source helper and installs only the independent
   root retirement-abort selector. It does not replace daily controls, source
   runtime/image, sudoers or hydration. Earlier partial preparation is retained
   and cannot be replayed.
4. Root invokes that installed release's `venv/bin/python -I -B launcher.py --first-session-retirement-observe`
   once, inside the new deadline and existing market gate. The unchanged
   canonical pinned PAPER Gateway/read-only probe runs two controlled stops
   against current literal credentials; no hydration or order operation occurs.
   The fixed `/usr/local/sbin/strategy-lab-retirement-safety-abort` remains
   available independently of expiry. Require exact retained fresh identities,
   current same-account flat/no-orders proof and full post-probe quiescence.
5. Independently review the private authorization, completion and evidence.
   Obtain a **new closure snapshot** with the observe-qualified command above.
   Stage root0600 `azure-first-session-qualified-closure-review.json` beside
   the original input, with schema1, original `attempt_id`, `helper_release`,
   `expires_at` no later than ten minutes from review, the observation
   authority expiry **or** five minutes after safety completion (whichever
   comes first), new `snapshot_sha256`, original `terminal`,
   plus `safety_review` containing exactly schema1,
   `authorization_sha256`, `completed_sha256`, `evidence_sha256`, and
   `independently_reviewed:true`. Those three digests are canonical JSON
   digests of the independently reviewed records, not arbitrary formatted-file
   hashes. Stage original raw terminal bytes as
   `azure-first-session-qualified-closure-evidence-<old-id>.bin`.
6. Root runs `first_session_review.py --close-qualified --input <original-input> --helper-release <same-sha>`.
   The selected user then runs the operator command from step4 of the pre-root
   procedure with action`close-expired-qualified` and the new exact ready file
   and raw-file SHA. The operator parses the same bytes it hashed before
   authentication; it never reopens the ready file to select a packet.
   This performs Storage-only create-only/CAS closure, never
   an ARM request or completion/replay of the pending qualifier. Root finishes
   with `first_session_review.py --finalize-qualified-closure --input <original-input> --helper-release <same-sha>`.
   The safety completion must remain at most five minutes old through this
   finalization; stale/partial/changed state refuses, without automatic retry.
Historical Gateway records retain their actual Docker image ID: a classic
store's config ID or a containerd store's OCI index ID. Original-state reads
verify the full pinned platform content before accepting either representation;
they never rewrite the record or replace the policy config digest. Fresh
observation selectors, completion and retained-history checks preserve that
exact recorded ID. The expiry-independent abort remains metadata-only and
identity-scoped; it does not depend on a successful image export.

7. Preserve the returned typed schema3 closed head/history and every old byte.
   Only the fixed old rollover policy, its abort selector and target HYDRATION
   selector are archived; literal selection/generations, target manifest,
   workspaces/logs/settings, old sidecars and pending cloud records remain.
   A separately selected new ID/grant/deadline/date may then follow the normal
   fresh qualification route. Its builder checks actual active target settings
   before reconstructing historical source settings; only the authenticated
   completed safety helper may be reused, never an arbitrary existing release.
   First-day full-shell transport qualification and genuine account/data/FX/E0/
   risk/warm-up/supervision remain separate gates. There is no trading
   readiness, daily stop receipt, unattended authority or Functions dependency.

**Supported sequence (each changing batch needs separate operator approval):**

1. Release reviewed source through normal `main`; create an installable bundle
   with `prepare_azure_host.py` and the existing pinned native wheelhouse.
   Under the separately approved original-host maintenance identity, keep the
   bot/Gateway off and advance only the clean checkout to that exact main.
   Do not run `deploy.sh bot`, rebuild/tag the frozen image, or replace its
   runtime with the sidecar's source SHA.
2. Root runs
   `(umask 022; /usr/bin/python3.12 -B deploy/ibkr-docker/install_azure_host.py --bundle <bundle> --release-sha <main-sha> --prepare-missed-first-session-sidecar)`.
   Use the independently verified **original native interpreter**, not a
   generic `python3` alias or a different venv: predecessor reconstruction uses
   `sys.executable`, including exact pip entrypoint bytes. The actual frozen83
   predecessor uses `/usr/bin/python3.12`; the prior generic-interpreter refusal
   and separate successful original-interpreter operation remain evidence, not
   permission to relax the verifier or edit a shebang.
   Use this process-local standard umask for the **public helper code**, not a
   global private-file permission change: the existing installer creates its
   release root with0755 filtered by the caller's umask. Inheriting077 leaves
   it0700 and prevents the required real UID1000 execution. Protected input,
   intent, settings and evidence files/directories retain explicit0600/0700;
   never loosen those or skip the installed proof.
   This reconstructs/verifies the installed83 source/dependency tree, builds
   a separate immutable release, performs authenticated read-only inspection,
   installs one fixed **root-only** rollover abort wrapper (no sudoers), and
   records the exact review. It does not switch either original wrapper,
   hydrate credentials, change an owner, or log in.
3. Keep the same full review privately on the selected operator workstation.
   From that exact clean reviewed-main checkout, the already signed-in
   **user** runs
   `python deploy/ibkr-docker/azure_first_session_operator.py --review <private-local-review.json> --subscription <original-subscription> --tenant <original-tenant> --principal-id <previously-selected-user-object-id> --action qualify`.
   It holds/renews owner/controller blob leases, persists create-only cloud
   intent, and CAS-pauses controller then owner. Through bounded ARM Run Command
   on the **already running original maintenance VM**, it invokes only the
   pinned isolated sidecar. Root checks the exact authenticated pause, intent
   and still-held operator leases; under local exclusion it archives original
   owner/policies, hydrates exact same-version target credentials as UID1000,
   and runs two genuine isolated read-only cold logins. The VM's managed
   identity remains **control Reader**, never leases/writes control; operator
   tokens are never sent to the guest. The selected CLI uses subscription-only
   token requests and independently checks returned tenant/subscription,
   the token's exact previously selected user object ID and
   signed-in user context; no `az login`, principal substitution or credential
   fallback is provided. Original controls/history are never reconciled, moved,
   aborted or overwritten. The separate bounded watchdog/abort stops only this
   attempt. All target containers must stop before a candidate.
4. Independently review the private candidate at
   `<data-root>/first-session-rollovers/<attempt_id>/gateway-restore-evidence.json`.
   Within the original deadline, root creates mode-0600
   `/etc/strategy-lab/azure-missed-first-session-adoption.json` with exactly
   `{"schema":1,"review_sha":"<digest(full-review)>","evidence_sha":"<digest(candidate)>","independently_reviewed":true}`.
   Invoke the same workstation command with `--action adopt`. Root rechecks
   original history, unchanged authority, stopped writers and actual target
   proof; publishes exact target daily/stop/evidence/readable metadata and a
   create-only local `staged.json`; then returns the exact target hashes.
   Only after that real root result does the **selected operator** conditionally
   publish target controller policy and new unarmed owner **last**. The cloud
   controller stays paused. An external create-only phase journal is marked
   completed only after exact CAS readbacks. No old authority is erased.
5. Verify the create-only `staged.json` under
   `/var/lib/strategy-lab-first-session-rollovers/<attempt_id>/`, exact target
   policies/owner, and all containers off. Use its sibling
   `controller-policy.json` as the **new** supervised operator policy; the
   original dated controller file remains historical. Local staging alone is
   **not** cloud adoption: require the matching completed
   `control/first-session-rollovers/<attempt_id>/adopt.json`.
   Invoke the workstation command with `--action release` only after review.
   Root rechecks all committed target files, stopped containers and authenticated
   operator-held target authority; only after the actual exact root result does
   the selected operator CAS-clear controller pause, never `armed`.
   Copy the non-secret target controller policy through the approved operator
   channel, not a raw private settings/account export.
6. **Qualify safe close before deallocating or dispatching.** Frozen83's raw
   mount-array comparison and checkout-source equality do not support the
   corrected host-source/runtime83 close path. Only after all three actual
   rollover phases are **completed**, root uses the already prepared exact
   same reviewed-main helper `<main-sha>`; never rebuild/edit frozen83 or
   reuse the expired qualification authority. From the clean exact checkout:
   `/opt/strategy-lab-host/releases/<main-sha>/venv/bin/python -B deploy/ibkr-docker/install_azure_host.py --inspect-unused-first-session-host --release-sha <main-sha>`.
   Capture that non-secret hashes/paths-only observation in a root-owned
   mode-0600 file outside Git; do not print the private full rollover review.
   The inspector requires the exact retained original/configuration/four
   target containers, all off, genuine closed qualification/adoption/release,
   unchanged policies/credentials/images/VM/disk, inactive supervisors and
   watchdogs, and no dispatch/claim/bootstrap/trading/recovery history.
   The version-two preparation record must match the complete unchanged
   installed-N tree, and its source must match the exact reviewed Git commit.
   It does not hydrate credentials or invoke a broker.
   Later activated `deploy.sh azure-stop` retains every routine preflight
   guard but verifies exact pinned Git/source locally through the installed
   UID1000 helper's read-only `--verify-host`; it never fetches future main
   before close. Non-activated routes retain their original fetch behavior.

   Independently review that observation. Root creates mode-0600
   `/etc/strategy-lab/azure-host-activation-review.json` containing exactly
   `{"schema":1,"activation_id":"<fresh-32-hex>","expires_at":"<fresh-aware-UTC-time>","snapshot_sha256":"<digest(observation)>","independently_reviewed":true}`.
   `digest` is the existing sorted-JSON SHA256 from
   `vibe.trading_bot.core.daily_lifecycle`; this is not the raw file hash.
   The separate activation deadline must be future, at most ten minutes,
   and the whole transaction must finish before the target08:30 ET boot
   window. With separate approval, run the same exact interpreter/installer
   with `--activate-unused-first-session-host --release-sha <main-sha>`.

   Under install/rollover/deployment exclusion, it creates durable private
   intent at `/var/lib/strategy-lab-host-activation/`, retains original
   control bytes and both immutable releases, and switches the existing
   no-argument daily/commission-abort executables to their true new source.
   Both original sudoers remain byte-identical. One fixed **unprivileged**
   `/usr/local/sbin/strategy-lab-azure-stop` runs only as UID1000; no new
   sudo grant is installed. Actual isolated installed-N imports and the
   corrected in-memory mount comparison are checked as UID1000, not through
   checkout/system/frozen83 modules. This is not a stop or broker test.
   Root checks actual sudoers bytes; the unprivileged verifier checks their
   restricted ownership/modes and root-bound hashes without reading/copying
   the root-only0440 files.

   Require root `completed.json` plus the exact public hashes/paths-only
   `/etc/strategy-lab/azure-host-activation.json` and its sibling
   `azure-host-activation.committed.json`. Pending/missing/malformed mapping,
   changed code/control/metadata or any partial/unknown publication refuses;
   preserve everything and reconcile independently, never rerun/rollback.
   The original commission selector stays historical and hash-bound, not
   deleted to force daily mode. Only a valid committed mapping selects daily
   mode; its absence after handover cannot silently return to commissioning.
   Later real start/stop checks do **not** reuse the maintenance expiry,
   virgin observation or full pre-start owner bytes. They retain stable
   session/grant/lineage/generation/runtime83/data bindings alongside the
   unchanged actual date/window/owner/bootstrap/account/risk checks.
   Existing `deploy.sh azure-stop` and `azure-stop-check` select the pinned
   unprivileged implementation, with actual operational Compose/data paths
   and exact clean bound sourceN/main; no future-main fetch is required.
7. The maintenance operator separately confirms stopped original/target
   containers and exact original VM identity, and returns that VM to
   **deallocated** through the approved bounded maintenance procedure. There is
   deliberately no fabricated stop receipt or self-deallocation in this tool.
   Only then, on the selected date, the existing explicit `azure_operator.py`
   dispatcher may be used in **08:30 <= ET < 09:15**, with the new policy and
   grant. Explicit session attendance and actual account/data/FX/E0/risk/warm-up
   gates remain mandatory; authority is not proof of an awake human. Stop at
   any genuine human-only challenge. No source test is operational acceptance.

Partial preparation/qualification/adoption/release is sticky: preserve the
entire intent, original files, candidate, containers and cloud records.
Never delete them or rerun to clear uncertainty. Before owner publication,
controller pause prevents startup; adoption retains that pause until the
separate committed-state release. Any pending cloud phase, lost root/ARM result
or lost CAS response requires exact
authenticated reconciliation, not replay. If an isolated probe must be stopped,
root may invoke `/usr/local/sbin/strategy-lab-first-session-rollover-abort`;
it works after expiry, without credential/owner/market prerequisites, and only
stops that attempt's identified containers. It does not unpause, grant,
flatten/cancel orders, delete evidence or deallocate the VM.

Gateway TCP readiness is not IBC read-only confirmation. After the exact
`ReadOnlyApi=yes` / `ExistingSessionDetectedAction=secondary` config gate,
commissioning polls for either original IBC read-only-true marker within the
**remaining original 300-second Gateway startup deadline**, before starting
each probe. Waiting rechecks cancellation, original expiry, mount/history/owner
invariants and running/non-OOM Gateway state. Missing/late confirmation still
refuses through the existing abort path; neither socket/config alone nor this
local fix qualifies an actual login. See the retained
[December 15 readiness incident](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md#december-15-azure-read-only-confirmation-readiness-race).

The static config pipelines strip CR and match complete lines using
`grep -x ... >/dev/null`, **not** `grep -q`. Both matches must consume the
complete input: early success can close the pipe while `tr` is writing,
producing SIGPIPE/exit141 under the required `pipefail` even for valid config.
Do not disable `pipefail`, accept141, display/read the actual secret-bearing
config for debugging, or replace this gate with socket/log success. The
[separate main27 config incident](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md#december-15-azure-config-check-sigpipe)
occurred before the read-only confirmation wait.

### Guarded Azure stop: implementation, not deployment

The approved B3 v1.1 order is provisional bot checkpoint -> fresh flat/settled
pre-disconnect reconciliation -> actual joined bot stop -> Gateway stop and
both-stopped verification -> complete stopped-writer backup/readback -> expiring
receipt. A recorded broker observation is never refreshed after disconnect.
Failure/timeout does not force-kill the bot, assume Gateway stopped, issue a
usable receipt or permit automatic resumption. History/disks remain allocated.
The persistent `deployment/azure-stop-failed.json` requires operator
reconciliation and blocks both startup and later receipt confirmation.

Host prerequisites are Linux UID 1000, reviewed main, the verified data disk
and Compose data/log/state links, `deploys.log` linked into
`<data_root>/deployment/deploys.log`, restart policy `no`, pinned images and the
explicit prepared `--azure-bootstrap` bot. The root-owned reviewed
`/etc/strategy-lab/azure-stop.json` has exactly:
`schema=1`, `binding` (absolute bootstrap policy path), `credentials_manifest`
(absolute approved version-pinned Key Vault manifest), `data_root` (absolute
verified disk root), `data_uuid`, `gateway_image_sha`,
`gateway_nonsecret_files` (exact full `gateway/tws_settings/...` components),
`gateway_restore_evidence_sha`, and `deadline_seconds` (30-900).
No credentials belong in this policy or archives.

The independently root-reviewed
`/etc/strategy-lab/gateway-restore-evidence.json` must have exactly `schema=1`,
the pinned `image_sha`, matching `files`, `cold_login_restored=true` and
`credentials_excluded=true`; its canonical JSON digest must match the policy.
This is a **trusted operator commissioning attestation**, not a universal
secret scanner or proof supplied by offline tests. Every required Gateway file
must be classified non-secret and restored with approved Key Vault cold login
at the existing private/commissioning gate. Unknown/credential-bearing files
or an unproven restore block this path; never whitelist them to make it pass.
No private Gateway inspection or commissioning occurred in this implementation.
Before upload, the runtime/host also refuse known literal credential bytes in
database/files/Gateway/container logs, including values spanning read chunks.
The host retrieves the complete approved active Key Vault versions without
stale-file fallback; values are never printed. This check does not certify
opaque/encoded files or replace pinned-image/operator secret classification.

The snapshot preserves all seven actual databases (including the daily fence),
committed WAL via online SQLite backup/integrity checks, risk/indicator/cache
files, required file logs, deployment history and classified Gateway settings.
Both stopped containers' bounded Docker logs are captured separately.
Pending/failed publication passes only with the existing durable identity-bound
outbox evidence; dead letters or unverified delivery refuse success and are
retained. Provisional `checkpoints/` never become adoptable final `sets/`.
Do not report local synthetic restore coverage as actual Gateway/Supabase
commissioning or full CAD replay.

A receipt lasts at most five minutes **and** the original stop deadline.
Its local committed/no-failure barrier plus fresh original guest/backup
confirmation **and successful completed stop-command result** are mandatory
before any controller ARM call. A lost/ambiguous command response is not success,
even if a receipt Blob exists. A failed data mount cannot be used to write a
failure marker into an OS-disk shadow; preserve disks and reconcile the
failed/unknown command rather than bypassing it. Immutable claims
live in `control`, held under the owner lease; ambiguous/replayed claims require
ARM reconciliation rather than another attempt. The helper requests no ARM
operation. B4's controller and pause policy are implemented offline;
**independent failure/heartbeat delivery remains uncommissioned**. The host's redacted failure output is not delivered
email/Discord evidence. No unattended operation is allowed until those gates
and the separate arming approval pass. Neither new action has been run on a host.

**Account migration prerequisite:** `BROKER__IB_ACCOUNT_ID` is no longer an
inline Compose override. Before deploying this change on any existing host,
the operator must privately populate the intended account in
`secrets/trading-bot.env` (approved Key Vault hydration on Azure).
Do not copy/infer `DASHBOARD__ACCOUNT_ID`: it is the existing Supabase identity.
Regular and bracket/OCA orders now explicitly bind the configured broker account;
visibility/mismatch errors prevent transmission without printing identifiers.

`azure_runtime.py` is host-only credential preparation, not a resume command.
It requires Linux UID 1000, the exact filesystem UUID and existing UID-1000 data
directories, a reviewed secrets symlink into the persistent runtime directory,
and every explicitly approved secret version. It rejects partial/disabled/expired
retrieval, redirects, extra configuration keys and mixed persistence endpoints.
The independently reviewed broker base currency is preserved; SOFTWARE_USD
valuation and its unresolved CAD admission/replay gates are described in the
canonical design. The five dashboard symbols, existing timeframes/metrics table
and remote publication remain fixed; invalid flags or unbounded account-data
timeouts are rejected rather than silently accepted.
One atomic symlink promotion publishes a complete `600`/`400` generation;
credential generations are excluded from recovery archives and are never
authoritative. No operator should run it against real credentials before the
separate secret-import/bootstrap approval and complete lifecycle integration.

Reviewed manifests use bounded, no-follow descriptor reads with root ownership,
mode, hard-link, identity and modification checks. Hydration retains data/runtime/
deployment directory descriptors, uses a nonblocking local lock, and checks the
mount/layout before retrieval, after retrieval and around promotion/fsync.
Credential writes and failure cleanup stay anchored to the original data disk;
no recursive cleanup can follow a replacement path into an OS-disk shadow.
Held symlink descriptors prevent unlink/recreate inode reuse from silently
rebinding the active generation. The captured temporary pointer must target
this operation's unique staged generation exactly; the active pointer must
resolve to that same anchored directory after promotion/fsync. Cleanup checks
retained pointer/file/directory identities first, preserving conflicting
replacements and requiring reconciliation instead of deleting them.
Nested runtime filesystems, changed mounts,
replaced locks and concurrent generation changes block startup. A failure after
promotion preserves the new generation for review and does not authorize start
or fall back to older credentials. These are host-preparation checks, not boot,
adoption, cloud ownership, shutdown or complete-session evidence.

The Azure-only Compose overlay disables automatic container restarts, including
unexpected guest/daemon reboot recovery. Only the reviewed Azure daily/stop
actions select it; do not apply it manually. Commissioned daily mount, credential
and admission checks remain mandatory.
Its env files use Compose **2.30+ `format: raw`**, replacing the base env-file
list, and contain literal single-line `KEY=value` bytes. Do not shell-source
these files or add shell/dotenv quotes. Quotes, backslashes, dollars and leading
spaces are credential data. Actual Compose-parser regression tests cover them;
a Python dotenv roundtrip alone was not sufficient. Standard `compose config`
rendering may escape dollars for re-import, which is not a changed runtime value.

Image construction now bakes `/app/image-release.json` as root-owned `0444`
metadata and sets the OCI source-revision label. Reviewed `deploy.sh` builds
pass the full checked-out main SHA through `SOURCE_REVISION`; manual legacy
builds without it are explicitly `unverified`. The strict
`require_image_release(expected_sha)` API rejects missing/unverified/writable/
wrong-owner/changed artifacts and ignores environment revision claims.
The import-time `BUILD_INFO` timestamp is not build provenance. This source
artifact does not prove an image digest, clean reviewed main, immutable running
code or admission: actual cached-image inspection by the reviewed host launcher
remains required. The experimental explicit bot bootstrap/admission selector is
documented in `vibe/trading_bot/README.md`; it does not enable a host start action.
The launcher must issue its root-owned/read-only, actual-boot/session/grant-bound
binding only after verified UUID/image/private recovery and immediate credential
activation checks. Do not create that binding manually or apply the overlay:
the launcher's root installation, private Gateway-state commissioning, Functions
packaging and operational commissioning remain incomplete. Daily actions never
pull/build, restart intraday, create a competing login or arm schedules.

### Azure daily controller: offline implementation, not deployment

#### Explicit supervised operator route (offline candidate, 2026-12-13)

`azure_operator.py` is a separately named operator-workstation adapter, not a
service credential fallback or a commissioned launch. It reuses the guarded
controller and guest lifecycle. It requires an already logged-in **Azure CLI
user** in AzureCloud and explicit approved subscription, tenant, session and
existing grant. It checks the selected CLI account and both Storage/ARM token
audiences; it never runs `az login`, uses MI/environment/developer credentials,
changes IAM, creates a grant, arms an owner or widens the fixed VM target.
Use only separately approved operator rights for the existing exact controller
resources; no Contributor/Owner or secret-access expansion is implied.

After separately approved host/cloud commissioning and exclusive-source
cutover, select the reviewed non-secret controller policy and genuine
operator-session grant privately. The root-reviewed daily/stop policy,
actual boot, calendar/pre-open deadline, UID1000/mount UUID, exact release and
images, private account/E0/FX inputs, durable journals/logs and complete recovery
set remain mandatory. A candidate branch is not an operational release.
From the approved operator checkout, with these variables already selected:

```powershell
python deploy\ibkr-docker\azure_operator.py --policy $Policy --subscription $Subscription --tenant $Tenant --session $Session --grant-id $Grant --action dispatch
python deploy\ibkr-docker\azure_operator.py --policy $Policy --subscription $Subscription --tenant $Tenant --session $Session --grant-id $Grant --action observe
```

Each command is one bounded, foreground invocation, not a loop or scheduler.
`dispatch` **may mutate**: during 08:30-09:15 ET it starts the single deallocated
VM under the existing unarmed `operator_session` grant, then calls the real
root launcher. Later invocations check the same-session initialization fence
at/after 09:15 and, at/after regular close +30 minutes, request ordered
bot-before-Gateway stop, full stopped-writer backup and receipt confirmation
before deallocation. Use that same explicit `dispatch` command for the guarded
end-of-session stop; this adapter does not add an early-stop or force-stop
override. Outside the boot window it cannot start a new session. Half-days
and other/wrong sessions are refused. Initialization is **not** entry/broker
readiness. The user accepted observed-total semantics for supervised paper-account
slippage samples; those semantics still require reviewed implementation and real
entry-admission checks. The integrated CAD source candidate adds default-closed,
scoped paper admission, but no configuration is activated. Its finished
close/protection follow-up and exact-a50 upgrade source are locally integrated;
final combined native validation and actual host upgrade remain pending.
Integration is not source acceptance,
release or permission to admit entries.

`observe` reads the exact owner, dispatcher state and ARM power only. It never
creates state, runs a guest command, invokes `azure_resume`, adopts a backup or
repairs authority. A paused but otherwise matching owner can be inspected;
that exception applies only to observation, never dispatch. Missing dispatcher
state is an explicit failure, not synthesized readiness. The bounded
`SL_OPERATOR` output reports phase, pending action/uncertainty and power without
raw owner/account/token data; retain it in the approved operator evidence
location. It does not prove broker reconciliation or actual backup usability.

The separately frozen source candidate for first-day transport is documented
in the canonical design's
[complete-shell contract](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#first-day-complete-shell-and-semantic-ack-correction-source-only).
It requires the full native shell preflight/trailers, not marker-only resume
or stop output. Accepted request/URL tracking and the completion digest remain
until caller proof validation; malformed/mismatched output is not permission
to replay. A validated stop receipt also retains a durable no-repeat marker.
Only the exact existing Gateway-drift warning is supported on changing native
profiles; unknown stderr or deployment-log append failures require review.
This is source-contract qualification with synthetic external boundaries, not
an observed actual daily envelope, installed-host acceptance or permission to
start/close a session. Existing broker/data/FX/E0/risk and supervision gates
are unchanged.

On `pending`, observe and retain the original operation/history; a later
explicit dispatch may finish a known pinned deallocation without another POST.
Lost/uncertain start, guest or deallocation results remain sticky and require
separate operator reconciliation. Observation does not clear pauses, pending
records, failure markers or receipt claims. Never delete/edit those records to
force retry; failed/unknown stop retains disks/history and cannot authorize
deallocation. Do not use no-argument `azure_resume.py` as a readiness probe:
it prepares and starts children. Use `observe` or the already supported
read-only `azure-session-check`, not an accidental startup command.

No installed immutable helper source, installer, dependency specification,
template or image is changed by this adapter. It is not added to the host
bundle; the operator workstation needs the existing tested Blob SDK
(`azure-storage-blob==12.30.3`, with its dependencies) and Azure CLI, not
`azure-identity`. Service/Functions MI behavior is unchanged. Functions
publication/Flex quota, scheduler, automated alerts/DR qualification,
three-session qualification and the independent historical CAD simulator are
deferred for this supervised route; no real cloud/host/broker operation was
performed to validate this candidate.

That unchanged-helper statement applies only to the operator adapter. The
combined CAD candidate changes `azure_runtime.py` to deliver its optional
four-field acceptance template, binding the account only from the same pinned
`ib-account` secret during hydration. The installed-a50 helper cannot consume
the new key. The locally integrated exact-a50 migration extension uses only
the two reviewed predecessor identities and the existing guarded transaction;
it has not upgraded the actual host. The separately approved native upgrade and
actual compatibility checks remain required before activation. Do not edit
runtime env files or bypass installed controls.

`azure_controller.py --policy <reviewed-local-policy>` retains the historical CLI
adapter. The existing Functions/Python3.12 host remains deferred for the
user-selected supervised MVP; the explicit operator route does not publish it.
Its strict policy is `schema=1`, `storage`, `runtime_policy` (the existing exact
bootstrap policy), and `job_seconds` (60-600 CLI;60-570 Functions). Functions uses only its
system-assigned platform identity endpoint/API2019-08-01, existing Storage/ARM
scopes and Compute2024-11-01; no developer-token or permission fallback exists.
`prepare_azure_functions.py` builds a hash-locked native Linux3.12
`released-package.zip`, not a remote build/publication. Candidates cannot run
controller mode. Actual MI/private package activation, timer/diagnostics/alerts
remain commissioning-gated. No command/function was run against Azure.

The dispatcher leases `control/dispatch.json`, records each mutation intent
before transmission and never retries POST. Calendar/DST, half-day skip and the
08:30-09:15 ET boot window govern new starts. Existing explicit operator grants
remain unarmed; scheduled grants require the existing armed owner. Controller
and cost pauses block future starts, not necessary safe shutdown. It checks the
actual initialization fence at 09:15, **not broker readiness**, and requests the
guarded stop at 16:30. It requires the completed successful command output,
single-use receipt, original guest/full-backup confirmation and maintained owner
lease before the sole deallocation. After transmission, lease renewals track
ownership without asking the deallocating guest to execute more commands.

Bounded GET polling accepts only the same subscription's East US operation
endpoint at the pinned API. When ARM returns both status and Location URLs,
the actual completed guest result must be retrieved; status-only success is not
a stop receipt. Uncertain mutations are not replayed. A lost deallocation
response may record observed power read-only, but cannot automatically adopt
the backup or resume. Known pending deallocation can finish by authenticated
status plus actual deallocated state, without a second POST or extended receipt.
Failures preserve disks/history and require operator reconciliation.

On a **previously commissioned** UID-1000 Azure host, `deploy.sh azure-resume`
calls the fixed root-reviewed `/usr/local/sbin/strategy-lab-azure-resume`
wrapper, which reads `/etc/strategy-lab/azure-daily.json`. Its exact
fields are `schema=1`, `runtime_policy`, `credentials_manifest`, `data_root`,
with only the explicitly reviewed `first_install` authorization optional;
it cross-checks the existing stop policy. The commissioned narrow sudoers/root
installation must execute only this reviewed main helper, never arbitrary paths.
The root wrapper publishes `/run/strategy-lab/bootstrap.json` as root-owned
read-only data after verified preparation. No secret is in that binding.

Preparation requires stopped existing containers, pinned local main images,
the exact mount and current grant/original deadline. It stages and readbacks
the adopted seven-database bot/Gateway/log set, refuses any current-day fence,
and archives **all existing configured roots**, including post-backup receipts
and deployment/control commits, under `<data_root>/history/<grant>`. It promotes
the exact set without merging late writes into its checksum claims. Scheduled
restore also reconciles the prior local receipt with that adopted manifest.
Partial restore/start retains originals/staging plus a sticky failure marker;
never delete these to force an automatic retry. Archive growth remains a
cost/preflight item, not permission for automatic history deletion.

The bounded new-history first-install exception is specified in the
[bot README](../../vibe/trading_bot/README.md#explicit-new-history-first-install).
It uses the same controller/root wrapper/Compose path, not missing-backup
fallback. Identical reviewed root/cloud authorization must bind the new lineage,
namespace, paper/reporting accounts, client, policy and exact owner/session/grant.
An unarmed operator grant, `recovery=null` and an empty inherited Gateway digest
are required. The configured history roots must be virgin; existing containers,
if any, must be stopped. Create-only local/cloud claims and actual schema
initialization precede a default-closed fence. Replays/interruption never erase,
overwrite or reseed state. Cash reset does not prove stock-flatness.
Actual fresh flat-and-settled broker checks still precede management/entries.
The first successful full stopped-writer backup/deallocation switches to normal
recovery; all subsequent backups/restores retain the genesis provenance and
period boundary. A consumed root authorization may remain, but is no longer
startup authority. No Oracle history is imported, no published Supabase history
is deleted, and no new service/IAM/resource is needed by the code.

Gateway starts before bot, with no pull/build and repeated owner, calendar and
original deadline checks. Gateway health is API liveness, not account/data
commissioning. `SL_RESUMED` and `SL_SESSION_INITIALIZED` mean only same-boot
application initialization; the separate warmup/risk/broker admission contracts
still govern entries. `SL_FAILURE`/`SL_HEARTBEAT` records are redacted evidence
for the independent Monitor query, not proof of delivered alerts. Actual
minimum-scope MI endpoint access, packages, root helper, diagnostics/query,
alerts, private recovery/CAD replay and three sessions remain uncommissioned;
no source stop, login, deployment or arming is authorized here.

### Offline B5 host/Functions preparation

`prepare_azure_host.py --wheelhouse <native-wheels> --output <bundle>`
requires clean actual main==origin/main and compares its finite19 source bytes
against Git. `--candidate` is explicitly noninstallable; it is used only in
release CI, never to bypass reviewed-main promotion. Full transitive wheel
hashes and native ABI tags are checked; actual Blob12.30.3/Functions1.26.0
imports are verified in isolated Linux3.12 environments without application or broker startup.
`azure-host-requirements.txt` and Functions requirements pin direct dependencies;
the prepared bundle records full native-wheel/dependency hashes.

`install_azure_host.py` is **operator-only**, not a daily command.
After separate approval it requires root/Ubuntu24.04/Python3.12,
python3.12-venv/visudo/runuser, a clean exact reviewed host main and restricted
root parents. It installs `/opt/strategy-lab-host/releases/<sha>` offline,
verifies source against actual Git, runs pipcheck/imports and prepares the
fixed no-argument root wrapper with cleared environment/isolated interpreter.
The sole sudoers grant is `ubuntu` invoking that wrapper with no arguments;
it does not permit arbitrary root Python/env/paths. User-level preparation
uses the same installed interpreter and restricted source paths, not system
Python or inherited root credentials. **Initial mode still refuses and preserves
existing/partial installations.** The explicit predecessor migration below is a
separate preparation action; routine operations remain through reviewed
`deploy.sh`. No migration implementation or CI result commissions a real host.

<a id="explicit-uncommissioned-legacy053-helper-migration"></a>

#### Explicit uncommissioned legacy053/a50 helper migration

The supported source installations are exactly:

- Legacy `053ce752f1a0ef21d15436724a46e71013ab3ce0`, produced by its original
  installer: 18 helper sources, retained wheels/lock, native venv and launcher,
  without `manifest.json`.
- Modern `a50f79defc425c74ad01bb7495a1dd74f4cec9ef`, produced by its original
  installer: all 19 helper sources, retained wheels/lock, native venv, launcher
  and `manifest.json`.

Both require the fixed wrapper and exact no-argument sudoers grant. The target
must be a later reviewed-main descendant of the selected predecessor.
This is not a generic upgrade, repair or hot swap of a commissioned host.
**Do not install the daily policy first.**
Both `/etc/strategy-lab/azure-daily.json` and
`/run/strategy-lab/bootstrap.json` must be absent, including dangling aliases.
`ubuntu` must remain UID1000. External control must remain unarmed, with no
concurrent installation, policy preparation or resume attempt.

For legacy053, the independently approved original `requirements.lock` SHA256 is already
recorded in the coordinator's December 8 host-install evidence:
`6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae`.
It is a non-secret artifact pin, not a request for new private input. It is
**not** the source-map, manifest or bundle-file-map digest. The operator must
verify the retained original artifact against that existing approval; hashing
today's installed lock and declaring it trusted is not supported. Preserve
`/var/lib/strategy-lab-runtime-install`, all old releases and the original
Oracle disk/history/Supabase evidence. This helper never reads that private
install directory, credentials, daily-policy contents or broker state.

After ordinary review/release to main and **separate specific installation
approval**, prepare a fresh installable bundle using the existing native
preparer above. On the intended Ubuntu24.04/Python3.12 host, from the clean
`/opt/strategy-lab` checkout at the exact reviewed `main==origin/main` SHA:

```bash
# NEW_SHA and BUNDLE identify the separately reviewed main release/native bundle.
sudo /usr/bin/python3.12 -B deploy/ibkr-docker/install_azure_host.py \
  --bundle "$BUNDLE" --release-sha "$NEW_SHA" \
  --migrate-from 053ce752f1a0ef21d15436724a46e71013ab3ce0 \
  --previous-lock-sha256 6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae
```

For an a50 installation, use the same command with
`--migrate-from a50f79defc425c74ad01bb7495a1dd74f4cec9ef` and
`--previous-lock-sha256 "$REVIEWED_A50_LOCK_SHA256"`. Obtain that pin from the
independently reviewed original a50 bundle; the legacy053 pin above is not
an a50 approval. Do not derive trust from today's installed manifest or lock.
The installed modern manifest must be complete and consistent, but every
source is also compared against the exact a50 Git object, and the wheel lock
against the separately supplied original pin. Only these two exact
predecessors are supported; unknown, partial or current-target installations
are not adopted.

The coordinator supplied retained independent **a50** artifact evidence:
`artifact-review.json` and `migrate-result.json` both establish original
requirements-lock SHA256
`6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae`,
manifest `2e2ab7bc7ee6613676ab1d718c9ad4c01fba0ca606eae2f686c2697568daeeda`
and bundle tree `c370ca76ac5507235e26f347a220789d0cc81ecf761f8adb432b935ff8266950`
with 19 sources/12 native wheels. The a50 migration record was committed at
`2026-12-13T02:51:09.876103+00:00`. Equality with the legacy053 lock hash is
incidental, not inferred approval. No new user pin request is needed; this
historical artifact evidence does not replace actual installed/native
compatibility checks or the separate host-upgrade approval.

The migrator checks root ownership/restricted original paths and files, exact
historical source/launcher/wrapper/sudoers bytes, the independently pinned old
wheel lock, dependency files and source bytecode. It reconstructs a temporary
trusted native venv from the approved retained wheels and compares the old
environment without executing the old interpreter. Unexpected files, aliases,
ownership/write permissions, package changes or runtime/venv differences refuse
handover. A changed native interpreter/ensurepip baseline needs separate review,
not an automatic repair or weaker check.

Under an exclusive root lock, it records a durable non-secret transaction in
`/opt/strategy-lab-host/migrations/<OLD_SHA>-<NEW_SHA>.json`, constructs
`releases/<NEW_SHA>` offline, verifies actual Git source, wheel hashes,
`pip check` and isolated imports, and flushes the complete restricted tree.
Only a recorded **ready** tree can replace the fixed wrapper atomically, on the
wrapper's own filesystem. Sudoers bytes and permissions are unchanged.
The old immutable release and all private/runtime/history state are preserved.
Successful readback records **committed**; the normal success output means
helper preparation only. Never invoke the wrapper without arguments as a
"check": that is the daily resume/start entry point, not validation.

**Interruption and rollback limitations:** rerun the identical approved command
only when the durable record is `ready` or `committed`, with unchanged original
installation, target, bundle and uncommissioned prerequisites. It reconciles
either the old wrapper or an already-switched exact new wrapper; it never
rebuilds over a completed stage. A `preparing` record, incomplete package,
uncommitted transaction `.new`, unknown control temporary, altered tree or
different target is **not retry authority**. Stop and retain every file for
operator review. There is no automatic rollback, stage deletion, control
renaming, force flag or commissioned-host recovery procedure. A separately
reviewed disposition/new release is required for partial preparation; the old
wrapper remains untouched if handover did not occur. A failure after the atomic
switch may already select the new helper, but absent policy/binding still
prevents commissioning. Do not remove those gates to obtain a successful retry.

Legacy native migration acceptance is recorded in the
[reliability contract](../../docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#explicit-legacy053-host-helper-migration).
The host-package suite additionally exercises the actual a50 installer,
offline handover/retry and source/lock/commissioning/interruption refusals.
These fixtures exercise historical installers and native package paths in
disposable root-owned test directories, not the live installation or private
original wheelhouse. No VM, container, broker, timer, service or managed identity
is started or called. Actual retained-artifact/runtime compatibility, root
handover and subsequent policy/UID/mount/image/private/backup/stop commissioning
still need separate approval and real evidence.

#### First-run Azure commissioning

**Source support, not host acceptance (December 14, 2026).** The initial host
cannot use ordinary daily resume to manufacture Gateway recovery evidence:
daily startup still requires a genuine current one-use unarmed operator grant,
reviewed policies and its original pre-open window. Commissioning instead uses
the installed root helper's explicitly selected, bounded, separate namespace.
It never starts the trading CLI, strategy, publishers or application stores;
there is no E0, inherited history, backup receipt, session grant or unattended
arming. The five-symbol/risk/CAD semantics remain unchanged. Compose now states
the intended five trading symbols explicitly (rather than the settings class's
unrelated three-symbol default).

**Pinned behavior, not master documentation:** the reviewed Gateway OCI index
`1e2236804ac949b789197c225a048c0c891c9958f948c87166226e5b647ff581`
selects linux/amd64 manifest
`fc7aac782c1ee4b17c9ace1798f5e0caf38aac99f69eb72712a49059bd69df7a`,
whose image config digest is
`87f33ec21d08fa5352079b91f44e584b0acda1e1d58300d1a448e26c10edd2af`.
These are three different identities. Classic Docker stores report the config
as `Id`; the observed Docker29 containerd store reports the OCI index as `Id`.
`docker_identity.py` verifies the exact immutable repository digest, linux/amd64,
and a private temporary `docker image save` export without creating a container.
For the index-backed representation it hashes the original index, verifies its
unique amd64 manifest selection, hashes that manifest and its selected config,
and verifies the compressed layer digests. Both representations hash the actual
config and ordered uncompressed layers against its diff IDs, and cross-check
inspect's rootfs. Classic exports omit registry manifests; their content is
pinned by the independently reviewed index/amd64-manifest/config tuple and
config-authenticated diff IDs, not inferred from architecture alone.
Missing, inconsistent, unknown or changing content fails closed. Export and
hashing are bounded and temporary content is removed on success or failure.
Azure Compose and isolated commissioning explicitly select linux/amd64.

The verified store ID binds created containers and abort/stop readbacks; it is
**not** substituted for the config digest in commissioning evidence, stop policy
or recovery identity. Daily resume uses the same content verifier. The probe's
actual immutable bot ID/revision checks remain separate and unchanged.
Its actual filesystem layer contains the controls pinned in
`azure_commission.PINNED_CONTROLS`. Before executing the image, the supervisor
copies those three controls from each **created, stopped** container and checks
their SHA256. The actual IBC template describes `secondary` as terminating the
new login without displacing an existing one. Both normal Compose and
commissioning explicitly use `secondary`, never `primaryoverride`.
Commissioning additionally sets `READ_ONLY_API=yes`, disables scheduled
Gateway restarts, checks generated IBC configuration and requires IBC's actual
read-only-checkbox confirmation before starting the probe. No order is sent
to test that setting.

**Prepare, separately from any start:** after normal reviewed-main release,
build the matching immutable bot image and hash-locked Ubuntu24.04/Python3.12
helper bundle. Do not rebind `:local` merely for commissioning; its probe uses
the actual reviewed image digest. The image-identity helper has 21 bundled
sources; its exact9d predecessor had 20.
An earlier bot-build result does **not** prove the Gateway image is cached.
With specific preparation approval, use the separate supported cache-only action:

```bash
bash deploy/ibkr-docker/deploy.sh azure-commission-cache --yes
```

It requires UID1000, exact clean current `main`/`origin/main`, normal deployment
preflight, no running containers and outside-market-hours operation with no
override. It pulls only the above exact linux/amd64 Gateway digest and verifies
the selected platform/config/content through the shared verifier, rather than
equating index and config IDs. It creates/starts no container, contacts no broker,
does not build the bot or rebind `:local`, and writes no `deploys.log` or virgin
trading history. All its Compose resolution, including preflight, uses the Azure
`format: raw` overlay so literal quotes/dollars are not dotenv interpolation.
Actual cache success still needs this host's readback; public
OCI metadata and a bot-build record are insufficient.

For the specifically supported **uncommissioned exact796** predecessor use the
existing guarded transaction:

```bash
sudo python3 deploy/ibkr-docker/install_azure_host.py \
  --bundle /operator/reviewed-new-bundle --release-sha <REVIEWED_NEW_MAIN_SHA> \
  --migrate-from 796232cb28c0788bbe1536740ea75ba7395a0039 \
  --previous-lock-sha256 <INDEPENDENT_ORIGINAL_LOCK_SHA256> \
  --previous-tree-sha256 <INDEPENDENT_INSTALLED796_TREE_SHA256>
```

The tree pin is additional provenance, not a replacement for historical Git,
native package, ownership and wrapper verification. The supplied operational
context identified installed796 tree
`8cb25f65710014dfee38bf46e3821e406434bac11bc2fe00f1e6bba76825d7bb`;
the source session did not inspect that host. Verify its retained original
evidence before use. Unknown predecessors still fail. The original daily
no-argument sudo grant remains unchanged; a separate root-owned, exact
no-argument `strategy-lab-azure-commission-abort` wrapper/sudoers rule is added
only for this release. Unknown/partial abort controls fail closed; an identical
recorded migration can finish an exact staged control. Preserve the old helper,
transactions and private metadata. No services are started by installation.

**Already installed exact9d commissioning helper:** do not reuse the 19-source
796 path for the actual 20-source installation at
`9dfeeeafce080f3f417bc5f1f9c02d09c6400dde`. After reviewed-main release of the
compatibility fix, use its separately supported exact predecessor:

```bash
sudo python3 deploy/ibkr-docker/install_azure_host.py \
  --bundle /operator/reviewed-new-bundle --release-sha <REVIEWED_NEW_MAIN_SHA> \
  --migrate-from 9dfeeeafce080f3f417bc5f1f9c02d09c6400dde \
  --previous-lock-sha256 <INDEPENDENT_ORIGINAL_LOCK_SHA256> \
  --previous-tree-sha256 <INDEPENDENT_INSTALLED9D_TREE_SHA256>
```

The coordinator supplied the actual9d installed tree
`be5576426295a78dcfe7b90891c93eb0785fa88f0d6521347681393776b49beb`,
source-inventory digest
`7a8cbccda2455373ac03b796cd31c29ca953b512d038d314f88473de35ec8449`,
and retained independent wheel lock
`6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae`.
These are supplied historical evidence, not a fresh inspection by this source
session; independently verify the retained originals before use. The installer
requires the supplied tree and lock **in addition to** all20 historical sources
and manifest matching that exact Git commit, native wheel/venv/bytecode,
ownership, launcher and daily grant verification. Unknown predecessors still
fail; a target must be a later reviewed-main descendant.

Exact9d migration additionally requires absent commissioning policy/control
directory, daily policy and boot binding, and the original exact abort wrapper
and sudoers rule. The guarded transaction hands over both daily and abort
wrappers without broadening either no-argument grant, and records committed
only after both readbacks. An interrupted handover can resume only its identical
recorded complete target; unknown controls/stages remain preserved and blocked.
It never invokes either wrapper or starts a service. Preserve the old9d/796
releases, transaction, original private metadata and all failure history.

#### Exact e874 retained-cache migration (separate root review)

The released e874 wrapper used `python -I`, which ignores its environment's
`PYTHONDONTWRITEBYTECODE=1`. The corrected daily/abort wrappers and direct
watchdog interpreter therefore use explicit `-B`. Do not delete generated
caches or rewrite an earlier installation/transaction digest to hide the delta.
The historical9d20-source inventory and its absent-control gates are unchanged.

Only the exact e874 predecessor
`e874babc225f1252897dee7aa8afb488dec4aead` has the additional retained-cache route.
After separate source release and specific operator approval:

```bash
sudo python3 deploy/ibkr-docker/install_azure_host.py \
  --bundle /operator/reviewed-new-bundle --release-sha <REVIEWED_NEW_MAIN_SHA> \
  --migrate-from e874babc225f1252897dee7aa8afb488dec4aead \
  --previous-lock-sha256 <INDEPENDENT_ORIGINAL_E874_LOCK_SHA256> \
  --previous-tree-sha256 <ORIGINAL_E874_INSTALL_TREE_SHA256> \
  --cache-migration-review /operator/root-reviewed-cache-migration.json
```

The additional original regular root0600 review document has exactly `schema`
(integer1), `previous_release` (the exact e874 SHA), and these SHA256 fields:
`original_tree_sha256`, `observed_tree_sha256`,
`predecessor_transaction_sha256`, `commission_policy_sha256`,
`commission_active_sha256`, `commission_aborted_sha256`, `history_sha256`.
The original tree pin must equal the CLI pin and the unchanged committed
9d-to-e874 transaction's target. Pin that entire original transaction and both
original/observed installed trees independently; do not generate a review by
trusting only the currently modified tree. The retained9d tree and lock must
still match its original committed transaction.

`history_sha256` uses `azure_commission.commissioning_history_digest` over the
entire original data disk's `commissioning` directory: path/type, owner/group,
mode and file content, including private captures and excluded Gateway settings.
Its bounded private review must not print filenames, account exports or values.
No new capture or login is part of migration. The old tree must reconstruct
the original fingerprint in memory by excluding only source-matching,
timestamp/size/code-verified optimize0 CPython3.12 caches and their newly added
cache directories. Every source, dependency, wheel, launcher, owner/mode and
other byte remains independently verified. Nothing is removed or normalized on disk.

The original attempt must be **both expired and explicitly aborted**, with its
exact supervisor dead and original watchdog inactive. Original root policy,
active identity, request, retained runtime proof and created container IDs/images
must agree; created containers must remain stopped and uncreated ones absent.
All foreign containers and competing legacy writers must be inactive, trading
roots virgin, daily/boot policies absent, and cloud owner/admission absent or the
operation refuses (unknown cloud state also refuses). The lifecycle lock stays
held across preparation, both exact control publications and transaction commit.
A fresh verified **target** interpreter performs bounded read-only VM/mount/cloud/
container/history checks before each publication; no old interpreter or wrapper
is executed. New evidence is separately recorded; original attempts, controls,
caches and migration records remain untouched.

This route grants no admission or recovery proof. A failed Gateway exit1 may be
a preserved stopped writer for helper migration without qualifying a successful
commissioning stop. Original failed commissioning is not retrospectively repaired.

For e874 only, independently pinned original/observed reconstruction precedes
code-object decoding. The unchanged venv is still matched against fresh trusted
locked wheels. Complete-stream code equality, including recursive original
filenames, handles marshal interning/reference-encoding differences without
accepting any changed venv byte. Historical9d/796 comparison remains unchanged.

#### Exact a931 forward migration after the two aborted attempts

This separate **local source candidate**, not a host action, supports only
predecessor `a9317843b9873012df47d185e8a88490e1d12aa5`. Its resume and abort
wrappers already contain `-I -B`; historical wrapper bytes are not acceptable.
Do not use the e874 cache exception, remove caches/history, overwrite a helper,
or add a generic predecessor to reach the readiness fix.

After separate source/release and host-action approval, the installer selection is:

```bash
sudo python3 -B deploy/ibkr-docker/install_azure_host.py \
  --bundle /operator/reviewed-new-main-bundle \
  --release-sha <EXACT_REVIEWED_NEW_MAIN> \
  --migrate-from a9317843b9873012df47d185e8a88490e1d12aa5 \
  --previous-lock-sha256 <INDEPENDENT_ORIGINAL_A931_LOCK_SHA256> \
  --previous-tree-sha256 <INDEPENDENT_UNCHANGED_A931_TREE_SHA256> \
  --aborted-attempt-review /operator/root-reviewed-a931-attempts.json
```

The separate root-owned mode-0600 strict JSON review has exactly:

| Field | Binding |
|---|---|
| `schema`, `previous_release` | Integer1 and the exact a931 SHA above |
| `previous_tree_sha256` | Independently established original a931 full installed-tree fingerprint; no source-cache exclusion |
| `predecessor_transaction_sha256` | Raw SHA256 of the committed e874-to-a931 migration record |
| `commission_policy_sha256`, `commission_active_sha256`, `commission_aborted_sha256` | Raw SHA256 of the current original root selection/active/aborted files |
| `history_sha256` | `azure_commission.commissioning_history_digest` of the complete retained commissioning root, including both failed attempts |
| `archived_attempt_id` | Original e87432hex attempt ID; selects only the existing sibling control archive |
| `archived_active_sha256`, `archived_aborted_sha256` | Raw SHA256 of the original archived active/aborted files |

These are independently reviewed operator inputs, never built-in actual host
pins. The route requires both attempts expired/explicitly aborted, both original
supervisors dead, exact empty locks/control inventories and no daily/bootstrap
authority. It retains and rechecks the committed9d/e874/a931 provenance chain,
all three installed trees, e874 caches, archived/current controls and both
histories. New target code performs read-only original container-ID/image/label/
restart-policy/stopped/non-OOM, watchdog, mount/layout/VM/no-owner/virgin-root
checks. Both attempts require an integer Docker `RestartCount` of zero, and
the entire existing container-name set must equal their combined recorded
created-container inventories; even a foreign stopped container refuses.
An archived watchdog reported `LoadState=not-found` / `ActiveState=inactive`
is accepted even when `systemctl show` exits nonzero, matching the current-unit
gate. Nonzero loaded-unit results and active/unknown states still refuse.
Exactly two histories and no recovery candidate are supported; a failed
attempt's exit1 remains only a stopped-writer observation, never qualification.

Before each wrapper handover and after the final abort-wrapper readback, the
target's isolated `-I -B` interpreter repeats quiescence and full tree/control/
history checks. Only complete recorded `ready`/`committed` stages may resume;
partial/foreign targets or changed inputs refuse. The exact no-argument sudo
rules are unchanged. The route never executes old helper code, deletes evidence,
rewrites policy, contacts a broker or starts a new attempt.

The a931 venv alone uses the existing full code/type/recursive-path comparison
against freshly rebuilt locked wheel sources, in addition to the independent
full-tree pin and complete native environment inventory. A fresh standalone
strict verifier on a retained physical synthetic a931 installation reproduced
a marshal-reference-only mismatch in Werkzeug `headers.cpython-312.pyc`,
not just a pytest-parent discrepancy. Source caches remain forbidden for a931;
the historical/e874 comparison flags and cache reconstruction are unchanged.
See the [retained incident evidence](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md#exact-a931-source-migration-follow-up).

#### Exact main27 forward migration after the third aborted attempt

The config SIGPIPE follow-up adds a separate finite route **only** from
`27f629c6fb1fc7efbd84e7ad97ba1952ce6f37bf`. The earlier a931 two-attempt
route cannot migrate this state. After normal source/release review, the
coordinator-owned rollout uses the same installer flags as above, but selects
that exact `--migrate-from`, its independently established original full tree
and wheel lock, and a new root-owned mode-0600 `--aborted-attempt-review`.
This is a source contract, not authorization or evidence of installation.

The strict JSON review has exactly:

| Field | Binding |
|---|---|
| `schema`, `previous_release` | Integer1 and the exact main27 SHA above |
| `previous_tree_sha256` | Independently established original main27 complete installed tree, with no exclusions |
| `predecessor_transaction_sha256` | Raw SHA256 of the committed a931-to-main27 transaction |
| `commission_policy_sha256`, `commission_active_sha256`, `commission_aborted_sha256` | Raw SHA256 of the current original root policy and current active/aborted files |
| `history_sha256` | `azure_commission.commissioning_history_digest` of the complete original commissioning root, exactly three attempts |
| `containers_sha256` | `daily_lifecycle.digest` of the ordered six original inspect records described below |
| `archived_attempts` | Exactly two objects, oldest first (e874, then a931); each has exactly `attempt_id`, `release_sha`, `active_sha256`, `aborted_sha256` |

Archive IDs are distinct original32hex IDs, not user-selected new attempts.
The full source release SHAs and raw original active/aborted file hashes must
match their retained archives. No actual operator input pin is a product
constant. Container digest order is e874 initial Gateway/probe, a931 initial
Gateway/probe, main27 initial Gateway/probe. Each record is exactly the JSON
inspect object returned by `_verify_stopped_commission_containers`:
`id`, `image`, `name` (leading slash), `labels`, `restart`,
`restart_count` and the complete Docker `state` (`.State`). The complete
`labels` dictionary includes inherited image/OCI and Compose labels, not just
`strategy-lab.commission`. The existing container identity gate still requires
that commissioning label to equal the original attempt ID; the independently
frozen full-record digest rejects every added, removed or changed label.
Do not filter labels or regenerate pins from a refused observation. Thus the
digest also binds original exited/created status, timestamps and other daemon
state, not just a weaker stopped boolean. Do not copy secret environment/config
contents into the review.

The current lifecycle lock remains held throughout migration. All three
attempts must be expired/explicitly aborted with dead original supervisors,
exact empty locks/control inventories, exactly two expected archive directories
and no extra histories or candidate. Only each attempt's original initial
Gateway/probe may have been created; exactly those six names/IDs/images,
independently pinned full label dictionaries with the correct commissioning
identity, restart-policy `no`, native integer zero restart counts and
stopped/non-OOM states must exist. Foreign stopped names also
refuse. All three watchdog pairs and competing legacy units must be inactive
or explicitly absent; nonzero loaded-unit/unknown state refuses.
Mount/layout/VM/virgin-root/no-owner and absent daily/bootstrap gates still apply.

The new route binds the committed a931-to-main27 record and complete existing
9d/e874/a931 ancestry, locks, manifests and all four unchanged installed trees.
It preserves every historical cache, transaction, log and control byte.
Exact modern `-I -B` resume/abort wrappers and unchanged no-argument sudo rules
are required. The target's isolated native verifier repeats checks before and
after publication and after the final abort-wrapper readback; exact final
target wrappers are rechecked before committing the transaction. Only complete
recorded `ready`/`committed` stages may recover; there is no generic upgrade,
source-cache exception, attempt reconciliation, candidate adoption, broker
contact or authority grant.

Main27's independently tree-pinned **venv only** uses the established full
code/type/recursive nested-filename comparator against freshly reconstructed
locked sources. A fresh standalone `python -I -B` process, importing the real
installer without pytest, independently reproduced the strict Werkzeug
marshal-reference mismatch on a physical synthetic main27 installation with
unchanged before/after tree. Source caches remain forbidden and historical,
e874 and a931 comparison flags remain unchanged. The retained
[main27 incident](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md#december-15-azure-config-check-sigpipe)
distinguishes this source qualification from operational acceptance.

**December 15 source-only rollout blocker:** the coordinator reports the
ordinary PR15/main281 release passed CI, but guarded Observe refused before
Prepare because this route incorrectly required singleton label dictionaries.
All six original containers have inherited labels, and independently bounded
diagnostics confirmed their full records still match the original frozen pins.
Installed helper and VM checkout remain main27, not main281. The local
correction removes only that redundant singleton test; the full digest and
commission identity gate remain mandatory. The coordinator's duplicate operator
assertion needs its own versioned correction and review before any installation.
Neither correction is permission to repin, Prepare, retry or contact the broker.
See the [incident and source qualification](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md#december-15-azure-inherited-label-observe-refusal).

#### Pinned controlled-stop commissioning evidence

Legacy schema2 stateless evidence and plain `verify_gateway_stop(state)` retain
their exact0/143 requirements. A newly captured exit1 can qualify only through
schema3's `pinned-readonly-stateless-sigterm-v1` observation profile; a standalone
exit1 remains failure. Both independent cold logins must still prove the same
flat PAPER account/runtime and the exact intentionally empty settings snapshot.
Mixed observations keep the existing0/143 contract for a normal stop; **each**
exit1 observation requires its own complete witness.

The producer first observes the just-completed successful read-only account
proof and re-inspects the original still-running/non-OOM/non-dead/non-restarting
container ID, pinned image and `StartedAt`. It stops that exact ID with the
existing `docker stop --timeout60` command. Exit1 additionally requires a
successful command, unchanged original process/image identity, bounded local
daemon events (exactly one commanded signal15, stop and die1; no prior death,
restart or SIGKILL), and original stopped/no-OOM state. Stop and die events may
arrive in either order; daemon event delivery may lag physical `FinishedAt`.
Wall/monotonic timing binds the complete stop and event-observation window.
The five-second freshness boundary is the original successful probe's actual
`FinishedAt`, inspected by its recorded ID/image **before** retrieving logs or
persisting the proof, not a reset helper-entry clock. Delayed log/file operations
cannot refresh that evidence. Docker UTC RFC3339Nano timestamps accept0-9
fractional digits and normalize exactly to integer nanoseconds without floats;
invalid formats or calendar dates refuse.

Exact independently pinned Gateway control hashes and source/runtime/account
identity are mandatory. Both log streams are checked for exact ordered anchored
shutdown/IBC-exit1 lines, not substring matches; exit11/137 prefixes, missing
markers, exceptions, OOM or SIGKILL refuse. Raw bounded logs/events stay in new
root0600 files in that private phase directory. Only normalized fixed markers,
event/process metadata and hashes enter the root-reviewed witness. The shared
stateless validator also checks schema3 during later recovery policy checks.

This is a vendor-controlled stopped-writer plus empty-snapshot claim, **not**
application-graceful shutdown or opaque-settings persistence. No IBC command
server, port, new login, FX operation, daily-stop relaxation or entry authority
is added. The original failed e874 attempt has no schema3 witness and stays
failed; historical substring flags are not promoted into full-line proof.

If UID1000 policy readers need metadata access, preserve the original root0600
manifest and prepare a separately reviewed copy:

```bash
sudo python3 deploy/ibkr-docker/install_azure_host.py \
  --copy-reviewed-manifest /operator/original-reviewed-manifest.json
```

Only `/etc/strategy-lab/azure-credentials-readable.json` is written, as an
unaliased independent regular root:1000 file, mode0640. Existing differing
copies are refused, not overwritten. Its content is version/config metadata,
not fetched secret values. Review its parent traversal/group access separately.

**Actual operator prerequisites:** confirm the other paper host/login is stopped,
review a genuinely flat account/no working orders, retain private originals,
and operate outside weekday09:25-16:05ET. There is no market-hours override.
No other container, active legacy Gateway/bot/display service or enabled legacy
start timer may compete. The real mount UUID, actual IMDS VM identity, clean
matching `main`/`origin/main`, installed noncandidate helper and local immutable
images must match review. Active literal credential-generation bytes must
match all seven current pinned Key Vault versions. No extra IAM is created.
The unchanged hydrator's exact per-file permissions are required: UID1000
`tws_password` mode0400 and both environment files mode0600. Do not chmod a
genuine generation to satisfy a different assumed mode.
The host must authenticate that canonical `control/owner.json` is **BlobNotFound**;
authorization/network/container-not-found errors are not absence. Any existing
owner, daily policy, boot binding, history or first trading attempt blocks this
first-run-only route.

The operator privately installs root-reviewed
`/etc/strategy-lab/azure-commission.json` with exactly:

```json
{
  "schema": 1,
  "attempt_id": "<NEW_32_LOWERCASE_HEX>",
  "data_root": "<ACTUAL_VERIFIED_DATA_MOUNT>",
  "data_uuid": "<ACTUAL_UUID>",
  "release_sha": "<REVIEWED_NEW_MAIN_SHA>",
  "bot_image_sha": "<ACTUAL_MATCHING_IMAGE_ID_WITHOUT_sha256_PREFIX>",
  "credentials_manifest": "<ABSOLUTE_ORIGINAL_REVIEWED_METADATA_PATH>",
  "storage": "<ACTUAL_STORAGE_NAME>",
  "vm_id": "<ACTUAL_EXACT_STRATEGY_LAB_VM_RESOURCE_ID>",
  "calendar_first": "<REVIEWED_ISO_DATE>",
  "calendar_last": "<REVIEWED_ISO_DATE_WITHIN_400_DAYS>",
  "expires_at": "<AWARE_UTC_WITHIN_NEXT_15_MINUTES>",
  "exclusive_paper_login_reviewed": true
}
```

These are schema placeholders, not approved values. There is deliberately no
trading-session date/grant/armed flag. The immutable image computes actual
AppSettings/ruleset hashes and a complete XNYS calendar using its installed
calendar version; it refuses inconsistent paper/five-symbol settings. Raw
account mappings, secrets and account totals are never printed. The
independently reviewed base currency interprets broker BASE totals; the probe
does not discover base currency, activate CAD policy or create session E0.

```bash
bash deploy/ibkr-docker/deploy.sh azure-commission --yes
# Independently available even if the foreground process/credential/clock failed:
bash deploy/ibkr-docker/deploy.sh azure-commission-abort
```

Before creating or starting containers, the supervisor commits a private
root-owned abort identity under `/var/lib/strategy-lab-commission` and arms a
fixed900-second root systemd watchdog from the immutable installed launcher.
Both operator abort and watchdog stop only the recorded, image/attempt-bound
commissioning containers (probe before Gateway), independent of deploy lock,
daily policy, credentials or market clock. All container restart policies are
`no`. A failed stop never authorizes deallocation; retain allocation and alert.
The watchdog cannot prove a dead Docker daemon/kernel stopped writers.

**Genuine recovery contract:** `data_root/commissioning/<attempt>/` holds
private Compose/proofs/excluded inventories. Both login settings roots start
empty. Gateway and probe stop before stopped-writer metadata capture; the
stateless snapshot is explicitly `{"schema":1,"mode":"stateless-cold-login-v1","files":{}}`.
The second independent Gateway receives a verified empty settings directory
and repeats fresh API/single-paper-account/flat/no-working-order proof with the
same actual runtime/account identity. All generated Gateway files are
**potentially secret and excluded**, including encrypted/opaque files;
no literal-byte scan certifies them safe. No dummy non-secret marker is needed.
Empty **local** settings do not establish absence of broker/server-loaded
preferences (`s3store=true` in the pinned vendor template); fresh enforced
read-only/conflict/account checks and actual second-login acceptance remain
mandatory. This path does not change remote account settings.
The original Gateway stop state is retained: ordinary exit0 or TERM143 is
accepted only when Running/OOMKilled/Dead/Restarting are all false. SIGKILL137,
OOM, restarting/dead containers and other abnormal statuses cannot certify
recovery. Probe success still requires exit0.
Only after both normal stops, final cleanup and snapshot readback can
`gateway-restore-evidence.json` be emitted. Failures retain private history,
mark abort and never emit commissioned success. Reusing the intent, old
failure marker or namespace is not retry authority; reconcile explicitly.

**A fresh attempt after failure:** use `azure-commission-abort` first and
preserve the original control/work directories. Wait for the original
15-minute intent deadline and foreground supervisor to finish; never kill or
edit its identity to bypass reconciliation. After reviewing the failure, install
a new root-reviewed commissioning policy with a new32hex attempt ID and fresh
deadline, then invoke `azure-commission` normally. The helper requires the same
verified disk and virgin trading namespace, confirms the old supervisor no
longer exists (or its boot ended), verifies recorded containers stopped, settles
and verifies the exact old watchdog timer/service, and atomically archives the
entire control directory as `/var/lib/strategy-lab-commission-<OLD_ATTEMPT>`.
It creates a separate fresh control/work namespace without deleting old
failure/evidence/lock state. A live/unexpired old intent, unknown watchdog,
existing archive, reused ID or non-virgin trading roots fails closed. Retained
containers stay stopped with restart=no; their names/IDs are not reused.

The parent/operator must independently inspect actual host results before
copying that candidate to the root-reviewed
`/etc/strategy-lab/gateway-restore-evidence.json`. The **new stop-policy schema2**
keeps all v1 fields, requires `gateway_nonsecret_files: []`, and adds
`gateway_recovery_mode: "stateless-cold-login-v1"`. Set the evidence hash to
the canonical `digest(evidence)`, use the probe-derived `runtime_policy` in
the reviewed daily policy, and bind exact credentials/config/image identities.
This intentionally empty contract is not accepted by v1. V2 final backup
excludes generated Gateway settings but retains them locally; restore archives
the old settings without uploading them and explicitly creates/readbacks an
empty replacement. Complete bot databases, history, stop fences, configured
logs and authenticated backup readback remain mandatory.

Remove the commissioning selection policy only after review, leaving all
evidence/control/history intact. Then, separately, the operator chooses a
specific eligible initial trading date and creates a genuine current one-use
unarmed new-history owner/grant and matching first-install authorization.
Daily startup still requires08:30-before09:15ET. This route does not make
late startup valid, synthesize owner/grant/E0/receipts, publish Functions,
change CAD/risk limits or authorize automatic trading. Changing the reviewed
runtime/credentials/Gateway config invalidates the exact v2 proof.
Offline tests, native disposable filesystem/migration fixtures and OCI source
inspection are not actual login, deployment, restoration or commissioning.

`prepare_azure_functions.py` adds exact committed timer/host source and the
reviewed non-secret policy to the bundle. It requires the committed
`azure-functions` direct pin in the artifact lock before installation, verifies
installed artifact metadata/module location and imports with `-I -S` plus only
explicit artifact paths. Global SDK packages cannot satisfy a missing/wrong
artifact. The host-only wheel contract is unchanged. The UTC monitored :15/:30 timer has
no startup replay, a600s host timeout and the unchanged bounded controller
deadline. IaC disables the timer and defaults heartbeat-only; no jobs/host
commands occur in that mode. Native ZIP validation is not cloud execution.
Direct private-container upload does not activate FC1 code; approved ARM
`/onedeploy` with `remoteBuild=false` needs reachable source/container.
The original private-OAuth source contract was not established. The scoped
operator user-delegation SAS amendment below supersedes that source-only policy;
it does not authorize public ingress, shared keys or extra networking.
Actual policy/MI/access/timer/schema/email, private restoration/CAD replay,
three complete sessions and explicit arming remain required.

#### Scoped operator OneDeploy preparation (approved design only)

The user selected offline preparation of a **single reviewed package** with a
nonrenewing, at-most15-minute HTTPS/read-only **user-delegation SAS**. This is
not authorization to obtain a real token, upload, publish, assign IAM, start a
timer/job or change any resource now. The runtime controller, destination
system-assigned MI, VM/RG roles, disabled app ingress and private container
remain unchanged. No account/service SAS, storage key, public source or
network fallback is supported.

`publish_azure_functions.py` is an **operator-workstation** tool, never a VM
root helper or runtime-controller dependency. Its default operation is offline:
verify clean reviewed `main==origin/main`, exact release/independently reviewed
ZIP SHA256, noncandidate manifest/policy, required `released-package.zip` name,
selected app and matching dedicated `stslfunc` storage. It writes only a
non-secret plan outside Git. Existing approved Blob12.30.3 dependencies are
used; the prepared host/Functions wheel locks and IaC are not changed.

Future operator procedure, **only after separate publication/IAM approvals**:

1. Use a private, unrecorded operator terminal and existing private Azure CLI
   login, not an agent terminal, CI or recorded shell. Disable debug/HTTP
   tracing, transcripts, profilers and memory/core dumps. Review the exact main
   release, independently hash/review its native ZIP, current selected-app
   identity/destination storage and **disabled timer/heartbeat-only mode**.
   The helper does not read app-setting secrets or enable/disable timers.
2. Prepare the public plan, supplying non-secret reviewed values:

   ```powershell
   python -B deploy\ibkr-docker\publish_azure_functions.py --plan <outside-Git-plan.json> --package <released-package.zip> --package-sha <reviewed-ZIP-SHA256> --release-sha <reviewed-main-SHA> --app-id <selected-app-resource-ID> --storage <dedicated-stslfunc-name>
   ```

3. After the specific live approval, the operator alone may run
   `python -B deploy\ibkr-docker\publish_azure_functions.py --publish-after-approval --plan <outside-Git-plan.json> --package <released-package.zip>`
   and type the displayed non-secret confirmation. No SAS/credential argument,
   clipboard input or secret output exists. Non-TTY publication is refused.
   The tool verifies ingress disabled, original destination authentication,
   private container and HTTPS/TLS/shared-key/anonymous settings. It creates a
   nonoverwriting source blob, snapshots it and SHA256-reads that exact immutable
   snapshot before signing. The URL grants only `r`, `https`, `sr=bs` to that
   one reviewed snapshot; key/SAS expiry stays within the **original**15-minute
   attempt, including upload time. A snapshot is another retained copy/reference
   of this package, not approval for another package or automatic cleanup.
4. The captured CLI OAuth result, delegation key and SAS stay in process memory;
   the SAS goes only in the authenticated ARM `/extensions/onedeploy` request
   body with `remoteBuild=false`. No SAS is written to chat, Git, files,
   command lines, logs, status journals or error output. Redirects/retries of
   the publication are refused. This does **not** prove ARM/resource-provider
   history/log secrecy: the bearer URI is disclosed to that service, and
   its private access/redaction/retention require commissioning. Python memory
   cannot promise cryptographic erasure; do not inspect the eventual secret.
5. Upload/HTTP200/`provisioningState=Succeeded`/build completion are not activation.
   Only the exact returned deployment ID plus HTTP200 `RuntimeSuccessful`,
   one successful/no failed/no pending instance and no errors can report
   `activation_reported` within the original window. This is a platform report,
   **not** commissioned timer/MI/alert behavior, healthy trading or arming.
   If ARM does not return a usable exact ID, the tool intentionally stops at
   unknown; actual Flex response-to-status correlation is a live gate.
6. Preserve the plan, source snapshot and its non-secret `.attempt.jsonl`
   journal on any failure/timeout/lost response; never rerun publication, create
   a new plan to bypass the record, renew the SAS or switch routes. Read-only
   `python -B deploy\ibkr-docker\publish_azure_functions.py --reconcile --plan <outside-Git-plan.json>`
   uses only the recorded exact ID, never `latest`. Late runtime success is
   labelled `late_activation_observed_not_authorized_success` and returns
   nonzero; the original expiry is not changed. Missing ID needs private
   operator correlation against the recorded request/publication identity,
   not a fabricated success or automatic resubmission. No cleanup or job/start
   command is performed.

The **operator**, not controller MI, needs the dedicated Functions-storage
`Microsoft.Storage/storageAccounts/blobServices/generateUserDelegationKey/action`
(e.g. Blob Delegator at that account), plus source-container
`.../containers/blobs/read` and `.../containers/blobs/write` for upload/snapshot.
Read preflight needs the selected account's `Microsoft.Storage/storageAccounts/read`.
The selected app needs `Microsoft.Web/sites/read`, `sites/extensions/write`
and the status operation's read permission (its exact minimum registered/
accepted mapping remains commissioning-gated; do not invent a role action). No blanket
Contributor/Reader, `listKeys`, role write, runtime publisher or additional
VM/RG grant is prepared. Existing assignments are not assumed and none are
created by this tool. No new fixed-charge service is added; source/snapshot
retention, upload/read/copy and any egress incur actual byte/operation costs
within the already conditional estimate, not a fresh unconditional quote.

References: [ARM pull versus client push](https://learn.microsoft.com/en-us/azure/azure-functions/functions-deployment-technologies#secured-virtual-networks),
[Flex package/OneDeploy](https://learn.microsoft.com/en-us/azure/azure-functions/deployment-zip-push#deploy-by-using-bicep-or-an-azure-resource-manager-template),
[exact runtime status API](https://learn.microsoft.com/en-us/rest/api/appservice/web-apps/get-production-site-deployment-status?view=rest-appservice-2024-11-01),
[delegation-key scope](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-blob-user-delegation-sas-create-cli),
[shared-key-disabled SAS compatibility](https://learn.microsoft.com/en-us/azure/storage/common/shared-key-authorization-prevent#understand-how-disallowing-shared-key-affects-sas-tokens).

Hydration now retains the latest version-response availability and earliest
expiry across the complete credential set. It checks current aware time after
each response, after complete retrieval, before promotion and after the final
directory fsync; the initial retrieval timestamp cannot certify later activation.
Clock rollback, missing activation evidence or an expired version blocks
preparation. A failure after promotion preserves the new generation but returns
failure, never an old-file fallback. The eventual start harness still must
ensure active credentials immediately before starting containers; this adapter
does not authorize startup or persist a reusable activation/shutdown receipt.
Each successful preparation check advances the bundle's clock high-water mark:
a later retreat is rejected even when it remains after version retrieval.

## Layout

```text
deploy/ibkr-docker/
├── docker-compose.paper.yml
├── deploy.sh                      # status | check | bot | gateway | rollback-bot
├── import-ibkr-credentials.sh      # IBKR login -> secrets/, never echoes values
├── cutover-systemd-to-docker.sh   # one-time migration from the legacy systemd stack
├── rollback-to-systemd.sh         # undo the cutover
├── rotate-env-key.sh              # swap one secret in secrets/trading-bot.env
└── examples/                     # tracked templates, never runtime credentials
    ├── ib-gateway.env.example
    └── trading-bot.env.example
```

These paths are git-ignored and exist only on the host:

| Path | Contents | Owner / mode |
|------|----------|--------------|
| `secrets/ib-gateway.env` | `TWS_USERID` | deploy user, `600` |
| `secrets/tws_password` | IBKR password, no trailing newline | uid `1000`, `400` |
| `secrets/trading-bot.env` | bot secrets and dashboard settings | deploy user, `600` |
| `data/trading-bot/` | bot SQLite DBs (`/app/data`) | uid `1000` |
| `logs/trading-bot/` | bot file logs (`/app/logs`) | uid `1000` |
| `state/tws_settings/` | IB Gateway settings (`jts.ini`) | uid `1000` |
| `deploys.log` | one line per `deploy.sh` change: time, action, result, sha, user | deploy user |

Both images run as uid `1000`. That is why the container-read paths are chowned to `1000`, whatever that uid is called on the host.

Templates live outside `secrets/` so Azure's required secrets symlink can select
a persistent credential generation without deleting tracked examples. The exact
deployment-local `data`, `logs`, `state`, `runtime`, `secrets` and `deploys.log`
paths are ignored as directories/files or symlinks; source and examples remain
tracked and subject to the unchanged clean-source checks. This layout does not
change credential filenames, ownership checks or hydration/first-install policy.

From the repository root, the source-cleanliness regression uses disposable Git
repositories and synthetic runtime files only; it needs Python and Git, not
Docker or credentials:

```bash
python -B -m unittest discover -s tests/deploy -p test_azure_runtime_layout.py -v
```

Run it on native Linux for symlink/pointer-promotion evidence. Windows without
symlink privileges skips that case explicitly; directory and dirty-source checks
still run.

## Fresh Host Setup

Prerequisites are Docker Engine with the Compose v2 plugin, a checkout at `/opt/strategy-lab`, and a deploy user in the `docker` group. A 1 GB VM needs swap: IB Gateway's JVM uses up to 768 MB of heap.

```bash
cd /opt/strategy-lab/deploy/ibkr-docker
sudo bash import-ibkr-credentials.sh --prompt          # hidden prompts
cp examples/trading-bot.env.example secrets/trading-bot.env && chmod 600 secrets/trading-bot.env
sudo bash rotate-env-key.sh DASHBOARD__SUPABASE_SERVICE_KEY   # repeat for each secret
sudo mkdir -p data/trading-bot logs/trading-bot state/tws_settings
sudo chown -R 1000:1000 data/trading-bot logs/trading-bot state/tws_settings
bash deploy.sh check
bash deploy.sh gateway        # first start: brings up ib-gateway, then the bot
```

## Windows PC / WSL2 cutover

For the historical dedicated laptop assignment, preparation-only stop point and dated
handoff evidence, read the
[November 24 laptop handoff](../../docs/trading-bot-mvp/ibkr-integration/2026-11-24-laptop-paper-bot-handoff.md).
The user deferred the research-PC cutover and will approve the Oracle stop
only after the laptop is prepared. This link adds no operational authorization.

Use Docker Desktop's Linux engine and enable integration for the deployment's
Ubuntu WSL2 distribution in Settings -> Resources -> WSL Integration. Run the
same production harness **inside WSL**, as a non-root deploy user, from a
separate clean `main` checkout on Linux storage. Do not run the Linux harness
from Git Bash, deploy a research worktree, or use the local-development Compose
file. Store SQLite/credentials under Linux storage, not a `/mnt/c` checkout.
Use the existing Fresh Host Setup prerequisites and ownership rules.

For a new dedicated WSL deploy user, an operator can provision it once:

```powershell
wsl -d Ubuntu -u root -- useradd --uid 1000 --create-home --shell /bin/bash trading-deploy
wsl -d Ubuntu -u root -- usermod -aG sudo,docker trading-deploy
wsl -d Ubuntu -u root -- passwd trading-deploy
wsl -d Ubuntu -u trading-deploy
```

First check that UID 1000 is unused and the `docker` group exists. If either
check fails, review the existing user/socket permissions instead of overwriting
them. The operator enters the Linux password privately. Inside that user's
shell, clone this repository's `main` to `~/strategy-lab` and check Docker
access. The credentials required for repository access are also operator-owned.
No Gateway or bot should start during preparation.
The root `.dockerignore` excludes credentials, durable deployment data and the
research worktree's temporary artifacts from the Docker build context.

### Cutover order

1. Prepare the destination's Docker/Compose, clean `main`, disk/headroom and
   image build before interrupting the source. Review fresh broker positions
   and working orders; old dashboard rows or container health do not establish
   a flat account. Do not place/cancel/flatten orders implicitly.
2. After main's deployment guardrails pass, obtain approval to stop the source.
   On the VM, update only through `git pull --ff-only origin main`, then run
   `bash deploy/ibkr-docker/deploy.sh stop`. The harness preflights, prompts,
   stops the bot before the Gateway and verifies both stopped. It does not
   delete containers, images, data, settings, credentials or the Oracle instance.
   A failed stop must be resolved before proceeding.
3. With source writers stopped, use an operator-approved private transfer of
   **all** `data/trading-bot/` files (including SQLite WAL/SHM), plus retained
   logs. Never delete the originals. Do not start with a fresh execution journal:
   broker/order identity, session risk state and publisher IDs must survive.
   Verify transfer completeness and SQLite integrity before destination start.
   Credentials are entered through hidden helpers or copied by the operator;
   agents never read them and no private files belong in Git/chat.
4. Restore ownership/access for UID 1000; prepare destination settings or
   privately transfer them while the source Gateway is stopped. Verify the
   source remains stopped, then run destination `deploy.sh check`. Ask for the
   separate destination `gateway` approval and use the normal harness.
5. Verify running image/version, paper account, broker reconciliation, API
   liveness, persistence and publishing. Outside market hours, readiness 503
   and absent live ticks are expected; observe the next real warm-up/session,
   EOD positions/orders and cooldown before claiming collection is trustworthy.

An explicitly stopped `unless-stopped` container stays stopped across Docker
daemon restarts. Do not resume the preserved VM while the PC owns the login.
If returning to the VM, first stop the PC through its harness and reconcile
and privately transfer the newer durable state; starting the VM with its old
journal is not a valid failback. Resume only with an approved `gateway` action.

### Continuous PC operation and expansion

Docker restart policies do not start Windows, Docker Desktop or WSL after every
reboot by themselves. Configure and verify Docker Desktop startup, required
user sign-in/WSL availability, Windows AC sleep settings and planned Windows
updates **with the operator**. Do not globally disable updates, security
controls or sleep without approval. Test actual recovery; a logged-in session
is not unattended boot assurance. Retain rotating logs and monitor disk,
resource pressure, broker data freshness and alert delivery.

For the initial migration, preserve `orb_resting_stop_paper_5sym`, its symbol
priority and all risk caps. Review three consecutive complete, reconciled
sessions as an operational shakedown, not statistical proof. Ten symbols are a
later separately versioned configuration: review symbols/entitlements and the
five-position/notional limits, which can otherwise prevent extra entries.
Do not increase leverage or risk silently to create samples. Keep added-symbol
observations separately identifiable; paper fills cannot establish real-money
queue position or slippage, and same-day observations are correlated.

## Health Checks

For connection failures, re-login loops or missing data, start with the
[IB Gateway troubleshooting guide](../../docs/trading-bot-mvp/ibkr-integration/gateway-troubleshooting.md).
It records known incidents, safe log collection, failure classification and
post-recovery evidence. Preserve logs before restarting or deploying.

```bash
cd /opt/strategy-lab
bash deploy/ibkr-docker/deploy.sh status
```

`status` is read-only. It shows the host sha vs `origin/main`, container health, `/api/health` and `/health/ready` codes (`503` from `/health/ready` is normal outside warm-up and trading), legacy systemd unit and timer state, recent bot milestones, memory/disk and the last deploys.

### Passive Gateway connection audit

`status` also runs one metadata-only socket/process audit using the host's
Python 3 standard library and Docker access. `--watch-connections` repeats only
that audit every 60 seconds in the foreground; Ctrl+C stops it. It installs no
service, opens no IB client connection and changes no orders, sessions or settings.
Inspection failure returns nonzero rather than reporting an empty/healthy audit.

JSON samples show established connections to ports 4002/4004 **inside the
Gateway network namespace**, expected bot addresses discovered from the shared
Docker network, local relay/probe connections, unexpected peers, and Gateway/host
JVM PIDs. Multiple bot sockets and additional JVMs are flagged for investigation,
not automatically disconnected. Only process names are read, never arguments or
environment variables. Samples also include the legacy services/timer's activation
metadata and Java/Python/IBC/Xvfb/relay processes outside the two containers.
These are candidates for investigation, not proof that an unrelated Python/Java
process uses IBKR. The audit excludes its own Python process.

Host memory, pressure-stall metrics and cumulative CPU/swap counters are included.
Watch mode adds interval I/O-wait/steal percentages and swap page rates (not
since-boot averages); the first sample, a host reboot, or a failed collection
cannot establish a valid rate. A transient collection failure is emitted as an
`audit_error` JSON record, not an empty/healthy inventory, and watch mode retries
after 60 seconds. One-shot inspection still exits nonzero on failure.

This is not authentication or client-ID verification: a bot-IP connection need
not be client 201; loopback connections may be probes or the socat relay. A short
connection between samples can be missed. It cannot observe competing sessions
held at IBKR, prove the source of `10197`, or certify live data/order protection.
Warnings do not change trading or readiness.

With explicit operator approval, add `--record-connections` to the foreground
watch. It appends metadata-only JSON lines to
`deploy/ibkr-docker/logs/gateway-connections.jsonl`, retaining the current file
and three backups at at most 5 MiB each (approximately 20 MiB total). New files
are owner-only. Recording failure exits nonzero rather than silently losing
evidence. Only one recording watcher should run against this file at a time.
The plain `status` and `--watch-connections` paths write no audit files.
No daemon, timer or unattended watcher is installed or enabled automatically:
closing the terminal stops collection, and brief processes between samples can
still be missed. Do not equate an available recorder with a recorded history.

### Quote-timeout diagnostics

Bot warnings tagged `[IB QUOTE TIMEOUT]` include symbol/client/generation,
elapsed time, caller budget and overrun, local socket flag, last upstream code,
and the phase (`qualification`, `subscription_lock`, `pacing`, `subscribing`,
or `waiting_for_tick`). Shared subscription details include pacing delay,
the ordinary/tick-by-tick request IDs, update/tick counts and the last error
matching those request IDs. Missing IDs are explicitly `None`; unrelated
symbols' errors are not attributed to the request.

`[IB CONNECTIVITY]` records numeric upstream/session-conflict codes and request
IDs without free-form broker text, account details or quote values. These logs
do not certify broker health: a connected socket can coexist with `1100`, and
the last upstream code can be historical. An overrun includes scheduling and
cleanup latency; correlate it with the host's interval/pressure evidence rather
than declaring VM contention or IBKR the sole cause. Timeout budgets, pacing,
subscription ownership, cancellation and entry/readiness guards are unchanged.

### Recover dashboard metric publication

Follow the [dashboard operator procedure](../../docs/trading-bot-mvp/dashboards/live-dashboard-operator-notes.md#metric-identity-conflicts-http-409)
before running `recover-dashboard-metrics`. The Supabase identity migration must
be verified, all publishers must use `metric_id`, a consistent outbox backup must
exist, and the reviewed recovery code must be deployed through `main`.

The harness locks/preflights as a production change, previews the eligible
latest dead letters and asks for confirmation. It creates immutable successors
only for Supabase metric HTTP 409/23505 legacy-name/time conflicts. Original
payloads, domain timestamps and failure rows remain unchanged; stale previews
or changed predecessors fail explicitly. The existing publisher drains the
successors on its next poll (normally within 300 seconds); no second publisher
or broker session is started.

Queued is not published. Inspect successor states and remote metric IDs before
declaring recovery. Historical dead letters remain in raw SQLite counts; the
cooldown summary reports them as `recovered_dead_letter` only after a newer
successor is recorded in the durable publication ledger. Unrelated or still
unresolved dead letters continue to alert.

A healthy start logs `Connected to IB at ib-gateway:4004`, `Dashboard RemoteDataPublisher started` and `Trading loop started`. The gateway is healthy once its API port `4002` accepts connections, which takes about 1–2 minutes after start while IBC logs in.

The checked-in configuration schedules the daily Gateway auto-restart at **07:15 UTC**
(`AUTO_RESTART_TIME`), or 02:15 EST / 03:15 EDT. This is after IBKR's published North
America maintenance window (00:15-01:45 ET Sunday-Friday; through 02:00 ET Saturday).
`TWS_COLD_RESTART=07:15` is a separate **Sunday-only** full login, after IBKR's Sunday
01:00 ET authentication-token reset; it is not a second daily restart.
The old 04:00 UTC schedule preceded maintenance and put the Sunday cold restart
before the required token reset. Applying this correction requires an approved
`deploy.sh gateway`, not a bot-only deployment. See the troubleshooting guide for
the November 10 incident evidence and actual rollout status; schedule correction
is a recovery mitigation, not proof that IBKR cannot disconnect again.

At warm-up, the bot reconnects and reconciles its persistent **execution client** before activating borrowed market-data providers, reading carryover positions or capturing session equity. This connection step is required even if optional broker health checks are disabled. Failed recovery blocks trading and defers the equity snapshot until a subsequent warm-up attempt; it does not persist a session-long snapshot failure merely because the client was disconnected. An execution-client disconnect during market hours also triggers warm-up recovery.

Container health and `/api/health` indicate liveness, not broker readiness. After overnight recovery, look for `IB execution client healthy` and a successful session equity snapshot, then confirm fresh market data. A successful connection before the scheduled restart does not prove that the next session is ready.

Execution, IB-backed market-data providers, and health checks share one broker/client
(the configured execution client ID). Warm-up reconnects that owner before activating
the data provider. Provider cooldown/failover only stops that provider; the execution
connection remains available for order monitoring and parity, and is disconnected at
orchestrator shutdown. Standalone IB data providers still own their own connection.

Connection recovery/disconnect is serialized at the broker. Overlapping quote callers
share one in-flight request per contract: polling, execution benchmarks, and the optional
resting-entry gap-fill quote all use that path. Cancelling one caller does not cancel
the others' request; when the last caller leaves, subscriptions are cleaned up.
Independent contracts can proceed concurrently. Completed quotes are not cached.

The broker enforces IB's [15-second minimum between tick-by-tick requests for the same
instrument](https://interactivebrokers.github.io/tws-api/tick_data.html).
Each caller's timeout includes qualification, pacing, and waiting for a tick. This
can slow snapshot polling or time out a quote requested just after another completed;
it never substitutes a stale quote. If the optional gap-fill quote times out, placement
keeps the existing `gap_fill`-unknown behavior rather than waiting indefinitely.
Sharing a client does not resolve competing live/paper login or entitlement errors.

## Deploying Code Changes

Run this after changes are merged to `main`:

```bash
cd /opt/strategy-lab
bash deploy/ibkr-docker/deploy.sh bot
```

`bot` does, in order:

1. Preflight. It requires a non-root docker user; a clean `main` checkout with no commits that are missing from `origin/main`; no legacy systemd units running and no legacy timer enabled (`trading-bot-phase2-start.timer` starts the old `ibc-gateway`, which takes the IBKR login from Docker), no foreign containers running; all secrets present; a valid compose config; at least 2 GB free disk; and the time outside market hours.
2. `git pull --ff-only origin main`, then lists the new commits.
3. Asks for confirmation.
4. Tags the current image `strategy-lab-trading-bot:previous`, then builds the new one.
5. Recreates only `trading-bot` (`--no-deps`), so the gateway session stays logged in.
6. Verifies the container is healthy, the log contains `Connected to IB at ib-gateway:4004` and `Trading loop started`, and `/api/health` returns 200.
7. Records the result in `deploys.log`.

If verification fails, `deploy.sh rollback-bot` restores the `:previous` image. Then revert the bad change on `main` and run `bot` again so the checkout and the running image match. The script also warns when the pulled compose file changes the gateway, which `bot` does not apply. Reclaim disk occasionally with `docker image prune -f`.

Do not use `docker compose restart`: it neither rebuilds the image nor re-reads `env_file`.

## Upgrading IB Gateway

1. Choose a `gnzsnz/ib-gateway` stable tag. Get its digest with `docker buildx imagetools inspect ghcr.io/gnzsnz/ib-gateway:<tag>`.
2. Update the `image:` tag and digest in `docker-compose.paper.yml` and merge to `main`.
3. Outside market hours, on the host: `bash deploy/ibkr-docker/deploy.sh gateway`. It pulls `main` and the new image, recreates `ib-gateway`, and waits up to 7 minutes for it to be healthy. It then recreates `trading-bot` against the new gateway and verifies it.

## Rotating a Secret

`rotate-env-key.sh` swaps one `KEY=value` line in `secrets/trading-bot.env` without echoing the secret. It:

1. backs up the file;
2. reads the new value at a hidden prompt;
3. shows the length and last 4 characters of the old and new values;
4. asks for confirmation, then replaces the line atomically.

The running container keeps the old value until it is recreated, so finish with `deploy.sh bot` as the deploy user. `docker compose restart` would not re-read `env_file`.

```bash
sudo bash deploy/ibkr-docker/rotate-env-key.sh DASHBOARD__SUPABASE_SERVICE_KEY      # bot write key
sudo bash deploy/ibkr-docker/rotate-env-key.sh OPERATIONAL_METRICS__SUPABASE_ANON_KEY
bash deploy/ibkr-docker/deploy.sh bot
```

The rotation script leaves `.bak.*` copies of the env file in `secrets/`. Delete them once the new key is confirmed working.

To change the IBKR password, rerun `sudo bash deploy/ibkr-docker/import-ibkr-credentials.sh --prompt`. Then run `bash deploy/ibkr-docker/deploy.sh gateway`.

`DASHBOARD__SUPABASE_SERVICE_KEY` is the bot's server-side write key; the browser dashboard uses only the anon key in its own config. Research publishing keys (`RESEARCH_SUPABASE_*`) live only in the research workstation's `.env` and are not deployed with the bot. Keep research and live-trading service keys separate; the script warns if two `*KEY` values match.

## Dashboard Publisher

The Supabase `RemoteDataPublisher` runs inside the `trading-bot` process. It starts when all of these hold:

- `DASHBOARD__ENABLED=true`
- `DASHBOARD__REMOTE_PROVIDER=supabase`
- the Supabase URL and service key are set.

It drains the local outbox at `/app/data/local/publish_outbox.db`. There is no separate publisher container.

## VNC (manual GUI fallback)

VNC is off. To look at the Gateway GUI temporarily:

1. Add `VNC_SERVER_PASSWORD` to `secrets/ib-gateway.env`.
2. Add a local override publishing `127.0.0.1:5900:5900` on `ib-gateway`.
3. Recreate the gateway, then connect through an SSH tunnel.

Remove both afterwards.

## Legacy systemd Stack (rollback only)

Before November 2026 the Oracle VM ran natively under systemd:

| Unit | Role |
|------|------|
| `xvfb-ibkr` | Virtual display |
| `ibc-gateway` | IBC + IB Gateway from `/opt/ibkr` and `/opt/IBC` |
| `x11vnc-ibkr` | VNC fallback |
| `trading-bot-phase2` | `.venv` bot with `EnvironmentFile=/etc/strategy-lab/trading-bot-phase2.env` |

`cutover-systemd-to-docker.sh` does the migration:

- stops and disables these units, keeping the unit files;
- backs up `/opt/strategy-lab/data` to `/var/backups/strategy-lab/`;
- copies the data into `data/trading-bot/`;
- copies the systemd env file to `secrets/trading-bot.env`;
- starts Compose.

`rollback-to-systemd.sh` reverses it, optionally copying Docker-era bot data back first. Never run both stacks at once: they compete for one IB login and port 8080. Once the Docker stack has proven stable, the units and `/opt/ibkr`, `/opt/IBC`, `/etc/ibkr` and `/etc/strategy-lab` can be removed.
