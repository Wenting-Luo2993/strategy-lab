<!-- taskboard
{"id":"execution-roadmap","title":"Execution-quality measurement roadmap","projects":["execution-quality"],"status":"current","kind":"roadmap","reviewed":"2026-12-14"}
-->
# Execution-quality measurement roadmap

The [portfolio paper plan](../trading-bot-mvp/2026-11-08-portfolio-paper-trading-plan.md)
defines the measurement intent. Its old rollout estimates are not current status.
Bars alone cannot measure fill slippage. Paper fills also do not establish
real-money queue position, liquidity or execution quality.

**Configurable PAPER capital/funding source:** the user approved implementing
the [capital/funding design](../trading-bot-mvp/ibkr-integration/capital-and-funding-policy-design.md).
The active/default session remains whole-account. Parent-reviewed source was
released at e874; a coordinator-owned actual capture/private replay accepted
whole-account mode and correctly refused USD/CAD equity modes for missing fields.
Original commissioning remains aborted; this is not an operational policy switch.

```taskboard-task
{"id":"execution-capital-policy-source","title":"Review configurable capital and fail-closed funding implementation","project":"execution-quality","status":"done","milestone":"Configurable PAPER allocation","note":"Coordinator directly reviewed final source, ordinarily merged PR12 to e874babc225f1252897dee7aa8afb488dec4aead and independently accepted exact PR49427736901/main49430566815 CI. Cash-only continues to refuse current unbounded entry routes. New helper immutability/vendor-stop defects are separately tracked; no financial normalization is changed by those follow-ups.","acceptance":"Review default parity, all three profiles, separate funding refusal, correction/fee/ownership-safe durable sleeves and reservations, native restart/final-send checks, private read-only collector and separate exact-target requalification without weakening first-install restrictions.","reviewed":"2026-12-15","depends_on":[],"refs":["capital-funding-design","execution-roadmap"]}
```

```taskboard-task
{"id":"execution-capital-policy-release","title":"Release reviewed capital policy source and exact host/image identities","project":"execution-quality","status":"waiting","milestone":"Configurable PAPER allocation","note":"Source released at accepted e874; coordinator performed actual9d-to-e874 installation and first protected probe. Installed helper changed only by22independently verified source caches; Gateway exit1 correctly aborted commissioning. Await immutable-helper follow-up release/actual migration and separately qualified shutdown contract; original identities/attempt remain preserved.","acceptance":"Record actual merged main, green applicable CI and approved prepared helper/image identities; preserve frozen predecessor source inventory and migration/authority controls.","reviewed":"2026-12-15","depends_on":["execution-capital-policy-source"],"refs":["capital-funding-design","azure-scheduled-paper-design"]}
```

```taskboard-task
{"id":"execution-capital-account-qualification","title":"Privately capture and replay the actual Azure PAPER account","project":"execution-quality","status":"waiting","milestone":"Observed broker capabilities","note":"Coordinator's actual single-capture private replay matched independent raw/native-summary/causal-FX expectations at December15T01:40:43.027364Z: account_total succeeds; usd_equity/cad_equity correctly refuse missing currency evidence. Initial missing-pandas import was diagnosed and observed-image dependency versions pinned in native3.12.3/no-network replay. No new login/mode, actual image3.11 execution, nonzero fills/fees/cash-only or later-session adoption was qualified; cold commissioning remains aborted.","acceptance":"Use the released supervised probe, preserve protected raw evidence, publish only allowlisted metadata, independently compare profile/refusal results, document missing capabilities and demonstrate supported later-session exact-policy requalification/adoption without granting entry authority or resetting history/E0.","reviewed":"2026-12-15","depends_on":["execution-capital-policy-release"],"refs":["capital-funding-design","azure-scheduled-paper-design"]}
```

