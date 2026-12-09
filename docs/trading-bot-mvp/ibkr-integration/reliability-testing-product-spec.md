<!-- taskboard
{"id":"reliability-spec","title":"Reliability and CI/CD acceptance gates","projects":["live-reliability","deployment-cicd"],"status":"current","kind":"plan","reviewed":"2026-12-08"}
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

## First-owner Azure carryover attribution boundary

**December 8, 2026, offline code-contract finding at released base
`053ce752f1a0ef21d15436724a46e71013ab3ce0`.** This addendum is not an
operational status refresh of the historical observations above. It changes no
deployment, cutover, endpoint or project-stage record. The selected behavior
remains the same bot automatically closing only its proven prior-session stock
carryovers and coordinating associated orders at regular market open, within
the unchanged configured five-symbol scope. It does not require the user to
liquidate positions manually.

The initial evidence checkpoint `10b34dfbbf3bfbdb5ecef84ef1fa32c94abf8968`
found the first-owner startup integration blocked by an unsupported attribution
boundary, not by a need for a new bot:

- `IBExecutionStore` retains UUID/orderRef and permanent-ID order lifetimes.
  Migration archives unlinked old submissions as `legacy-submission:*`.
  Neither its schema nor `durable_fingerprint()` attests an authoritative
  starting stock inventory or complete execution coverage through downtime.
- `InteractiveBrokersAPI.reconcile_executions(strict=True)` rejects missing
  responses/disconnections, but a completed `reqExecutionsAsync()` response is
  not an attestation of the entire offline interval. The supported response has
  no coverage boundary. Fresh shutdown observations retain current account net
  quantities, working-order count and unresolved commissions, not position
  origin. Recovery-set checksums establish retained bytes, not missing trades.
- A journaled bot buy of ten shares plus a current ten-share broker position
  fits two histories: the original bot carryover, or an earlier unrecorded bot
  sale followed by an unrelated ten-share acquisition outside the returned
  history. A still-working bot protective stop can exist in either history.
  Symbol membership, equal net quantities, a valid order identity and a verified
  journal hash therefore cannot resolve the current position's ownership.

The synthetic integration regression
`test_cold_owner_cannot_infer_position_origin_from_matching_journal_net` in
`vibe/tests/trading_bot/test_azure_session.py` exercises real execution ingestion,
order restoration and the orchestrator initialization boundary, with a journaled,
broker-only or unreconciled partially filled stop. The two hypothetical histories
produce identical fresh observations/journal hashes despite different bot-owned
remainders. The regression requires explicit refusal before lifecycle producers,
no SDK placement/cancellation, blocked entries, preserved E0 bytes/object and
unchanged nonflat shutdown refusal. It does not demonstrate a successful
carryover exit; there is no newly authorized management path.

**Minimum next boundary decision:** supply either an authoritative account- and
stock-contract-scoped opening inventory with explicit ownership plus complete
subsequent execution coverage through fresh reconciliation, or independently
confirmed exact current position and associated-order attribution at exclusive
cutover. The latter must bind actual quantities/contracts/order lifetimes to the
account and current broker generation; a symbol list, stale assertion or naked
quantity match is insufficient. Neither option has been supplied or implemented.
Do not fabricate an adoption/grant/admission state or obtain private inputs as
part of this offline work.

After an explicitly approved boundary is representable, a bounded first-owner
exit-only integration still needs implementation and synthetic close/settlement,
partial-fill, reconnect and retry acceptance before release. It must preserve
protection on uncertainty, exclude same-day recovery positions, retain original
E0/decision-time FX/risk/account semantics and keep existing cold entry admission,
flat-and-settled stop/backup/deallocation and full-session validation gates.
Actual source-history and broker acceptance remain separate from local tests.

### Private-confirmation implementation and real review procedure

The user selected exact private cutover confirmation after the preceding
counterexample. This approves the approach, not any unseen position/order
attribution or real order action. Feature work implements a finite
process/owner/session/broker-generation-bound review in the existing container
tmpfs, a root-owned read-only confirmation, durable confirmation consumption
and an entry-fenced controller reusing existing protective cancellation and
market-close execution. No new service, IAM role, secret or recovery-tree
approval file is introduced. The application writes facts, never approval.

