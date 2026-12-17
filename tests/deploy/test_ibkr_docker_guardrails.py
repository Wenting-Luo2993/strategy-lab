"""Static guardrails for the production Docker deployment (deploy/ibkr-docker).

These run in CI (.github/workflows/deploy-guardrails.yml) and locally with
`python -m pytest tests/deploy -q`. They protect invariants that a well-meaning
edit could silently break: paper-only trading, no public ports, no inline
secrets, pinned gateway image, and the deploy harness/skill staying in sync.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
DEPLOY = REPO / "deploy" / "ibkr-docker"
COMPOSE_FILE = DEPLOY / "docker-compose.paper.yml"
DEPLOY_SH = DEPLOY / "deploy.sh"
SKILL_DIR = REPO / ".claude" / "skills" / "deploy-trading-bot"
SKILL_MD = SKILL_DIR / "SKILL.md"

SECRET_NAME = re.compile(r"(KEY|SECRET|PASSWORD|TOKEN|WEBHOOK)", re.IGNORECASE)
ALLOWED_INLINE = {"TWS_PASSWORD_FILE"}


@pytest.fixture(scope="module")
def compose() -> dict:
    return yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def gateway(compose) -> dict:
    return compose["services"]["ib-gateway"]


@pytest.fixture(scope="module")
def bot(compose) -> dict:
    return compose["services"]["trading-bot"]


def _env(service: dict) -> dict:
    env = service.get("environment", {})
    if isinstance(env, list):
        env = dict(item.split("=", 1) for item in env)
    return {k: str(v) for k, v in env.items()}


def test_project_name_is_stable(compose):
    assert compose["name"] == "strategy-lab"


def test_only_expected_services(compose):
    assert set(compose["services"]) == {"ib-gateway", "trading-bot"}


def test_gateway_image_pinned_by_tag_and_digest(gateway):
    assert re.fullmatch(
        r"ghcr\.io/gnzsnz/ib-gateway:[\w.-]+@sha256:[0-9a-f]{64}", gateway["image"]
    ), "bump the gateway deliberately: tag AND digest (README 'Upgrading IB Gateway')"


def test_paper_trading_only(gateway, bot):
    assert _env(gateway)["TRADING_MODE"] == "paper"
    assert _env(bot)["BROKER__MODE"] == "paper"


def test_gateway_not_published_to_host(gateway):
    assert "ports" not in gateway, "IB API must stay on the compose network only"
    assert "network_mode" not in gateway


def test_bot_ports_bound_to_loopback(bot):
    for port in bot.get("ports", []):
        assert str(port).startswith("127.0.0.1:"), f"public port binding: {port}"
    assert "network_mode" not in bot


def test_bot_talks_to_gateway_over_compose_network(bot):
    env = _env(bot)
    assert env["BROKER__IB_HOST"] == "ib-gateway"
    assert env["BROKER__IB_PORT"] == "4004"


def test_account_identity_is_not_overridden_by_compose(bot):
    assert "BROKER__IB_ACCOUNT_ID" not in _env(bot)
    assert "DASHBOARD__ACCOUNT_ID" not in _env(bot)


def test_bot_waits_for_healthy_gateway(bot):
    assert bot["depends_on"]["ib-gateway"]["condition"] == "service_healthy"


def test_gateway_healthcheck_probes_paper_api(gateway):
    assert "4002" in " ".join(gateway["healthcheck"]["test"])


@pytest.mark.parametrize("day", ["2026-01-10", "2026-01-11", "2026-07-11", "2026-07-12"])
def test_gateway_restarts_after_ibkr_maintenance_in_est_and_edt(gateway, day):
    env = _env(gateway)
    assert env["TZ"] == env["TIME_ZONE"] == "Etc/UTC"
    for key, fmt in (
        ("AUTO_RESTART_TIME", "%I:%M %p"),
        ("TWS_COLD_RESTART", "%H:%M"),
    ):
        restart = datetime.combine(
            date.fromisoformat(day),
            datetime.strptime(env[key], fmt).time(),
            tzinfo=timezone.utc,
        ).astimezone(ZoneInfo("America/New_York"))
        assert restart.date() == date.fromisoformat(day)
        # Latest published reset ends at 02:00 ET (Saturday); allow 15 minutes.
        assert time(2, 15) <= restart.time() < time(9, 25), (
            f"{key} must follow maintenance/token reset and precede warm-up: {restart}"
        )


@pytest.mark.parametrize("service", ["ib-gateway", "trading-bot"])
def test_restart_policy(compose, service):
    assert compose["services"][service]["restart"] == "unless-stopped"


@pytest.mark.parametrize("service", ["ib-gateway", "trading-bot"])
def test_no_inline_secrets(compose, service):
    leaked = [k for k in _env(compose["services"][service]) if SECRET_NAME.search(k) and k not in ALLOWED_INLINE]
    assert not leaked, f"secret-like variables must live in secrets/*.env: {leaked}"


@pytest.mark.parametrize("service", ["ib-gateway", "trading-bot"])
def test_env_files_are_required_secrets(compose, service):
    entries = compose["services"][service]["env_file"]
    assert entries
    for entry in entries:
        assert isinstance(entry, dict) and entry.get("required") is True
        assert entry["path"].startswith("./secrets/")


def test_password_is_a_file_secret(compose):
    assert compose["secrets"]["tws_password"]["file"] == "./secrets/tws_password"


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)


@pytest.mark.parametrize(
    "path",
    [
        "deploy/ibkr-docker/secrets/trading-bot.env",
        "deploy/ibkr-docker/secrets/ib-gateway.env",
        "deploy/ibkr-docker/secrets/tws_password",
        "deploy/ibkr-docker/data/trading-bot/x.db",
        "deploy/ibkr-docker/logs/trading-bot/x.log",
        "deploy/ibkr-docker/state/tws_settings/x",
        "deploy/ibkr-docker/deploys.log",
    ],
)
def test_runtime_files_are_gitignored(path):
    assert _git("check-ignore", "-q", path).returncode == 0, f"{path} must be gitignored"


def test_secret_examples_are_tracked():
    tracked = _git("ls-files", "deploy/ibkr-docker/examples").stdout.split()
    assert set(tracked) == {
        "deploy/ibkr-docker/examples/ib-gateway.env.example",
        "deploy/ibkr-docker/examples/trading-bot.env.example",
    }
    assert not _git("ls-files", "deploy/ibkr-docker/secrets").stdout


def test_shell_scripts_executable_and_lf():
    listing = _git("ls-files", "-s", "deploy/ibkr-docker").stdout.splitlines()
    scripts = [line for line in listing if line.endswith(".sh")]
    assert any(line.endswith("deploy/ibkr-docker/deploy.sh") for line in scripts)
    for line in scripts:
        mode, _, _, path = line.split(maxsplit=3)
        assert mode == "100755", f"{path} must be committed executable"
        assert b"\r\n" not in (REPO / path).read_bytes(), f"{path} has CRLF line endings"


def _deploy_actions() -> set[str]:
    text = DEPLOY_SH.read_text(encoding="utf-8")
    match = re.search(r"^\s*(status\|[\w|-]+)\)", text, re.MULTILINE)
    assert match, "could not find the action list in deploy.sh"
    return set(match.group(1).split("|"))


def test_deploy_actions_documented_in_skill():
    skill = SKILL_MD.read_text(encoding="utf-8")
    actions = _deploy_actions()
    assert actions == {
        "status", "check", "bot", "gateway", "rollback-bot", "recover-dashboard-metrics", "stop",
        "azure-stop", "azure-stop-check", "azure-resume", "azure-session-check",
        "azure-commission", "azure-commission-abort", "azure-commission-cache",
    }
    for action in actions:
        assert f"deploy.sh {action}" in skill, f"SKILL.md does not document 'deploy.sh {action}'"


def test_skill_frontmatter():
    text = SKILL_MD.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "SKILL.md needs YAML frontmatter"
    meta = yaml.safe_load(match.group(1))
    assert meta["name"] == SKILL_DIR.name
    assert len(meta["description"]) <= 1024
    assert "deploy" in meta["description"].lower()


@pytest.mark.parametrize(
    ("preflight_result", "confirmation_result", "stop_result", "running", "inspect_result", "expected_stops", "success"),
    [
        (0, 0, 0, "false", 0, 2, True),
        (1, 0, 0, "false", 0, 0, False),
        (0, 1, 0, "false", 0, 0, False),
        (0, 0, 1, "false", 0, 1, False),
        (0, 0, 0, "true", 0, 1, False),
        (0, 0, 0, "false", 1, 1, False),
    ],
)
def test_stop_preserves_resources_and_aborts_before_gateway_on_failure(
    preflight_result, confirmation_result, stop_result, running, inspect_result, expected_stops, success,
):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is required for deployment behavior validation")
    text = DEPLOY_SH.read_text(encoding="utf-8")
    body = re.search(r"^do_stop\(\) \{\n.*?^\}", text, re.MULTILINE | re.DOTALL)
    assert body
    script = f"""
