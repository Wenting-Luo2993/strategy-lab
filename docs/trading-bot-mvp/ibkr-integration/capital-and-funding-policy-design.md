<!-- taskboard
{"id":"capital-funding-design","title":"Configurable capital and funding policies","projects":["execution-quality","live-reliability"],"status":"current","kind":"plan","reviewed":"2026-12-15"}
-->
# Configurable capital and funding policies

## Status and scope

Implementation was approved after the original December 14 design. This
document imports that design into the source branch and records the implemented
contracts and remaining release/actual-account gates. The implementation and
synthetic/native qualification were released in main
`e874babc225f1252897dee7aa8afb488dec4aead` after parent-reviewed ordinary PR12
and exact-head/main CI. The coordinator subsequently captured and privately
replayed one real account observation, described below. This is **not an
operationally qualified policy switch or successful cold commissioning**.
The execution roadmap tracks those separately.

The goal is one implementation, then startup configuration-only selection of
`account_total`, `usd_equity` or `cad_equity` for a new authorized PAPER session.
The current session and default configuration retain whole-account sizing.
This work is separate from the Docker 29 image-identity change.

A feature flag cannot supply missing broker data, create USD funding, authorize
trading or bypass commissioning. LIVE trading, validation orders, automatic FX,
account resets, larger symbols/risk limits and changed ORB execution semantics
are out of scope. Use the existing TWS socket API and owning adapter, never a
competing Client Portal/API login or account subscription.

## What IBKR actually returns

TWS delivers asynchronous callbacks, not one atomic JSON account object.
Amounts are strings with account, tag and currency fields; ib_insync provides
equivalent objects. These values and identifiers are entirely synthetic:

```python
accountSummary(101, "DU_EXAMPLE", "NetLiquidation", "100000.00", "CAD")
accountSummary(101, "DU_EXAMPLE", "AvailableFunds", "30000.00", "CAD")
updateAccountValue("NetLiquidationByCurrency", "60000.00", "USD", "DU_EXAMPLE")
updateAccountValue("NetLiquidationByCurrency", "20000.00", "CAD", "DU_EXAMPLE")
updateAccountValue("CashBalance", "10000.00", "USD", "DU_EXAMPLE")
updateAccountValue("SettledCashByDate",
                   "20261214:8000.00;20261215:10000.00", "USD", "DU_EXAMPLE")
```

| Source | Evidence | Important boundary |
| --- | --- | --- |
| Account summary / summary end | Native NLV, AvailableFunds, BuyingPower; `$LEDGER:ALL` cash tags | Maximum two active requests; completion is not an atomic mark timestamp |
| Account updates / download end | Currency NLV, CashBalance, ExchangeRate, SettledCashByDate, AccountReady, portfolio | One single-account subscription; observe the existing owner's initial download |
| Positions, executions, fees, open orders | Exposure, ownership, corrections, obligations, reservations | Reconcile asynchronous sources, account and order lifetime |
| Timestamped CAD/USD bid/ask | Causal software conversion | Not the ledger ExchangeRate and never an FX order |
| reqPnL | Account/model diagnostics | Different resets; not the currency/sleeve ledger |

`AccountEvidence` and `AccountMetric` retain explicit account, account-wide
segment, blank model, currency, metric, generation, aware receipt time and
initial completion. Broker mark time remains unknown. Only exact supported
tags are accepted; segment/model/other-account totals cannot substitute.
`BASE` is a duplicate/presentation row, never another currency asset.
Monetary parsing uses finite Decimal values, preserves negative liabilities
and valid zero, and refuses missing/conflicting/unsupported values.
AccountReady=false, incomplete downloads and generation changes block use.

Account summary/updates are generally three-minute/change-driven. Neither
request completion nor a new FX quote makes embedded security marks fresh or
synchronized. `SettledCashByDate` amounts are cumulative: never sum dates or
use a future credit today. A broker date alone does not establish intraday
settlement. Actual pinned Gateway capabilities must be observed.

## Historical baseline and evidence limits

