# Local Backtest Research Viewer

Dependency-light, local-only inspection for the schema v10+ research SQLite
database. The server uses Node's built-in `node:sqlite`; the browser receives
only allowlisted JSON views and static HTML/CSS/MJS.

For cross-device continuation, see the
[2026-10-16 backtest handoff](../../docs/backtest-research-summaries/2026-10-16-backtest-handoff.md),
including current status, remaining work, and a reproducible synthetic preview.

## Runtime

Use **Node.js 22.13.0 or newer**. `tools/backtest-research-viewer/.node-version`
pins the minimum LTS baseline. Node 22.13.0 is where `node:sqlite` stopped
requiring the experimental command-line flag and includes the `DatabaseSync`
read-only API used here. Node still labels the module a release candidate
(Stability 1.2), so the viewer deliberately uses only this small, tested API
surface. The tool's `package.json` enforces the minimum. Prefer an LTS release
(Node 22.13+ or Node 24+); newer non-LTS releases also satisfy the API floor.

## Run

From the repository root:

```powershell
npm --prefix tools\backtest-research-viewer install
node tools\backtest-research-viewer\server.mjs
```

The database resolves exactly like the Python research store:

1. `RESEARCH__DB_PATH`
2. `RESEARCH__DATA_DIR\research.sqlite3`
3. OS-local application data (`%LOCALAPPDATA%\strategy-lab\research.sqlite3`
   on Windows)

Choose a different database only when the process starts:

```powershell
node tools\backtest-research-viewer\server.mjs --db C:\local\research.sqlite3
```

For the current ORB programme on Windows, select its actual recording database,
not an older preview snapshot:

```powershell
$researchDb = python -B -c "import os; from pathlib import Path; print((Path(os.environ['LOCALAPPDATA']) / 'strategy-lab' / 'orb_edge_2026.sqlite3').resolve())"
node tools\backtest-research-viewer\server.mjs --db "$researchDb"
```

Resolve the path using the same Python runtime that records experiments:
Windows Store Python can redirect application data into its package
`LocalCache`. Node cannot see that redirection through the nominal
`%LOCALAPPDATA%` path.

The configured database path is visible in the viewer header. A copied
snapshot does not receive new experiments; changing `--db` requires restarting
the viewer. The research writer's `--research-db` and viewer's `--db` must
refer to the same file to see subsequent writes.

Open `http://127.0.0.1:4178`. `--port` may select another local port.
`--host` accepts loopback values only.

## Reading guide

The header has a **Guide** toggle and a **Take the tour** button.

- With the guide on, small **?** hints sit next to each panel heading. Click one
  to see what the panel shows, how to read it and where to dive deeper.
- **Take the tour** steps through every visible panel in the current view.
- Each detail dialog has a **Tour this view** button for the experiment or run on screen.
- The toggle is remembered in the browser's `localStorage` (`backtest-viewer.guide`).
  The guide is on by default. Press Escape to close a bubble.

The guide text lives in `public/guide.mjs` (`GUIDE_STEPS`). Most steps target a panel by
its exact heading text. `tests/guide.test.mjs` fails if a heading is renamed and its
guide step is left behind.

## Experiment-first review

The primary explorer lists **controlled experiments**, not unrelated segment
runs. A nested walk-forward experiment declares its parameter axes and candidate
values, objective, fixed reference configuration and complete split plan.
Opening it shows a dialog sized to 90% of the viewport, with a fold overview,
then aligned training/validation candidate
comparisons, the validation selection rationale and the one frozen test result.
Every linked segment opens the existing chart/trade dialog; closing it leaves
the experiment dialog in place, including its scroll position and expanded folds.
The experiment dialog has its own scroll area and a persistent close button;
Escape closes the topmost dialog. The flexible analysis workspace is no longer
mounted or loaded in the local viewer.

```powershell
python scripts\run_nested_walk_forward.py `
  --symbol QQQ --dev-start 2023-01-03 --dev-end 2023-12-29 `
  --oos-start 2024-01-02 --oos-end 2024-06-28 `
  --axis orb_minutes=strategy.orb_duration_minutes:5,15,30 `
  --record-runs --experiment-title "ORB duration comparison"
```