**Portable checkpoints:** initial counterexample/evidence
`10b34dfbbf3bfbdb5ecef84ef1fa32c94abf8968`; explicitly incomplete WIP
`251e1fa6e7166bd1b3da8abce863902ab5244594` (14 new synthetic tests and 32
selected baseline tests passed at that checkpoint). The completed implementation
head is `297dbe720367c3f96a87cf6dab774a19608d9ee4`, on the same
`wenting-luo2993-azure-carryover-recovery` branch. Subsequent documentation-only
descendants preserve that code revision and its CI attribution. None of these
checkpoints is an installed release. The released source base for this work remains
`053ce752f1a0ef21d15436724a46e71013ab3ce0`; operational status/registry records
are managed separately.

**Supported scope and execution contract**

- Only first-owner PAPER recovery, eligible full-day sessions, the unchanged
  QQQ/AMZN/GOOGL/MSFT/TSLA USD stock contracts and whole-share quantities.
  Durable executions are reconciled and their projections restored strictly
  before requesting management permission. The exact current inventory is a
  new trusted starting boundary, not a claim that missing historical fills were
  reconstructed or that matching journal nets prove ownership.
- Selected existing orders must have supported durable prior-session `sl:`
  orderRef/permanent-ID lifetimes, actual expected account/client, side and
  quantities, and roles `entry`, `exit`, `eod` or `protective_stop`. Broker-only,
  archived/unlinked or role-less legacy lifetimes cannot be adopted by this
  confirmation. Unknown ownership, mixed ownership in a selected symbol,
  multiple reducing orders, over-sized/wrong-side protection or unreconciled
  partial quantities block. Actual private inputs have not established whether
  these prerequisites pass.
- Every inventory row is explicitly classified as bot-owned or unrelated;
  omissions and overlaps block. Unrelated holdings/orders and FX cash are not
  liquidation targets. Their unexpected change still blocks automation.
- At regular open, cancel only the specifically confirmed original
  entry/exit/EOD order lifetimes and await terminal acknowledgements. Restore
  only confirmed protective contexts, then use the existing executor's bounded
  protective cancellation and market close. Original order-only cleanup is
  supported without sending a stock order. There is no blanket cancellation.
- A new close is persistent/monitored, never cancel-and-resubmitted on timeout
  or partial fill. Pending cancellation cannot lead to a market close.
  A late permanent-ID acknowledgement cannot cause another send. A reconciled
  terminal partial close can receive one exact residual protective stop at its
  original price; it does not authorize a second market close. Ambiguous
  transmission blocks both retries and speculative reprotection that could
  reverse exposure.
- Fresh expected-account/all-client broker observations, exact position deltas,
  execution history and order lifetimes are rechecked before action. The private
  file is reread immediately before SDK mutation. Socket loss **or** upstream
  connectivity events permanently revoke proof, including a loss/restoration
  pair without a socket-generation change. Owner/grant/session/account/currency
  changes, stale generations, proof loss and wall/monotonic expiry block.
- E0, decision-time FX, risk limits, history/trade identities and session clocks
  are not rebased/reset. Same-process warmup is exit-management-only and does
  not run the old generic carryover helper. A normally adopted same-day session
  cannot enter this first-owner path. The whole carryover day stays entry-fenced,
  even after successful closure; it is not a full validation session.
- Shared stop/backup/deallocation still requires **the entire account** to be
  flat and settled, including commissions and unrelated holdings/orders.
  Completing just the confirmed bot inventory does not relax that invariant.

**Minimal real private-review procedure (not operational authorization)**

1. Follow the deployment/operations skill and existing approval gates before
   any real boot or root/container operation. Verify exclusive source ownership,
   unchanged scope, adopted durable history and the actual expected account.
   No such operation was performed here. Use only a normally authorized boot
   in the existing window (one hour to fifteen minutes before regular open).
2. With inherited state, initialization writes private facts to the existing
   container tmpfs at `/tmp/carryover-review.json` and logs that it is waiting.
   It starts no legacy restored-order monitor or expiry cancellation.
   Review lasts at most ten minutes and never beyond regular open; it does not
   shift warmup, ORB or session clocks. The facts contain actual account and
   contracts/quantities, full working-order terms/permanent IDs/orderRefs,
   current identity/grant/client/currency, connection generation, journal hash,
   random process nonce, creation and expiry.
