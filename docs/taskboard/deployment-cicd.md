<!-- taskboard
{"id":"cicd-roadmap","title":"Deployment CI/CD roadmap","projects":["deployment-cicd"],"status":"current","kind":"roadmap","reviewed":"2026-11-14"}
-->
# Deployment CI/CD roadmap

## First-run commissioning source candidate (December 14, 2026)

The released796 first-install flow cannot create its own required Gateway
restore evidence without violating virgin trading-root and current-session
guards. The separate bounded read-only commissioning candidate and explicitly
versioned stateless recovery contract are documented in the
[canonical deployment runbook](../../deploy/ibkr-docker/README.md#first-run-azure-commissioning).
The original file-classified v1 contract remains supported and unchanged.
Local source evidence must not be reported as host acceptance.

The local implementation was qualified from
its own offline Git bundle on native Ubuntu24.04/Python3.12.3:574 deployment/probe
tests passed with no skips, plus6 affected exact796/a50 migration cases passed.
The earlier complete native helper suite passed75 cases; its sole old a50
fixture incorrectly used the new20-source inventory and was corrected to the
explicit historical inventory, then passed in the6-case rerun. Windows passed387
with263 platform skips; those skips are not native evidence. Actual standalone
Compose2.34.0 parsed synthetic literal quotes/dollars through the cache action's
Azure raw overlay. The cache action was not run against a real engine.

The actual public IBC3.24.2 `ibcstart.sh` was separately executed against an
isolated fake Java process: TERM propagated and retained exit143, with the
child reaped. Vendor script SHA256:
`cb070b4c1c0034f5feec32de5bad028d34db1cff91b82e0d431284c9c5a2bc85`.
This is process-contract evidence, not an actual Gateway/container/login.
Native regressions preserve that original exit state, reject hard kill/OOM,
exercise safe fresh-intent archival and actual UID1000 read-only metadata access.
The commissioner accepts the unchanged real hydrator's mode0400 password and
mode0600 environment files, not a synthetic all0600 approximation. Native
commissioning fixtures invoke the actual hydrator with synthetic values and
reject a writable password, read-only environment or publicly readable file.

```taskboard-task
{"id":"cicd-first-run-source","title":"Qualify bounded first-run Gateway commissioning source","project":"deployment-cicd","status":"done","milestone":"Supervised first session","note":"Local implementation from base796 qualified with574 native deployment/probe passes and6 affected native migration passes, real hydrated credential modes, actual Compose raw parsing and isolated vendor TERM143 evidence. Read-only commissioning, fixed abort/watchdog, expired-intent archival and cache-only image preparation preserve virgin daily trading roots. Source-only: no live-host operation, cache pull, broker login or unattended arming performed.","acceptance":"Committed local source passes focused actual probe and native disposable shell/permission/helper/stop/restore regressions; exact base/head, tested blob identities and remaining operational gates are reported.","reviewed":"2026-12-14","depends_on":[],"refs":["cicd-roadmap"]}
```

```taskboard-task
{"id":"cicd-first-run-host-proof","title":"Review actual Gateway recovery proof before initial session binding","project":"deployment-cicd","status":"waiting","milestone":"Supervised first session","note":"Coordinator reports normal PR15/main281 CI passed after prior590native qualification, then guarded Observe refused singleton labels before Prepare. Bounded diagnostics confirm all six original full inspect records, four helper trees and three aborted controls/histories unchanged; inherited labels are genuine, correct commission identity and full independent digest match. Actual VM checkout/helper stay27. Local protocol-only label correction passes37focused/414complete native cases; await separate source review and operator-assertion correction before any rollout decision. No Prepare/install/image/login/policy change/retry occurred. Genuine two-login/stop proof, protected evidence review and current unarmed day-specific grant remain unproved; minimum supervised path first, currency-specific allocations second.","acceptance":"Actual matching released host produces independently reviewed genuine cold-login recovery evidence with untouched virgin trading roots; only then bind a reviewed exact initial trading session without arming unattended operation.","reviewed":"2026-12-15","depends_on":["cicd-first-run-source","cicd-azure-commission-config-sigpipe","cicd-azure-main27-forward-migration","cicd-azure-main27-inherited-labels"],"refs":["cicd-roadmap","gateway-evidence","azure-scheduled-paper-design"]}
```

The [reliability specification](../trading-bot-mvp/ibkr-integration/reliability-testing-product-spec.md)
defines the staged gates. At this review, `.github/workflows/` contains Pages
deployment and deployment guardrails, not the proposed full bot-regression gate.

```taskboard-task
{"id":"cicd-httpx","title":"Repair the dashboard API test-harness incompatibility","project":"deployment-cicd","status":"ready","milestone":"Reliable test baseline","note":"34 existing tests use the removed httpx.AsyncClient(app=...) argument. They were excluded from the identity release's 758-test passing run, not silently counted as green.","acceptance":"Migrate the affected test transport pattern and demonstrate the full intended gate without this exclusion.","reviewed":"2026-11-14","depends_on":[],"refs":["reliability-spec","gateway-evidence"]}
```

```taskboard-task
{"id":"cicd-required-tests","title":"Wire bot regressions into CI and define required checks","project":"deployment-cicd","status":"backlog","milestone":"PR regression gate","note":"Reuse existing tests before adding infrastructure. Branch protection configuration is a separate explicit setting, not implied by adding YAML.","acceptance":"Broker/shared-code changes trigger appropriate tests without production secrets; document required-check enforcement and demonstrate a failing change blocks promotion.","reviewed":"2026-11-14","depends_on":["cicd-httpx"],"refs":["reliability-spec"]}
```

```taskboard-task
{"id":"cicd-integration","title":"Add simulated deployment and recovery failure gates","project":"deployment-cicd","status":"backlog","milestone":"Behavioral integration","note":"Exercise unsafe legacy ownership, PendingCancel, partial failures and restoration without touching the Oracle VM.","acceptance":"Unsafe deployment state is rejected before mutation; bot-only updates preserve Gateway ownership and uncertain cancellations cannot authorize duplicate exits.","reviewed":"2026-11-14","depends_on":["cicd-required-tests"],"refs":["reliability-spec"]}
```

```taskboard-task
{"id":"cicd-release-evidence","title":"Standardize approved-release verification evidence","project":"deployment-cicd","status":"backlog","milestone":"Release assurance","note":"The deploy harness is already used. The remaining work is a repeatable evidence contract and gate, not unattended production deployment.","acceptance":"Tie release revision, migration checks, health layers and fresh broker observations to a retained report, with explicit failed and unobserved outcomes.","reviewed":"2026-11-14","depends_on":["cicd-integration"],"refs":["reliability-spec","gateway-evidence"]}
```