Schema v11 adds `research_experiments` and explicit many-to-many
`research_experiment_runs` membership. Each invocation has a distinct study ID;
deduplicated segment runs may belong to multiple experiments. Membership is
recorded during evaluation, before a final report exists. Interrupted studies,
inconclusive folds, failed candidates and recording gaps remain visible.
Finalized study definitions/results are immutable. The driver stays free of I/O.

**Training is not a hidden performance shortlist:** it evaluates and checks all
declared candidates. Validation uses the connected-plateau medoid and freezes
the chosen setting before test. Experiment check outcomes and stored segment-run
lifecycle states are distinct and labelled separately. A missing run validation
report is shown as **Not validated**, never a reassuring green pass.

`--record-test-only` retains the experiment's candidate comparison summaries but
omits training/validation trade/equity drill-downs. Missing summaries, untested
settings, reserved final holdout and display bounds are explicit; no partial
fold set is presented as a stitched OOS result.

Older runs have no experiment identity. They remain in **Individual segment
runs & ungrouped history**, without guessing membership from dates, notes or
parameter similarity. Schema v10 databases remain readable, with an explicit
empty experiment view until migrated by a writer. Viewing never migrates or
rewrites a database. Synthetic demo studies use `synthetic_demo/v1` and are
visibly labelled as UI fixtures, not research evidence.

## Study panels

Experiments whose definition `kind` is `fixed_rule`, `paired_comparison`,
`platform_validation` or `condition_diagnostic` get a dedicated panel (other experiments keep the
walk-forward view):

- outcome badge, evidence-role banner ("Exploration: cannot confirm."), the
  pooled or paired estimate with its interval, minimum edge and MDE;
- cumulative R and drawdown, net R histogram, by-year, by-symbol, exit reasons,
  MAE/MFE scatter, cost sensitivity and labelled-diagnostic condition terciles;
- programme trial counts and, for validation studies, a pass/review badge.

Condition diagnostics have no new simulation runs. Their panel displays the
source-experiment link, original protocol and disclosed ATR-seed erratum,
exact three contrasts, frozen symbol cutoffs, missing-data coverage, condition
cells, every recorded robustness slice and advance-rule decisions. Frozen
diagnostic cutoffs keep their full stored precision. The panel does
not request or fabricate filtered equity, R-series or excursion charts.

Fixed-rule experiment details also show an upfront per-symbol performance
table: net expectancy and its recorded interval, equity Sharpe, maximum
drawdown and calendar-day duration, net-dollar profit factor and net P&L.
Equity drill-down links appear only when equity points are actually retained.
Diagnostic retention saves trades, not mark-to-market equity points: cumulative
R is not an equity curve, and missing curves/metrics remain explicitly
unavailable. Independent symbol-account Sharpes are not averaged into a
portfolio Sharpe. Profit factor uses winning net dollars divided by absolute
losing net dollars; no-loss samples are unavailable rather than infinite.

Time charts now use locally served **TradingView Lightweight Charts**; R
histograms and MAE/MFE scatter use **Apache ECharts**. No CDN or upload is
involved. Chart modules load only when a detail view needs them and release
charts/resize observers when it closes. Charts are centred, full-width, 440px
high for time series and 400px for diagnostics. Metrics use 2-4 decimal places;
stored JSON keeps its original precision.