3. An authorized human privately reads those facts from that exact running
   container and independently verifies real bot ownership/prior-session origin
   and associated order lifetimes against trusted private records. Verify **all**
   remaining rows are unrelated. Neither five-symbol membership nor an equal
   journal net is sufficient. If anything is unknown, do not confirm or guess.
4. Privately construct a JSON object with exactly these fields. This is a real
   operator decision, not an auto-generated approval or a synthetic test fixture:

   | Field | Required value |
   | --- | --- |
   | `schema` | integer `1` |
   | `identity_sha`, `grant_id`, `account_id` | exact values from the reviewed facts |
   | `intent` | string `confirm` |
   | `review_sha` | `daily_lifecycle.digest()` of the complete reviewed JSON object (SHA-256 of sorted-key compact JSON, `allow_nan=False`) |
   | `prior_session` | actual independently confirmed prior session, ISO date before this session |
   | `bot_positions` | unique integer conIds of the exact wholly bot-owned stock positions |
   | `bot_orders` | unique string permanent IDs of the exact associated bot orders |
   | `unrelated_positions`, `unrelated_orders` | corresponding unique conIds/string permanent IDs of every other reviewed row |

   At least one bot position/order is required. Each current row must appear
   exactly once in its bot/unrelated partition. The review hash binds the
   explicit side/quantities/contracts/order terms and runtime nonce; approval
   cannot alter them by supplying a different quantity or extending an expiry.
5. Using the site's **already approved** root/container access, privately stage
   the complete reviewed JSON on the same existing tmpfs, root-owned UID 0,
   readable by the bot's GID 1000, mode `0440`. Atomically rename the completed
   regular single-link file to `/tmp/carryover-confirmation.json`. Do not stream
   a partial JSON document into the final pathname, use aliases/hard links,
   give the app write permission, copy an old proof, or publish it in Git/chat,
   logs or durable recovery roots. Root publication is required; the bot UID
   cannot create a valid approval for itself. No additional credential, IAM
   assignment, host bind mount or listening endpoint is needed.
6. The same process freshly verifies owner/broker/journal and exact inventory
   again, durably consumes only review/confirmation hashes into the exit-only
   daily fence, and waits for regular open before order actions. A
   reconciled close plus zero unresolved commissions is the bot-scope completion
   observation; separately inspect the retained actual fills/journals and
   original E0/FX evidence privately. A live/partial close, pending cancellation
   or alert is **not** settlement or a successful validation day.
7. Proof expires at regular open plus ten minutes (also bounded monotonically)
   and cannot cross process/owner/broker/connectivity changes. There is no
   intraday re-confirmation service or late entry catchup. An interrupted or
   blocked attempt requires private reconciliation and a new independently
   authorized normal boot/fresh nonce/review; original recovery checksum,
   owner/identity and boot-window checks still apply and may themselves block.
   A stale tmpfs confirmation must be removed by the trusted operator before
   that new process can request review. Do **not** reset a fence/journal,
   replace E0, edit an adopted recovery manifest or relax shutdown to make
   restart work. This is re-confirmation, not a requirement for manual liquidation.

**Failure/acceptance limits:** protection that was still working before a refused
action remains untouched. If protection was legitimately cancelled and the
subsequent close transmission becomes ambiguous, or authority disappears in
that gap, protection may be uncertain/unavailable. Existing executor alerts plus
the carryover blocked alert explicitly surface this; no duplicate close,
speculative replacement order or success-shaped fallback is sent. Retain the
venue orders, durable evidence and fenced process for urgent private
reconciliation. Expiry/reconnect does not magically resolve residual exposure.

**Historical final local evidence:** **420 passed, 93 skipped, 236 warnings**, no failures,
for the combined offline runtime/daily-lifecycle/broker/executor/resting-stop
groups on Windows. The 93 existing native-POSIX cases were skipped, not passed
locally. Native CI acceptance was still pending at that local checkpoint; the
subsequent verified acceptance below closes that offline/native gate, not the
separate actual mounted-runtime controls.
The synthetic tests exercise actual broker/exchange/executor and orchestrator
boundaries, including close/settlement, entries fenced, proof/identity/snapshot
refusals, original working-order cleanup, unrelated holdings/orders, pending
cancels, partial/zero fills, terminal reprotection, late acknowledgement,
ambiguous sends, stop-fill/cancel race, upstream/socket loss, same-session
warmup/E0 preservation, restart/replay refusal and unchanged global stop.
Actual final command:

