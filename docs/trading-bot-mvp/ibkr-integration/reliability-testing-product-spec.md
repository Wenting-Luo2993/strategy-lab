<!-- taskboard
{"id":"reliability-spec","title":"Reliability and CI/CD acceptance gates","projects":["live-reliability","deployment-cicd"],"status":"current","kind":"plan","reviewed":"2026-12-14"}
-->
# IBKR Operational Reliability and Testing Product Specification

**Status:** Proposed CI/CD and operational assurance; focused source safeguards
and local regressions implemented separately from pipeline enforcement.
**Evidence baseline:** Monday November 9 through Wednesday November 11, 2026,
including the successful restart/warm-up and subsequent intraday failure.
Production safeguards: `d31d7a4`, deployed after separately approved Gateway
recovery at November 12 00:08 UTC (November 11 evening EST). The CI/CD pipeline
remains proposed. Connectivity recovered, but three positions remain open with
no open orders returned by the post-recovery broker query.

**November 12 follow-up:** That trading day also suffered an intraday
upstream stall and failed EOD exits. Separately approved recovery at November 13
03:38 UTC runs `a1b5cab` (same bot code, updated documentation). Fresh broker
positions at 03:39 UTC: MSFT +3, TSLA +4, GOOGL +6, QQQ +2, with no open orders
returned. This supersedes the earlier current-exposure snapshot, not its history.
See troubleshooting section J. The user knows of no competing login; the source
of `10197` and repeated upstream stalls remains unresolved.

The [gateway troubleshooting guide](gateway-troubleshooting.md) owns the detailed
timeline, sanitized evidence, recovery procedures and incident closure status.
This specification defines the desired outcomes, not an implementation plan.
Only explicitly recorded observation windows establish operational success.

**November 14 identity follow-up:** Friday's TSLA exit refusal was reproduced:
historical QQQ169 fills collided with a newer TSLA169 stop despite different
permanent IDs. The v1.4.14 repair journals UUID/orderRef identities before
submission, binds broker permanent IDs, separates historical execution replay
from live API routing, and preserves cancel-confirm-reconcile-close safeguards.
Regression gates now exercise cross-symbol/same-symbol number reuse, legacy
stop adoption, partial/complete fill races, corrections, pre-ack restart,
foreign clients and non-destructive journal migration. An ambiguous live stop
blocks initialization. This does not repair upstream `10197` or close existing
exposure; section K of the troubleshooting guide owns deployment observations
and the downgrade/reconciliation limitation.
The approved bot-only rollout completed at **November 14 04:28 UTC,
`385a516`**, after 758 bot tests passed (34 existing HTTPX-incompatible API
tests excluded). Startup and journal-preservation checks passed. Fresh 04:29
UTC broker state remained **TSLA -4, no open orders**; the next live EOD is
still unobserved.

## Problem and intended outcome

The bot can be alive and its Gateway API port reachable while broker operations
and market data are unusable. Recent incidents also exposed competing Gateway
ownership, fragmented client recovery and insufficient automated regression gates.
Operators need to distinguish these failures, know whether trading is safely
blocked, and verify recovery without disturbing orders or risk state.

The intended outcome is an evidence-based path from change review to approved
deployment and subsequent operating-session assurance. Passing CI establishes
software behavior under tested conditions; it cannot guarantee future IBKR
availability or replace observing the next real trading session.

## Observed issues, mitigations and uncertainty