Date inputs and pan/zoom select a window; **All history** restores it.
The four comparison charts share a live time window while dragging/zooming,
then recalculate their range metrics when the gesture settles. Crosshairs share
the same date and hovered ticker; each chart shows its own value and axis
units. Leaving a chart clears the linked crosshairs.
Initial ranges come from the complete data calendar, not the library's
pre-paint placeholder. Container and price-axis resizing preserve that range,
including on narrow panels; otherwise valid curves can appear flat or clipped.
The **All** checkbox adds the sum of every independent ticker account,
including hidden individual lines: the five $100,000 accounts start at
$500,000, and cumulative R is summed. Combined R drawdown is recalculated
from that summed curve, not added from individual drawdowns. All is not a
shared-capital portfolio backtest. Different candidates/walk-forward folds/roles
and repeated ticker accounts cannot be combined (fixed-rule symbol membership
ordinals are not temporal folds), and missing member observations are not
filled with zero or invented equity.
Calendar-year buttons show only years with data. Each selects January 1 to
December 31, clipped to the first/last available observation for partial
dataset boundary years, and recalculates the same selected-range metrics.
Cumulative R restarts at zero, and R drawdown resets its running peak.
Run equity uses the complete last-retained-observation-per-market-session
series, not a strided intraday subset. Window return/drawdown use the preceding
retained session, or recorded starting capital for the first session. Daily
drawdown does not replace the stored full-run intraday risk summary.
Partial trade input is labelled and does not produce selected-range results.
Missing retained equity remains unavailable rather than reconstructed from R.

The experiment comparison now uses a responsive 2x2 grid: daily buy-and-hold
benchmarks, cumulative R, reconstructed closed-trade equity, and drawdown in R.
Ticker checkboxes hide/show independent accounts across the grid. Benchmark
and closed-trade curves each rebase to recorded starting capital at the first
selected daily close. They are not a combined portfolio. Reconstruction uses
complete retained net P&L at exit sessions, never R or inferred position sizes.
Daily prices come from regular-session closes in the local parquet directory;
source file checksums are exported. No dividend cash flows or benchmark fees
are explicitly added. Existing source prices are continuous across the checked
AMZN, GOOGL and TSLA split dates; the viewer does not apply a second adjustment.
Stored intraday equity/risk remains distinct from these derived daily curves.
Each exported calendar stays within that member's retained equity/trade/exit
observation span, not the enclosing study dates; without equity retention it
does not claim coverage outside the observed trades. Named and unnamed
timezone-aware parquet timestamp indices are supported.
`/api/experiments/:id/daily-series` reads an explicitly prepared daily snapshot
from `daily-series\<experiment-id>.json` beside the selected research SQLite
file. This avoids price-reader stalls in Node-launched Windows processes.
Prepare it with the read-only exporter:

```powershell
python -B -m vibe.research_pipeline.daily_series --db C:\local\research.sqlite3 `
  --experiment <experiment-id> --prices vibe\data\parquet `
  --output C:\local\daily-series\<experiment-id>.json
```

Without a prepared file, the endpoint derives closed-trade/R aggregates only;
benchmark prices remain unavailable. It never reruns the trading strategy.

Experiment-to-run links stay out of the way. Each study panel ends with a
collapsed "Linked runs (N)" section listing the stored runs it recorded (symbol,
segment role, trade count, mean net R, trade dates); a run alias opens its
detail. In the other direction, run detail shows one small "Part of
<experiment>" line, and the runs list shows a small experiment link. Both
reopen the experiment. The experiment list summarises study kind, symbols and
evidence role.

Supporting read-only endpoints: `GET /api/experiments/:id/r-series`,
`GET /api/experiments/:id/excursions` (evenly sampled above 5000 trades, with
`sampled: true`) and `GET /api/programmes/:programme/trials`. Databases without
retained trades or MAE/MFE columns return `available: false`.

## Run detail

Open a run alias in the explorer for a wide, performance-first dialog inspired
by the supplied QuantConnect reference:

- Headline equity, net profit, return, total costs, trade count, win rate,
  expectancy in R, and Sharpe. Missing values stay unavailable, not zero.
- Performance: daily equity/selected-window return toggle, date inputs and
  pan/zoom, selected-window daily drawdown, session-return bars, and recorded
  full-run intraday statistics with their calculation versions.
- Trades: loaded-row P&L distribution and statistics, symbol/exit-reason and
  outcome filters, and a paginated ledger with entry/exit timestamps in their
  recorded exchange offsets. Filters operate on the loaded rows; the server's
  cap and any incomplete coverage are disclosed.
- Configuration, Validation, and Provenance & lifecycle keep parameters,
  findings, identities, checksums, retention, transitions, and publication
  status available without burying the charts. Tabs support arrow/Home/End
  keyboard navigation.