```powershell
python -B -m pytest -q -p no:cacheprovider vibe\tests\trading_bot\test_azure_session.py vibe\tests\trading_bot\test_daily_lifecycle.py vibe\tests\trading_bot\test_interactive_brokers_api.py vibe\tests\trading_bot\test_execution.py vibe\tests\trading_bot\test_resting_stop_entry.py --tb=short
python -B tools\taskboard\build.py --check
python -B tools\taskboard\build.py
```

**Verified native CI acceptance, completed 2026-12-09T00:49:41Z:**
[Deploy Guardrails workflow_dispatch run 48198955436](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/48198955436)
completed **success** on exact implementation head
`297dbe720367c3f96a87cf6dab774a19608d9ee4`.

| Job | Verified result and scope |
| --- | --- |
| `azure-runtime` | **1346 passed, no skips, 34 warnings**; all five locally selected runtime/daily-lifecycle/broker/executor/resting-stop files included. Actual image built, never started. |
| `guardrails` | **438 passed, 4 skipped, 1 warning**; all four skips explicitly delegate Linux/Python 3.12 package controls to native packaging, not an unaccepted test gap. |
| `azure-host-package` | **Success**, including **4 passed, 10 deselected, 1 warning** under Python 3.12; actual locked imports and candidate-install refusal verified. |

The coordinating session inspected final run metadata, every step, the actual
workflow at that head and real logs. This documentation checkpoint independently
rechecked the completed-success/head/completion metadata; it did not rerun
tests, rebuild/start an image or change code. **Native CI acceptance is no
longer pending.** Keep this run attributed to `297dbe720367c3f96a87cf6dab774a19608d9ee4`,
not to a later docs-only head.

The initial counterexample remains in history and still refuses journal-only
inference without real private proof. Its initialization expectations now allow
strict non-trading history replay before refusal; no SDK action is thereby
authorized. No actual private inputs/attribution/confirmation, source transfer,
broker/cloud operation, container start, PR, merge, release or commissioning
occurred. This is a completed bounded local implementation, **not operational
acceptance or release readiness**. Real source/history and supported old `sl:`
lifetimes/roles, operator-private review/approval, actual mounted controls,
reviewed-main release and operational commissioning remain unaccepted under
separate authorizations. Native CI does not certify unseen private attribution,
real mounted controls or actual market-open/settlement/stop behavior. The
initial carryover day remains exit-only, not a full validation session.

```taskboard-task
{"id":"reliability-azure-carryover-attribution-boundary","title":"Accept the private cutover boundary against real supported history and mounted controls","project":"live-reliability","status":"waiting","milestone":"Safe exit recovery","note":"Initial 10b34df and Windows 420-pass/93-skip evidence retained. Native acceptance is verified on exact code 297dbe720367c3f96a87cf6dab774a19608d9ee4 by successful run 48198955436, completed 2026-12-09T00:49:41Z: azure-runtime 1346 passed/no skips, guardrails 438 passed/4 explicitly delegated package skips, azure-host-package success including 4 passed under Python3.12 plus locked imports/candidate-install refusal. Image built, never started. Real source/private review, supported old sl: lifetimes/roles, actual mounted controls, reviewed-main release and operational commissioning remain unaccepted; initial carryover day remains exit-only, not full validation.","acceptance":"Under separate authorization, establish real supported durable source/history and exact operator-private account/contract/quantity/order attribution; verify actual mounted UID/file controls, reviewed-main release, first-owner market-open close/settlement and unchanged global stop/backup gates. Native CI is accepted, not pending or a substitute for these real gates. Preserve E0/FX, unrelated holdings and whole-day entry fencing; do not count the initial exit-only carryover day as full validation.","reviewed":"2026-12-08","depends_on":[],"refs":["reliability-spec"]}
```