| Issue | Observed evidence and current mitigation | Remaining gap or uncertainty |
|---|---|---|
| Competing authenticated Gateways, Monday | At 13:20 UTC the legacy systemd timer started an old Gateway beside Docker production. The timer was disabled, legacy services stopped and deployment preflight guards added. | This does not explain the earlier 05:16 UTC re-login, which predates the timer. Behavioral prevention needs a durable gate, not only script-text checks. |
| Fragmented API-client ownership | Data/diagnostic recovery could leave execution disconnected. Execution recovery fix `4d7fee5` deployed Monday evening. The complete shared execution/data client and quote coordination shipped in `faf7e61` early November 11 UTC. Borrowed providers no longer own transport lifecycle; behavioral tests cover overlapping quote cancellation and recovery. | Multiple API clients to **one** Gateway are supported; they are not competing Gateway logins. Shared ownership fixes local lifecycle issues, not an upstream login/session stall. |
| Upstream session stalled, Tuesday | Local API connections succeeded while account, position and order requests timed out with `2110`/`2103` warnings. Logs showed 56 failed execution-health cycles and safe deferral of equity/carryover reads. The legacy timer remained disabled. | The exact broker-side reason recovery stalled remains unknown. More local socket reconnections cannot necessarily repair the upstream session. Log counts are not an execution-journal audit. |
| Restart timing | The old 04:00 UTC daily restart preceded North America maintenance; the Sunday-only cold restart also preceded Sunday's 01:00 ET token reset. Both schedules changed to 07:15 UTC (02:15 EST / 03:15 EDT), confirmed in actual IBC logs after approved deployment. Wednesday's daily restart and warm-up subsequently succeeded. | A deployed mitigation, not proof of root cause or full-session reliability. The Sunday-only cold restart remains unobserved. |
| Incomplete health signals | Container TCP health and process liveness passed despite unusable broker operations. Current readiness uses alive plus websocket-or-heartbeat, not a complete fresh broker-operation/data contract. The dashboard is not a Gateway/IBC log stream. | Need layered, phase-aware readiness and actionable failure classification; stale dashboard data alone does not identify a Gateway failure. |
| Separate market-data conflict | Earlier `10197` competing-session/entitlement symptoms were followed by successful retries. | The cause remains unresolved; later historical-data success does not establish permanent live-data access or close this follow-up. |
| Wednesday intraday dependency failure | Scheduled restart at 07:15 UTC and warm-up around 14:25 UTC succeeded, followed by 91 account-risk errors and 95 dashboard account/position persistence failures. Four `10197` errors preceded three `1100` events around 19:04 UTC and an IBC retry message. Legacy services/timer remained inactive. | The competing session's location and upstream failure cause remain unknown. Successful morning startup is not full-session reliability; dashboard fills are not authoritative current exposure. |
| False readiness and missing escalation | Both health endpoints returned 200 after broker failure. No successful alert/cooldown marker was found in the retained window. Known failure blockers and alert attempts subsequently deployed in `d31d7a4`. | Full freshness/phase policy and durable notification delivery remain proposed. Absence of earlier log markers does not establish webhook configuration or delivery state. |
| Unconfirmed end-of-day exits | AMZN, MSFT and TSLA exits failed at 20:55 UTC because protective-stop cancellations were unacknowledged. Repeated cancellation produced `10148`; the client library locally labelled the trade `Cancelled`. | Deployed safeguards reject rejection-derived cancellation as terminal, avoid resending PendingCancel and alert on uncertainty. After recovery, broker positions were MSFT -3, AMZN -7, TSLA +4, with no open orders returned. Deployment did not flatten exposure or establish working protection. |
| Invalid bar after a data gap | All five symbols timed out near the close; ten completed-bar handlers failed on `NoneType.__format__`. An empty aggregation placeholder could be emitted when trading resumed in a later interval. | Source now drops the empty interval and starts a real bar from the new trade, without inventing OHLC data. Freshness/completeness assurance remains a separate requirement. |
| Secondary symptoms | P&L request timeouts and `10185` cancellation errors were also observed. | Subscription lifecycle/causality is not established by this investigation; retain as follow-up rather than attributing every symptom to one root cause. |

### Deployment baseline and latest operational position

The approved `faf7e61` rollout recreated Gateway and bot around November 11
05:31-05:35 UTC. Both containers were subsequently healthy; IB connection,
trading-loop and publisher startup markers were present. API liveness returned
200 and after-hours readiness returned the expected 503.

A disposable deployed-code probe passed connection sharing, borrower disconnect
isolation, concurrent owner reconnect with normal retry settings, and fresh
server-time, account, positions, open-order and execution reads. An initial
one-attempt/10-second probe failed immediate recovery; its underlying cause was
not captured, so the shorter settings are not an established cause. The probes
placed no test orders and reset no production risk state.

Wednesday subsequently supplied positive evidence for the 07:15 UTC daily
restart, 14:25 UTC warm-up and initial trading. Seven distinct filled order IDs
were logged across five symbols; that is not seven completed round trips.
The afternoon failure invalidates any full-day success claim. The last retained
runtime log was 20:59:27 UTC; an independent read-only diagnostic connection then
timed out during synchronization with upstream/data-farm warnings. It could not
verify current positions or working orders and placed/cancelled no orders.
The later approved bot-only rollout failed because execution synchronization still
timed out against the existing Gateway. Separately approved Gateway + bot recovery
then passed at November 12 00:08:20 UTC with `d31d7a4`, healthy containers and
fresh startup markers. A fresh read-only snapshot at 00:08:51 UTC confirmed
MSFT -3, AMZN -7 and TSLA +4 shares, with no open orders returned. This establishes
open exposure, not successful EOD exits. No diagnostic orders or risk resets were
performed. The Sunday-only cold restart and next full trading session remain
unobserved; the guide records the rollout timeline.

### Deployed safeguards, operational assurance still pending

The `d31d7a4` changes address reproducible software defects, not the unknown broker
outage cause:

- Known upstream, account-risk and per-symbol polling failures block readiness
  and relevant new entry submissions; recovery clears only the matching failure.
  Upstream restoration messages alone do not release entries: fresh account
  verification is required. Existing exit handling remains enabled.
- Account exceptions include their type, even for an empty `TimeoutError`.
  Existing risk behavior already blocked entries when evaluation failed; this
  is not evidence that the earlier empty error string allowed trading.
- Dependency and unconfirmed protective-cancellation failures attempt a
  deduplicated operator alert. Missing webhook configuration and unsuccessful
  delivery are logged. This is not durable delivery/retry assurance.
- PendingCancel retries wait rather than send another cancel. Real ib_insync
  `10147`/`10148` error events are tested: their local `Cancelled` state cannot
  authorize a market close. A later authoritative confirmation can resolve it;
  otherwise ambiguity remains fail-closed and requires reconciliation.
- Empty interval placeholders are not emitted as real bars after data gaps.

These are reactive safeguards, not a freshness TTL or complete broker-readiness
redesign. Existing cached position reads are not authoritative reconciliation.
The alert path does not yet guarantee retries after a failed delivery; already
working orders require reconciliation rather than an assumption that blocking
new submissions cancels them. No automatic Gateway restart or full warm-up loop
was introduced, and no existing equity baseline, halt or journal is reset.

## Goals and boundaries