At source `9dfeeeafce080f3f417bc5f1f9c02d09c6400dde`, inspected December 14,
the adapter requested `$LEDGER:ALL` and retained scoped currency cash but did
not populate currency NLV or settlement schedules. Existing optional
`settled_cash_balances` was not evidence that the broker supplied that field.
`SoftwareUSDValuation` intentionally accepted native whole-account totals,
not currency components. The settings distinguished contract currency from
account-base currency but did not select a capital sleeve.

The implementation adds evidence alongside that existing whole-account path;
it does not relabel a currency component as an account total. No actual
account information was obtained by this source work. Cash is not equity;
AvailableFunds is not settled USD; a positive balance does not prove a
cash-only account permission or borrowing prevention.

## Startup configuration and supported matrix

Use the existing BrokerSettings environment namespace:

```dotenv
BROKER__CAPITAL_POLICY_V2_ENABLED=false
BROKER__CAPITAL_PROFILE=account_total
BROKER__CAPITAL_FRACTION=1
BROKER__FUNDING_POLICY=broker_available_funds
```

These are reviewed startup settings, not hot switches or entry grants.
`capital_fraction` must be greater than zero and at most one. A disabled gate
with any nondefault selection is an error. Unknown names, auto-conversion,
LIVE accounts, non-CAD/USD base, non-USD execution and model portfolios refuse.
The independent existing PAPER/ownership/session acceptance controls remain.

| Profile with enabled gate | broker_available_funds | settled_usd_cash |
| --- | --- | --- |
| account_total | Supported existing whole-account broker-capacity contract | Explicitly refuses current uncapped entry routes |
| usd_equity | Supported conditional on observed complete USD/CAD coverage and sleeve reconciliation | Same explicit refusal |
| cad_equity | Supported conditional on observed complete USD/CAD coverage and sleeve reconciliation | Same explicit refusal |

The cash-only selector is an honest fail-closed contract, **not a functioning
no-borrowing execution mode**. Existing market and stop-market entries have
no proven finite maximum debit. No buffer can guarantee no overdraft.
Bounded execution, qualified settlement/fee reserves and account permissions
would require further implementation/review before permitting such entries.
`broker_available_funds` retains its existing limitations and is not a
no-borrowing/no-broker-conversion promise. No auto-FX toggle exists.

## Capital selection and durable tracking

`account_total` selects authoritative native whole-account NLV normalized to
USD. `usd_equity` selects USD NetLiquidationByCurrency, not cash or a
presentation-currency total. `cad_equity` selects CAD
NetLiquidationByCurrency converted to USD.

Synthetic example: 60,000 USD equity plus 20,000 CAD equity at 0.75 USD/CAD
gives 75,000 total, 60,000 USD-origin and 15,000 CAD-origin USD risk capital.
At an illustrative 0.5% trade-risk fraction those imply 375, 300 and 75 USD
before other caps. These are not changes to the selected ruleset's risk.

At the normal authorized pre-open E0, `CapitalAllocation` persists policy/hash,
scope, source units/times, causal FX, whole-account E0, allocated USD E0 and
initial CAD/USD cash. Currency coverage must reconcile to whole USD NLV
within max(1 USD, 0.1% of NLV); that gate is not a bound on mark-age/error.
Nonpositive selected equity, excess allocation or missing evidence refuses.

Currency/fractional allocations then use a **USD risk-allocation sleeve**:
original allocation plus owned execution cash deltas and currently marked
owned USD stocks, net of known USD commissions. Latest corrections replace,
not add to, original executions. Account/client/order-lifetime ownership is
verified against the durable journal. Missing/late fees block further entry
until reconciled. Portfolio/position and CAD/USD cash mismatches, unsupported
assets, manual trades or unexplained flows block instead of being adopted.
No top-up, external-flow credit, automatic conversion or E0 recreation exists.
A CAD-origin allocation therefore does not disappear when it buys a USD stock.

This is allocation origin, not isolated collateral or CAD-denominated economic
exposure. Full-fraction account_total retains broker-total accounting. For
every mode, whole-account E0/current loss, margin, liquidity, ownership,
protection, entry authority and selected five-symbol limits remain in force.
The active policy/selected E0 is exposed in orchestrator portfolio status;
funding headroom is explicitly unknown until the current entry recheck.