set -euo pipefail
COMPOSE=(docker compose -f paper.yml)
BOT=strategy-lab-trading-bot
GW=strategy-lab-ib-gateway
SCRIPT_DIR=/deploy
acquire_lock() {{ :; }}
preflight() {{ return {preflight_result}; }}
confirm() {{ return {confirmation_result}; }}
warn() {{ :; }}
step() {{ :; }}
ok() {{ :; }}
record() {{ printf 'record:%s\\n' "$*"; }}
die() {{ echo "$*" >&2; exit 1; }}
git() {{ echo test-revision; }}
docker() {{
  if [[ "$1" == inspect ]]; then
    echo {running}
    return {inspect_result}
  fi
  printf 'docker:%s\\n' "$*"
  return {stop_result}
}}
{body.group(0)}
do_stop
"""
    result = subprocess.run([bash, "-c", script], capture_output=True, text=True, timeout=10)
    stops = [line for line in result.stdout.splitlines() if line.startswith("docker:")]
    assert len(stops) == expected_stops
    assert stops == [
        f"docker:compose -f paper.yml stop --timeout 60 {service}"
        for service in ["trading-bot", "ib-gateway"][:expected_stops]
    ]
    assert (result.returncode == 0) is success
    assert ("Stack stopped" in result.stdout) is success
    assert ("record:stop ok" in result.stdout) is success


def test_deploy_script_guards():
    text = DEPLOY_SH.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text
    assert "EUID -ne 0" in text, "deploy.sh must refuse to run as root"
    assert "git pull -q --ff-only origin main" in text
    assert "--no-deps" in text, "bot redeploys must not recreate the gateway"
    assert "in_market_hours" in text


@pytest.mark.parametrize(("activated", "remote", "fault"), [
    (True, "offline", None), (True, "advanced", None),
    (True, "offline", "partial"), (True, "offline", "missing"),
    (True, "offline", "checkout"), (True, "offline", "dirty"),
    (True, "offline", "branch"), (True, "offline", "docker"),
    (True, "offline", "legacy"), (True, "offline", "foreign"),
    (True, "offline", "secrets"), (True, "offline", "config"),
    (True, "offline", "disk"), (True, "offline", "market"),
    (False, "current", None), (False, "advanced", None), (False, "offline", None),
])
def test_actual_azure_stop_shell_keeps_all_guards_without_activated_remote_fetch(activated, remote, fault):
    """Full shell entry; real local Git and disposable command/transport doubles only."""
    if sys.platform != "linux":
        pytest.skip("Native Bash UID, permissions and Git process behavior")
    uid, gid = (1000, 1000) if os.getuid() == 0 else (os.getuid(), os.getgid())
    identity = {"user": uid, "group": gid, "extra_groups": ()} if os.getuid() == 0 else {}
    with tempfile.TemporaryDirectory(prefix="sl-stop-shell-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        repo, tools, records = (root / name for name in ("repo", "tools", "records"))
        for path in (repo, tools, records):
            path.mkdir()
        if os.getuid() == 0:
            os.chown(repo, uid, gid)
            os.chown(records, uid, gid)
        deploy = repo / "deploy" / "ibkr-docker"
        deploy.mkdir(parents=True)
        environment = {
            "PATH": f"{tools}:/usr/bin:/bin", "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0",
        }

        def git(*args):
            return subprocess.check_output(
                ["/usr/bin/git", "-C", str(repo), *args], env=environment, text=True, **identity,
            ).strip()

        def executable(path, body):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)

        trace = records / "events"
        mapping, helper = root / "etc" / "azure-host-activation.json", root / "bin" / "stop"
        script = DEPLOY_SH.read_text(encoding="utf-8")
        for old, new in (
            ("/etc/strategy-lab", str(mapping.parent)),
            ("/var/lib/strategy-lab-host-activation", str(root / "activation-state")),
            ("/usr/local/sbin/strategy-lab-azure-stop", str(helper)),
            ("/tmp/strategy-lab-deploy.lock", str(records / "deploy.lock")),
        ):
            script = script.replace(old, new)
        (deploy / "deploy.sh").write_text(script, encoding="utf-8")
        (repo / ".gitignore").write_text("deploy/ibkr-docker/secrets/\ndeploy/ibkr-docker/deploys.log\n")
        executable(deploy / "azure_stop.py",
                   f"#!/usr/bin/python3\nfrom pathlib import Path\n"
                   f"Path({str(trace)!r}).open('a').write('synthetic-stop\\n')\n")
        (deploy / "deploys.log").touch()
        (deploy / "deploys.log").chmod(0o666)
        secrets = deploy / "secrets"
        secrets.mkdir()
        for name in ("ib-gateway.env", "tws_password", "trading-bot.env"):
            (secrets / name).write_text("synthetic-only\n")
        git("init", "--quiet", "--initial-branch=main")
        git("config", "user.name", "Synthetic native test")
        git("config", "user.email", "synthetic@example.invalid")
        git("add", ".")
        git("commit", "--quiet", "--no-gpg-sign", "-m", "bound source")
        pinned = git("rev-parse", "HEAD")
        origin = root / "origin.git"
        subprocess.run(["/usr/bin/git", "init", "--quiet", "--bare", str(origin)], check=True)
        if os.getuid() == 0:
            for path in (origin, *origin.rglob("*")):
                os.chown(path, uid, gid)
        git("remote", "add", "origin", str(origin))
        git("push", "--quiet", "origin", "main")
        if remote == "advanced":
            future = git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "future main")
            git("push", "--quiet", "origin", f"{future}:refs/heads/main")
        elif remote == "offline":
            git("remote", "set-url", "origin", str(root / "unavailable-origin.git"))
        if activated:
            mapping.parent.mkdir()
            mapping.write_text(json.dumps({"state": "pending" if fault == "partial" else "completed",
                                           "release": pinned}))
            executable(helper, f"""#!/usr/bin/python3