The product must prevent known ownership/recovery regressions, reject unsafe
deployments before production mutation, preserve fail-closed trading behavior,
and report fresh evidence at the layer that failed. Readiness must distinguish
process liveness, local transport, upstream broker operations, execution/risk
eligibility, per-symbol data and downstream publishing. An expected closed market
or a valid risk halt must not be mistaken for an infrastructure failure.

This specification defines high-level acceptance, not CI job implementation.
The source safeguards above do not implement the proposed pipeline, monitoring,
or production changes. This document does not authorize restarts or deployment,
introduce an auto-remediation loop, promise broker uptime, or change trading
strategy/risk policy. Exact jobs, YAML, mock design, module APIs, commands,
timeouts, alert thresholds and engineering task breakdown belong to later design.

CI must not require production secrets or start a second real Gateway with
production credentials. Verification must not submit/cancel live test orders,
reset session equity or risk halts, or weaken live-data requirements to pass.
Production-changing actions retain explicit operator approval and the existing
deployment safety process.

## Existing coverage versus proposed capability

[Deploy Guardrails](../../../.github/workflows/deploy-guardrails.yml) currently
runs shell syntax, ShellCheck, Compose validation with dummy secrets, and
[`tests/deploy`](../../../tests/deploy/test_ibkr_docker_guardrails.py).
Its path filters cover deployment assets, the bot Dockerfile, deployment skill,
deployment tests and the workflow itself; broker-only changes do not trigger it.
It does not run the trading-bot regression suites. The other current workflow
deploys the dashboard, not trading-bot regression coverage.

The deployment tests protect static configuration/script invariants and check
restart timing across winter/summer and weekend dates. Legacy timer tests chiefly
inspect script text; they do not demonstrate rejection before production mutation.
Relevant behavioral coverage already exists for
[shared-client ownership and quotes](../../../vibe/tests/trading_bot/test_ib_shared_client.py),
[warm-up recovery](../../../vibe/tests/trading_bot/test_warmup_phase.py), and
[portfolio risk](../../../vibe/tests/trading_bot/test_portfolio_risk.py).
Recorded local regression success is not equivalent to an automatically enforced
PR gate. The stages below are proposed requirements, not claims of implemented
end-to-end coverage.

The new focused regressions additionally cover actual client-library cancellation
error semantics and no-close safety in
[resting-stop execution](../../../vibe/tests/trading_bot/test_resting_stop_entry.py),
independent [readiness blockers](../../../vibe/tests/trading_bot/test_health.py),
missing-symbol polling/recovery in
[orchestrator integration](../../../vibe/tests/trading_bot/test_dashboard_orchestrator_integration.py),
and [empty intervals after gaps](../../../vibe/tests/trading_bot/test_data.py).
These local tests do not need production credentials or assert broker availability.
The broad local run also exposed 34 existing dashboard API tests using the removed
`httpx.AsyncClient(app=...)` argument. That test-harness compatibility gap must be
resolved when establishing the full required gate; it is not evidence that these
broker safeguards failed, nor a reason to silently declare the whole suite green.

## High-level assurance pipeline and gates

| Priority / stage | Required capability and gate | Outcome-based acceptance |
|---|---|---|
| 1. PR regression CI | Automatically run relevant shared-client, warm-up, risk, data, readiness, notification and order-lifecycle coverage for trading-bot changes, alongside deployment guardrails. Failed required checks prevent promotion. | Broker-only changes receive coverage. Detect borrower lifecycle errors, overlapping subscription cancellation, empty bars, silent dependency failures and unsafe cancellation acknowledgements before release, without production access. |
| 2. Deployment safety integration gate | Exercise deployment behavior against an active legacy Gateway, an enabled-but-inactive timer, incompatible/foreign stacks and unsafe actions. Reject unsafe state before production mutation; bot-only updates preserve Gateway ownership. | Rejection leaves production workloads unchanged with an actionable reason. A safe bot-only update does not restart/recreate Gateway or create a competing authenticated session. Evidence demonstrates behavior, not merely matching script text. |
| 2. Recovery integration gate | Exercise local API connectivity with unresponsive upstream requests, transport loss, concurrent recovery and restoration. Preserve a single transport owner and fail closed while prerequisites are unavailable. | Simulated upstream failure cannot report trading-ready merely because the socket is connected. Recovery preserves session equity and valid risk halts, avoids duplicate order/subscription effects, and restores eligible operations only after fresh evidence and reconciliation. |
| 2. Trading-day failure and exit gate | Exercise healthy warm-up followed by partial/multi-symbol data loss, failed account reads, delayed fills, PendingCancel, rejected cancellation and unavailable end-of-day exits. Include the real client library's error-to-status behavior. | Missing data cannot fabricate bars or enable stale-data entries. Failures do not stop exit monitoring. Unconfirmed stop cancellation never authorizes a duplicate/unsafe close; unresolved exposure is explicitly reported, not counted as flattened. Existing orders and risk state survive recovery. |
| 2. Alert and evidence gate | Exercise missing webhook configuration, delivery rejection/timeout, repeated failures, restoration and a new failure episode, plus downstream publishing loss. | Operators receive actionable, deduplicated incidents with layer/symbol, time, revision and uncertainty. Failed delivery is observable, with a designed bounded retry/escalation path. Dashboard/publisher success never substitutes for broker confirmation. |
| 3. Approved deployment verification and readiness | Verify the running release, effective daily/Sunday restart configuration and bounded fresh read-only broker operations, rather than relying on old startup markers. Prefer the running bot's shared client; any diagnostic connection is temporary, isolated and order-free. | Results identify which layers passed, failed or remain unobserved, with timestamps and actionable failure categories. Fresh server-time/account/positions/orders/executions evidence is separate from live-data readiness. Diagnostics leave production client ownership, orders and risk state intact. |
| 4. Full-session operational assurance | Observe actual daily/Sunday restart, pre-market readiness, intraday per-symbol data/account/publishing freshness, end-of-day broker reconciliation and cooldown/summary delivery. Distinguish expected outside-market behavior from failure. | Morning success cannot close a full-day incident. Each phase has evidence; end-of-day positions, working orders and protective coverage are broker-confirmed or explicitly unknown. Missing cooldown, stale publishing and failed exits escalate even if containers remain healthy. |