Sleeve admission sums every simultaneous durable nonterminal entry leg,
including OCA legs, subtracts reconciled fills and retains uncertain sends.
Only actual Filled/Cancelled/ApiCancelled acknowledgements release a terminal
reservation. These are admission-price notional reservations, **not guaranteed
maximum cash-debit reservations**. Native transmission rechecks exact policy,
allocation, account generation/event sequence, quantity, ownership, cash and
remaining sleeve headroom immediately before send. Evidence/policy failure
does not disable owned exits or protective orders.

## Source boundaries and offline qualification

```mermaid
flowchart LR
    A["Owning IB callbacks and execution journal"] --> B["Scoped account evidence"]
    B --> C["Capital profile and durable USD allocation"]
    B --> D["Funding and whole-account safety"]
    C --> E["Existing position sizing"]
    D --> F["Final native entry recheck and reservations"]
    E --> F
    F --> G["Existing guarded USD stock adapter"]
```

Pure money/evidence, policy and sleeve arithmetic live in `vibe/common/models`
and `vibe/common/risk`; broker I/O stays in the existing adapter. Existing
settings, portfolio risk snapshot, warmup, exchange, sizing evidence and
execution journal are reused, not replaced by a plugin framework.

Synthetic tests cover the six selector combinations, signed/zero/missing
values, BASE/scoping/readiness/generation, FX and coverage, cumulative
settlement, CAD-origin stock fills, partial fills/corrections/late fees,
manual flows, all-leg reservations and final-boundary refusals. Native tests
exercise actual durable risk-file persistence/restart and same-session
policy mismatch without resetting whole-account E0/loss limits. Native
commissioning tests use temporary Linux ownership/modes and synthetic
Docker/Blob/broker transport, never an actual VM/account.

## Configuration-only later-session selection

Full AppSettings hashing remains unchanged; no capital field is excluded.
Adding default fields changes the exact settings hash across this release,
even with the rollout gate off. Old recovery/cold-login proof is not silently
valid for the new runtime. Same-session changes refuse and keep original E0,
history and halt state. Turning a gate off is not recovery.

First-install `commission()` still requires virgin roots, no owner and absent
daily/bootstrap policies. It is not a shortcut for an established host.
The **separate root-reviewed stopped-history route** selects the fixed
`/etc/strategy-lab/azure-capital-requalification.json`. Its top-level object
has exactly `commission` and `transition`. The latter binds schema 1,
attempt/deadline, complete source/target runtime and settings snapshots,
exact paused/unarmed source owner, authenticated recovery manifest/checksum,
later eligible target session, complete stopped-history digest and explicit
stopped-history review.

Only capital fields and fresh same-policy/account CAD acceptance may differ
in settings; ruleset/calendar/host/account/currency/execution controls cannot
change. The source full hash is retained even when historical settings lack
the new fields. The helper verifies the complete authenticated predecessor
backup, original application-stop/receipt chain, actual stopped original
containers and unchanged retained history at repeated boundaries. Fresh
target cold logins must prove the complete exact target runtime/settings.
Deadline is at most 15 minutes; ordinary market-window/watchdog/abort controls
still apply. Simultaneous first-install/requalification root selections refuse
without precedence; the fixed abort route remains available.

The output is only a target **candidate cold-login proof**. It does not update
the cloud owner, daily policy, boot binding, credentials, grant, active session
or E0. Independent root review/adoption and the existing full
snapshot/restore/owner reconciliation and fresh unarmed operator-session
procedure remain required. Do not clear journals or reuse dated acceptance
to make a switch work. Helper installation/migration restrictions still apply;
this is not a new installer bypass for an unsupported commissioned predecessor.
Actual later-session switching must still be demonstrated on the original
host before it is called operationally qualified.

## Protected actual Azure PAPER validation

