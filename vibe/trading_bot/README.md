# Trading Bot - Complete Implementation

Live trading bot infrastructure with real-time data streaming, execution management, orchestration, notifications, and cloud sync.

Azure first-run commissioning uses the separate `core.commission_probe` process,
not the trading CLI or a dry-run strategy. The installed root supervisor starts
only a pinned read-only paper Gateway and that bounded account/configuration
probe. Two cold logins from empty settings can produce a candidate **version 2
stateless recovery** record; generated Gateway files remain private and excluded,
not certified non-secret. This does not initialize stores, sample session E0,
grant entry admission or arm trading. See the supported procedure and stop path
in [the deployment runbook](../../deploy/ibkr-docker/README.md#first-run-azure-commissioning).

## Configurable PAPER capital and funding

Startup `BROKER__CAPITAL_POLICY_V2_ENABLED` defaults to `false`.
`BROKER__CAPITAL_PROFILE=account_total|usd_equity|cad_equity`,
`BROKER__CAPITAL_FRACTION` (0 < fraction <= 1) and independent
`BROKER__FUNDING_POLICY=broker_available_funds|settled_usd_cash` require an
enabled gate for any nondefault selection. Currency profiles select observed
currency **equity**, not cash, and preserve a durable USD allocation through
owned fills/corrections/fees and restart; whole-account loss/ownership controls
remain. Missing capabilities refuse without total/zero fallback.

`settled_usd_cash` explicitly rejects existing uncapped market/stop-market
entries: no finite maximum debit means no defensible no-borrowing guarantee.
No automatic FX execution is implemented. Full settings/runtime proof binding
remains; later-session changes need the separate stopped-history root review,
fresh target cold-login proof and independent adoption, not a hot flag flip.
The owning commissioning probe writes bounded mode-0600 private raw captures;
`core.account_capture` provides offline metadata-only capabilities and replay.
See the [complete design and qualification boundaries](../../docs/trading-bot-mvp/ibkr-integration/capital-and-funding-policy-design.md).

## Overview

The trading bot is organized in phases from foundation to deployment:

### Phase 0: Shared Components
- Core models (Trade, Order, Position, Signal)
- Data models and validation
- Risk management (position sizing, stop loss)
- Strategies (ORB, indicators, signal generation)
- Validation rules (trend alignment, volume confirmation)

### Phase 1: Foundation Infrastructure
- **Configuration System**: Pydantic-based settings with environment variable support
- **Logging Infrastructure**: Structured JSON logging with rotation and database storage
- **Trade Storage**: SQLite database for persistent trade data
- **Metrics Store**: Time-series metrics tracking for performance monitoring
- **Log Store**: Service log storage with automatic retention cleanup
- **Graceful Shutdown**: Signal handling with ordered cleanup sequence
- **Health Checks**: FastAPI endpoints for container orchestration

### Phase 2-4: Data, Exchange, and Execution
- Real-time data fetching from multiple providers
- Exchange integration and order execution
- Trade execution with risk management

### Phase 5: Orchestration and Deployment
- **Market Calendar Integration**: Market hours and holiday detection
- **Discord Notifications**: Real-time trade alerts with formatting
- **Rate Limiting**: Token bucket rate limiter for API compliance
- **Cloud Sync**: Database backup/restore to Azure/AWS
- **Health Monitoring**: System health aggregation and reporting
- **Main Orchestrator**: Trading loop coordination and component management
- **CLI Entry Point**: Command-line interface with backtest/validation/status
- **Docker Containerization**: Multi-stage builds and deployment-ready image
- **E2E Integration Tests**: Full trading cycle validation

### Phase 6: Dashboard and Monitoring
- **REST API Endpoints**: Account, positions, trades, metrics, health
- **WebSocket Server**: Real-time updates for trades, positions, metrics
- **Chart Generation**: P&L curves, drawdowns, win rates, performance
- **Streamlit Dashboard**: Interactive UI with auto-refresh
- **97 Unit Tests**: Comprehensive coverage of all dashboard components

## Directory Structure

```
vibe/trading_bot/
├── api/                         # API endpoints
│   ├── health.py               # Health check endpoints
│   └── dashboard.py            # REST API for dashboard (Phase 6)
├── config/                      # Configuration
│   ├── settings.py             # Pydantic BaseSettings
│   ├── constants.py            # Static constants
│   └── logging_config.py       # Logging configuration
├── core/                        # Core infrastructure
│   ├── service.py              # TradingService base
│   ├── scheduler.py            # Market calendar & hours (Phase 5.1)
│   ├── health_monitor.py       # Health monitoring (Phase 5.7)
│   └── orchestrator.py         # Main trading loop (Phase 5.8)
├── data/                        # Data management
│   ├── manager.py              # Data aggregation
│   ├── aggregator.py           # Multi-provider aggregation
│   ├── cache.py                # Data caching
│   └── providers/              # Data source providers
├── exchange/                    # Exchange integration
│   ├── mock_exchange.py        # Mock exchange for testing
│   └── slippage.py             # Slippage modeling
├── execution/                   # Order execution
│   ├── trade_executor.py       # Trade execution engine
│   └── order_manager.py        # Order lifecycle management
├── notifications/              # Discord notifications (Phase 5)
│   ├── payloads.py             # Notification payload schemas
│   ├── formatter.py            # Discord embed formatting
│   ├── rate_limiter.py         # Token bucket rate limiter
│   └── discord.py              # Discord webhook service
├── storage/                     # Data persistence
│   ├── trade_store.py          # SQLite trade storage
│   ├── metrics_store.py        # SQLite metrics storage
│   ├── log_store.py            # SQLite log storage
│   └── sync.py                 # Cloud sync service (Phase 5.6)
├── utils/                       # Utilities
│   └── logger.py               # Logger factory
├── main.py                      # CLI entry point (Phase 5.9)
├── Dockerfile                   # Docker image definition (Phase 5.10)
├── docker-compose.yml           # Docker Compose configuration
└── requirements.txt             # Python dependencies
```

## Installation

```bash
# Install in editable mode with dependencies
pip install -e vibe/trading-bot/

# Or install with development dependencies
pip install -e "vibe/trading-bot/[dev]"
```

## Configuration

Configuration uses Pydantic with environment variable support.

### Settings Structure

IB orders explicitly bind `BrokerSettings.ib_account_id` on every regular and
bracket/OCA leg. A configured account must be visible on the connected Gateway
and in account summaries; conflicting order metadata is rejected before sending.
`DashboardSettings.account_id` remains an independent reporting identity.
Durable fills, execution metrics and recovered trade projections use that
reporting scope, while broker account IDs remain unchanged in the raw execution
journal. Known foreign-account executions are excluded. Historical event/trade
identity conflicts are retained and block recovery rather than being remapped.
Strict execution recovery propagates local-store/outbox failures and permits
idempotent retry; an enqueued event is not evidence of remote publication.
The Azure migration is not deployed; its lifecycle/credential rollout gates are
tracked in the [scheduled paper design](../../docs/trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md).

Azure recovery uses `core/recovery_sets.py` and the managed-identity
`AzureRecoveryStorage` in `storage/sync.py`, not the legacy connection-string,
overwrite-in-place `DatabaseSync`. It publishes immutable
`sets/<session>/<nonce>/` components and a manifest only after complete SHA-256
readback. An exclusive renewable Blob lease serializes mutations. Keep the
newest verified complete set indefinitely during a pause; prune verified
superseded sets by 14 completed sessions, never elapsed days. Unknown or
checksum-conflicting versions/snapshots remain for operator reconciliation.
The adapter requires Azure Blob SDK 12.30.3+ (below 13); CI pins the tested version.
It accepts only explicitly selected non-secret `data/`, `logs/`,
`deployment/` and classified `gateway/` snapshot files. Callers must first produce and verify a complete
consistent snapshot with all writers drained; a successful upload does not
prove consistency, Gateway-settings completeness or safe shutdown. These
caller integrations now have an experimental B3 stopped-writer implementation
described below; daily host/controller now have bounded offline implementations,
while deployment and commissioning remain unfinished,
and no backup has been uploaded to Azure.

`core/shutdown_snapshot.py` captures the fixed configured trees with complete
SQLite integrity/readback and committed WAL consolidation. The prepared runtime
uploads a provisional `checkpoints/<session>/<nonce>/` bot set before final SDK
closure; it cannot be adopted/pruned as a completed final recovery set. The
original shutdown deadline starts at the first stop request and bounds checkpoint
progress. Existing fresh account/open-order/execution/generation checks stay at
the actual pre-disconnect barrier; source/store/outbox closure then records
`deployment/stop-<identity.sha>.json`. Constructor-only runtimes earn no record.
The CLI's successful application exit is not a host-stop/backup receipt.

The reviewed host `deploy.sh azure-stop` verifies actual bot-before-Gateway stop,
captures the full stopped-writer bot/Gateway/log set and only then publishes an
expiring receipt. `shutdown_receipt.claim_receipt` holds the owner lease,
persists an immutable claim and requires a fresh actual guest confirmation;
the ARM caller must renew/recheck and reconcile ambiguous results. Blob parsing
alone is insufficient: failed publication readback, missing local receipt commit,
failure markers, restart, stale/expired identity or missing backup prevent use.
No ARM/controller or independent-monitoring operation is implemented by these
helpers. The [host runbook](../../deploy/ibkr-docker/README.md) defines the
root-reviewed non-secret Gateway inventory/cold-restore attestation and required
deployment-history link; no actual private restore or session is claimed.
The external dispatcher/daily launcher are documented in that runbook. They
restore the exact adopted set, archive late receipt/control history, require
completed stop output and maintain the claim lease through bounded ARM polling.
They do not establish entry readiness, delivered alerts or operational acceptance.
Bounded B3/B4 source is accepted offline; B5 now prepares the user-selected
Functions/Python3.12 external host and finite hash-locked root helper rather
than retired AutomationPython3.10. Functions timer is disabled/heartbeat-only,
candidates cannot run controller mode and no root installer/cloud package
publication has occurred. See the runbook for fixed no-argument sudoers,
installed Python/cleared environment, native ZIP and actual commissioning gates.
All B1/B2/B5/B6 and B4 commissioning/operational approvals remain open.

The opt-in `PortfolioRiskManager(require_durable_state=True)` requires restricted
file and parent-directory flushes plus exact readback. Recovered same-session
state is re-flushed before it is credited. Admission equity must be finite,
account-scoped, available during the five-minute pre-open warmup and not late,
halted or failed. Unknown, conflicting or corrupt state is preserved without
mtime-based rebasing; write failures block entries but do not prevent exposure
halt/exit handling. `WarmupPhaseManager.last_outcome` records actual preparation,
health and equity outcomes independently of its legacy exit-management return.
These opt-in contracts are not yet selected by a complete Azure runtime/harness;
the explicit experimental daily selector described below now links their native
bootstrap/admission paths. The reviewed host launcher, publication and safe-stop
wiring remain unfinished. A persisted E0 or a warmup result alone never authorizes shutdown.
`DailyFence.admit` now requires the actual strict `PortfolioRiskManager` and
verified account/session-scoped pre-open E0 rather than an `equity_ok` boolean.
It also requires the actual fresh `WarmupOutcome` with preparation, health,
equity, entry and exit-management readiness, and the owning `InteractiveBrokersAPI`
with its own completed all-client reconciliation observation. Boolean warmup or
journal-recovery proxies, copied observations and stale/blocked outcomes cannot admit.
It rechecks risk state, cloud ownership, broker freshness and the clock under
the fence lock and again after readback; CAD observed-total commissioning blocks
the phase transition too. Admission persists hashes of verified E0, warmup,
broker and journal evidence; entry closure preserves that audit history.
The execution journal uses FULL SQLite synchronization and a fresh WAL-aware,
integrity-checked readback with a five-second verification bound. Pending writes,
weak synchronization, aliases/replaced files, read failures and subsequent
journal/broker events block admission. Position callbacks invalidate observations
alongside execution/order/connection changes; a failed fresh request invalidates
the previous observation. These checks do not certify source-transfer completeness,
publication coverage, stopped writers or a recovery backup.
New thread-local connections preserve the first database inode binding and are
published only after post-open/setup validation; mismatched candidates are closed.
Broker observation collection runs journal readback off the IB event loop, closes
the verification thread's SQLite connection, and rechecks delivered callbacks,
connection generation and the oldest completed broker-response age after awaiting it.
`observed_at` retains positions-response availability, with separate positions,
orders, executions and journal-verification timestamps; none are market-mark timestamps.
Cancelled/timed-out verification never publishes late evidence, and a still-running
readback blocks overlapping requests. The eventual shutdown harness must explicitly
drain these readbacks and run blocking fence/journal rechecks off-loop too.
Host/controller integration and ordered safe-stop wiring now have offline
implementations; their private/live commissioning remains unfinished.
`core.release_identity.require_image_release(expected_sha)` reads the baked
root-owned/read-only image source artifact, not an environment value or
import-time timestamp. Docker builds through the reviewed main harness provide
the full source SHA; unspecified legacy builds remain explicitly unverified.
Missing, mutable, unverified or mismatched artifacts fail the strict API.
This is a bootstrap prerequisite only: no image artifact is cloud ownership,
broker readiness or shutdown proof. Actual cached-image digest/clean-main
verification still belongs to the unfinished reviewed host launcher.
`AzureOwnerReader` retains off-loop work when its caller is canceled or its
12-second wait expires, rejects overlapping reads, and exposes bounded
`await reader.drain()` for the eventual shutdown integration. Draining discards
late results and surfaces unfinished/failed work; every subsequent admission
read fetches authenticated state again. An empty reader queue does not prove
broker, writer, publication or backup drain. This API is not yet selected by a
complete Azure runtime/shutdown harness.

The experimental `run --azure-bootstrap <binding>` selector is explicit and is
never inferred from `cloud_provider=azure`. `core/azure_session.py` checks a
root-owned/read-only binding before logging or application-store construction:
actual kernel boot/VM identity, read-only application root, expected persistent
mount device/root/UID, pinned settings/ruleset/calendar, fresh authenticated
cloud grant and complete readback-verified recovery checksums. Missing inherited
stores, changed files, unknown components, aliases, inaccessible subtrees or
conflicting ownership fail closed rather than constructing a fresh journal.
The approved five symbols, paper endpoint/client and separate Supabase identity
remain required; legacy cloud-sync backup is not selected.

### Explicit new-history first install

Normal complete recovery remains the default. The separately authorized
`first_install` contract is the only exception to inherited-store requirements:
it starts a **new execution/performance period**, not an Oracle migration or
continuous history. Empty paths, missing/corrupt backups and an account cash
reset never select it. Oracle disks and existing Supabase rows/identities are
untouched. An optional paper cash reset belongs to the operator; IBKR explicitly
states that [resetting cash does not close positions](https://www.ibkrguides.com/clientportal/accountmanagementforpapertradingaccount.htm#reset).
If a reset is chosen, first-session approval/E0 must wait until it has actually
posted with verified effective time/amount/currency. Request acceptance or an
expected next-day completion is not completion, flatness or next-open readiness.

Before any separately approved destination start, an operator reviews identical
`first_install` objects in the root-owned `/etc/strategy-lab/azure-daily.json`
and authenticated `control/owner.json`. The exact authorization fields are:

| Field | Required meaning |
| --- | --- |
| `schema`, `history_boundary` | Integer `1`, literal `new_history_no_oracle_import` |
| `lineage_id`, `data_root` | New 32-lowercase-hex lineage and exact absolute, unaliased reviewed persistent namespace |
| `account_id`, `dashboard_account_id`, `client_id` | Explicit selected paper account, unchanged independent reporting identity, integer `201` |
| `policy_sha` | Existing canonical `daily_lifecycle.digest(runtime_policy)`, binding storage, VM, data UUID, release/image, settings, ruleset and calendar |
| `owner_generation`, `session`, `grant_id` | Exact owner generation and eligible operator session/32-hex grant |

The owner must remain unarmed, unpaused and exclusively assigned to that VM;
its admission mode is `operator_session`, `recovery` is `null`, and
`gateway_sha` is `daily_lifecycle.digest({})` (no inherited Gateway files).
This authorization does not waive reviewed-main release, credentials, actual
mount/UID, root-helper, pinned local images, calendar/08:30-09:15 ET boot window,
original operation deadline or exclusive broker-login commissioning.
No new `--fresh` flag or alternate startup service exists. The existing
controller and reviewed `bash deploy/ibkr-docker/deploy.sh azure-resume`
procedure consume the authorization only after separate operational approval;
do not manufacture an application bootstrap binding or run internal helpers.

The controller creates `control/first-installs/<lineage_id>.json` once before
starting the VM. Host preparation permits absent containers only on this explicit
route; any present configured containers must be stopped. All configured bot,
Gateway, deployment and log history roots must be virgin, with no prior
archive/restore/start/failure attempt. It durably creates
`deployment/first-install-intent.json` before startup. The immutable application
verifies that same boot/grant/authorization, creates a local
`genesis-started.json` and one-use `backups/genesis/<lineage_id>/started.json`,
then initializes the six **actual existing store schemas**, the existing daily
fence, and the portfolio manager's empty risk-state schema. Risk equity is
`null`, not a fabricated E0. `genesis-committed.json` records genuine provenance
and `stores_initialized_entries_closed`, not broker readiness or trade authority.

Before management/entry producers are allowed, the actual owning adapter must
freshly reconcile the selected account's positions, all-client working orders
and execution/commission settlement, then recheck owner, connection generation,
events and freshness. Nonflat/unknown/disconnected/foreign/stale evidence blocks
without cancelling, adopting or flattening anything. FX cash may remain;
native CAD totals, decision-time FX/software-USD risk, warmup E0 and current
five-symbol rules/caps are unchanged. CAD admission commissioning remains blocked.

The committed genesis timestamp is the durable period boundary. Actual
pre-boundary executions returned by IBKR are retained only as broker-journal
settlement evidence: they do not replay into the new trade/metric projections or
listeners, but unresolved commissions still block admission/stop. A period-bound
execution requires explicit broker account and timezone-aware execution time.
Existing reporting identities, order lifetime IDs and publication mechanisms
are retained; no dashboard scope/schema or old remote rows are changed.

Any interruption/repetition preserves its intent, cloud claims, partial stores,
E0 and fences and refuses reseeding. Never clear those artifacts to retry.
After the first successful **complete stopped-writer backup and safe
deallocation**, the controller consumes the first-install authority and adopts
the normal exact seven-database/Gateway/log recovery set. A retained root
authorization is then only matched against committed provenance, not reused.
Subsequent recovery preserves all three genesis records and the original period
boundary; it cannot erase/replace the existing lineage or restore over a partial
genesis. Ordinary missing/corrupt recovery still blocks.
SQLite backup copies are sealed in standalone DELETE journal mode before
manifest publication, so read-only restore verification does not create
unmanifested WAL/SHM files; the source databases are not converted or reset.

Offline acceptance and remaining real commissioning gates are recorded in the
[reliability contract](../../docs/trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md#new-history-first-install-contract-december-9).
This feature branch is not a reviewed-main release or evidence of any live start.

Recovery traversal/readback uses the original native root descriptors and
parent-relative directory/file opens, not a pathname-only tree walk. Actual
opened candidates must match their original named identities; directory/file
counts are bounded. All directory memberships and file signatures are checked
again before the complete verified map is published. Changed/unreadable roots,
foreign identical-byte candidates or late extra history refuse adoption and
preserve history. Acquired file descriptors are owned before type validation or
stream construction; wrappers borrow them, and lexical disposal covers wrapper
failures without transferring/double-closing ownership. These are within-call native
root/candidate/readback guarantees, not complete external-writer coverage,
authenticated arbitrary-tamper detection or a consistent shutdown snapshot.

The launcher must independently verify the filesystem UUID, actual immutable
cached image and private Gateway transfer/start prerequisites before issuing
that binding. The binding's image/Gateway hashes are compared with authenticated
ownership; they are not independent in-container proof of Docker image identity
or Gateway-state classification. No operator should manufacture a binding or
run this path on a host while the reviewed launcher/approval gates remain unfinished.

The actual IB adapter receives the daily guard and the portfolio manager selects
strict durable state. Cold-start warmup rejects inherited positions/working orders through
fresh all-client reconciliation immediately before E0, without entering the
legacy automatic carryover-flatten path or cancelling orders. Admission consumes
actual warmup, E0, risk and broker/journal evidence off-loop, then rechecks
delivered events/response age.
CAD observed-total commissioning remains hard-blocked. Admission failure is
reported before ready logs/embeds and keeps API entry readiness blocked while
preserving the legacy exit-management return.

Successful admission is bound to the actual owning IB object and connection
incarnation. Disconnects, upstream loss/return requiring verification, or a
later warmup revoke local entry authority and API readiness immediately; the
final synchronous transmission check rejects a changed incarnation even inside
an already-held reservation. Fresh health does not reopen the persisted daily
fence or authorize readmission. Same-runtime recovery of a cold-adopted session
reconnects data/aggregators and requires fresh complete broker/journal
visibility, but allows existing positions/protection for management only. It
reads the original durable E0 without taking a new snapshot, reports degraded
entry readiness, and never invokes carryover flattening. Missing E0 still blocks
entries without withholding otherwise recovered exit management. Ordinary
explicit exits/protective stops retain their transmission path, including CAD
accounts; this is not permission for observed-FX-loss flattening or shutdown.

Opening groups reserve the existing cross-process fence off-loop and retain it
through synchronous SDK transmission/journaling; OCA legs cannot interleave
with the event loop. Terminal closure stops this producer, not broker-held
orders. Canceled workers are retained and joined; inherited reservation contexts
cannot authorize after release. Daily-fence connections preserve their first
inode and cannot silently recreate/rebind a lost adopted database.

`AzureSessionRuntime.close()` also seals the authenticated owner reader before
awaiting work and rejects future bootstrap operations. Retained owner/bootstrap
results cannot publish after closure. Its shielded close joins the fence,
owner reader and bootstrap workers independently; a failed fence does not skip
the other joins. Interrupted callers retain the close task, and failed retained
work still requires reconciliation. `reader.drain()` remains a non-terminal
join; only `reader.close()` prohibits future identity/Blob reads. These are
bootstrap/entry-producer guarantees, not closure of broker or application writers.

Azure component initialization reconciles complete broker account/orders/journal
before any legacy restored-order monitoring or expiry cancellation. Inherited
exposure is rejected without cancellation/flattening; the legacy restoration
path is excluded for Azure cold starts. This initial check does not adopt the
session or seed E0: the first warmup still performs fresh cold admission checks,
while later same-runtime recovery remains management-only.

`await order_manager.stop_local_producers()` terminally rejects new manager
submissions, tracking/restoration and cancellations, wakes/joins monitoring
without cancelling venue orders, and joins accepted in-flight operations and
retained lifecycle callbacks. Per-order callback tails preserve fill-before-
terminal ordering even if a monitor is cancelled. Failed callbacks/producers,
including completed tasks whose done hooks have not run, prevent a successful
drain; a timeout/cancelled caller retains the joining task for a later retry.
This API is not yet wired into complete Azure stop/snapshot orchestration.
It proves neither broker flatness, remote acknowledgements, nor closure of
external SDK/orchestrator writers. The legacy `shutdown()` still cancels
pending venue orders and must not be substituted for this non-trading primitive.

The owning `InteractiveBrokersAPI.close_owner(observation)` now provides a
separate terminal adapter boundary. It first requires its own fresh, complete
flat/settled account/order/journal observation, seals future request/transmission
inputs, and joins accepted request scopes rather than entire caller tasks.
Owned stock/FX subscriptions and retained quote cleanup are drained without
initiating venue cancellation. Final SDK execution/commission/status callbacks
remain active until the installed SDK's actual `Connection.connection_lost`
boundary; `IB.disconnectedEvent` and `isConnected() == False` alone are
insufficient. Async execution listeners and journal readback threads are joined.
An off-loop final journal hash must match the original observation, with
unchanged owning SDK/transport identity, expected connection/event transition,
and the original five-second response window. Clock retreat or monotonic expiry,
failed/cancelled callbacks, late events, or unfinished work reject evidence.
Timeout/cancelled callers retain the close task; retries cannot rebind it to
another observation or return invalidated evidence. Existing explicit OCA
orphan rollback is unchanged; this is not a generic cancel-all operation.
`assert_closure_current()` checks retained adapter identity/state, not a new
broker request or independent physical backup. The method is not yet integrated
with the complete Azure orchestrator/publisher/snapshot/host-stop path and
does not authorize a shutdown receipt or deallocation.

Observation currentness and terminal closure share the original positions-response
monotonic availability and a wall-clock high-water carried through journal
verification and successful currentness checks. A clock retreat at the handoff,
or original monotonic age exceeding five seconds despite a smaller wall age,
rejects closure before disconnect. The evidence timestamp comes from a validated
terminal check, not a new unchecked wall-clock sample.

`await remote_data_publisher.close(timeout_seconds)` seals new publisher work and
joins retained loop/flush workers. Cancelled flush or stop callers do not interrupt
the remote-write/local-acknowledgement sequence or release flush serialization.
Cancelled/timed-out terminal callers retain the same close task for a bounded
retry; failed workers, including an earlier restarted loop, prevent success.
SQL startup-reset/pruning errors also invalidate terminal proof, including
retention failures whose legacy maintenance API logs the error and returns zero.
Ordinary `stop()` remains restartable. Terminal closure rejects future start,
flush, reconciliation and retention maintenance, without deleting failure history.
This is publisher-owned joining only: durable retryable failures can remain.
Supabase upserts require an explicitly supplied positive uncoerced bigint version,
and exactly one returned row with a matching conflict identity and valid integer
version. Missing submitted versions are not defaulted. Price-bar `bar_start` must
be a valid aware instant before HTTP; returned timestamps are validated even
when their strings are equal. Equivalent aware representations are accepted,
but naive/invalid legacy values remain unsupported without a timezone guess or
history rewrite. The submitted version means applied; a
strictly newer matching row means stale-rejected, never delivered. Missing,
malformed, older or wrong-identity responses remain retryable failures rather
than being silently superseded. Retention deletions require an authenticated
bounded absence readback before local acknowledgement. Caller cancellation
cannot interrupt this readback/ack sequence. Private response bodies are not
included in failure history. Legacy custom destinations returning `None` remain
supported; historical ledger/stale rows are not retroactively verified.
Supabase returns immutable `PublicationAcknowledgement` metadata for each
complete outbox event. It records submitted/returned versions, exact-event and
local-payload digests, submitted conflict identity, endpoint/request-intent
digests, publisher-declared code revision and aware validation time. Deletion
absence and explicit empty no-ops are separate operations; neither claims an
upsert version. This is client-validated key/version evidence, not an independent
remote payload checksum, synchronized market mark or writer-ownership proof.
The acknowledgement and local completion state commit atomically; the ledger
retains the original version/provenance and independently computed immutable
event digest/operation after published-row pruning.
`get_publication_acknowledgement(event_id)` reads an exact immutable event,
rejects conflicting/malformed evidence against that retained binding. Missing
legacy binding is checked against the complete original outbox event if still
available; otherwise lookup returns `None`, even for a well-formed acknowledgement.
Migration does not infer old acknowledged versions/bindings from
watermarks or upgrade `None`/enum-only destinations. Generic `is_published()` and
status counts retain their legacy meanings, not strict Azure delivery proof.
Joining is not remote-delivery, explained-backlog,
source-writer, recovery-backup or shutdown-receipt evidence.

`publication_evidence_report()` classifies one consistent retained outbox/ledger
read: applied upserts, confirmed deletions and empty no-ops, unverified legacy
publication, remote stale rejection, local successor presence, unresolved
supersession and pending/failed/publishing/dead-letter backlog. Failure history
is counted separately and unchanged; pruning does not erase retained evidence
or turn unknown history into delivery. Conflicting evidence fails explicitly.
The report does not establish complete source/export coverage or shutdown safety.
Azure startup validates every required source reader/event before any enqueue.
Each source envelope must have nonempty string identities/type/destination, a
supported operation, an object/serializable finite JSON payload and explicit
timestamp representations. No version is invented before local allocation.
This is common envelope validation, not destination schema or market-as-of proof.
Identified durable execution/parity metrics are reconstructed using their
existing idempotency key as the unchanged remote `metric_id`, including corrected
commissions. Metrics without that retained identity remain local/unverified,
are counted and warned about, and receive no invented publication ID.

Azure construction carries each of the six recovered SQLite files' verified
device/inode/size/mtime/ctime and retained file/data-root descriptors into the
actual store and owning IB adapter. First opening checks that original state
before and after `sqlite3.connect`, before any schema/PRAGMA write, and uses
`mode=rw`: missing stores cannot become new databases. Later thread connections
and accesses recheck the original file/root identities and reject replacement
or aliasing without rebinding. Pathname restoration alone is insufficient:
the compiled `sqlite_file_authority` extension uses SQLite's public
`SQLITE_FCNTL_HAS_MOVED` control to validate the candidate's actual main-file
VFS authority before schema writes/publication, and again on later access.
Unsupported VFS, missing native support or moved/substituted candidates fail
closed. Extension loading is enabled only for the reviewed image-bundled
library and disabled in `finally`; no runtime compilation/download or bypass
setting exists. The Docker builder compiles it with `libsqlite3-dev`; the
runtime needs no compiler. Initial named WAL/SHM/journal state is also compared
with verified recovery presence/signatures before application setup.
The owning journal's fresh read-only fingerprint candidate uses the same
actual-file authority check before reading and again before returning its hash;
restoring the original pathname cannot credit a foreign candidate.
Own schema/data writes may change size/times
after the verified first opening. Local non-Azure creation/WAL/timeout defaults
remain supported. The common helper's `close()` still closes only the calling
thread's connection; adoption binding is not all-writer joining, a consistent
WAL/SHM snapshot, complete source coverage or safe-stop evidence.

The daily process does not roll into another session. It exits nonzero without
publication/backup/ordered-stop receipt evidence. Reader/fence joining is not
all-writer shutdown proof; process/directory descriptors remain held until
process exit. Controller, complete snapshot/Gateway classification, final publisher proof
and safe-stop receipts are still unfinished.
Application `run()` owns its main body and one shielded cleanup worker.
`request_shutdown()` synchronously and permanently fences Azure opening authority;
it does not immediately seal the actual runtime's management/read producers.
An original cold-adopted main body remains alive with entry-only fencing until
fresh account/all-client-order/journal reconciliation is flat and settled.
It reuses the existing data/cache/exit cycle without opening signals/resting
orders, readmission, E0 rebasing or stop-specific venue cancellation/flattening.
Same-session dependency recovery remains management-only. Missing visibility,
working/PendingCancel orders and unresolved commissions cannot authorize cleanup.
The first request freezes Azure-versus-legacy classification and the original
runtime, broker, exchange, guard, adopted broker, account/client and
primary/active/secondary provider identities, plus risk/E0 snapshot content/path,
executor/order manager and strategy objects. Azure cleanup rechecks this
binding across the main-body barrier and subsequent joins. Removed/replaced
owners or changed provider lifecycle authority require reconciliation, not
legacy cleanup or a new stop owner. Before any provider disconnect, all retained
Azure providers must borrow the original execution broker; an owning, foreign
or unsupported provider is rejected before it can generically disconnect IB.
Before irreversible runtime/source closure, actual Azure cleanup performs
another fresh flat/settled preflight. The independent entry-fence worker is
retained across caller interruption; failed/cancelled/self-joining work cannot
be replaced or credited. Admission already in flight cannot undo this fence.
Pre-stop warmup, market-idle, cooldown and ordinary cycle/backoff waits wake on
either an entry-stop request or terminal shutdown, so the original main body
can promptly reconcile the broker. Management-only cadence/backoff and retained
REST polling still wait on terminal shutdown only; a latched entry-stop request
does not spin these producers. The helper disposes its own event waiters on
wakeup, timeout or caller cancellation without sealing management readers.
For Azure, elapsed cooldown requests this stop protocol rather than generically
disconnecting IB. First stop also freezes the actual cooldown manager and its
report-work scope. After fresh flatness, the original main body joins retained
parity/history/replay-thread/file/metric work, bounded publication flush and
retention maintenance, then reconciles the broker again before leaving management.
Direct cleanup repeats that preflight/report join/recheck before runtime sealing.
Caller cancellation/timeout retains the same report finalizer; cancelled,
failed or self-joining work cannot earn closure. Terminal Azure classification
and session are frozen in the original report context,
along with its work, configuration, exchange, publisher, readers and writer
callbacks. Actual history/replay/notification awaits and file/metric/enqueue/
retention boundaries recheck that context; temporary runtime removal or a
same-session replacement cannot switch to legacy behavior and restore itself
through an acknowledgement. Context failure remains unverified after restoration;
failed first capture cannot recapture, reset or earn terminal credit.
Azure file/metric/flush/retention writer failures are explicit and sticky;
logged legacy optional-report behavior
is preserved. Azure report flush validates every supplied typed source before
any enqueue, uses strict retained trade identities and includes operational
metrics. It never automatically revives unchanged dead letters or fabricates
identities for unidentified historical trades. Source repair receives the
immutable original session date; all-history readers retain their historical
timestamps rather than relabelling rows. Legacy cooldown and explicit maintenance
retry defaults are unchanged. The report uses the immutable Azure session date
even across midnight, and keeps unsupported CAD replay errors rather than running a USD
simulation. Joined, missing/unavailable reports and publication/source coverage
remain separate: report joining proves neither parity completeness nor delivery,
latest-final-projection coverage or a consistent recovery snapshot.
`shutdown()` joins the body, retained runtime work, the current REST poll,
local order-manager producers and the gracefully stopped API server before
provider/exchange closure. The publisher remains open for final projections
and closes afterward. This does not use the manager's venue cancel-all path.
Publisher close receives the configured shutdown wait and validates it as
finite/positive; interruption retains its actual close worker, not a new drain.
Azure exchange cleanup requires its actual adopted IB/guard/account/client
identity, a fresh flat/settled observation and the SDK's joined terminal
transport closure; it has no generic-disconnect fallback. Durable final
execution/commission projections are repaired before publisher closure.
Azure cleanup then seals the actual publisher, joins existing drains, repairs
its frozen supplied trade/metric/price/dashboard readers and performs a final
bounded flush (the existing five-batch cooldown limit and configured shutdown
wait). `finalize_sources(...)` retains this worker across caller interruption;
`close(...)` joins the same worker. Strict acknowledgement classifications and
retryable/publishing/dead-letter/unverified counts remain explicit; supplied
readers do not establish complete source coverage. Unchanged dead letters are
not automatically retried by final reconciliation. Native outbox cold-replay
coverage preserves payload/version/failure history; it is not full account replay
or backup proof. Flush budgets retain their original monotonic deadline across
lock waiting and bound destination awaits; self-joining destination children
are refused and unjoined workers cannot count as completed closure.
The ordinary publisher loop joins the owned budgeted flush directly; an
external caller's bounded join timeout cannot kill that loop after a handled
destination timeout. Genuine cancelled/failed workers still invalidate closure.
`publication_evidence_report(source_events)` additionally binds typed supplied
envelopes to exact retained event/successor IDs, payloads, operations and allocated
versions in the same outbox read transaction, including pruned ledger evidence.
New enqueues independently retain a digest of the original logical ID, allocated
successor/event/version and payload hash; the ledger copies it without deriving
provenance from an ID that merely resembles a successor. Old missing digests are
not backfilled, and remain unverified for supplied-source credit.
Missing/legacy bindings, mismatches and stale remote versions remain unverified.
It never substitutes status/watermarks for an acknowledgement or proves complete
source/writer/snapshot coverage.
The retained broker evidence is scoped: even a joined publisher may leave
new projections pending, and nonflat failure does not promise a still-running
application management loop. Full stop/recovery policy remains unfinished.
Cleanup failures/timeouts stay explicit and do not establish safe-stop proof.
The first stop also retains the original historical manager/provider/cache,
their work scopes and mutation authority, manager callbacks and all aggregator
objects/callbacks. Azure cleanup rejects substitutions across its joins.
If the first synchronous capture fails, admission is still fenced and that
stop remains permanently unverified. Repairing configuration cannot recapture
a replacement runtime or switch the failed Azure stop to legacy cleanup.
Historical requests retain their executor work and full manager cache/callback
operation across caller cancellation or timeout. Terminal close seals new
registration and joins existing work; failure/self-joining stays explicit.
Cache persistence errors remain unverified even when legacy logging/fallback
returns a frame. Cache mutation and aggregator input/callback registration are
sealed before terminal closure. Existing aggregation callbacks are joined
off-loop, but final elapsed-bar projection runs on the application loop, not a
worker touching the publisher's event. Incomplete bars remain incomplete and
retained; terminal cleanup never uses manual partial-bar `flush()` as completed
data. These source-producer joins precede the owning IB terminal boundary and
publisher closure. They do not register/close every SQLite connection, inventory
all retained sources, verify strict delivery or establish consistent snapshots.
Legacy cleanup also joins these newly retained known data sources before its
generic exchange close; it does not inherit Azure broker/account acceptance.
The six SQLite store classes retain actual native connections and their cursors.
`seal_and_close(timeout_seconds)` seals registration before waiting for its
lock, refuses live foreign-thread owners, active SQL/backup calls and pending
transactions, and closes held cursors without disabling native thread affinity.
`assert_connections_closed()` verifies this registered set only. Foreign
owners must dispose their own handles; legacy rollback-on-close or failed
native disposal cannot later count as verified terminal closure. Journal
verification workers dispose newly opened thread-local connections in `finally`,
including failed verification, while retaining an existing caller connection.
Directly constructed managed cursors register at their native constructor
boundary too; cursor/connection rebinding, untracked factories/blob handles
and database deserialization are unsupported.
Azure DailyFence now uses the same retained recovery binding and native
main-file candidate authority before schema/transaction access. First-boot
creation is exclusive, restricted and descriptor-relative to the verified
parent; an unexpected existing file is never adopted. Every lexical fence
connection uses managed cursor disposal and registered thread ownership.
Runtime close joins fence work before sealing registration. First stop retains
the original fence/guard linkage, registry, path and binding; replacements
cannot earn closure. Closed fence inventory is read-only. Legacy fence creation
and daily admission semantics remain unchanged. This is main-file/registered
source evidence, not complete sidecar, external-writer or snapshot coverage.
Application retained-source inventory now includes that original closed fence
separately from the six publishing stores. Known lifecycle rows are local-only;
unknown tables remain unsupported/unverified, and a missing or unbound fence
does not gain native provenance or publication credit. Unsupported fence owner
classes are refused before the six registered store sets are disposed.
State-file reads bind the opened descriptor to the named inode before and
after reading, including default readers without optional owner/write-bit
restrictions. Descriptor and pathname versions are checked against their own
initial metadata because Windows ctime semantics differ between those APIs.
Durable writes retain the original parent descriptor through descriptor-relative
rename, directory flush and exact readback; the destination must be the actual
restricted staged inode. Cleanup is parent-relative and refuses an unknown
replacement at the staging name. These are within-call file/parent checks,
not recovered-root, risk-writer closure, arbitrary-tamper or complete-snapshot
proof.
Durable portfolio risk now retains its original state work, constructor mode
and thread. Known state mutations remain on that thread; Azure admission
readback uses the same retained executor future through `run_state_readback`,
without granting that worker write authority. `close_state_source` seals known
calls and joins the original readback/close task after timeout or caller
cancellation. State IO failures and owner replacement remain unverified after
repair; ordinary rejected valuations without state IO do not latch a writer
failure. Legacy non-durable behavior is unchanged and cannot claim this closure.
Azure cleanup freezes the original risk/E0/source owners, rejects failed state
before local/SDK disposal, and joins the state writer after existing terminal
SDK projections. Final projection and broader source coverage remain unverified.
The experimental Azure initializer now requires the explicitly recovered
`data/trading-bot/local/session_risk_state.json`. `DurableFileBinding` borrows
the retained original root and parent descriptors, validates the first recovered
file signature and anchors subsequent reads/staging/rename to that parent.
Missing inherited risk state is refused rather than recreated. The production
binding requires UID1000, non-writable root/parent permissions and restricted
risk-file access; transferred legacy permissions require operator commissioning.
The original binding remains part of risk/application ownership across joins.
After the known state writer joins, bounded native readback records actual byte
size/hash as local-only file inventory, never latest-projection or publication
credit. Unknown/replaced staging is preserved, not renamed over original state.
Unbound legacy state retains explicitly unverified provenance. This covers one
known risk file, not all risk/FX readers, the complete recovered tree, arbitrary
tamper, SDK-after-backup ordering or consistent-snapshot proof.
Experimental Azure initialization also selects `OwnedIndicatorStateStore`
through the existing shared indicator engine's optional storage protocol.
It retains constructor directory/thread/work and native parent handles, bounds
pickle file IO and uses the existing restricted atomic writer. Missing indicator
state may seed normally; corrupt/unsupported history is preserved and explicitly
fails rather than being treated as absent. IO/owner failures remain sticky after
repair. Backend removal cannot reactivate the shared engine's legacy writer,
and backend selection bypasses legacy directory creation as well.
Application stop captures original engine/state-dictionary/backend/disposer ownership,
refuses unowned/failed writers before SDK disposal and joins known indicator IO
and its retained handles before SDK closure. Timeout/caller cancellation retains
the original work until actual joining. Handle-disposal failure remains
unverified even if a later close attempt returns to the same object.
The actual constructor `ExitStack` remains the disposal owner: substitution
before/during joining fails before native/SDK cleanup, and restoring the old
pointer cannot erase that failure. Completed retained workers are reconciled
directly before waiting so queued done callbacks cannot make joining spin.
Unbound helper mode retains constructor-owned directory authority with unverified
initial file signatures. Explicit Azure initialization instead retains the
verified recovery-tree directory identities and each original indicator file
signature. Its backend duplicates the already recovered local-parent descriptor,
borrowing the runtime's original data-root/parent lineage rather than adopting a
new pathname owner. Known recovered files must match on their first read or
first write; changed, missing or unadopted existing history is refused and
preserved. Absent keys may seed normally. A missing recovered directory is
created exclusively relative to the original parent and that parent is flushed;
an intervening directory or a failed flush cannot become a fallback.
Native entry/exit parent guards remain inside the original registered call,
including self-joining refusal. The application freezes recovery/initialization
owners as well as the original disposer across stopping. These initial-file
checks do not certify pickle trust, signing or arbitrary external tampering.
The selected backend also retains the actual opened/read and staged/write
signatures and bytes from its known IO. After sealing, one registered read-only
executor inventories indicator files through the original native directory
handles before disposal. It matches known files against recovered or owned-IO
signatures/hashes, rechecks earlier candidates and directory membership, and
never decodes unknown history. Unknown entries remain `unsupported_unverified`;
known indicator files are `local_only`, not publication acknowledgements.
For explicitly recovered sources, later loads and saves also validate the prior
known record before decoding or overwriting. They cannot refresh evidence from
a replacement or silently recreate a missing known file; only new absent keys
may seed. Constructor-only unbound behavior remains unchanged.
Timeout/caller cancellation retains that original worker/join; it grants no
state-write authority. Original source/application ownership is checked while
joining and before disposal; failure remains sticky after restoration.
Only the joined original task's immutable metadata is retained for later
inventory reads. Returned dictionaries are copies and cannot rewrite it.
Constructor-only unbound mode remains explicitly unverified. These are bounded
within-join file/readback checks, not a snapshot producer, subsequent snapshot-time
immutability, complete recovered/external-source coverage or latest-projection
certification; all wider backup and stop gates remain open.
UID1000 is required by the production initializer; test-process UID substitutions
are not commissioning. Ordinary non-Azure indicator behavior is unchanged.

Explicit Azure CLI bootstrap selects `OwnedLoggingSource` after recovery
verification; generic cloud settings and ordinary logging remain unchanged.
The existing logging configuration constructs its owned rotating handler inside
the logging factory, after old-handler cleanup. JSON/console formats, 10-MB
rotation and five backups are preserved. Original handler/stream-reference/
lock/configuration and file-route owners are retained. Synchronous emit, flush,
open and rotation calls are counted, including real thread writers. Registration
precedes entry guards and remains until final ownership/failure classification
finishes under the original handler lock. Counter validation and sealing use the
original count lock without native IO; async joining does not take the handler
lock while an admitted call is pending. A shielded original `OwnedSourceWork`
worker joins them after timeout/caller cancellation.
Self-joining, actual IO/disposal failure or substituted owners cannot earn
closure after restoration. Attached unknown file handlers are refused.
IO failure emits a redacted stderr notice even when standard logging exception
verbosity is disabled; sticky state does not replace immediate error visibility.
At terminal cleanup the original file routes detach, while console diagnostics
remain available. Owner/route/application checks run during joining and before
native handle disposal; original handles close before SDK disposal. Cached late
file emits/opens cannot reopen the sealed handler. Missing logging ownership is
explicitly `missing_unverified`, not full source coverage.
On POSIX, the selected handler also owns the constructor's original native parent
descriptor and its original disposer. Parent identity/UID/non-writable-by-others
checks precede file opening; append, exclusive creation and standard rotation use
that descriptor rather than re-adopting a pathname. Opened/named regular-file
identity, single-link and write-permission checks reject foreign candidates.
Acquired candidates close on validation or wrapper-construction refusal; the
original parent and stream descriptors close only after known calls join.
Substituted directory/disposer owners refuse before SDK disposal, including
during an actual pending writer. Windows keeps the existing pathname behavior.
Explicit Azure bootstrap additionally binds the selected log directory to the
original verified-recovery root descriptor before calling the logging factory.
`LoggingRecoveryBinding` retains original root/directory identities and initial
file signatures. Root-level development logs and one direct environment
subdirectory are supported. Binding rechecks original directory membership and
known-file readback; the constructor duplicates/opens through that borrowed root,
never re-adopting a pathname. Missing/changed known active files and unadopted
existing files refuse before append. An absent active file may be exclusively
created; a genuinely absent environment directory may be exclusively created
and parent-flushed with mode0700. An unadopted existing directory cannot seed.
The selected factory no longer performs a separate pathname mkdir; legacy and
unbound defaults retain it. Production binding requires UID1000, not a test UID.
The original recovery owner is retained by application shutdown; substitution
before/during joining refuses before SDK disposal. Owned directory/stream FDs
close without disposing the borrowed recovery root.
This validates initial recovered authority only. Subsequent external file changes,
log durability/inventory/latest projection, complete recovered/external source
coverage and private snapshots remain unverified. It does not fix the unresolved
backup-before-SDK order or certify arbitrary concurrent namespace mutation.

After actual owning-IB terminal projections and real publisher closure, Azure
cleanup preflights every retained store set before disposing any. Original
store/registry/path/binding and publisher/outbox owners are rechecked. A foreign
handle or pending transaction keeps registered-set closure unverified without
rolling back or partially disposing the other sets.
Closed-store read-only inventory hashes every retained table/schema, including
unknown history, blobs and WITHOUT ROWID tables.
Native nonfinite REAL values use explicit signed source-digest tags, preserving
unknown history without weakening the publisher's finite-JSON validation.
Known local metadata, unverified sources and unsupported tables are
distinguished; absent stores and unidentified trade/metric rows remain explicit.
Inventory readback validates
the actual adopted candidate and never reopens a sealed writer. Closed-journal
fingerprinting likewise remains read-only and requires the registered set closed.
Strict trade reconciliation uses retained trade/account identities, not numeric
local-row fallbacks; legacy export behavior/history is unchanged.
These are registered-set and structural-inventory boundaries, not all external
writers/readers, source-to-outbox coverage, strict delivery, consistent WAL/SHM
or private Gateway backup and stop-receipt proof.
The embedded Uvicorn server does not take the CLI's signals or cancel active
requests to simulate joining. CLI signals retain one shutdown task and restore
only owned handlers; replacements are preserved and rejected. These joins do
not certify all writers, broker terminal closure, source completeness or backup.
Warmup outcomes and MARKET_START embeds distinguish preparation/E0/exit management
from entry readiness: healthy CAD preparation with verified E0 is still degraded
for entry admission and reports its actual uncommissioned reason. The legacy
scalar return remains available for protection/ordinary exits. Already broker-held
ENTRY orders are not canceled by these guards and can still fill; fresh all-client
reconciliation and separately approved cutover must resolve them before any new
owner/session admission. No blind protection cancellation or FX-loss flattening is
authorized by these diagnostic gates.
The superseding approved `SOFTWARE_USD` policy keeps IBKR's reviewed CAD base
but converts authoritative whole-account native NLV/AvailableFunds to USD for
software E0, sizing, headroom and daily-loss checks. Stock prices, stops,
notionals, trade price-P&L/R and software risk budgets are USD; percentages/caps
are unchanged. Native amounts/currencies, account scope, observation availability
and original decision FX remain in the snapshot/journal. CAD cash FX movements
therefore affect USD-equivalent daily loss; the earlier native-CAD loss policy
is superseded. Missing/mismatched native NLV/funds labels fail closed; cash is
never substituted for funds or added again to total NLV. Actual expected-account
`CashBalance` ledger rows retain CAD/USD labels when available; cross-account
`All` rows are ignored. Aggregate `SettledCash` is not a per-currency breakdown,
so that unavailable breakdown stays `None`.

`common/risk/valuation.py` freezes decision FX from the existing broker client's
owned USDCAD tick-by-tick BidAsk stream: midpoint, explicit pair orientation,
maximum 5-second broker-market age, maximum 10-bps spread, real-time type 1 and
receipt no later than decision time. USDCAD is CAD per USD: divide CAD totals by
midpoint; a reverse CADUSD quote is USD per CAD and multiplies. Money is not
rounded before sizing/loss comparisons; existing whole-share floors remain.
Account-summary totals are observed broker values (updates about every three
minutes); response completeness/availability is not their market-mark timestamp.
That unknown as-of stays unknown, separate from actual FX market/receipt time.
USD-normalized observed CAD totals are not commissioned for reliable admission.
The risk manager and broker reject new CAD-base entries without a bypass flag;
the orchestrator cannot use this uncommissioned observed loss to flatten inherited
positions. Diagnostic sizing/loss calculations and verified E0 storage remain
available, but do not authorize trading. Existing protective/EOD/manual-flatten
paths remain available. A separately approved bounded broker-report comparison
and explicit acceptance of the mark/as-of contract are still required.
Five shared tick slots leave four stock slots while
FX streams; live entitlements/capacity are still unverified. USD-base/USD stock
valuation uses rate 1 without requesting FX. The execution journal retains
immutable decision FX, native NLV/funds and normalized USD/initial-risk evidence before
transmission; new transmissions recheck FX freshness. Historical missing units
are not relabeled, and historical FX is not reused for new sizing.

The existing parity/backtest engine lacks the CAD cash/FX account path: even a
USD-normalized E0 does not establish full-account replay parity. Cooldown and
offline replay explicitly refuse the CAD-base/unknown path.
Cooldown still saves broker bars and reports unclassified price-R/FX evidence,
not a matched session. Recorded-decision isolated sizing diagnostics can use
USD E0 with original conversion evidence; this is not full multi-currency simulation. Full account
parity remains an acceptance/design gate before unattended arming. No FX cash
trade, account reset, currency-label change, source probe or new login is added.
The linked live account supplies the paper base; paper cannot independently
choose another base. No live/paper base change is performed. CAD-to-USD E0 must
be available before open: flat/no fills cannot prove late USD E0 because FX moves.

Settings are organized into logical groups:

```python
from vibe.trading_bot.config.settings import AppSettings

settings = AppSettings()  # Loads from environment

# Trading configuration
settings.trading.symbols  # List of trading symbols
settings.trading.initial_capital  # Starting capital
settings.trading.use_stop_loss  # Enable stop loss

# Data configuration
settings.data.yahoo_rate_limit  # Requests per second
settings.data.bar_intervals  # Bar intervals to track

# Cloud configuration
settings.cloud.enable_cloud_sync  # Enable cloud sync
settings.cloud.cloud_provider  # Cloud provider type

# Notifications
settings.notifications.discord_webhook_url  # Discord integration
settings.notifications.notify_on_trade  # Alert on trade execution

# App settings
settings.environment  # development/production
settings.log_level  # DEBUG/INFO/WARNING/ERROR
settings.health_check_port  # Health server port (default 8080)
settings.shutdown_timeout_seconds  # Graceful shutdown timeout
```

### Environment Variables

```bash
# Trading settings
export SYMBOLS='["AAPL", "GOOGL", "MSFT"]'
export INITIAL_CAPITAL=10000
export FINNHUB_API_KEY="your-api-key"

# Data settings
export YAHOO_RATE_LIMIT=5
export DATA_CACHE_TTL_SECONDS=3600

# Cloud settings
export ENABLE_CLOUD_SYNC=true
export CLOUD_PROVIDER="azure"

# Phase 5 Notifications
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."
```

### IB monetary and operational data

- `BROKER__IB_CURRENCY` is the instrument/order currency (for example `USD` for QQQ).
- `BROKER__IB_ACCOUNT_BASE_CURRENCY` is the account base currency (the reviewed paper account uses `CAD`). It is required to resolve IB values reported as `BASE`; a missing value remains unknown rather than being labeled USD.
- `BROKER__IB_MODEL_CODE` scopes IB account-wide P&L (blank means the whole account), and `BROKER__IB_ACCOUNT_DATA_TIMEOUT_SECONDS` bounds account/P&L reads.
- `BROKER__IB_EXECUTION_DB_PATH` stores the local durable IB order/execution journal (default `./data/local/ib_executions.db`).
- Account snapshots keep balances from a bounded IB account-summary request and source realized/unrealized P&L from IB's supported `reqPnL` account/model feed, cancelling each subscription after use. Account-wide P&L is labeled only with the resolved account base currency.
- IB execution and commission callbacks are journaled by `execId` before in-process consumers run. The default empty `ib_insync` commission placeholder is not treated as a report: commission is ready only when a populated report has the matching `execId`. Late callbacks and the broker's historical fill cache update the same durable execution across restart. Startup hydrates restored open orders into lifecycle monitoring so later partial/full fills update trade and strategy state, while duplicate-symbol submissions remain blocked.
- Partial entry/retry fills update one logical trade's cumulative quantity and weighted entry. Partial closes retain broker, strategy, and dashboard state with the remaining quantity; the trade closes only after the broker position is flat. Per-order close watermarks are committed atomically with trade updates so restart recovery and late commission callbacks cannot reapply a persisted partial close.
- After the executor and strategy initialize, durable executions are replayed through per-execution lifecycle watermarks. This reconstructs open/closed trades and managed strategy positions after a crash without double-applying entry or close fills.
- Execution rows are keyed by broker execution ID. Partial fills remain separate, retries/restarts are idempotent, missing metrics are rebuilt from durable execution rows, and `TRADE_CLOSED` remains a lifecycle event without generating another execution metric.
- Position P&L recalculated from instrument prices is labeled in instrument currency; broker-provided account-base P&L remains separate. Missing source currencies stay unknown.
- New authoritative equity P&L observations carry `broker` provenance and P&L schema version 2. Historical rows without provenance remain unknown and are never relabeled as broker values.
- Slippage version 2 uses a timestamped live IB tick-by-tick BidAsk quote for market/stop orders and the submitted limit for limit orders. Delayed, frozen, undated, or stale IB quotes are rejected as execution benchmarks. Historical version-1 slippage remains stored but is invalid for execution-quality analysis.

Dashboard retention defaults:

- Published outbox rows: 7 days, deleted in batches of 500; pending, publishing, failed, and dead-letter rows are never pruned. A durable publication ledger prevents pruned execution events from being recreated on restart, while the non-prunable per-aggregate version-watermark table keeps allocation monotonic across prune/restart and concurrent local publishers. Every changed payload is an immutable ordered successor; older unpublished versions are permanently superseded, and an in-flight predecessor must finish before its successor can publish. Supabase must return the matching conflict identity and submitted version before an upsert is acknowledged. Only a valid strictly newer matching row is credited as a stale fence; unknown/empty/malformed responses remain failures, not delivery or verified remote supersession.
- Raw equity snapshots: 14 days.
- Five-minute equity snapshots: through 90 days.
- Daily final snapshots: beyond 90 days.
- Non-poll event snapshots are retained. Equity bucketing uses `America/New_York` by default. Late observations advance an aggregate close only when newer, and daily promotion discovers every historical intermediate granularity so bucket-size configuration changes cannot strand old aggregates. Aggregate upsert and source deletion are separate idempotent outbox commands; local source rows are removed only after both remote operations are confirmed. Supabase deletion acknowledgement requires a same-session authenticated `GET` confirming that none of the targeted snapshot IDs remain (`limit=1`); failed/malformed readback leaves the command retryable.

Configure these through `DASHBOARD__LOCAL_RETENTION_DAYS`,
`DASHBOARD__OUTBOX_PRUNE_BATCH_SIZE`, `DASHBOARD__EQUITY_RAW_RETENTION_DAYS`,
`DASHBOARD__EQUITY_FIVE_MINUTE_RETENTION_DAYS`,
`DASHBOARD__EQUITY_BUCKET_MINUTES`, and `DASHBOARD__EQUITY_MARKET_TIMEZONE`.

## Phase 5: Orchestration and Deployment Features

### Market Calendar Integration (Task 5.1)
Market-aware trading with pandas_market_calendars:
- Automatic market hours detection
- Holiday and early close handling
- Next open/close time queries
- Support for multiple exchanges (NYSE, NASDAQ, etc.)

### Discord Notifications (Tasks 5.2-5.5)
Real-time trade notifications with formatting:
- Order notification payloads (ORDER_SENT, ORDER_FILLED, ORDER_CANCELLED)
- Discord embed message formatting with colors
- P&L and slippage calculations
- Token bucket rate limiting (5 req/2s compliance)
- Async notification queue with retry logic

### Cloud Sync Service (Task 5.6)
Automatic database backup and synchronization:
- Support for Azure Blob Storage and AWS S3
- Compression before upload
- Sync metrics tracking (success rate, last sync time)
- Automatic download on startup if cloud is newer

### Health Monitoring (Task 5.7)
System health tracking and reporting:
- Component health aggregation
- Error tracking and reporting
- Heartbeat logging (configurable interval)
- Health check endpoints (liveness, readiness, startup probes)
- Status queries for external monitoring

### Main Orchestrator (Task 5.8)
Complete trading loop coordination:
- Component initialization in correct order
- Market-aware trading cycles (sleep during off-hours)
- Error handling with component isolation
- Graceful shutdown with position closure
- Backtesting support

### CLI Entry Point (Task 5.9)
Command-line interface with multiple commands:
```bash
# Start live trading
python -m vibe.trading_bot run

# Run backtest for date range
python -m vibe.trading_bot backtest --start 2026-02-01 --end 2026-02-05

# Validate configuration
python -m vibe.trading_bot validate-config

# Show current status
python -m vibe.trading_bot show-status

# Help
python -m vibe.trading_bot --help
```

### Docker Containerization (Task 5.10)
Production-ready containerization:
- Multi-stage build for optimized image size
- Non-root user for security
- Health checks integrated
- Memory limit: <512MB
- Proper signal handling (exec form ENTRYPOINT)
- JSON logging for container log aggregation

## Testing

Comprehensive test suite with 107+ tests:

```bash
# Run all Phase 5 tests
pytest vibe/tests/trading_bot/core/test_scheduler.py
pytest vibe/tests/trading_bot/notifications/
pytest vibe/tests/trading_bot/core/test_health_monitor.py
pytest vibe/tests/trading_bot/storage/test_sync.py
pytest vibe/tests/e2e/test_full_cycle.py

# Run with coverage
pytest vibe/tests/trading_bot/ --cov=vibe.trading_bot --cov-report=html

# Focused operational-data requirements
pytest vibe/tests/trading_bot/test_operational_data_requirements.py
```

Test coverage includes:
- Market scheduler: 19 tests (market open/close detection, holidays, schedules)
- Notification payloads: 15 tests (validation, serialization, P&L calculations)
- Message formatter: 11 tests (formatting, colors, field layout)
- Rate limiter: 21 tests (burst, blocking, refilling, concurrent access)
- Discord notifier: 11 tests (queueing, rate limiting, webhook handling)
- Health monitor: 16 tests (aggregation, error tracking, health endpoints)
- Cloud sync: 12 tests (upload, download, compression, metrics)
- E2E integration: 16 tests (orchestrator lifecycle, full trading cycle)

## Quick Start

### Local Development

```bash
# Install dependencies
pip install -e vibe/trading_bot/

# Configure environment
export SYMBOLS='["AAPL"]'
export INITIAL_CAPITAL=10000
export FINNHUB_API_KEY="your-key"
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/..."

# Run backtest
python -m vibe.trading_bot backtest --start 2026-02-01 --end 2026-02-05

# Start live trading (with mock exchange)
python -m vibe.trading_bot run

# Check status
python -m vibe.trading_bot show-status
```

### Docker Deployment

```bash
# Build image
docker build -t trading-bot:latest .

# Run container
docker run \
  -e SYMBOLS='["AAPL","GOOGL"]' \
  -e INITIAL_CAPITAL=50000 \
  -e DISCORD_WEBHOOK_URL="..." \
  -v ./data:/app/data \
  trading-bot:latest run

# Or use docker-compose
docker-compose up
```

## Architecture Highlights

- **Modular Design**: Each component is independent and testable
- **Async/Await**: Non-blocking I/O for data fetching and notifications
- **Thread-Safe**: SQLite connection pooling, thread-local storage
- **Rate Limiting**: Automatic API compliance with token bucket algorithm
- **Error Resilience**: Graceful degradation when components fail
- **Monitoring**: Health checks and metrics for observability
- **Cloud-Ready**: Container-native with health probes and log streaming

## Environment Variables

# Additional Notifications
export DISCORD_WEBHOOK_URL="https://discord.com/..."

# App settings
export ENVIRONMENT=production
export LOG_LEVEL=INFO
export HEALTH_CHECK_PORT=8080
```

### .env File

Create a `.env` file in the project root:

```bash
ENVIRONMENT=development
LOG_LEVEL=DEBUG
SYMBOLS=["AAPL", "GOOGL", "MSFT", "AMZN", "NVDA"]
INITIAL_CAPITAL=10000.0
FINNHUB_API_KEY=your_api_key_here
ENABLE_CLOUD_SYNC=false
```

## Usage

### Basic Service Setup

```python
from vibe.trading_bot.core.service import TradingService
from vibe.trading_bot.config.settings import get_settings

# Get settings
settings = get_settings()

# Create service
service = TradingService(config=settings)

# Register shutdown handlers
def cleanup():
    print("Cleaning up...")

service.register_shutdown_handler(cleanup)

# Start service (blocks until shutdown signal)
service.start()
```

### Logging

```python
from vibe.trading_bot.utils.logger import get_logger, log_with_context

# Get logger
logger = get_logger(__name__)

# Basic logging
logger.info("Trading started")
logger.warning("Low capital")
logger.error("Connection failed")

# Logging with context
log_with_context(
    logger,
    "info",
    "Trade executed",
    symbol="AAPL",
    quantity=100,
    price=150.0,
)
```

### Trade Management

```python
from vibe.trading_bot.storage.trade_store import TradeStore
from vibe.common.models import Trade

# Create store
store = TradeStore(db_path="./data/trades.db")

# Insert trade
trade = Trade(
    symbol="AAPL",
    side="buy",
    quantity=100,
    entry_price=150.0,
)
trade_id = store.insert_trade(trade)

# Update trade
store.update_trade(trade_id, exit_price=155.0, status="closed")

# Query trades
trades = store.get_trades(symbol="AAPL", status="closed")
stats = store.get_pnl_stats(symbol="AAPL")
```

### Metrics Tracking

```python
from vibe.trading_bot.storage.metrics_store import MetricsStore

# Create metrics store
metrics = MetricsStore(db_path="./data/metrics.db")

# Record metrics
metrics.record_metric(
    metric_type="trade",
    metric_name="pnl",
    metric_value=150.0,
    dimensions={"symbol": "AAPL", "strategy": "orb"}
)

# Aggregate metrics
daily_pnl = metrics.aggregate_metrics(
    metric_type="trade",
    metric_name="pnl",
    aggregation="sum",
    start_time="2024-01-15T00:00:00",
    end_time="2024-01-16T00:00:00",
)

# Get statistics
stats = metrics.get_metric_stats(
    metric_type="trade",
    metric_name="pnl",
)
```

### Service Logs

```python
from vibe.trading_bot.storage.log_store import LogStore

# Create log store
log_store = LogStore(db_path="./data/logs.db", retention_days=3)

# Insert logs
log_store.insert_log(
    level="INFO",
    logger="app.trading",
    message="Order submitted",
    extra_data={"order_id": "12345"}
)

# Query logs
logs = log_store.get_logs(level="ERROR", limit=100)

# Clean up old logs (3+ days)
deleted = log_store.cleanup_old_logs()
```

### Health Checks

```python
from vibe.trading_bot.api.health import set_health_state, app
import uvicorn

# Update health state
set_health_state(
    is_alive=True,
    websocket_connected=True,
    recent_heartbeat=True,
)

# Start health check server (on port 8080 by default)
if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
```

#### Health Check Endpoints

- `GET /health/live` - Liveness probe (200 if alive)
- `GET /health/ready` - Readiness probe (200 if ready to trade)
- `GET /metrics` - Prometheus-compatible metrics
- `GET /health/state` - Full health state (internal use)

Example responses:

```bash
# Liveness
curl http://localhost:8080/health/live
# {"status":"alive","timestamp":"2024-01-15T10:30:45.123456"}

# Readiness
curl http://localhost:8080/health/ready
# {"status":"ready","timestamp":"...","checks":{...}}

# Metrics
curl http://localhost:8080/metrics
# {"status":"ok","timestamp":"...","uptime_seconds":3600.5,"metrics":{...}}
```

## Database Schemas

### Trades Table

```sql
CREATE TABLE trades (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    quantity REAL NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,
    entry_time TEXT NOT NULL,
    exit_time TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    pnl REAL,
    pnl_pct REAL,
    strategy TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX idx_symbol ON trades(symbol);
CREATE INDEX idx_strategy ON trades(strategy);
CREATE INDEX idx_status ON trades(status);
CREATE INDEX idx_entry_time ON trades(entry_time);
```

### Metrics Table

```sql
CREATE TABLE metrics (
    id INTEGER PRIMARY KEY,
    metric_type TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    dimensions TEXT,
    timestamp TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_metric_type ON metrics(metric_type);
CREATE INDEX idx_metric_name ON metrics(metric_name);
CREATE INDEX idx_timestamp ON metrics(timestamp);
```

### Service Logs Table

```sql
CREATE TABLE service_logs (
    id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    logger TEXT NOT NULL,
    message TEXT NOT NULL,
    extra_data TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_timestamp ON service_logs(timestamp);
CREATE INDEX idx_level ON service_logs(level);
CREATE INDEX idx_logger ON service_logs(logger);
```

## Testing

Run all trading bot tests:

```bash
pytest vibe/tests/trading_bot/ -v

# Run specific test file
pytest vibe/tests/trading_bot/test_config.py -v
pytest vibe/tests/trading_bot/test_storage.py -v
pytest vibe/tests/trading_bot/test_service.py -v
pytest vibe/tests/trading_bot/test_health.py -v
```

## Thread Safety

All storage components use thread-local connections and locking:

- `TradeStore`: Thread-safe concurrent reads and writes
- `MetricsStore`: Thread-safe metric recording
- `LogStore`: Thread-safe log insertion

Safe to use in multi-threaded scenarios without external synchronization.

## Performance

### Database Optimization

- Indexes on frequently queried columns (symbol, status, timestamp)
- Connection pooling with thread-local storage
- Batch operations for bulk inserts
- Configurable database timeout (default 30s)

### Logging

- Rotating file handler (10MB max, 5 backups)
- JSON formatting for structured logging
- Separate file handlers per logger
- Console output for human readability

## Dependencies

Core dependencies:
- `pydantic>=2.0` - Settings validation
- `fastapi>=0.104` - Health check API
- `uvicorn>=0.24` - ASGI server
- `structlog>=23.2` - Structured logging
- `pytz>=2023.3` - Timezone handling

Development dependencies:
- `pytest>=7.0` - Testing framework
- `pytest-asyncio>=0.21` - Async test support
- `httpx>=0.24` - HTTP client for tests

## Phase 1 Completion Checklist

- [x] Task 1.1: Project Structure Setup
- [x] Task 1.2: Configuration System
- [x] Task 1.3: Logging Infrastructure
- [x] Task 1.4: SQLite Trade Store
- [x] Task 1.5: Metrics Store
- [x] Task 1.6: Service Log Store with Retention
- [x] Task 1.7: Graceful Shutdown Infrastructure
- [x] Task 1.8: Health Check Server

All 121 tests passing with 100% code coverage for core components.

## Phase 6: Dashboard and Monitoring

Comprehensive real-time monitoring dashboard with REST API, WebSocket support, and interactive UI.

### Components

1. **FastAPI REST Endpoints** (`dashboard/api.py`)
   - GET /api/account - Account summary (capital, P&L, statistics)
   - GET /api/positions - Open positions with unrealized P&L
   - GET /api/trades - Trade history with pagination and filtering
   - GET /api/metrics/performance - Win rate, Sharpe ratio, drawdown, profit factor
   - GET /api/health - System health status (uptime, errors, connectivity)

2. **WebSocket Server** (`dashboard/websocket_server.py`)
   - ConnectionManager for managing multiple WebSocket clients
   - Real-time broadcasting of:
     - Trade executions
     - Position updates
     - Metrics updates
     - Account changes
     - Health status changes

3. **Chart Generation** (`dashboard/charts.py`)
   - P&L equity curve visualization
   - Trade distribution by symbol
   - Win rate pie chart
   - Drawdown analysis
   - Monthly performance summary
   - All charts use Plotly with interactive features

4. **Streamlit Dashboard** (`dashboard/app.py`)
   - Account summary with metrics cards
   - Performance indicators (win rate, Sharpe, drawdown)
   - Health status monitoring
   - Open positions table with real-time P&L
   - Trade history with pagination
   - Interactive performance charts
   - Auto-refresh capability (5-60 second intervals)
   - Responsive design with dark theme

### Key Features

- **Real-time Updates**: WebSocket broadcasting to multiple connected clients
- **REST API**: Clean HTTP endpoints for dashboard data access
- **Performance Optimized**: Indexed database queries, pagination support
- **Comprehensive Testing**: 97 unit tests covering all functionality
- **Deployment Ready**: Docker support, Streamlit Cloud compatible
- **Error Handling**: Graceful error messages and fallbacks

### Testing Coverage

- 34 API endpoint tests
- 29 WebSocket server tests
- 34 chart generation tests
- Total: 97 tests passing

### Dependencies Added

- `fastapi>=0.104` - REST API framework
- `uvicorn>=0.24` - ASGI server
- `websockets>=11.0` - WebSocket protocol
- `streamlit>=1.28` - Dashboard UI
- `plotly>=5.0` - Interactive charts

## Next Steps

Phase 7 will implement:
- Advanced analytics and risk metrics
- Trade journal with notes and analysis
- Strategy performance comparison
- Real-time alerts and notifications integration
- Mobile-responsive dashboard improvements
- Export functionality (CSV, PDF reports)

## License

Part of the Strategy Lab Trading Bot project.