Priorities are staged delivery order, not dates or reliability commitments.
Existing behavioral tests should be wired into CI first; deployment and recovery
integration gates then strengthen what is proven before release. Broker-aware
verification and scheduled assurance extend that proof into approved operation,
without turning CI into a production broker client.

The promotion sequence is therefore **source regressions -> simulated deployment
and partial-failure gates -> approved release -> fresh read-only verification ->
whole-session observation**. A failed stage retains its evidence and blocks the
unsafe next action; it does not automatically restart the Gateway, flatten
positions or reset risk state.

November 12 adds acceptance cases: a pre-open close timeout must not be treated
as cancellation when its order can still fill at the open; cooldown's cached
position report must be reconciled with fresh broker state rather than instructing
operators to clear it by restarting; and intermittent recovery must not generate
unbounded alert noise. The 86 logged system-error sends show why per-episode
deduplication alone is not sufficient operational assurance.

## Evidence and completion criteria

Each gate must produce reviewable, sanitized evidence tied to the tested or
running revision and observation window. Report passed, failed and not-observed
outcomes separately. Distinguish local transport loss, upstream unresponsiveness,
operator-required authentication, session/entitlement conflicts, stale symbol data
and publishing failures; retain unknown causes rather than inventing a diagnosis.

The capability is complete when the stages above can demonstrate their stated
outcomes, failures block unsafe promotion or entries as appropriate, and operators
can identify the next safe action without exposing credentials/account details.
An unresolved broker outage must remain visible and trading must remain safely
gated; neither a green CI result nor a successful disposable probe closes it.
The early Monday re-login, Tuesday/Wednesday upstream failures, `10197` origin,
P&L/subscription symptoms and Wednesday's confirmed open exposure without observed
working protection remain
separate follow-ups until the incident guide records evidence resolving them.

## New-history first-install contract (December 9)