Validation findings expose their retained observed value, expected bound, and
diagnostic context in an expandable evidence panel, with recursive credential
redaction. New calculations are audited independently: expectancy against the
net R sample, and Sharpe against exchange-local session-close returns. Candidate
review flags cover extreme expectancy/Sharpe, single-session concentration
(including leave-one-out Sharpe), and almost constant nonzero returns.
These flags request investigation, not a declaration that a strategy is invalid.
Old runs are not revalidated merely by viewing them.

The role warning remains above every tab. An unlabelled run is **not** inferred
to be a test run, and a test role does not imply validation has completed.
No records are quarantined, relabelled, or deleted by opening this dialog.

Equity is a line of retained observations, not fabricated OHLC candles. X
positions reflect elapsed time, not observation index. Return uses recorded
starting capital rather than the first returned point and is not rebased when
zooming. Session returns are computed from the last full-curve observation of
each recorded session date, before display downsampling; the first session
uses recorded starting capital. If capital is unavailable that first return
and the cumulative-return chart remain unavailable. Intraday drawdown also
keeps its full-run peak when zooming, including starting capital in the peak
when available so an initial loss cannot disappear. Full-curve risk extrema are shown
separately because display downsampling can omit a trough.

Benchmark, exposure, margin, turnover, PSR, and capacity are not invented from
unrelated metrics. Missing trade/equity rows have explicit availability
messages; independent fetch errors do not blank the run summary or the other
retained-row panel.

## Security boundary

- Opens one fresh `DatabaseSync` connection per request with `readOnly: true`.
- Enforces `PRAGMA query_only=ON`, `trusted_schema=OFF`, foreign keys, and a
  bounded busy timeout.
- Does **not** use SQLite's `immutable=1` URI flag: this database is WAL-backed
  and may receive newly committed runs while the viewer is open. Claiming it is
  immutable can ignore WAL changes and contradict refresh-on-demand. Fresh
  read-only/query-only connections preserve both safety and current reads.
- Binds to `127.0.0.1` by default, rejects non-loopback bind addresses,
  non-loopback peers, and non-loopback/malformed Host headers.
- Accepts only `GET` and `HEAD`.
- Has no arbitrary SQL, database picker, upload, file-reading, mutation, or
  dynamic table/column endpoint.
- Uses parameter binding for every user filter and allowlists all sort fields,
  endpoint paths, and static assets.
- Bounds page sizes to 100 and search/filter values to 100 characters.
- Bounds detail collections (metrics/findings/lineage/artifacts) and reports
  their total/truncation state rather than materializing unbounded rows.
- Redacts credential-shaped keys and JWT/Bearer-shaped values from returned
  registry/configuration data and error surfaces. Browser-visible database and
  artifact paths are home/environment-relative or basename-only.

Schema v9 adds the `run_trades` and `run_equity_points` tables, so runs recorded
with `full` or `diagnostic` retention expose row-level trade and equity detail.
Availability is *measured* rather than inferred from the declared retention
profile: a run can claim full retention and still have no rows (recorded before
v9, or interrupted mid-recording), so the UI reports what is actually present.
Summary-retained runs continue to show counts and checksums only.
Artifact previews are available only for database-referenced,
repository-relative files that resolve beneath the checkout after symlink
resolution. Images are limited to PNG/JPEG/GIF/WebP and 5 MB; Markdown, CSV,
JSON, text, YAML, HTML, XML, and logs are rendered as escaped text and limited
to 1 MB. External, absolute, missing, oversized, and unsupported files remain
references only.

Schema v9 artifact-publication metadata is also available through
artifact-ID-addressed endpoints. Staged bytes resolve from
`RESEARCH__ARTIFACT_STAGING_DIR`, or from `artifact-staging` beside an explicit
viewer database when that variable is unset. The server verifies containment,
size, and SHA-256 before returning a bounded preview; browser requests never
provide a staging path or object key.

## Test

```powershell
node --test tools\backtest-research-viewer\tests\*.test.mjs
node --check tools\backtest-research-viewer\server.mjs
node --check tools\backtest-research-viewer\public\app.mjs
```