**December 14 UTC supervised MVP candidate:** the user selected authoritative
observed CAD whole-account totals normalized by causal FX, explicitly accepting
unknown/unbounded embedded-mark timing/error. The
[current design addendum](../trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md#supervised-paper-observed-cad-candidate-2026-12-14-utc)
records scoped, expiring paper-policy acceptance and the unchanged five-symbol
risk/loss response. Its evidence is consolidated into the existing authoritative
review task `execution-azure-cad-admission` there. This is offline candidate
integration, not source acceptance, activation or a collection session;
historical CAD parity remains unsupported, not an MVP simulator prerequisite.
Earlier full-replay/admission statements below retain their historical context.

**December 5 destination decision:** the laptop was abandoned because it was
too slow. Review the [scheduled Azure design](../trading-bot-mvp/ibkr-integration/2026-12-05-azure-scheduled-paper-bot-design.md):
the user accepted the scheduled D2as_v5/two-SSD design, existing Supabase,
Key Vault secrets/private account ID and non-secret host configuration, then
requested backtest squash and fresh-branch end-to-end preparation. Azure tasks
are in that design. Implementation/preflight is approved; specific creation,
private import, source stop/destination login and arming remain gates.
Oracle remains the source until a separately approved cutover.
Keep the five-symbol ruleset and risk limits unchanged. The
[laptop handoff](../trading-bot-mvp/ibkr-integration/2026-11-24-laptop-paper-bot-handoff.md)
and its uncompleted tasks below are retained as unselected historical work.

```taskboard-task
{"id":"execution-laptop-prepare","title":"Prepare the dedicated laptop without starting trading","project":"execution-quality","status":"backlog","milestone":"Dedicated collection host","note":"No longer selected: user abandoned the slow laptop on Dec 5 in favor of scheduled Azure planning. Not completed; retain the Nov 24 setup evidence. Prior research-PC preparations do not establish laptop readiness.","acceptance":"If this destination is selected again, record actual supported hardware/OS, non-root WSL Docker access, clean reviewed main and green guardrails, successful pinned image build/download, and approved power/reboot behavior; explicitly list remaining private-state prerequisites and stop before broker startup.","reviewed":"2026-12-05","depends_on":[],"refs":["laptop-paper-handoff","azure-scheduled-paper-design","portfolio-paper"]}
```

```taskboard-task
{"id":"execution-laptop-cutover","title":"Migrate paper collection to the laptop while preserving Oracle","project":"execution-quality","status":"backlog","milestone":"Exclusive host cutover","note":"Laptop destination abandoned Dec 5; no cutover was completed by this work. Preserve the historical plan and source. Azure cutover is a separate task with fresh approvals and exposure checks.","acceptance":"If the laptop destination is selected again, refresh exposure and preflights, verify approved source stop, privately restore complete consistent runtime state and credentials with ownership/integrity checks, then record approved laptop start and exclusive paper ownership with layered verification.","reviewed":"2026-12-05","depends_on":["execution-laptop-prepare"],"refs":["laptop-paper-handoff","azure-scheduled-paper-design","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-laptop-shakedown","title":"Observe three complete laptop collection sessions","project":"execution-quality","status":"backlog","milestone":"Forward collection readiness","note":"Not observed and no longer selected after the Dec 5 Azure pivot. More compute or startup liveness does not close upstream/parity/reconciliation incidents.","acceptance":"If the laptop is selected again, retain three consecutive complete sessions with warm-up, fresh/completed per-symbol data, reconciled positions/orders, durable matched fills/benchmarks and commissions, publication, EOD and cooldown/alerts; explain disruptions and exclusions without treating paper fills as real-money proof.","reviewed":"2026-12-05","depends_on":["execution-laptop-cutover"],"refs":["laptop-paper-handoff","azure-scheduled-paper-design","gateway-evidence","portfolio-paper"]}
```

```taskboard-task
{"id":"execution-ten-symbol-review","title":"Review ten-symbol collection after the Azure shakedown","project":"execution-quality","status":"backlog","milestone":"Collection coverage decision","note":"Still deferred until three complete sessions on the selected destination. Dec 5 Azure planning does not authorize more tickers or altered capital/concurrency limits; same-day fills remain correlated.","acceptance":"If selected, review symbol entitlements and provenance, version the exact collection universe/risk configuration, estimate constraints on fill frequency and preserve cohort separation without silently raising risk, leverage or accessing reserved research data.","reviewed":"2026-12-05","depends_on":["execution-azure-shakedown"],"refs":["azure-scheduled-paper-design","laptop-paper-handoff","portfolio-paper"]}
```

```taskboard-task
{"id":"execution-capture","title":"Implement portfolio paper capture and parity reports","project":"execution-quality","status":"done","milestone":"Instrumentation","note":"The portfolio plan records stages 1-5 implemented; the incident guide records deployed use. This is implementation evidence, not a clean sample.","acceptance":"Shared ruleset, portfolio risk, broker-side protection and daily parity/slippage capture are implemented with traceable order data.","reviewed":"2026-11-14","depends_on":[],"refs":["portfolio-paper","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-sample-audit","title":"Audit matched fills, session completeness and exclusions","project":"execution-quality","status":"ready","milestone":"Usable sample","note":"Audit existing retained data without placing trades. Missing bars, outages, identity collisions and mismatched strategy revisions need explicit exclusions, not silent averaging.","acceptance":"Report eligible sessions and matched entry/stop fills with trigger benchmark, side, timestamps, revision, commissions, missingness and exclusion reasons.","reviewed":"2026-11-14","depends_on":["execution-capture"],"refs":["portfolio-paper","gateway-evidence"]}
```

```taskboard-task
{"id":"execution-collect","title":"Accumulate a reviewed paper-execution sample","project":"execution-quality","status":"waiting","milestone":"Forward observations","note":"Elapsed calendar days are not sufficient evidence. Agree review cadence and precision/coverage requirements; current collection quality is not measured by this board.","acceptance":"Retain usable sessions with parity checks and a documented adequacy assessment; label all fills as paper observations.","reviewed":"2026-11-14","depends_on":["execution-sample-audit","reliability-session"],"refs":["portfolio-paper","orb-results"]}
```

```taskboard-task
{"id":"execution-cost-review","title":"Compare slippage tails with the resting-stop cost model","project":"execution-quality","status":"backlog","milestone":"Cost-model decision","note":"Row 10 is sensitive to extra slippage. Separate entry and protective-stop fills, adverse tails and uncertainty rather than reporting only a mean.","acceptance":"Publish distribution and uncertainty by order role, assess model sensitivity, and record whether to retain, stress or reject the assumed costs; do not claim live-money validation.","reviewed":"2026-11-14","depends_on":["execution-collect"],"refs":["orb-results","portfolio-paper"]}
```