This is a bounded **offline implementation**, separate from the historical
November observations and from the coordinator-owned Azure operational design.
The user accepted a new execution/performance-history boundary after the Oracle
instance could not start (`HTTP500 InternalError`, out of host capacity).
No Oracle history was exported. The user's optional paper cash-reset suggestion
is not evidence that a reset occurred or the selected account is flat:
[IBKR says cash resets do not close positions](https://www.ibkrguides.com/clientportal/accountmanagementforpapertradingaccount.htm#reset).
There is no permission here to inspect secrets/private inputs, start services,
reset cash, cancel/adopt orders, flatten positions, deploy/promote main, change
risk/currency/symbols or arm scheduling. Oracle disks and published Supabase
history remain untouched; local unexported history is not called continuous.

**Later operator report:** the paper-balance reset was submitted and its request
received, but it remains unexecuted and is expected next day. Effective
time/amount/currency and broker completion are not verified. First-session
approval/E0 must wait for the chosen reset to post, then fresh stock-flat,
no-orders/settled reconciliation and normal currency/risk checks. Request
acceptance does not establish completion or promise next-open readiness.

The [supported procedure and exact authorization fields](../../../vibe/trading_bot/README.md#explicit-new-history-first-install)
use the existing controller, root daily policy, binding, storage factories and
lifecycle infrastructure. Normal complete restoration remains the default.
Only identical operator-reviewed root/cloud `first_install` authority may
initialize a virgin configured namespace. It binds a new lineage, namespace,
paper/reporting account, client, policy/release/image and owner generation plus
one eligible operator-session grant. Persistent controller/runtime cloud claims
and local intent/start/commit records make interrupted/repeated attempts
non-reseedable. The six actual store factories, existing fence and existing
portfolio state schema initialize without a fabricated recovery manifest or E0.

Required behavior and acceptance:

| Boundary | Required outcome |
| --- | --- |
| No authority / normal restoration | Empty paths or missing/corrupt recovery cannot choose genesis. Existing restore checks remain in force. |
| Existing/partial namespace and interrupted/replayed attempt | Preserve every prior file, journal, risk baseline and fence; no overwrite, cleanup, silent repair or success-shaped fallback. |
| Broker ownership / start of producers | Fresh complete expected-account positions, all-client orders and execution settlement; actual owning client/connection generation, current exclusive owner and fresh unchanged observations. Nonflat, unknown, foreign, stale, disconnected or changed-generation input blocks before management/entry producers, with no trading/cancellation/adoption. |
| Risk / reporting | FX cash may remain. Native CAD totals and causal software-USD risk/FX, warmup E0, QQQ/AMZN/GOOGL/MSFT/TSLA and current rules/caps remain unchanged. Preserve Supabase identities/rows. Genesis timestamp distinguishes the new period; earlier genuine broker executions are settlement-only journal evidence, never new-period performance replay. |
| Recovery after genesis | Normal seven-database and complete Gateway/log stopped-writer backup includes genuine genesis records. The existing bot-before-Gateway, fresh flat/settled, receipt/claim/deallocation controls remain. Only successful complete backup/deallocation consumes genesis authority; subsequent normal restores retain lineage, E0, fences and the period boundary. |

Source starts from clean default main and actual remote main
`053ce752f1a0ef21d15436724a46e71013ab3ce0`, not the deferred carryover branch.
The portable feature branch is `wenting-luo2993-azure-clean-first-start`.
Initial implementation was pushed at
`754fff77f78a2c4b26acd227078710ef65bc6bd5`; the hardened code checkpoint is
`f861baf196b5f17ded696424abc9b17e8752ba50`. Documentation is a separate
successor, not a claim that either revision is released or commissioned.

### Offline evidence and corrections

The [actual genesis/normal-restore and broker-boundary tests](../../../vibe/tests/trading_bot/test_azure_session.py)
exercise actual store factories, native file authority, a complete seven-database
snapshot/manifest, actual host archive/promotion and a later normal runtime.
Broker SDK responses and Azure/Docker are synthetic; none is a private review.
[Host/controller failures](../../../tests/deploy/test_azure_daily_resume.py),
[period-bound execution provenance](../../../vibe/tests/trading_bot/test_interactive_brokers_api.py)
and the existing stop, ownership, risk/FX and recovery suites remain exercised.

| Exact revision / native run | Recorded result |
| --- | --- |
| `754fff77f78a2c4b26acd227078710ef65bc6bd5` / [48209647294](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48209647294) | Not acceptance: runtime **2 failed, 1325 passed**; host package passed; deployment **452 passed, 4 skipped**. |
| `3b3c815f6410937ccefb1fc8c4149b3843d4921e` / [48210559814](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48210559814) | Not acceptance: runtime **5 failed, 1325 passed**; host package passed; deployment **457 passed, 4 skipped**. |
| `f861baf196b5f17ded696424abc9b17e8752ba50` / [48211727098](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48211727098) | **All three jobs succeeded.** Runtime **1330 passed, no skips** (34 warnings); deployment **457 passed, 4 skipped** (1 warning); host-package selector **4 passed, 10 deselected** (1 warning), plus actual packaged imports and candidate-install refusal. |

The failed runs retained real failures rather than accepting Windows skips.
Fixtures were corrected to run the normal retained SQLite inventory before
snapshot, include the required bot-log root and retain a complete owner binding;
a mistakenly edited neighboring risk-binding fixture was restored. Extending
the test through actual host promotion also identified a real SQLite boundary:
backup copied WAL mode, so read-only verification could create WAL/SHM files
outside the authenticated set. Only the backup copy is now sealed in standalone
DELETE journal mode **before** hashing/publication. No source journal is reset,
and no namespace/readback guard is weakened. The existing stopped-writer test
now checks read-only restore, original committed rows and byte-identical
verification with no sidecars.

Commands used from this isolated checkout:

```powershell
git ls-remote origin refs/heads/main
python -B -m pytest vibe\tests\trading_bot\test_azure_session.py vibe\tests\trading_bot\test_interactive_brokers_api.py tests\deploy\test_azure_daily_resume.py tests\deploy\test_azure_guarded_stop.py -q -p no:cacheprovider --disable-warnings -r f
gh workflow run deploy-guardrails.yml --ref wenting-luo2993-azure-clean-first-start
gh run view 48211727098 --json headSha,status,conclusion,jobs
```

The final local Windows selector returned **190 passed, 179 skipped** (175
warnings); those native-filesystem skips are not first-install acceptance.
The broader local deployment collection was blocked by missing
`azure.functions`; native deployment CI supplies that environment. A WSL
stdlib-only invocation (`wsl --cd (Get-Location).Path --exec python3 -`) also
exercised the actual snapshot helper against a WAL source: source bytes and
retained rows/schema were unchanged, the backup passed read-only integrity and
created no sidecars. It is narrow supporting evidence, not the full runtime
suite. Native CI builds the actual image but never starts it; the host candidate
package remains explicitly noninstallable. The final build-only image digest is
`sha256:9aa7ca3b3c486a7fcd7c5513fe75836f3412adb0cd3c53012046b8c472ca3f9f`;
this is not a released/commissioned image. Taskboard validation and generation
pass with **5 projects, 52 tasks, 18 documents**, and `git diff --check` passes.

```taskboard-task
{"id":"reliability-azure-clean-genesis","title":"Implement authorized Azure new-history genesis and offline acceptance","project":"live-reliability","status":"done","milestone":"Azure first-install safety","note":"Code f861baf on the isolated default-main feature branch passed exact-head native run 48211727098: runtime 1330/no skips, deployment 457/4 skips, actual packaged imports and build-only image. Separate README/reliability documentation preserves failed-run evidence and pending-reset/commissioning gates. No release, live start, reset completion or session observation is claimed.","acceptance":"Verified pushed code and separate documentation checkpoints; exact-head native host/deployment/runtime gates pass, covering virgin initialization, refusal/replay/interruption, fresh owning-broker flat/settled checks, provenance and subsequent complete normal recovery without weakening existing controls.","reviewed":"2026-12-09","depends_on":[],"refs":["reliability-spec"]}
```

**Remaining commissioning gates:** ordinary review and reviewed-main release;
separately approved actual root-helper/package/UID/mount/image and independent
alert/managed-identity checks; genuine private configuration, verified posting
of the chosen paper reset, and fresh
expected-account/client/exclusive-owner flat-and-settled verification under the
intended generation; CAD observed-total freshness and full mixed-currency replay;
classified new Gateway settings and complete restore/backup/stop evidence;
separately approved destination start and three complete eligible observed
sessions, then explicit unattended arming. New history replaces Oracle recovery,
not any of those gates. No live private review is available or claimed, no image
has been started, and this work establishes no new Azure session observation.

## Explicit legacy053 host-helper migration

**December 12 offline implementation; not release or host commissioning.**
This work starts from freshly verified remote/main
`d0b750f55439bcb1f914a847af3c31d194200ac6`, containing the accepted new-history
genesis implementation. It does not reopen that source audit or change the
parent's cloud/controller/identity/private commissioning design.
The branch is `wenting-luo2993-azure-host-migration`.
The verified code checkpoint is
`7f3051319cde635158b8e0cfc04dc442bb24f74b`; operator/evidence documentation
is a separate successor commit, not a released or installed revision.

The concrete defect is an unsupported handover, not failed runtime startup:
the initial installer refuses any existing release/wrapper/sudoers with
`Existing helper installation requires separately reviewed migration`.
The installed source identified in the handoff is
`053ce752f1a0ef21d15436724a46e71013ab3ce0`; removing its controls to imitate
a fresh install would bypass preservation and review, so it is not a procedure.
Initial mode retains that refusal. Explicit migration accepts only this known
legacy source, a newly reviewed main bundle and an independently approved
original dependency-lock pin.

The already-known original lock SHA256 is
`6d52719837c072e27d1bb4b90e36a2343ad0c538b1d39ac91d74d17f04ce1dae`
from the coordinator's approved December 8 native host-install evidence. It
is not a missing secret/user input, and is not interchangeable with the recorded
source-map/manifest/bundle-file-map hashes. This session did not inspect the
root-private original artifact or refresh live host state.

### Contract and supported operator procedure

The [deployment README](../../../deploy/ibkr-docker/README.md#explicit-uncommissioned-legacy053-helper-migration)
owns the exact future command and failure procedure. Both daily policy and boot
binding must be absent, including aliases; UID1000, actual clean reviewed
`main==origin/main`, original root-owned/restricted installation and exact
legacy source/package/control verification are mandatory. The old venv is
compared with a fresh trusted offline reconstruction, never executed to establish
its own trust. Unknown, changed, writable, foreign-owner, partial or aliased
installations refuse. A different native Python/ensurepip baseline requires
separate review rather than silently accepting changed installed packages.

A durable root transaction binds old/new identities, bundle, independently
pinned old lock and verified old/new tree digests. Construction and isolated
imports happen before a `ready` checkpoint; only then can one atomic replacement
select the new fixed wrapper. Sudoers is validated but never rewritten.
The old immutable release, original install evidence, private configuration,
data disks, history and Supabase remain untouched. Import/pip verification
never invokes the no-argument wrapper, cloud API, Docker, broker or service.

The same approved command may reconcile a complete unchanged `ready` stage
before/after wrapper replacement, or verify a `committed` stage. A partial build,
`preparing` intent, transaction `.new`, unrecorded temporary, changed target or
changed inputs must remain preserved and refused. There is no force, deletion,
control-renaming workaround, automatic rollback or commissioned-host hot-upgrade
mode. A preparation interruption requires an explicitly reviewed disposition;
a handover interruption can use the bounded recorded retry. These are distinct
outcomes, not a blanket claim that any failure can be retried.

### Offline migration evidence

The focused [host package tests](../../../tests/deploy/test_azure_host_package.py)
read the actual Git053 preparer and installer, create their genuine 18-source
installation in disposable native root-owned paths, advance a separate clean
fixture checkout to the target and prepare the actual 19-source native bundle.
The original host-only dependency closure is prepared separately from the
current Functions artifact's wheelhouse. Actual venv creation, offline
hash-locked pip installation/check, imports,
filesystem metadata, source bytecode, `visudo`, durable files and atomic wrapper
replacement are exercised. Host account lookup is synthetic; no production
account is created. Native wheels are the workflow's real downloaded packages,
not the private December 8 wheelhouse; **the production legacy lock/environment
is not thereby accepted**.

Coverage includes initial-mode refusal; source, bytecode, package, wheel, pin,
launcher, wrapper, sudoers, ownership/write bits, alias, missing component,
UID, policy/binding, dirty/mismatched main, candidate and unknown-target
refusals; actual hash-consistent foreign-source and incomplete-dependency
preparation failures; partial stages; interruptions on either side of atomic
handover; exact retry and refusal after target/bundle/intent tampering.
Old release and synthetic private-state preservation are checked.
Both short native install paths and long paths that trigger pip's shell
shebang shim are exercised. Injected failures must reach their expected durable
`preparing`/`ready` record and actual target directory: an unrelated earlier
preflight refusal cannot count as testing a handover/preparation failure.

| Exact revision / native run | Recorded result |
| --- | --- |
| WIP `5d5355b74e97f00b2657d7518cc6c4545b19bfe0` / [49000199542](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49000199542) | Not acceptance: host **6 failed, 37 passed**; deployment **457 passed, 31 skipped**; runtime **1330 passed, no skips**. |
| `2bec46143eac250a1fbf3e83fbbdff8715d7ead7` / [49000663579](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49000663579) | Not acceptance: host **5 failed, 42 passed**; deployment **457 passed, 35 skipped**; runtime job succeeded. |
| `d54e3f6cba2ef30ca56fdbd87eb3c1c9869672c4` / [49000880577](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49000880577) | Original host-only dependency closure added; still not acceptance: host **5 failed, 42 passed**; deployment **457 passed, 35 skipped**; runtime **1330 passed, no skips**. |
| `7f3051319cde635158b8e0cfc04dc442bb24f74b` / [49001341864](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49001341864) | **All three jobs succeeded.** Native host **49 passed, no skips** (1 warning); deployment **457 passed, 37 skipped** (1 warning); runtime **1330 passed, no skips** (34 warnings). Actual packaged imports and candidate-install refusal passed. |

The first native failure reproduced a real verifier error: marshaling an inline
temporary compiled object uses different reference flags from the compiler's
held code object. Keeping the compiled object before serialization fixes the
comparison without unmarshaling or executing old bytecode; a real-compiler
regression checks valid and altered code. Later native runs exposed pip's
path-length-dependent console-script shebangs. The trusted reconstruction now
matches the old path length before comparing normalized path bytes; no package
file, generated script or bytecode comparison was disabled. The final short/
long installation-to-handover cases passed.

The deployment job uses Python3.11/non-root: its **37 explicit skips** are
32 native migration cases, the Python3.12 bytecode case and four Functions
native-package cases. The native host job separately runs all 49 host tests
without skips and the Functions package selector (**4 passed, 10 deselected**).
The actual runtime image was built but never started:
`sha256:1db05f727f327f6d9d4dc674c747edcab5f699bc9b66d577fdec792c1facfda6`.
Neither that build nor the deliberately noninstallable CI candidate is an
approved production artifact.

The initial local Windows selector returned **15 passed, 28 skipped**.
The final expanded selector returned **16 passed, 33 skipped**. Those skips
include all native migration cases and are not acceptance. WSL
Ubuntu24.04/Python3.12.3 was present but lacked `pytest` and `ensurepip`; creating
an isolated validation venv therefore failed. No system package or production
host was changed; the existing `deploy-guardrails` workflow/manual dispatch
provides native validation instead of a new probe infrastructure.
The failed temporary WSL venv was removed. Taskboard validation and generation
pass with **5 projects, 53 tasks, 18 documents**; `git diff --check` passes.

Commands used from this isolated checkout:

```powershell
python -B -m pytest tests\deploy\test_azure_host_package.py -q -p no:cacheprovider --disable-warnings
gh workflow run deploy-guardrails.yml --ref wenting-luo2993-azure-host-migration
gh run view 49001341864 --json headSha,status,conclusion,jobs
python tools\taskboard\build.py --check
python tools\taskboard\build.py
```

```taskboard-task
{"id":"reliability-azure-host-migration","title":"Implement explicit uncommissioned legacy053 helper migration","project":"live-reliability","status":"done","milestone":"Azure host preparation","note":"Code 7f3051319cde635158b8e0cfc04dc442bb24f74b pushed/remote-verified from main d0b750f. Exact native run 49001341864: host49/no skips, deployment457/37 explicit native skips, runtime1330/no skips; all jobs succeeded. Separate README/reliability documentation preserves earlier failures, actual scope and bounded recovery. Initial refusal remains; old immutable release/private state preserved. No actual installation, release, broker evidence or commissioning is claimed.","acceptance":"Pushed code and separate operator/reliability documentation checkpoints; exact-head native historical053 installer-to-new-artifact tests pass, including source/package/control mismatches, actual preparation failure, partial/interrupted handover, preserved state and bounded same-target retry, with initial refusal and native runtime gates retained.","reviewed":"2026-12-12","depends_on":[],"refs":["reliability-spec"]}
```

**Remaining real acceptance:** ordinary review/release to main, then separate
specific native installation/migration approval; verify the retained original
artifact against its existing pin and actual interpreter/ensurepip environment;
perform the root handover and reconcile its exact transaction without invoking
resume as a check. Only afterward may separately approved private policies,
mount/UID/image/MI/independent alerts, CAD freshness/full mixed-currency replay,
fresh owning-broker flat/settled/E0/FX evidence, classified Gateway state,
complete backup/restore/stop, destination start, three sessions and explicit
arming be commissioned. Cash-reset posting is not broker/risk evidence.
Oracle import/carryover stays deferred; original disk/history and published
Supabase rows remain preserved. No VM or production state was read or changed
by this offline task.

## Docker29 first-run Gateway identity blocker

**December 14, 2026: source compatibility fix, not operational acceptance.**
The coordinator reported that released main
`9dfeeeafce080f3f417bc5f1f9c02d09c6400dde` passed the supported cache action's
preflight and exact Gateway pull, then failed `cached Gateway image ID differs`.
The reported Docker29.1.3/API1.52 overlayfs/containerd snapshotter represented
the image `Id` and OCI `Descriptor.digest` as pinned index
`1e2236804ac949b789197c225a048c0c891c9958f948c87166226e5b647ff581`;
it reported linux/amd64, five rootfs diff IDs and the exact pinned RepoDigest.
The source incorrectly compared this store ID to platform **config**
`87f33ec21d08fa5352079b91f44e584b0acda1e1d58300d1a448e26c10edd2af`.
The independently reviewed amd64 **manifest** is
`fc7aac782c1ee4b17c9ace1798f5e0caf38aac99f69eb72712a49059bd69df7a`.
No VM, cloud resource, credential/private-account file or broker session was
accessed by this source session. Public immutable registry metadata confirms
the index/manifest/config relationship; it does not prove a host's local cache.

The fix uses one bounded, offline local-export content verifier across cache,
commissioning, resume and stop. Index-backed stores must prove the original
index and selected platform manifest blobs, config and compressed layer hashes;
classic stores retain their exact config-ID checks and prove exported config
and ordered layer contents. Both paths verify actual uncompressed diff IDs,
inspect rootfs and before/after image identity. A plain index match plus reported
architecture is insufficient. Created stopped commissioning containers must
match the verified store ID (or the probe's independently pinned bot ID) before
any start. Abort records retain that actual ID, while persisted commissioning,
policy and recovery evidence still use the canonical config digest. Azure
Compose explicitly selects linux/amd64. No daemon setting or immutable digest
check is bypassed.

The [canonical runbook](../../../deploy/ibkr-docker/README.md#first-run-azure-commissioning)
also distinguishes the actual installed9d20-source helper from79619-source
history. Its exact migration requires independently supplied old tree/lock,
historical Git sources/manifest, native dependency/bytecode verification and
original daily/abort controls, with absent commissioning/daily/boot controls.
Both wrapper handovers are transaction-bound; an interrupted complete target
can resume without invoking either wrapper or changing the daily sudo grant.
Unknown/partial controls fail closed and old releases/failures remain.

Focused synthetic save/inspect regressions cover classic and observed Docker29
representations, wrong platform/index/manifest/config/layers, changing content,
created Gateway/probe mismatches and config-versus-store stop identity. Native
filesystem fixtures exercise historical installation, exact9d refusal cases
and interrupted two-wrapper handover. These are **not actual Docker29 engine
integration or host commissioning**. Normal exact-head PR CI and coordinator
review are required before merge; separately approved actual helper/image/cache
and first-run commissioning remain operational work. Existing virgin-history,
read-only API, independent watchdog, original deadline, abort and stop safeguards
are retained. Future changed-config requalification and financial policy are
outside this fix.

**Retained candidate evidence:** implementation head
`ec22f2d6a2925e82d02c51b274f96e01d9399c5b` was tested locally in
Ubuntu24.04/Python3.12.3: lifecycle/image selector **190 passed** (one warning),
and all native historical-helper tests **95 passed** (one warning). The latter
used a disposable exact-commit Git-bundle checkout: the first invocation from
the Windows worktree failed because Linux Git cannot resolve its Windows `D:`
worktree-metadata pointer, before it could exercise migration. Windows broad
deployment coverage was **398 passed, 294 native skips, 6 deselected**; those
skips are not acceptance.

The first normal PR CI run is preserved, not accepted:

| Candidate / normal PR run | Actual result |
| --- | --- |
| `ec22f2d6a2925e82d02c51b274f96e01d9399c5b` / [49408423719](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49408423719) | Native helper **95 passed**, commissioning **84 passed**, runtime **1497 passed**; general guardrails **1 failed, 559 passed, 132 skipped, 6 deselected**. |

The sole CI failure was the historical-inventory test trying to read9d from
the general job's shallow checkout. It is now explicitly assigned to the
existing native/full-history test scope, where it actually passed; no production
verification is skipped or replaced. Shell syntax, ShellCheck and Compose
configuration passed in that failed overall run. Its actual runtime image
`sha256:f304a6417369395f71c590ee68ce1fcdec81fc3a11ec0e7247da0171ad6026fb`
was built, never started. Final exact-head normal CI and coordinator review
remain separate requirements; the PR records their actual results. No source
test or successful job implies actual host installation/cache/commissioning.

```taskboard-task
{"id":"reliability-docker29-image-identity","title":"Review Docker29 selected-platform image compatibility fix","project":"live-reliability","status":"review","milestone":"Azure first-run commissioning","note":"Fresh base is exact main9dfeeeafce080f3f417bc5f1f9c02d09c6400dde/tree f9e4aa69f5019e4d75a7c57830729781200f63b0. Shared content verification and exact9d20-source migration are source candidates; normal exact-head PR CI and coordinator review/merge remain. Synthetic transport is not Docker29 integration or host acceptance.","acceptance":"One ordinary PR with full exact head/base, changed paths and successful normal CI; coordinator review and normal merge, with no operational or digest-check bypass.","reviewed":"2026-12-14","depends_on":[],"refs":["reliability-spec"]}
```

```taskboard-task
{"id":"reliability-docker29-host-acceptance","title":"Verify released helper and actual Docker29 first-run cache before commissioning","project":"live-reliability","status":"waiting","milestone":"Azure first-run commissioning","note":"Coordinator owns all actual host/cloud work. Supplied history says exact9d helper installed, original controls/private metadata preserved, no containers or first-run authority/evidence. Source changes and CI cannot satisfy actual migration, image/cache readback or two cold-login acceptance; no source-session operational access is authorized.","acceptance":"After reviewed-main release and specific operational approval, preserve independent9d tree/lock/history, complete supported exact migration and matching bot image, verify actual supported cache-only content readback, then separately satisfy the canonical first-run commissioning gates without inferred authority.","reviewed":"2026-12-14","depends_on":["reliability-docker29-image-identity"],"refs":["reliability-spec"]}
```