After normal reviewed-main image/helper release, use only supported
commissioning/requalification controls on the approved original Azure host.
The existing isolated `core.commission_probe`, not a second broker launcher,
observes the owner's initial account-update download, a completed/cancelled
summary request, actual flat positions/no open orders and timestamped FX.
It is bounded, disconnects on failure and never submits, cancels, converts,
flattens, resets, creates trading stores or samples session E0.

Each phase mounts only its owner-only private capture directory at
`/commission/private`. `account-capture.json` is exclusive, mode 0600,
unaliased, size-limited to 2 MiB and callback-limited to 4,096 rows.
Parent is mode 0700 owned by the probe UID. Raw callbacks, identifiers and
amounts remain private, outside logs/Git/taskboard/CI; generated Gateway
files also remain private and excluded from recovery. Timeout/exception
output is fixed metadata, never a broker body or raw exception message.
The existing 15-minute supervisor lifetime bounds capture, not retention;
the operator retains or securely removes the specific private files under
the applicable private-evidence retention policy.

After disconnect, run the **released** offline replay module as the private
file owner, in the already approved host/image context, never by injecting a
script around policy. Example paths are synthetic:

```text
python -B -m vibe.trading_bot.core.account_capture --capture /private/account-capture.json --capabilities-only
python -B -m vibe.trading_bot.core.account_capture --capture /private/account-capture.json --expected /private/expected.json
```

Both inputs must be original regular mode-0600 owner files, not aliases.
Capabilities output is a fixed boolean allowlist. Replay reconstructs parsed
evidence from original raw callbacks, verifies completion/generation/flatness
and normalized equality, and compares all three independently calculated
profile expectations. Expected result values are private strings, e.g.
`{"account_total":{"selected_usd":"75000.00"},"usd_equity":{"selected_usd":"60000"},"cad_equity":{"selected_usd":"15000.00"}}`
for the synthetic fixture above. Missing dependent evidence produces an
explicit `{"refused":true}` for that profile, not zero/total fallback.
Replay stdout reports only schema/match/profile-count metadata; exit 1 means
private review is required. Do not print the expected-result file.

Actual protected capture/replay remains the coordinator/operator's task.
A flat capture does not prove nonzero holdings, every account type,
settlement semantics, borrowing prevention, fills or execution acceptance.
Synthetic negative cases are not actual broker qualification. Never place
an order merely to complete the matrix.

### December 15 actual single-capture replay (coordinator-owned)

The coordinator reports independently matching raw callbacks, native summary
and causal FX expectations at **2026-12-15T01:40:43.027364Z** on the original
Azure VM, using released e874 in a separate native Python3.12.3 no-network
namespace. A genuine missing-pandas import initially failed; the coordinator
diagnosed it and pinned pandas3.1.2/numpy2.4.6/pydantic2.14.4 to independently
observed stopped-image versions before replay. That environment repair is not
proof that the actual image's Python3.11 execution was tested.

`account_total` succeeded; `usd_equity` and `cad_equity` both correctly refused.
Completed/ready account evidence, timestamped FX and a USD settlement schedule
were available. USD/CAD currency-equity and currency-cash capabilities were
absent, and the current entry debit remained unbounded. Both owning updates
and the completed mixed `$LEDGER:ALL` summary lacked
`NetLiquidationByCurrency`, `CashBalance` and `ExchangeRate`; base-CAD
`NetLiquidation` and `TotalCashValue` existed, and updates included
`SettledCashByDate` for BASE/CAD/USD. Independent FX evidence is distinct from
an absent ledger `ExchangeRate`.

This proves missing dependent currency evidence **in that capture**, not that
IBKR can never supply ledger fields. It is not three successful allocations,
nonzero asset/fill/fee/reservation qualification, cash-only acceptance,
new-session switching or cold-recovery acceptance. No new login or policy mode
was used for replay. Originals and independent expected values remain protected;
no raw identifiers or financial values are reproduced here.

## Acceptance, release and rollback