import json, subprocess, sys
from pathlib import Path
mapping = Path({str(mapping)!r})
if not mapping.exists() or json.loads(mapping.read_text()).get("state") != "completed":
    raise SystemExit(1)
for arguments, expected in [(["rev-parse", "HEAD"], json.loads(mapping.read_text())["release"]),
                            (["branch", "--show-current"], "main"), (["status", "--porcelain"], "")]:
    if subprocess.check_output(["/usr/bin/git", "-C", {str(repo)!r}, *arguments], text=True).strip() != expected:
        raise SystemExit(1)
with Path({str(trace)!r}).open("a") as log:
    log.write("verified\\n" if sys.argv[1:] == ["--verify-host"] else "synthetic-stop\\n")
""")
            if fault == "missing":
                mapping.unlink()
        if fault == "checkout":
            git("commit", "--quiet", "--no-gpg-sign", "--allow-empty", "-m", "unbound checkout")
        elif fault == "dirty":
            (repo / ".gitignore").write_text("changed tracked source\n")
        elif fault == "branch":
            git("checkout", "--quiet", "-b", "foreign")
        elif fault == "secrets":
            (secrets / "tws_password").unlink()
        executable(tools / "docker", f"""#!/usr/bin/python3
import sys
a = sys.argv[1:]
if a == ["info"] and {fault!r} == "docker": raise SystemExit(1)
if a[:2] == ["ps", "--format"] and {fault!r} == "foreign": print("foreign other-project")
if "config" in a and {fault!r} == "config": raise SystemExit(1)
""")
        executable(tools / "curl", "#!/bin/sh\nexit 0\n")
        executable(tools / "systemctl", f"#!/bin/sh\nexit {0 if fault == 'legacy' else 3}\n")
        executable(tools / "df", f"#!/bin/sh\nprintf 'Avail\\n{1 if fault == 'disk' else 10}G\\n'\n")
        executable(tools / "date", f"#!/bin/sh\nprintf '3 {1000 if fault == 'market' else 1630}\\n'\n")
        environment["GIT_TRACE"] = str(records / "git.trace")
        result = subprocess.run(
            ["/bin/bash", str(deploy / "deploy.sh"), "azure-stop", "--yes"],
            cwd=repo, env=environment, capture_output=True, text=True, timeout=30, **identity,
        )
        events = trace.read_text().splitlines() if trace.exists() else []
        expected = fault is None and (activated or remote != "offline")
        assert (result.returncode == 0) is expected, result.stdout + result.stderr
        assert ("synthetic-stop" in events) is expected
        if expected and activated:
            assert events == ["verified", "synthetic-stop"]
        git_trace = records / "git.trace"
        commands = git_trace.read_text() if git_trace.exists() else ""
        assert ("git fetch -q origin main" in commands) is (not activated)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["status", "--record-connections"], "requires status --watch-connections"),
        (["bot", "--watch-connections", "--record-connections"], "only with status"),
    ],
)
def test_recording_options_reject_unsafe_combinations_before_preflight(arguments, message):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is required for deployment argument validation")
    result = subprocess.run(
        [bash, str(DEPLOY_SH), *arguments], capture_output=True, text=True, timeout=10,
    )
    assert result.returncode != 0
    assert message in result.stderr
    assert "Preflight" not in result.stdout


def _bash_array(text, name):
    match = re.search(rf"^{name}=\(([^)]*)\)", text, re.MULTILINE)
    assert match, f"{name}=(...) not found"
    return set(match.group(1).split())


def test_legacy_timers_handled_everywhere():
    """A legacy timer that Requires=ibc-gateway restarts the old gateway, which
    steals the IB login from Docker (incident 2026-11-09). Cutover must
    disable it, rollback must re-enable it, and deploy.sh must refuse to run
    while it is enabled."""
    deploy = DEPLOY_SH.read_text(encoding="utf-8")
    cutover = (DEPLOY_SH.parent / "cutover-systemd-to-docker.sh").read_text(encoding="utf-8")
    rollback = (DEPLOY_SH.parent / "rollback-to-systemd.sh").read_text(encoding="utf-8")

    timers = _bash_array(deploy, "LEGACY_TIMERS")
    assert "trading-bot-phase2-start.timer" in timers
    assert _bash_array(cutover, "TIMERS") == timers
    assert _bash_array(rollback, "TIMERS") == timers
    assert 'systemctl disable --now "${TIMERS[@]}"' in cutover
    assert 'systemctl enable --now "${TIMERS[@]}"' in rollback
    assert 'is-enabled --quiet "$u"' in deploy, "preflight must fail on an enabled legacy timer"
    assert _bash_array(deploy, "LEGACY_UNITS") == _bash_array(cutover, "UNITS")

@pytest.mark.parametrize(
    "doc",
    ["deploy/ibkr-docker/README.md", "CLAUDE.md", ".vscode/copilot-instructions.md"],
)
def test_docs_point_to_harness(doc):
    text = (REPO / doc).read_text(encoding="utf-8")
    assert "deploy.sh" in text or "deploy-trading-bot" in text