Pre-merge native qualification of `38e2346` reproduced an additional host
preflight hazard: root `git status --porcelain` returned clean while refreshing
a stale stat cache and replacing a UID-1000 mode-0600 index with a root-owned
index. The commissioning subprocess helper replaced its environment and
dropped the caller's `GIT_OPTIONAL_LOCKS=0`. It now sets that value explicitly.
A native-root regression through the actual helper proves clean status
preserves index ownership, mode and bytes despite an unchanged tracked file's
refreshed mtime. This is disposable local qualification and recurrence
prevention, not a fresh VM/account acceptance or deployed incident resolution.

The coordinator's actual9d-to-e874 installation subsequently exposed a different
immutability defect: first invocation added22source `.pyc` files because
isolated Python ignores the environment's bytecode flag. The original tree
`c518cf58802c29eb67e2ac17a2819d28eca8b358b45034eb30644f5fb0b72ecc`
became
`218fb4afa0ad1ee48d338efe8696f4e3b2a4e397dbb2a378656c9d17c7b61ce9`.
The coordinator independently reconstructed the exact original by excluding
only added caches/cache directories and verified every code object against
retained source and its original path; all other bytes/modes were unchanged.
The augmented physical tree stayed unchanged through the later private replay.

The follow-up source adds explicit interpreter `-B` to both installed wrappers
and the direct watchdog launch. Real native daily/abort wrapper subprocess tests
failed before the fix and pass afterward; separate cache and aborted-attempt
refusals are synthetic native qualification, not host migration. The finite
[e874 migration contract](../../../deploy/ibkr-docker/README.md#exact-e874-retained-cache-migration-separate-root-review)
retains both physical/original pins, the old committed9d-to-e874 record and all
failed attempt/history/cache evidence. It requires separately reviewed expired,
aborted, stopped and unowned state under the lifecycle lock, with fresh target
read-only checks before either wrapper changes. No actual follow-up installation
or successful second login/cold candidate is claimed here.

Local qualification first refused newly added source caches at the existing
inventory gate, then exposed a bytewise marshal comparison difference in an
unchanged Werkzeug venv cache. The finite e874-only repair first reconstructs
the independently pinned exact original physical tree, then checks complete
code objects and every recursive original filename against trusted source.
Marshal reference/interning encoding is not code identity. All other installed
bytes stay pinned and historical9d/796 comparison remains unchanged. These were
failed local migration qualifications and source corrections, not successful
host transitions or permission to accept modified dependencies.

The same source follow-up adds a finite schema3 stateless shutdown profile for
the exact pinned vendor image. Plain0/143 verification and schema2 stay intact;
every exit1 observation instead needs fresh broker-proved original-process
identity, successful exact-ID supported stop, pinned controls, bounded
SIGTERM15/stop/die1 daemon events, no restart/OOM/SIGKILL, and exact anchored
shutdown/IBC-exit1 lines from both log streams. Two independent cold logins
must still have identical account/runtime and exact empty-snapshot evidence.
Shared recovery validation binds the new profile/hash. It neither claims
application-graceful shutdown nor persistence of excluded opaque settings.

The coordinator's old b722 observation established only historical fixed
substring flags, not this new full-line witness. The old attempt remains
aborted; future genuine observations must satisfy the new contract. Native
synthetic capture/validator tests are not actual host acceptance. No Docker
health status or actual IBC jar version was established: the profile uses the
recent read-only account proof, original live process and exact image/control
hashes, not a fictional health status or today's upstream Dockerfile version.
Source review additionally reproduced valid Docker RFC3339Nano precision being
rejected and a helper-entry timestamp incorrectly refreshing an older completed
probe. UTC precision0-9 now normalizes to exact integer nanoseconds; the original
successful probe's recorded-ID/image `FinishedAt` is captured before logs/file
operations and must remain within five seconds of our stop request. Actual-flow
synthetic delayed-log and delayed-proof-persistence cases refuse without a
second login/candidate. Repeated local migration readbacks also reject late
daily/boot policy creation before either control publication.

#### Prepublication local follow-up qualification

The broad native five-module host-package/commissioning/daily/guarded-stop/
requalification run passed **399 cases, no skips** at
`17866a13732e9cdc3959c6b4192a97337853c576`. This predates the three source-review
corrections above; it is **not** a full-suite result for the final source.
At reviewed `5ed7a3ceb4558b525b4c4941b10461f77a4d3993`, the complete four-module
commissioning/daily/guarded-stop/requalification suite passed **298 cases**;
focused wrapper/code/cache/final-readback tests passed **34 cases**; and
full-history native actual9d-to-e874-to-target integration, code comparison
and final-readback selectors passed **17 cases**, all without skips. The last
two selections overlap and must not be added as unique coverage.

These are disposable Ubuntu24.04/root/Python3.12.3 tests with real historical
Git installers/preparers, offline locked native wheels, real isolated wrapper/
target-interpreter subprocesses and a parser-only Compose executable. The
historical migration integration replaces only the target child's external
quiescence call; separate native cases exercise that verifier with synthetic
VM/cloud/container transports. Controlled-stop flows also use synthetic
transports, not real daemon/broker observations. No Docker daemon, cloud account,
protected financial capture, new login, CI, publication or host action was used.
The source22 inventory remains22. Its canonical immutable Git-blob digest is
`c60a7b03cf171a3594a84dd9ed159b29c19bc321e39558d888756fcb3fc6b1a3`
for **both5ed7 and93f**. Compute SHA256 of
`json.dumps({path: SHA256(git show SHA:path bytes)}, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()`
for exactly that revision's preparer `SOURCES`, not checkout bytes.

**Provenance correction:** the earlier93f document/handoff incorrectly reported
`99bda041bdd7f291cbf457bf34e0f8ca5b30602e7d9c7e926ca2dc4a08743d54`.
That is the Windows working-tree digest with `core.autocrlf=true`: all22 files
differed from their immutable Git blobs only by CRLF checkout line endings;
normalizing CRLF to LF reproduced every blob exactly. The mistaken claim is
retained here as a correction and is **not accepted release provenance**.
Independent Git-blob recomputation also reproduced the frozen9d20 digest
`7a8cbccda2455373ac03b796cd31c29ca953b512d038d314f88473de35ec8449`.
No executable/test change is part of this correction.

The expanded native baseline took1549.80seconds (25m49.80s), exceeding the
host-package CI job's old20-minute budget. Only that job's timeout is raised
to35minutes; selectors, tests, gates, other jobs and all operational deadlines
remain unchanged. This accommodates coverage, not skips, dispatch or bypass;
normal final exact-head CI is still required.

#### PR13 normal-CI failure and bounded fixture correction

The ordinary [PR13](https://github.com/Wenting-Luo2993/strategy-lab/pull/13)
publication used exact head
`5d2b5285801edf9077a106f3619e4283ca08adb9` against released `e874`.
Its automatically triggered
[run49451307323](https://github.com/Wenting-Luo2993/strategy-lab/actions/runs/49451307323)
**failed**: the native host-package step reported28failed/102passed/2errors
in719.14seconds, and the subsequent native commissioning step was skipped.
The guardrails and Azure-runtime jobs passed; that does not qualify the failed
source head. The failed runner used Ubuntu24.04 image20261129.29.1 and
CPython3.12.16, not the earlier local Python3.12.3 qualification.

Two independent fixture problems were investigated without changing installed
helper code, historical verifier bytes or any acceptance predicate:

- The raw wrapper-test venv inherited activation-script permissions, unlike
  real `build_release`, which already restricts directories/bin files to0755
  and other files to0644. The failed runner's exact public
  [image build script](https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/scripts/build/configure-system.sh)
  recursively sets `/opt` to0777 after toolset installation in the pinned
  [build order](https://github.com/actions/runner-images/blob/ubuntu24/20261129.29/images/ubuntu/templates/build.ubuntu-24_04.pkr.hcl);
  Python's venv copies activation-template permissions. A separate
  exact3.12.16/private-mount reproducer established
  mode0777, UID0, one link, a regular file and a canonical path, then observed
  actual `tree_digest` refusal. Installer-equivalent restrictive normalization
  passed. The original CI traceback did not retain stat values: those metadata
  are reproduced observations, not a fictional original CI stat capture.
  The disposable wrapper fixture now normalizes exactly as the real installer,
  exercising both0644 and0777 activation inputs without relaxing `root_path`.
- Strict legacy marshal-byte comparisons failed inside the long-lived pytest
  interpreter. The same unchanged physical actual9d fixture passed fresh
  isolated verification on exact3.12.16 through **both** the current verifier
  and immutable historical e874 verifier, yielding the same tree
  `15087ff409c9d5ed8fdd955fd8c03d5a725e3ed01bc0d5028bc6ad5fd7396706`.
  This reproduces execution-context-sensitive marshal reference state, not
  changed source/cache contents or permission to relax historical comparison.
  Only fixture calls now run the real selected verifier in a fresh `-I -B`
  process against the same physical installation, source and exact pins,
  matching the real standalone CLI boundary. Child failures retain their
  subprocess cause/stderr; deliberate source, bytecode, permission and inventory
  mutations must still refuse through that same route.

The first corrected-fixture trial exposed four setup errors in the local
exact-runtime driver: its inherited `PYTHONPATH` made historical non-isolated
pip consider dependencies outside the new venv already satisfied, followed by
an isolated import failure. Removing that driver-only environment leak while
loading pytest only in the parent fixed this reproducer contamination; no
installed dependency/source behavior was changed. The next targeted exact3.12.16
run passed10cases, including real9d migration, frozen e874 migration, wrapper
permission inputs and four malicious-fixture refusals.

The first full corrected-fixture3.12.16 module run reported137passed/1failed
in1549.73seconds. The remaining failure was a new child-context gap: the
deploy-user-owned a50 forward fixture deliberately gives only the parent
process exact-repository Git trust while retaining an explicitly untrusted
`BUILD_ENV`. The isolated verifier initially lost that parent trust and correctly
refused `git show` for dubious ownership. That fixture now explicitly passes
only its existing three exact-repository Git configuration entries to its
verifier child. The separate untrusted-command128 assertion, empty global
configuration, forward/backward/non-descendant ancestry checks and all product
predicates stay intact. All three ownership cases then passed on3.12.16.
A broader preceding3.12.3 selection passed57cases with no skips; it predates
this last fixture-context correction and is not final full-module acceptance.
The complete final fixture module then passed **138cases, no skips**, on
exact3.12.16 in1421.06seconds. Final3.12.3 ownership/wrapper/actual9d/e874/
malicious-verifier selectors passed **15cases, no skips**, in380.73seconds.
These overlap earlier selections and are not additive unique coverage.
The native clone ran the final test-file bytes against the unchanged reviewed
product blobs at5d2b; this is local qualification, not exact-new-head normal CI.
Product/frozen verifier bytes, source22 digest, historical inventories, CI
selectors and all operational predicates/deadlines remain unchanged.
Candidate review precedes any push; renewed exact-head normal CI remains
required after authorized publication.
No actual helper migration, Gateway stop, broker login or financial acceptance
follows from these disposable tests.

Source acceptance requires default parity, policy matrix, causal scope/unit
checks, correction/fee-safe sleeves, native durable restart/final-send
refusals, unchanged first-install restrictions and separate exact-target
transition success/refusals. Normal CI/review qualifies the source candidate.
Reviewed-main release, original-host protected capture and actual operational
switch qualification are separate tasks in the execution roadmap.

Rollback must preserve/reconcile owned exposure, history and exact authority;
no flag flip, history deletion, expired proof or baseline reset is a rollback.
No operation described here independently grants production permission.

## References

Official TWS documentation reviewed for the original December 14 design:

- [Account summary, ledger flags and limits](https://www.interactivebrokers.com/docs/tws-api/doc/accounts/summary)
- [Account updates, currency NLV, readiness and settlement](https://www.interactivebrokers.com/docs/tws-api/doc/accounts/updates)
- [P&L feeds and reset semantics](https://www.interactivebrokers.com/docs/tws-api/doc/accounts/pnl)

Project context: [execution roadmap](../../taskboard/execution-quality.md),
[Azure design](2026-12-05-azure-scheduled-paper-bot-design.md),
[deployment runbook](../../../deploy/ibkr-docker/README.md).
