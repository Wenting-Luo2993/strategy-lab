"""Offline dispatcher with real contracts and controlled Azure/guest boundaries."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from azure.core.exceptions import AzureError, ResourceExistsError, ResourceModifiedError

from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, digest
from vibe.trading_bot.core import shutdown_receipt

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    spec = importlib.util.spec_from_file_location("azure_controller", DIRECTORY / "azure_controller.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
finally:
    sys.path.remove(str(DIRECTORY))

sys.path.insert(0, str(DIRECTORY))
try:
    operator_spec = importlib.util.spec_from_file_location("azure_operator", DIRECTORY / "azure_operator.py")
    operator = importlib.util.module_from_spec(operator_spec)
    operator_spec.loader.exec_module(operator)
finally:
    sys.path.remove(str(DIRECTORY))

VM = "/subscriptions/00000000-0000-0000-0000-000000000001/resourceGroups/rg-strategylab-paper-eus/providers/Microsoft.Compute/virtualMachines/vm-strategylab-paper-eus"
TENANT = "00000000-0000-0000-0000-000000000009"
GRANT = "4" * 32


def signed_operation_url(vm=VM, operation="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"):
    subscription = vm.split("/")[2]
    return (
        module.ARM_ROOT + f"/subscriptions/{subscription}/providers/Microsoft.Compute/locations/eastus/"
        f"operations/{operation}"
        "?p=bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb&api-version=2024-11-01&t=639015231234567890"
        "&c=" + "A" * 2588 + "&s=" + "B" * 342 + "&h=" + "C" * 43
    )


def native_guest_envelope(stdout, stderr=""):
    return {"value": [{
        "code": "ProvisioningState/succeeded", "displayStatus": "Provisioning succeeded", "level": "Info",
        "message": "Enable succeeded: \n[stdout]\n" + stdout + "\n[stderr]\n" + stderr,
    }]}


def operator_controller(d, **kwargs):
    owner = d.cloud.get("owner.json")
    if "admission" not in owner:
        owner.update(armed=False, admission={
            "session": "2026-12-07", "mode": "operator_session", "grant_id": GRANT,
        })
        d.cloud.put("owner.json", owner)
    return operator.OperatorController(
        d.policy, d.cloud, d.receipts, d.arm, session="2026-12-07",
        grant_id=GRANT, clock=lambda: d.clock.value, sleep=d.advance, **kwargs,
    )


class Cloud:
    def __init__(self):
        self.objects, self.versions, self.locked = {}, {}, set()
        self.fail_renew = False
        self.renew_counts = {}

    def put(self, name, value):
        self.objects[name] = json.dumps(value).encode()
        self.versions[name] = self.versions.get(name, 0) + 1

    def get(self, name):
        return json.loads(self.objects[name])

    def get_blob_client(self, name):
        cloud = self

        class Blob:
            def upload_blob(self, value, overwrite=False, **kwargs):
                if not overwrite and name in cloud.objects:
                    raise ResourceExistsError("synthetic existing record")
                if "etag" in kwargs and kwargs["etag"] != cloud.versions.get(name):
                    raise ResourceModifiedError("synthetic owner conflict")
                cloud.objects[name] = value if isinstance(value, bytes) else value.read()
                cloud.versions[name] = cloud.versions.get(name, 0) + 1

            def download_blob(self, **kwargs):
                data = cloud.objects[name]
                return SimpleNamespace(readall=lambda: data,
                                       properties=SimpleNamespace(etag=cloud.versions.get(name)))

            def acquire_lease(self, **kwargs):
                if name in cloud.locked:
                    error = AzureError("synthetic active lease")
                    error.error_code = "LeaseAlreadyPresent"
                    raise error
                cloud.locked.add(name)

                class Lease:
                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        cloud.locked.remove(name)

                    def renew(self, **kwargs):
                        if cloud.fail_renew:
                            raise AzureError("synthetic lease loss")
                        cloud.renew_counts[name] = cloud.renew_counts.get(name, 0) + 1

                return Lease()

        return Blob()


@pytest.fixture(scope="module")
def daily_shell():
    """Real Bash/preflight/Git/wrapper bytes; private OS/process output boundary."""
    if sys.platform != "linux" or shutil.which("git") is None:
        pytest.skip("Native Bash, deployment UID and Git required")
    sys.path.insert(0, str(DIRECTORY))
    try:
        import install_azure_host as installation
    finally:
        sys.path.remove(str(DIRECTORY))
    uid, gid = (1000, 1000) if os.getuid() == 0 else (os.getuid(), os.getgid())
    identity = {"user": uid, "group": gid, "extra_groups": ()} if os.getuid() == 0 else {}
    with tempfile.TemporaryDirectory(prefix="sl-daily-shell-") as directory:
        root = Path(directory)
        root.chmod(0o755)
        repo, tools, records, release = (root / name for name in ("repo", "tools", "records", "release"))
        for path in (repo, tools, records, release):
            path.mkdir()
        if os.getuid() == 0:
            for path in (repo, records):
                os.chown(path, uid, gid)
        deploy = repo / "deploy" / "ibkr-docker"
        deploy.mkdir(parents=True)
        payload = records / "process.json"
        mapping, stop_wrapper = root / "etc" / "azure-host-activation.json", root / "stop"
        resume_wrapper = root / "resume"

        def executable(path, body):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
            path.chmod(0o755)

        script = (DIRECTORY / "deploy.sh").read_text()
        for old, new in (
            ("/etc/strategy-lab", str(mapping.parent)),
            ("/var/lib/strategy-lab-host-activation", str(root / "activation-state")),
            ("/usr/local/sbin/strategy-lab-azure-stop", str(stop_wrapper)),
            ("/usr/local/sbin/strategy-lab-azure-resume", str(resume_wrapper)),
            ("/tmp/strategy-lab-deploy.lock", str(records / "deploy.lock")),
        ):
            script = script.replace(old, new)
        (deploy / "deploy.sh").write_text(script)
        for name in ("azure_resume.py", "azure_stop.py"):
            shutil.copyfile(DIRECTORY / name, deploy / name)
        (repo / ".gitignore").write_text("deploy/ibkr-docker/secrets/\ndeploy/ibkr-docker/deploys.log\n")
        (deploy / "deploys.log").touch()
        (deploy / "deploys.log").chmod(0o666)
        secrets = deploy / "secrets"
        secrets.mkdir()
        for name in ("ib-gateway.env", "tws_password", "trading-bot.env"):
            (secrets / name).write_text("synthetic-not-a-credential\n")
        environment = {
            "PATH": f"{tools}:/usr/bin:/bin", "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0",
        }
        def git(*args):
            return subprocess.check_output(
                ["/usr/bin/git", "-C", str(repo), *args], env=environment, text=True, **identity,
            ).strip()
        git("init", "--quiet", "--initial-branch=main")
        git("config", "user.name", "Synthetic native test")
        git("config", "user.email", "synthetic@example.invalid")
        git("add", ".")
        git("commit", "--quiet", "--no-gpg-sign", "-m", "bound shell source")
        origin = root / "origin.git"
        subprocess.run(["/usr/bin/git", "init", "--quiet", "--bare", str(origin)], check=True)
        if os.getuid() == 0:
            for path in (origin, *origin.rglob("*")):
                os.chown(path, uid, gid)
        git("remote", "add", "origin", str(origin))
        git("push", "--quiet", "origin", "main")
        executable(resume_wrapper, installation.wrapper(release))
        executable(stop_wrapper, installation.stop_wrapper(release).decode())
        launchers = {"launcher.py": installation.launcher(release),
                     "stop_launcher.py": installation.stop_launcher(release)}
        for name, body in launchers.items():
            (release / name).write_text(body)
        interpreter = f"""#!/usr/bin/python3
import json, sys
from pathlib import Path
arguments = sys.argv[1:]
if arguments[:2] == ["-I", "-B"]:
    launcher = Path(arguments[2]).name
    assert launcher in ("launcher.py", "stop_launcher.py")
    arguments = arguments[3:]
    if arguments == ["--verify-host"]:
        assert launcher == "stop_launcher.py"
        raise SystemExit(0)
else:
    assert Path(arguments[0]).name in ("azure_resume.py", "azure_stop.py")
    arguments = arguments[1:]
assert arguments == [] or arguments == ["--check"] or (
    len(arguments) == 2 and arguments[0] == "--verify-receipt")
payload = json.loads(Path({str(payload)!r}).read_text())
sys.stdout.write(payload["stdout"])
sys.stderr.write(payload["stderr"])
raise SystemExit(payload["code"])
"""
        executable(release / "venv" / "bin" / "python", interpreter)
        executable(tools / "python3", interpreter)
        executable(tools / "sudo", '#!/bin/sh\n[ "$1" = -n ] && [ "$2" = -- ] || exit 99\nshift 2\nexec "$@"\n')
        executable(tools / "runuser",
                   '#!/bin/sh\n[ "$1" = -u ] && [ "$2" = ubuntu ] && [ "$3" = -- ] || exit 99\n'
                   'shift 3\n[ "$1" = bash ] && [ "$2" = deploy/ibkr-docker/deploy.sh ] || exit 99\nexec "$@"\n')
        executable(tools / "docker", f"""#!/usr/bin/python3
import json, sys
from pathlib import Path
drift = json.loads(Path({str(payload)!r}).read_text())["drift"]
if sys.argv[1] == "inspect": raise SystemExit(0 if drift else 1)
if "--dry-run" in sys.argv: print("Recreate ib-gateway")
""")
        executable(tools / "curl", "#!/bin/sh\nexit 0\n")
        executable(tools / "systemctl", "#!/bin/sh\nexit 3\n")
        executable(tools / "df", f"""#!/usr/bin/python3
import json
from pathlib import Path
print("Avail")
print(str(json.loads(Path({str(payload)!r}).read_text())["free_gb"]) + "G")
""")
        executable(tools / "date", "#!/bin/sh\nprintf '1 0835\\n'\n")

        def run(action, stdout, stderr="", *, code=0, receipt=None, drift=False, behind=False, free_gb=12):
            if behind:
                future = git("commit-tree", "HEAD^{tree}", "-p", "origin/main", "-m", "future source")
                git("push", "--quiet", "origin", f"{future}:refs/heads/main")
            payload.write_text(json.dumps({
                "stdout": stdout, "stderr": stderr, "code": code, "drift": drift, "free_gb": free_gb,
            }))
            payload.chmod(0o644)
            guest = module.guest_script(action, receipt).replace(f"cd {module.REPO}\n", f"cd {repo}\n")
            result = subprocess.run(
                ["/bin/bash", "-c", guest], cwd=repo, env=environment, capture_output=True,
                text=True, timeout=30, **identity,
            )
            assert all((release / name).read_text() == body for name, body in launchers.items())
            return result
        yield run


@pytest.fixture
def dispatcher(monkeypatch):
    clock = SimpleNamespace(value=datetime(2026, 12, 7, 13, 35, tzinfo=timezone.utc), ticks=0)

    def advance(seconds):
        clock.value += timedelta(seconds=seconds)
        clock.ticks += seconds

    monkeypatch.setattr(module.time, "monotonic", lambda: clock.ticks)

    class ClockDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.value

    monkeypatch.setattr(shutdown_receipt, "datetime", ClockDateTime)
    calendar = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic", "first_day": "2026-12-06",
        "last_day": "2026-12-08", "sessions": {
            "2026-12-06": None,
            "2026-12-07": {"open": "2026-12-07T14:30:00+00:00", "close": "2026-12-07T21:00:00+00:00", "early_close": False},
            "2026-12-08": {"open": "2026-12-08T14:30:00+00:00", "close": "2026-12-08T21:00:00+00:00", "early_close": False},
        },
    }
    runtime = {
        "schema": 1, "storage": "syntheticstorage", "vm_id": VM,
        "data_uuid": "00000000-0000-0000-0000-000000000002",
        "release_sha": "a" * 40, "image_sha": "b" * 64, "settings_sha": "c" * 64,
        "ruleset_sha": "d" * 64, "calendar": calendar,
    }
    policy = {"schema": 1, "storage": "syntheticstorage", "runtime_policy": runtime, "job_seconds": 600}
    cloud, receipts = Cloud(), Cloud()
    owner = {
        "schema": 1, "owner_vm": VM, "generation": 1, "paused": False, "armed": True,
        "release_sha": runtime["release_sha"], "config_sha": digest(runtime),
        "calendar_sha": digest(calendar), "image_sha": runtime["image_sha"],
        "recovery": {"manifest": "sets/2026-12-04/" + "e" * 32 + "/manifest.json", "sha256": "f" * 64},
        "gateway_sha": "1" * 64,
    }
    cloud.put("owner.json", owner)
    cloud.put("controller.json", {"schema": 1, "paused": False, "cost_paused": False, "policy_sha": digest(policy)})

    class Arm:
        def __init__(self):
            self.check = lambda: None
            self.before_post = lambda action: None
            self.power_state = "deallocated"
            self.actions = []
            self.lost = None
            self.before = None
            self.polls = []
            self.receipt = None

        def power(self):
            self.check()
            return self.power_state

        def status_url(self, value):
            return module.ArmClient(VM, None).status_url(value)

        def begin(self, action, request_id, script=None):
            self.check()
            if self.before:
                self.before(action, script)
            self.before_post(action)
            self.actions.append((action, script))
            if self.lost == action:
                raise LifecycleBlocked("synthetic lost mutation result")
            if action == "start":
                self.power_state = "running"
                return 204, {}, {}
            if action == "deallocate":
                self.power_state = "deallocated"
                return 204, {}, {}
            current = cloud.get("owner.json")
            identity = Identity(current["admission"]["session"], VM, "actual-synthetic-boot",
                                runtime["release_sha"], digest(runtime), digest(calendar), 1, runtime["image_sha"])
            if "deploy.sh azure-resume " in script:
                marker, result = "SL_RESUMED", {"identity": asdict(identity), "grant_id": current["admission"]["grant_id"]}
            elif "deploy.sh azure-session-check " in script:
                marker, result = "SL_SESSION_INITIALIZED", {"identity_sha": identity.sha, "entry_admission_verified": False}
            elif "deploy.sh azure-stop-check " in script:
                marker, result = "SL_STOP_CONFIRMED", {"identity_sha": identity.sha,
                                                     "backup": self.receipt["backup"], "gateway_sha": "2" * 64}
            else:
                nonce = "3" * 32
                self.receipt = {
                    "schema": 1, "identity": asdict(identity), "nonce": nonce, "fence": "closed",
                    "application_sha": "4" * 64,
                    "backup": {"manifest": "sets/2026-12-07/" + "5" * 32 + "/manifest.json", "sha256": "6" * 64},
                    "bot_stopped_at": (clock.value - timedelta(seconds=2)).isoformat(),
                    "gateway_stopped_at": (clock.value - timedelta(seconds=1)).isoformat(),
                    "issued_at": clock.value.isoformat(), "expires_at": (clock.value + timedelta(minutes=5)).isoformat(),
                    "completed_by": (clock.value + timedelta(minutes=10)).isoformat(),
                }
                name = f"{identity.session}/{nonce}.json"
                receipts.put(name, self.receipt)
                marker, result = "SL_STOP_RECEIPT", {"name": name}
            return 200, {}, {"value": [
                {"code": "ComponentStatus/StdOut/succeeded", "message": marker + " " + json.dumps(result)},
                {"code": "ComponentStatus/StdErr/succeeded", "message": ""},
            ]}

        def poll(self, url):
            return self.polls.pop(0)

    arm = Arm()

    def invoke():
        return module.Controller(policy, cloud, receipts, arm, clock=lambda: clock.value, sleep=advance).dispatch()

    return SimpleNamespace(policy=policy, runtime=runtime, cloud=cloud, receipts=receipts,
                           arm=arm, clock=clock, advance=advance, invoke=invoke)


def test_supported_day_claims_once_adopts_final_set_and_never_restarts(dispatcher):
    d = dispatcher
    assert d.invoke() == "initialized_not_entry_admitted"
    assert [action for action, _ in d.arm.actions] == ["start", "runCommand"]
    assert d.invoke() == "session_running"
    d.clock.value = datetime(2026, 12, 7, 14, 15, tzinfo=timezone.utc)
    assert d.invoke() == "session_running"
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    assert d.invoke() == "deallocated"
    assert sum(action == "start" for action, _ in d.arm.actions) == 1
    assert sum(action == "deallocate" for action, _ in d.arm.actions) == 1
    assert d.cloud.get("owner.json")["recovery"] == d.arm.receipt["backup"]
    assert d.cloud.get("owner.json")["gateway_sha"] == "2" * 64
    assert "claims/" + "3" * 32 + ".json" in d.cloud.objects
    assert d.invoke() == "already_completed"
    assert not d.cloud.locked


def test_operator_launch_observe_ordered_stop_uses_original_lifecycle(dispatcher):
    d = dispatcher
    assert operator_controller(d).dispatch() == "initialized_not_entry_admitted"
    before = dict(d.cloud.objects), list(d.arm.actions)
    assert operator_controller(d).observe() == {
        "blocked": False, "phase": "initialized", "pending_action": None,
        "uncertain": None, "power": "running",
    }
    assert (d.cloud.objects, d.arm.actions) == before
    d.clock.value = datetime(2026, 12, 7, 14, 15, tzinfo=timezone.utc)
    assert operator_controller(d).dispatch() == "session_running"
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    assert operator_controller(d).dispatch() == "deallocated"
    assert operator_controller(d).dispatch() == "already_completed"
    assert [action for action, _ in d.arm.actions] == [
        "start", "runCommand", "runCommand", "runCommand", "runCommand", "runCommand", "deallocate",
    ]
    assert d.cloud.get("owner.json")["armed"] is False
    assert d.cloud.get("owner.json")["recovery"] == d.arm.receipt["backup"]


@pytest.mark.parametrize("fault", ["armed", "grant", "session", "owner", "release", "generation"])
def test_operator_rejects_wrong_authority_before_writes_or_arm(dispatcher, fault):
    d = dispatcher
    controller = operator_controller(d)
    owner = d.cloud.get("owner.json")
    if fault == "armed":
        owner["armed"] = True
    elif fault in {"grant", "session"}:
        owner["admission"]["grant_id" if fault == "grant" else "session"] = (
            "0" * 32 if fault == "grant" else "2026-12-08"
        )
    elif fault == "owner":
        owner["owner_vm"] = VM.replace("vm-strategylab", "vm-other")
    elif fault == "release":
        owner["release_sha"] = "0" * 40
    else:
        owner["generation"] = True
    d.cloud.put("owner.json", owner)
    before = dict(d.cloud.objects)
    with pytest.raises(LifecycleBlocked):
        controller.dispatch()
    with pytest.raises(LifecycleBlocked):
        controller.observe()
    assert d.cloud.objects == before
    assert not d.arm.actions


def test_operator_unsafe_start_window_never_boots(dispatcher):
    d = dispatcher
    d.clock.value = datetime(2026, 12, 7, 14, 15, tzinfo=timezone.utc)
    assert operator_controller(d).dispatch() == "outside_boot_window"
    assert not d.arm.actions


@pytest.mark.parametrize("fault", ["missing", "identity", "grant", "phase"])
def test_operator_observation_never_creates_state_or_accepts_conflicting_history(dispatcher, fault):
    d = dispatcher
    controller = operator_controller(d)
    if fault != "missing":
        controller.dispatch()
        state = d.cloud.get("dispatch.json")
        row = state["sessions"]["2026-12-07"]
        if fault == "identity":
            row["identity"]["session"] = "2026-12-08"
        elif fault == "grant":
            row["grant_id"] = "0" * 32
        else:
            row["phase"] = "private-synthetic"
        d.cloud.put("dispatch.json", state)
    before = dict(d.cloud.objects), list(d.arm.actions)
    with pytest.raises(KeyError if fault == "missing" else LifecycleBlocked):
        operator_controller(d).observe()
    assert (d.cloud.objects, d.arm.actions) == before


@pytest.mark.parametrize("action", ["start", "runCommand", "deallocate"])
def test_operator_uncertain_operations_preserve_history_and_observe_without_replay(dispatcher, action):
    d = dispatcher
    if action != "start":
        operator_controller(d).dispatch()
        d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    d.arm.lost = action
    with pytest.raises(LifecycleBlocked):
        operator_controller(d).dispatch()
    before = dict(d.cloud.objects), list(d.arm.actions)
    observed = operator_controller(d).observe()
    assert observed["blocked"] is True
    assert observed["uncertain"] is True
    assert observed["pending_action"] == action
    with pytest.raises(LifecycleBlocked):
        operator_controller(d).dispatch()
    assert (d.cloud.objects, d.arm.actions) == before


def test_operator_cli_identity_is_explicit_and_never_uses_service_credentials(monkeypatch):
    calls = []
    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://localhost/synthetic")
    monkeypatch.setenv("IDENTITY_HEADER", "synthetic")
    monkeypatch.setattr(operator.shutil, "which", lambda name: "synthetic-az")
    monkeypatch.setattr(operator.time, "time", lambda: 1000)

    def run(arguments, **kwargs):
        calls.append(arguments)
        assert kwargs["capture_output"] and kwargs["check"] and kwargs["timeout"] == 20
        document = (
            {"id": VM.split("/")[2], "tenantId": TENANT, "state": "Enabled",
             "user": {"type": "user"}, "environmentName": "AzureCloud"}
            if arguments[2] == "show" else
            {"accessToken": "synthetic", "expires_on": 2000,
             "subscription": VM.split("/")[2], "tenant": TENANT}
        )
        return SimpleNamespace(stdout=json.dumps(document).encode())

    monkeypatch.setattr(operator.subprocess, "run", run)
    credential = operator.OperatorIdentity(VM.split("/")[2], TENANT)
    assert credential.get_token("https://storage.azure.com/.default").token == "synthetic"
    assert credential.get_token("https://storage.azure.com/.default").token == "synthetic"
    assert len(calls) == 2
    assert all("--subscription" in command for command in calls)
    assert "--tenant" not in calls[1]  # az account rejects tenant plus subscription on supported Windows CLI.
    assert not any("login" in command for command in calls)
    with pytest.raises(LifecycleBlocked):
        credential.get_token("https://vault.azure.net/.default")
    monkeypatch.setattr(operator.time, "time", lambda: 1950)
    monkeypatch.setattr(operator.shutil, "which", lambda name: None)
    with pytest.raises(LifecycleBlocked, match="no fallback"):
        credential.get_token("https://storage.azure.com/.default")


@pytest.mark.parametrize("fault", [
    "subscription", "tenant", "service", "cloud", "expired", "token_target", "token_tenant", "login_absent",
])
def test_operator_cli_rejects_wrong_context_or_missing_login_without_leaking_output(monkeypatch, fault):
    monkeypatch.setattr(operator.shutil, "which", lambda name: "synthetic-az")
    monkeypatch.setattr(operator.time, "time", lambda: 1000)
    calls = []

    def run(arguments, **kwargs):
        calls.append(arguments)
        if fault == "login_absent":
            raise operator.subprocess.CalledProcessError(1, arguments, stderr=b"private-synthetic")
        account = {"id": VM.split("/")[2], "tenantId": TENANT, "state": "Enabled",
                   "user": {"type": "user"}, "environmentName": "AzureCloud"}
        if fault in {"subscription", "tenant", "cloud"}:
            account[{"subscription": "id", "tenant": "tenantId", "cloud": "environmentName"}[fault]] = "wrong"
        if fault == "service":
            account["user"]["type"] = "servicePrincipal"
        token = {"accessToken": "private-synthetic", "expires_on": 1001 if fault == "expired" else 2000,
                 "subscription": "wrong" if fault == "token_target" else VM.split("/")[2],
                 "tenant": "wrong" if fault == "token_tenant" else TENANT}
        return SimpleNamespace(stdout=json.dumps(account if arguments[2] == "show" else token).encode())

    monkeypatch.setattr(operator.subprocess, "run", run)
    output = []
    credential = operator.OperatorIdentity(VM.split("/")[2], TENANT)
    policy = {
        "schema": 1, "storage": "syntheticstorage",
        "runtime_policy": {}, "job_seconds": 600,
    }
    # Exercise authentication failures through the same redacted public runner.
    monkeypatch.setattr(operator, "validate_policy", lambda policy: None)
    policy["runtime_policy"]["vm_id"] = VM
    assert operator.run_operator(policy, credential, "2026-12-07", GRANT, "dispatch", output.append) == 1
    assert "private-synthetic" not in "".join(output)
    assert 1 <= len(calls) <= 2


def test_operator_wrong_subscription_fails_before_credentials_or_clients(dispatcher):
    output = []
    credential = SimpleNamespace(subscription="0" * 36,
                                 get_token=lambda *args: pytest.fail("must not request token"))
    assert operator.run_operator(
        dispatcher.policy, credential, "2026-12-07", GRANT, "dispatch", output.append,
    ) == 1
    assert len(output) == 1 and output[0].startswith("SL_FAILURE ")


@pytest.mark.parametrize("action", ["dispatch", "observe"])
def test_operator_runner_uses_guarded_adapter_and_closes_clients(dispatcher, monkeypatch, action):
    import azure.storage.blob

    d = dispatcher
    controller = operator_controller(d)
    if action == "observe":
        controller.dispatch()
    clients, scopes, output = [], [], []

    def client(**kwargs):
        assert kwargs["credential"] is credential
        assert kwargs["retry_total"] == 0 and kwargs["logging_enable"] is False
        assert kwargs["use_env_settings"] is False
        assert kwargs["account_url"] == "https://syntheticstorage.blob.core.windows.net"
        result = SimpleNamespace(close=lambda: clients.append(kwargs["container_name"]))
        return result

    credential = SimpleNamespace(subscription=VM.split("/")[2], get_token=lambda scope: scopes.append(scope))
    monkeypatch.setattr(azure.storage.blob, "ContainerClient", client)
    monkeypatch.setattr(operator, "OperatorController", lambda *args, **kwargs: controller)
    before = dict(d.cloud.objects), list(d.arm.actions)
    assert operator.run_operator(d.policy, credential, "2026-12-07", GRANT, action, output.append) == 0
    assert scopes == ["https://storage.azure.com/.default", module.ARM_ROOT + "/.default"]
    assert clients == ["control", "receipts"]
    assert output[0].startswith("SL_OPERATOR ")
    if action == "observe":
        assert (d.cloud.objects, d.arm.actions) == before
    else:
        assert json.loads(output[0].split(" ", 1)[1])["outcome"] == "initialized_not_entry_admitted"


def test_operator_main_requires_explicit_action_and_never_runs_on_no_arguments(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["azure_operator.py"])
    monkeypatch.setattr(operator, "run_operator", lambda *args: pytest.fail("must not dispatch"))
    with pytest.raises(SystemExit) as error:
        operator.main()
    assert error.value.code == 2


@pytest.fixture
def first_dispatcher(dispatcher):
    d = dispatcher
    owner = d.cloud.get("owner.json")
    owner.update(armed=False, recovery=None, gateway_sha=digest({}))
    owner["admission"] = {"session": "2026-12-07", "mode": "operator_session", "grant_id": "4" * 32}
    owner["first_install"] = {
        "schema": 1, "history_boundary": "new_history_no_oracle_import",
        "lineage_id": "5" * 32, "data_root": "/mnt/synthetic-new-lineage",
        "account_id": "DU-SYNTHETIC", "dashboard_account_id": "dashboard-synthetic",
        "client_id": 201, "policy_sha": digest(d.runtime), "owner_generation": 1,
        "session": "2026-12-07", "grant_id": "4" * 32,
    }
    d.cloud.put("owner.json", owner)
    return d


def test_explicit_first_install_claims_lineage_once_then_adopts_only_complete_normal_backup(first_dispatcher):
    d = first_dispatcher
    authorization = d.cloud.get("owner.json")["first_install"]
    assert d.invoke() == "initialized_not_entry_admitted"
    assert d.cloud.get(f"first-installs/{authorization['lineage_id']}.json") == authorization
    assert d.invoke() == "session_running"
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    assert d.invoke() == "deallocated"
    owner = d.cloud.get("owner.json")
    assert owner["first_install"] is None
    assert owner["recovery"] == d.arm.receipt["backup"]
    assert owner["gateway_sha"] == "2" * 64
    assert sum(action == "start" for action, _ in d.arm.actions) == 1


@pytest.mark.parametrize("admission", ["scheduled", "operator", "first_install"])
def test_dispatch_validates_fresh_owner_with_advancing_wall_clock(dispatcher, request, admission):
    d = request.getfixturevalue("first_dispatcher") if admission == "first_install" else dispatcher
    observations = []

    def clock():
        d.advance(0.001)
        observations.append(d.clock.value)
        return d.clock.value

    controller = (
        operator_controller(d) if admission == "operator"
        else module.Controller(d.policy, d.cloud, d.receipts, d.arm, clock=clock, sleep=d.advance)
    )
    controller.clock = clock
    assert controller.dispatch() == "initialized_not_entry_admitted"
    assert [action for action, _ in d.arm.actions] == ["start", "runCommand"]
    assert all(before < after for before, after in zip(observations, observations[1:]))
    assert d.cloud.get("dispatch.json")["blocked"] is False
    if admission == "first_install":
        authorization = d.cloud.get("owner.json")["first_install"]
        assert d.cloud.get(f"first-installs/{authorization['lineage_id']}.json") == authorization


def test_owner_observation_crossing_boot_cutoff_does_not_claim_or_start(first_dispatcher):
    d = first_dispatcher
    d.clock.value = datetime(2026, 12, 7, 14, 14, 59, tzinfo=timezone.utc)
    controller = module.Controller(d.policy, d.cloud, d.receipts, d.arm,
                                   clock=lambda: d.clock.value, sleep=d.advance)
    read_owner = controller.owner

    def delayed_owner():
        owner = read_owner()
        d.advance(2)
        return owner

    controller.owner = delayed_owner
    assert controller.dispatch() == "outside_boot_window"
    assert d.arm.actions == []
    assert not any(name.startswith("first-installs/") for name in d.cloud.objects)
    assert d.cloud.get("dispatch.json")["blocked"] is False


@pytest.mark.parametrize("fault", ["absent", "policy", "generation", "grant", "scheduled", "replay", "lost_start"])
def test_first_install_never_becomes_a_missing_recovery_fallback_or_replay(first_dispatcher, fault):
    d = first_dispatcher
    owner = d.cloud.get("owner.json")
    if fault == "absent":
        owner.pop("first_install")
    elif fault in {"policy", "generation", "grant"}:
        key, value = {
            "policy": ("policy_sha", "0" * 64), "generation": ("owner_generation", 2),
            "grant": ("grant_id", "0" * 32),
        }[fault]
        owner["first_install"][key] = value
    elif fault == "scheduled":
        owner["armed"] = True
    elif fault == "replay":
        d.cloud.put(f"first-installs/{owner['first_install']['lineage_id']}.json", owner["first_install"])
    else:
        d.arm.lost = "start"
    d.cloud.put("owner.json", owner)
    with pytest.raises(LifecycleBlocked):
        d.invoke()
    before = list(d.arm.actions)
    with pytest.raises(LifecycleBlocked, match="Prior failure"):
        d.invoke()
    assert d.arm.actions == before
    assert len(before) == (1 if fault == "lost_start" else 0)


@pytest.mark.parametrize("reason", ["holiday", "early", "late", "paused", "cost", "unarmed", "duplicate"])
def test_noop_jobs_never_issue_arm_mutations(dispatcher, reason):
    d = dispatcher
    if reason == "holiday":
        d.clock.value = datetime(2026, 12, 6, 13, 35, tzinfo=timezone.utc)
    elif reason == "late":
        d.clock.value = datetime(2026, 12, 7, 14, 15, tzinfo=timezone.utc)
    elif reason == "early":
        d.policy["runtime_policy"]["calendar"]["sessions"]["2026-12-07"].update(
            close="2026-12-07T18:00:00+00:00", early_close=True,
        )
        settings = d.cloud.get("controller.json")
        settings["policy_sha"] = digest(d.policy)
        d.cloud.put("controller.json", settings)
    elif reason in {"paused", "cost"}:
        settings = d.cloud.get("controller.json")
        settings["paused" if reason == "paused" else "cost_paused"] = True
        d.cloud.put("controller.json", settings)
    elif reason == "unarmed":
        owner = d.cloud.get("owner.json")
        owner["armed"] = False
        d.cloud.put("owner.json", owner)
    else:
        d.cloud.put("dispatch.json", {"schema": 1, "blocked": False, "sessions": {}})
        d.cloud.locked.add("dispatch.json")
    d.invoke()
    assert not d.arm.actions


@pytest.mark.parametrize("fault", ["unexpected_power", "lost_start", "changed_owner", "pause_during_start", "late_resume"])
def test_start_failure_is_sticky_and_does_not_reopen_or_retry(dispatcher, fault):
    d = dispatcher
    if fault == "unexpected_power":
        d.arm.power_state = "running"
    elif fault == "lost_start":
        d.arm.lost = "start"
    else:
        def before(action, script):
            if action != "runCommand":
                return
            if fault == "changed_owner":
                owner = d.cloud.get("owner.json")
                owner["generation"] = 2
                d.cloud.put("owner.json", owner)
            elif fault == "pause_during_start":
                settings = d.cloud.get("controller.json")
                settings["paused"] = True
                d.cloud.put("controller.json", settings)
            else:
                d.clock.value += timedelta(hours=1)
        d.arm.before = before
    with pytest.raises(LifecycleBlocked):
        d.invoke()
    previous = list(d.arm.actions)
    assert d.cloud.get("dispatch.json")["blocked"]
    with pytest.raises(LifecycleBlocked):
        d.invoke()
    assert d.arm.actions == previous


@pytest.mark.parametrize("fault", ["lost_stop", "expired", "guest_conflict", "lease_loss"])
def test_stop_failure_never_credits_a_blob_or_issues_deallocate(dispatcher, fault):
    d = dispatcher
    d.invoke()
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    if fault == "lost_stop":
        d.arm.lost = "runCommand"
    else:
        def before(action, script):
            if action != "runCommand" or "azure-stop-check" not in script:
                return
            if fault == "expired":
                d.clock.value += timedelta(minutes=6)
            elif fault == "guest_conflict":
                d.arm.receipt["backup"]["sha256"] = "7" * 64
            else:
                d.cloud.fail_renew = True
        d.arm.before = before
    with pytest.raises((LifecycleBlocked, AzureError)):
        d.invoke()
    assert not any(action == "deallocate" for action, _ in d.arm.actions)
    assert d.cloud.get("dispatch.json")["blocked"]


def native_rollover_envelope(action="qualify"):
    result = {"schema": 1, "action": action, "review_sha": "1" * 64}
    result.update({"evidence_sha": "2" * 64} if action == "qualify" else {
        "target_owner_sha": "3" * 64, "controller_policy_sha": "4" * 64,
    })
    banner = ("Commissioning candidate captured; independently review private evidence before daily policy binding. "
              "No trading session, grant, backup receipt or unattended authority created.")
    return {"value": [{
        "code": "ProvisioningState/succeeded", "displayStatus": "Provisioning succeeded", "level": "Info",
        "message": "Enable succeeded: \n[stdout]\n" + (banner + "\n" if action == "qualify" else "") + "SL_ROLLOVER "
                   + json.dumps(result, sort_keys=True) + "\n\n[stderr]\n",
    }]}, result


@pytest.mark.parametrize("action", ["qualify", "adopt", "release"])
def test_native_rollover_envelope_requires_exact_per_action_framing(action):
    document, expected = native_rollover_envelope(action)
    assert module.guest_result(document, "SL_ROLLOVER") == expected


@pytest.mark.parametrize("fault", [
    "failed-top", "failed-row", "error-level", "foreign-title", "extra-row", "mixed-component", "extra-field",
    "missing-header", "missing-stderr", "stderr", "duplicate-frame", "duplicate-marker", "foreign-marker",
    "foreign-banner", "extra-stdout", "carriage-return", "nul", "oversize", "duplicate-json", "wrong-action",
    "truncated-json", "missing-blank", "missing-final-newline", "foreign-code", "nonstring-action",
])
@pytest.mark.parametrize("action", ["qualify", "adopt", "release"])
def test_native_guest_envelope_refuses_failed_partial_foreign_or_ambiguous_frames(fault, action):
    document, expected = native_rollover_envelope(action)
    row = document["value"][0]
    if fault == "failed-top":
        document["status"] = "Failed"
    elif fault == "failed-row":
        row["code"] = "ProvisioningState/failed"
    elif fault == "error-level":
        row["level"] = "Error"
    elif fault == "foreign-title":
        row["displayStatus"] = "Enable failed"
    elif fault == "extra-row":
        document["value"].append(dict(row))
    elif fault == "mixed-component":
        document["value"].append({"code": "ComponentStatus/StdOut/succeeded",
                                  "message": "SL_ROLLOVER " + json.dumps(expected)})
    elif fault == "extra-field":
        row["unexpected"] = True
    elif fault == "missing-header":
        row["message"] = row["message"].replace("Enable succeeded: \n", "")
    elif fault == "missing-stderr":
        row["message"] = row["message"].replace("\n\n[stderr]\n", "")
    elif fault == "stderr":
        row["message"] += "failure\n"
    elif fault == "duplicate-frame":
        row["message"] += row["message"]
    elif fault == "duplicate-marker":
        row["message"] = row["message"].replace("\n\n[stderr]", "\nSL_ROLLOVER {}\n\n[stderr]")
    elif fault == "foreign-marker":
        row["message"] = row["message"].replace("SL_ROLLOVER ", "SL_RESUMED ")
    elif fault == "foreign-banner":
        row["message"] = row["message"].replace("No trading session", "Trading session") if action == "qualify" else (
            row["message"].replace("\nSL_ROLLOVER ", "\n" + module.COMMISSION_SUCCESS_BANNER + "\nSL_ROLLOVER ")
        )
    elif fault == "extra-stdout":
        row["message"] = row["message"].replace("\nSL_ROLLOVER ", "\nunexpected output\nSL_ROLLOVER ")
    elif fault == "carriage-return":
        row["message"] = row["message"].replace("\n", "\r\n")
    elif fault == "nul":
        row["message"] += "\0"
    elif fault == "oversize":
        row["message"] = "x" * 65537
    elif fault == "duplicate-json":
        row["message"] = row["message"].replace('"schema": 1', '"schema": 1, "schema": 1')
    elif fault == "truncated-json":
        row["message"] = row["message"].replace("}\n\n[stderr]", "\n\n[stderr]")
    elif fault == "missing-blank":
        row["message"] = row["message"].replace("\n\n[stderr]", "\n[stderr]")
    elif fault == "missing-final-newline":
        row["message"] = row["message"].removesuffix("\n")
    elif fault == "foreign-code":
        row["code"] = "Unrelated/succeeded"
    elif fault == "nonstring-action":
        row["message"] = row["message"].replace('"action": "' + action + '"', '"action": []')
    else:
        row["message"] = row["message"].replace('"action": "' + action + '"', '"action": "resume"')
    with pytest.raises((LifecycleBlocked, ValueError)):
        module.guest_result(document, "SL_ROLLOVER")


def test_native_qualification_still_requires_its_canonical_banner():
    document, _ = native_rollover_envelope()
    document["value"][0]["message"] = document["value"][0]["message"].replace(
        module.COMMISSION_SUCCESS_BANNER + "\n", "",
    )
    with pytest.raises(LifecycleBlocked):
        module.guest_result(document, "SL_ROLLOVER")


@pytest.mark.parametrize("marker", ["SL_RESUMED", "SL_STOP_RECEIPT", "SL_HOST_ACTIVATED"])
def test_native_rollover_framing_does_not_extend_other_guest_protocols(marker):
    document, _ = native_rollover_envelope("release")
    document["value"][0]["message"] = document["value"][0]["message"].replace("SL_ROLLOVER", marker)
    with pytest.raises(LifecycleBlocked):
        module.guest_result(document, marker)


@pytest.fixture(scope="module")
def native_daily_profiles(daily_shell):
    identity = Identity("2026-12-07", VM, "synthetic-boot", "a" * 40, "b" * 64, "c" * 64, 1, "d" * 64)
    backup = {"manifest": "sets/2026-12-07/" + "5" * 32 + "/manifest.json", "sha256": "6" * 64}
    profiles = {}
    for action, marker, proof, trailer in (
        ("azure-resume", "SL_RESUMED", {"identity": asdict(identity), "grant_id": GRANT}, ""),
        ("azure-session-check", "SL_SESSION_INITIALIZED",
         {"identity_sha": identity.sha, "entry_admission_verified": False}, ""),
        ("azure-stop", "SL_STOP_RECEIPT", {"name": "2026-12-07/" + "3" * 32 + ".json"},
         "Guarded stop and final backup verified; ARM deallocation is separate.\n"),
        ("azure-stop-check", "SL_STOP_CONFIRMED",
         {"identity_sha": identity.sha, "backup": backup, "gateway_sha": "7" * 64},
         "Guarded Azure stop confirmation verified. No ARM operation requested.\n"),
    ):
        output = daily_shell(
            action, marker + " " + json.dumps(proof) + "\n" + trailer,
            receipt="2026-12-07/" + "3" * 32 + ".json" if action == "azure-stop-check" else None,
        )
        assert output.returncode == 0, output.stdout + output.stderr
        profiles[marker] = output, proof
        if action in {"azure-resume", "azure-stop"}:
            drift = daily_shell(action, marker + " " + json.dumps(proof) + "\n" + trailer,
                                drift=True, behind=True, free_gb=9)
            assert drift.returncode == 0 and "9G free on /" in drift.stdout
            profiles[marker + "-drift"] = drift, proof
    return profiles


@pytest.mark.parametrize("marker", [
    "SL_RESUMED", "SL_SESSION_INITIALIZED", "SL_STOP_RECEIPT", "SL_STOP_CONFIRMED",
])
def test_native_daily_complete_shell_profiles_preserve_exact_results(native_daily_profiles, marker):
    output, proof = native_daily_profiles[marker]
    assert module.guest_result(native_guest_envelope(output.stdout, output.stderr), marker) == proof
    warning = "WARN: running ib-gateway differs from compose; apply with: deploy.sh gateway\n"
    if marker in {"SL_RESUMED", "SL_STOP_RECEIPT"}:
        drift, expected = native_daily_profiles[marker + "-drift"]
        assert drift.stderr == warning
        assert module.guest_result(native_guest_envelope(drift.stdout, drift.stderr), marker) == expected
    else:
        with pytest.raises(LifecycleBlocked):
            module.guest_result(native_guest_envelope(output.stdout, warning), marker)


@pytest.mark.parametrize("marker", ["SL_RESUMED", "SL_STOP_RECEIPT"])
def test_native_changing_actions_never_accept_marker_only_or_partial_preflight(native_daily_profiles, marker):
    output, _ = native_daily_profiles[marker]
    with pytest.raises(LifecycleBlocked):
        module.guest_result(native_guest_envelope(output.stdout[output.stdout.index(marker + " "):]), marker)
    with pytest.raises(LifecycleBlocked):
        module.guest_result(native_guest_envelope(output.stdout.replace("  ok   compose config valid\n", "")), marker)


@pytest.mark.parametrize("marker", [
    "SL_RESUMED", "SL_SESSION_INITIALIZED", "SL_STOP_RECEIPT", "SL_STOP_CONFIRMED",
])
@pytest.mark.parametrize("fault", [
    "failed-top", "failed-row", "mixed", "duplicate-frame", "truncated-frame", "foreign-frame",
    "unknown-prefix", "duplicate-marker", "extra-trailer", "missing-line", "missing-output-newline",
    "stderr", "extra-field",
])
def test_native_daily_profiles_refuse_partial_foreign_or_ambiguous_evidence(native_daily_profiles, marker, fault):
    import copy

    output, proof = native_daily_profiles[marker]
    document = native_guest_envelope(output.stdout, output.stderr)
    row = document["value"][0]
    if fault == "failed-top":
        document["status"] = "Failed"
    elif fault == "failed-row":
        row["code"] = "ProvisioningState/failed"
    elif fault == "mixed":
        document["value"].append({"code": "ComponentStatus/StdOut/succeeded", "message": output.stdout})
    elif fault == "duplicate-frame":
        row["message"] += row["message"]
    elif fault == "truncated-frame":
        row["message"] = row["message"][:-1]
    elif fault == "foreign-frame":
        row["message"] = row["message"].replace("[stdout]", "[foreign]")
    elif fault == "unknown-prefix":
        document = native_guest_envelope("unbound shell output\n" + output.stdout)
    elif fault == "duplicate-marker":
        document = native_guest_envelope(output.stdout + marker + " " + json.dumps(proof) + "\n")
    elif fault == "extra-trailer":
        document = native_guest_envelope(output.stdout + "unbound success\n")
    elif fault == "missing-line":
        lines = output.stdout.splitlines(keepends=True)
        document = native_guest_envelope("".join(lines[1:]))
    elif fault == "missing-output-newline":
        document = native_guest_envelope(output.stdout[:-1])
    elif fault == "stderr":
        document = native_guest_envelope(output.stdout, "WARN: arbitrary diagnostic\n")
    else:
        altered = copy.deepcopy(proof)
        altered["foreign"] = True
        document = native_guest_envelope(output.stdout.replace(json.dumps(proof), json.dumps(altered)))
    with pytest.raises(LifecycleBlocked):
        module.guest_result(document, marker)


def test_operation_urls_and_guest_results_never_accept_other_scopes_or_202():
    arm = module.ArmClient(VM, None)
    good = module.ARM_ROOT + "/subscriptions/00000000-0000-0000-0000-000000000001/providers/Microsoft.Compute/locations/eastus/operations/" + "a" * 32 + "?api-version=2024-11-01"
    assert arm.status_url(good) == good
    for bad in (good.replace("eastus", "westus"), good.replace("2024-11-01", "2026-04-01"),
                good.replace("management.azure.com", "example.invalid"), good + "&api-version=2024-11-01"):
        with pytest.raises(LifecycleBlocked):
            arm.status_url(bad)
    with pytest.raises(LifecycleBlocked):
        module.guest_result({"status": "Succeeded"}, "SL_STOP_RECEIPT")
    with pytest.raises(LifecycleBlocked):
        module.guest_script("azure-stop-check", "2026-12-07/a; echo injected")


def test_native_signed_compute_status_url_preserves_exact_header_bytes():
    url = signed_operation_url()
    assert module.ArmClient(VM, None).status_url(url) == url


def test_native_signed_status_url_enforces_exact_total_length_boundary():
    url = signed_operation_url().replace("A" * 2588, "A" * 4096)
    url = url.replace("B" * 342, "B" * (342 + 8192 - len(url)))
    assert len(url) == 8192 and module.ArmClient(VM, None).status_url(url) == url
    with pytest.raises(LifecycleBlocked):
        module.ArmClient(VM, None).status_url(url + "C")


@pytest.mark.parametrize("contract", [None, "false", 0])
def test_retained_pending_without_completion_kind_or_with_malformed_kind_cannot_credit_provisioning(dispatcher, contract):
    d = dispatcher
    controller = module.Controller(d.policy, d.cloud, d.receipts, d.arm,
                                   clock=lambda: d.clock.value, sleep=d.advance)
    pending = {"action": "deallocate", "uncertain": False, "url": signed_operation_url()}
    if contract is not None:
        pending["status_required"] = contract
    row = {"pending": pending}
    d.arm.polls = [(200, {}, {})]
    with pytest.raises(LifecycleBlocked):
        controller.wait(row)
    assert row["pending"] == pending


@pytest.mark.parametrize("change", [
    lambda url: None,
    lambda url: b"https://management.azure.com/",
    lambda url: " " + url,
    lambda url: url + "\n",
    lambda url: url.replace("https:", "http:"),
    lambda url: url.replace("https:", "HTTPS:"),
    lambda url: url.replace("management.azure.com", "management.azure.com.invalid"),
    lambda url: url.replace("management.azure.com", "management.azure.com:443"),
    lambda url: url.replace("management.azure.com", "user@management.azure.com"),
    lambda url: url.replace("management.azure.com", "[invalid"),
    lambda url: url + "#",
    lambda url: url.replace("00000000-0000-0000-0000-000000000001", "0" * 36),
    lambda url: url.replace("eastus", "westus"),
    lambda url: url.replace("Microsoft.Compute", "Microsoft.Resources"),
    lambda url: url.replace("/operations/", "/operationResults/"),
    lambda url: url.replace("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "a" * 32),
    lambda url: url.replace("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "a" * 33 + "---"),
    lambda url: url.replace("2024-11-01", "2024-03-01"),
    lambda url: url.replace("bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "b" * 32),
    lambda url: url.replace("t=639015231234567890", "t="),
    lambda url: url.replace("t=639015231234567890", "t=+639015231234567890"),
    lambda url: url.replace("t=639015231234567890", "t=" + "9" * 20),
    lambda url: url.replace("t=639015231234567890", "t=63901523123456789x"),
    lambda url: url.replace("&c=" + "A" * 2588, "&c="),
    lambda url: url.replace("&s=" + "B" * 342, ""),
    lambda url: url.replace("&h=" + "C" * 43, "&h=" + "C" * 43 + "="),
    lambda url: url.replace("&c=", "&c=%41"),
    lambda url: url.replace("?p=", "?%70="),
    lambda url: url.replace("&s=", "&s=+"),
    lambda url: url.replace("&h=", "&h=/"),
    lambda url: url.replace("&h=", "&h=\u00e9"),
    lambda url: url.replace("A" * 2588, "A" * 4097),
    lambda url: url.replace("B" * 342, "B" * 4097),
    lambda url: url.replace("C" * 43, "C" * 4097),
    lambda url: url.replace("A" * 2588, "A" * 4096).replace("B" * 342, "B" * 4096),
    lambda url: url + "&p=bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    lambda url: url + "&h=",
    lambda url: url + "&api-version=2024-11-01",
    lambda url: url + "&monitor=false",
    lambda url: url + "&monitor=true&monitor=true",
    lambda url: url + "&monitor=true&extra=value",
    lambda url: url + "&extra=",
    lambda url: url + "&",
])
def test_native_signed_status_url_refuses_untrusted_profiles_before_authentication(change):
    with pytest.raises(LifecycleBlocked):
        module.ArmClient(VM, None).poll(change(signed_operation_url()))


@pytest.mark.parametrize("key,old", [("c", "A" * 2588), ("s", "B" * 342), ("h", "C" * 43)])
def test_signed_token_bounds_allow_rotation_without_freezing_observed_lengths(key, old):
    url = signed_operation_url().replace(f"{key}={old}", f"{key}=" + "z_9-" * 1024)
    assert module.ArmClient(VM, None).status_url(url) == url


def test_native_signed_location_profile_allows_only_single_true_monitor():
    url = signed_operation_url().replace("&api-version=", "&monitor=true&api-version=")
    assert module.ArmClient(VM, None).status_url(url) == url
    for bad in (url + "&h=", url + "&monitor=", url.replace("monitor=true", "monitor="),
                url.replace("monitor=true", "monitor=True")):
        with pytest.raises(LifecycleBlocked):
            module.ArmClient(VM, None).poll(bad)


@pytest.mark.parametrize("operation", ["a" * 32, "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"])
@pytest.mark.parametrize("monitor", ["", "&monitor=true"])
def test_legacy_compute_status_url_profile_remains_supported(operation, monitor):
    url = signed_operation_url(operation=operation).split("?")[0] + "?api-version=2024-11-01" + monitor
    arm = module.ArmClient(VM, None)
    assert arm.status_url(url) == url
    for suffix in ("&api-version=", "&monitor=", "&extra="):
        with pytest.raises(LifecycleBlocked):
            arm.status_url(url + suffix)


@pytest.mark.parametrize("kind", ["controller", "supervised-operator"])
@pytest.mark.parametrize("fault", [
    None, "location-only", "invalid-header", "invalid-location", "failed", "cancelled", "provisioning", "empty-status",
    "lost-post", "lost-status", "lost-result", "failed-result", "malformed-guest", "wrong-guest-proof",
    "native-shell", "native-shell-bad-resume", "native-shell-bad-check",
    "native-shell-bad-stop", "native-shell-bad-confirm", "native-shell-bad-receipt",
])
def test_native_signed_arm_transport_through_controller_preserves_one_post_and_sticky_failure(dispatcher, kind, fault, request):
    import urllib.error

    d = request.getfixturevalue("first_dispatcher") if fault and fault.startswith("native-shell") else dispatcher
    if kind == "supervised-operator":
        owner = d.cloud.get("owner.json")
        owner.update(armed=False, admission={"session": "2026-12-07", "mode": "operator_session", "grant_id": GRANT})
        d.cloud.put("owner.json", owner)
    scopes, requests, responses = [], [], {}
    shell = request.getfixturevalue("daily_shell") if fault and fault.startswith("native-shell") else None
    arm = module.ArmClient(VM, SimpleNamespace(get_token=lambda scope: (
        scopes.append(scope) or SimpleNamespace(token="synthetic-arm-only")
    )), sleep=d.advance)
    assert any(isinstance(handler, module.NoRedirect) for handler in arm.opener.handlers)

    def response(status, headers, document):
        return nullcontext(SimpleNamespace(
            status=status, headers=headers, read=lambda limit: json.dumps(document).encode(),
        ))

    class Opener:
        def open(self, request, timeout):
            requests.append((request.method, request.full_url))
            assert request.get_header("Authorization") == "Bearer synthetic-arm-only"
            if request.full_url.endswith("/instanceView?api-version=2024-11-01"):
                return response(200, {}, {"statuses": [{"code": "PowerState/" + d.arm.power_state}]})
            if request.method == "POST":
                action = module.urllib.parse.urlsplit(request.full_url).path.rsplit("/", 1)[1]
                body = json.loads(request.data) if request.data else {}
                _, _, result = d.arm.begin(action, request.get_header("X-ms-client-request-id"),
                                            body.get("script", [None])[0])
                if action == "runCommand" and fault in {"malformed-guest", "wrong-guest-proof"}:
                    if fault == "malformed-guest":
                        result["value"][0]["message"] = "SL_RESUMED {"
                    else:
                        proof = json.loads(result["value"][0]["message"].removeprefix("SL_RESUMED "))
                        proof["grant_id"] = "9" * 32
                        result["value"][0]["message"] = "SL_RESUMED " + json.dumps(proof)
                if action == "runCommand" and shell:
                    command = body["script"][0].split("deploy.sh ", 1)[1].split()[0]
                    message = result["value"][0]["message"]
                    marker, raw = message.split(" ", 1)
                    proof = json.loads(raw)
                    if fault == "native-shell-bad-resume" and command == "azure-resume":
                        proof["grant_id"] = "9" * 32
                    elif fault == "native-shell-bad-check" and command == "azure-session-check":
                        proof["identity_sha"] = "9" * 64
                    elif fault == "native-shell-bad-stop" and command == "azure-stop":
                        proof["name"] = "2026-12-08/" + "3" * 32 + ".json"
                    elif fault == "native-shell-bad-confirm" and command == "azure-stop-check":
                        proof["backup"] = {**proof["backup"], "sha256": "9" * 64}
                    elif fault == "native-shell-bad-receipt" and command == "azure-stop":
                        receipt = d.receipts.get(proof["name"])
                        receipt["backup"]["sha256"] = "invalid"
                        d.receipts.put(proof["name"], receipt)
                    stdout = marker + " " + json.dumps(proof) + "\n"
                    if command == "azure-stop":
                        stdout += "Guarded stop and final backup verified; ARM deallocation is separate.\n"
                    elif command == "azure-stop-check":
                        stdout += "Guarded Azure stop confirmation verified. No ARM operation requested.\n"
                    name = f"2026-12-07/{'3' * 32}.json" if command == "azure-stop-check" else None
                    completed = shell(command, stdout, receipt=name)
                    assert completed.returncode == 0, completed.stdout + completed.stderr
                    result = native_guest_envelope(completed.stdout, completed.stderr)
                if fault == "lost-post":
                    raise urllib.error.URLError("synthetic accepted mutation, response unavailable")
                index = sum(method == "POST" for method, _ in requests)
                url = signed_operation_url(operation=f"{index:08x}-aaaa-aaaa-aaaa-aaaaaaaaaaaa")
                location = signed_operation_url(operation=f"{index:08x}-bbbb-bbbb-bbbb-bbbbbbbbbbbb") + "&monitor=true"
                terminal = {"status": "Succeeded"}
                if fault == "failed":
                    terminal = {"status": "Failed"}
                elif fault == "cancelled":
                    terminal = {"status": "Cancelled"}
                elif fault == "provisioning":
                    terminal = {"properties": {"provisioningState": "Succeeded"}}
                elif fault == "empty-status":
                    terminal = {}
                responses[url] = [(202, {}, {"status": "InProgress"}),
                                  (202 if fault in {"failed", "cancelled"} else 200, {}, terminal)]
                responses[location] = [(200, {}, result)]
                if fault == "location-only" and action != "runCommand":
                    responses[location] = [(204, {}, {})]
                if fault == "lost-result":
                    responses[location] = [(202, {}, {"status": "InProgress"})]
                elif fault == "failed-result":
                    responses[location] = [(200, {}, {**result, "status": "Failed"})]
                headers = {"Azure-AsyncOperation": url + ("&h=" if fault == "invalid-header" else "")}
                if fault == "location-only":
                    headers = {"Location": location}
                elif action == "runCommand":
                    headers["Location"] = location + ("&monitor=false" if fault == "invalid-location" else "")
                return response(202, headers, {})
            if fault == "lost-status":
                raise urllib.error.URLError("synthetic polling response unavailable")
            return response(*responses[request.full_url].pop(0))

    arm.opener = Opener()

    def invoke():
        arguments = dict(clock=lambda: d.clock.value, sleep=d.advance)
        if kind == "supervised-operator":
            return operator.OperatorController(d.policy, d.cloud, d.receipts, arm, session="2026-12-07",
                                               grant_id=GRANT, **arguments).dispatch()
        return module.Controller(d.policy, d.cloud, d.receipts, arm, **arguments).dispatch()

    if shell and fault != "native-shell-bad-resume":
        assert invoke() == "initialized_not_entry_admitted"
        d.clock.value = datetime(2026, 12, 7, 14, 15, tzinfo=timezone.utc)
        if fault != "native-shell-bad-check":
            assert invoke() == "session_running"
            d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    if fault not in {None, "location-only", "native-shell"}:
        with pytest.raises(LifecycleBlocked):
            invoke()
        assert d.cloud.get("dispatch.json")["blocked"] and d.cloud.get("owner.json")["paused"]
        if fault == "invalid-location":
            pending = d.cloud.get("dispatch.json")["sessions"]["2026-12-07"]["pending"]
            assert pending["accepted_status"] == 202 and pending["status_required"] is True
            assert pending["result_url"].endswith("&monitor=true&monitor=false")
            assert not any(method == "GET" and url == pending["result_url"] for method, url in requests)
        if fault in {"malformed-guest", "wrong-guest-proof"} or shell:
            pending = d.cloud.get("dispatch.json")["sessions"]["2026-12-07"]["pending"]
            assert pending["action"] == "runCommand"
            assert pending["accepted_status"] == 202 and pending["status_required"] is True
            assert pending["url"] in responses and pending["result_url"] in responses
            assert len(pending["completion_sha256"]) == 64
        before = list(requests)
        with pytest.raises(LifecycleBlocked):
            invoke()
        assert [row for row in requests if row[0] == "POST"] == [row for row in before if row[0] == "POST"]
        assert sum(action == "start" for action, _ in d.arm.actions) == 1
        assert not any(action == "deallocate" for action, _ in d.arm.actions)
    else:
        if not shell:
            assert invoke() == "initialized_not_entry_admitted"
            d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
        assert invoke() == "deallocated"
        assert sum(action == "start" for action, _ in d.arm.actions) == 1
        assert sum(action == "deallocate" for action, _ in d.arm.actions) == 1
        assert len({url for method, url in requests if method == "POST"}) == 3
        assert not d.cloud.get("dispatch.json")["blocked"]
        if shell:
            owner = d.cloud.get("owner.json")
            assert owner["first_install"] is None and owner["recovery"] == d.arm.receipt["backup"]
            assert len([name for name in d.cloud.objects if name.startswith("first-installs/")]) == 1
            before = list(requests)
            assert invoke() == "already_completed"
            assert [row for row in requests if row[0] == "POST"] == [row for row in before if row[0] == "POST"]
    assert scopes and set(scopes) == {"https://management.azure.com/.default"}
    assert any(method == "POST" for method, _ in requests)


def test_completed_guest_tracking_requires_exact_caller_acknowledgement_without_repoll_or_replacement(dispatcher):
    d = dispatcher
    assert d.invoke() == "initialized_not_entry_admitted"
    native = d.arm.begin
    result_url = signed_operation_url()
    def accepted(action, request_id, script=None):
        _, _, document = native(action, request_id, script)
        d.arm.polls.append((200, {}, document))
        return 202, {"Location": result_url}, {}
    d.arm.begin = accepted
    controller = module.Controller(d.policy, d.cloud, d.receipts, d.arm,
                                   clock=lambda: d.clock.value, sleep=d.advance)
    controller.state = d.cloud.get("dispatch.json")
    controller.state_blob = d.cloud.get_blob_client("dispatch.json")
    row = controller.state["sessions"]["2026-12-07"]
    assert controller.operation(row, "runCommand", module.guest_script("azure-session-check"),
                                poll_seconds=0) is None
    document = controller.wait(row)
    retained = json.loads(json.dumps(row["pending"]))
    assert retained["url"] == result_url and retained["completion_sha256"] == digest(document)
    before = dict(d.cloud.objects), list(d.arm.actions), list(d.arm.polls)
    with pytest.raises(LifecycleBlocked, match="acknowledgement"):
        controller.wait(row)
    with pytest.raises(LifecycleBlocked, match="never replacement"):
        controller.operation(row, "runCommand", module.guest_script("azure-session-check"))
    with pytest.raises(LifecycleBlocked, match="Exact completed"):
        controller.acknowledge(row, {"foreign": True})
    assert (d.cloud.objects, d.arm.actions, d.arm.polls) == before
    assert row["pending"] == retained
    proof = module.guest_result(document, "SL_SESSION_INITIALIZED")
    assert proof["identity_sha"] == Identity(**row["identity"]).sha
    controller.acknowledge(row, document)
    assert row["pending"] is None
    assert d.cloud.get("dispatch.json")["sessions"]["2026-12-07"]["pending"] is None


def test_process_exit_after_validated_stop_ack_never_reissues_the_guest_stop(dispatcher):
    d = dispatcher
    assert d.invoke() == "initialized_not_entry_admitted"
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    class ProcessExit(BaseException):
        pass
    class Interrupted(module.Controller):
        def acknowledge(self, row, result):
            super().acknowledge(row, result)
            if row.get("stop_receipt"):
                raise ProcessExit()
    with pytest.raises(ProcessExit):
        Interrupted(d.policy, d.cloud, d.receipts, d.arm,
                    clock=lambda: d.clock.value, sleep=d.advance).dispatch()
    state = d.cloud.get("dispatch.json")
    row = state["sessions"]["2026-12-07"]
    assert not state["blocked"] and row["pending"] is None
    assert row["stop_receipt"] == f"2026-12-07/{'3' * 32}.json"
    before = list(d.arm.actions)
    with pytest.raises(LifecycleBlocked, match="never repeat"):
        d.invoke()
    assert d.arm.actions == before and not any(action == "deallocate" for action, _ in before)


def test_same_calendar_manifest_uses_dst_and_refuses_missing_coverage():
    from vibe.trading_bot.core.daily_lifecycle import SessionManifest

    document = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic-dst", "first_day": "2026-03-06",
        "last_day": "2026-03-09", "sessions": {
            "2026-03-06": {"open": "2026-03-06T14:30:00+00:00", "close": "2026-03-06T21:00:00+00:00", "early_close": False},
            "2026-03-07": None, "2026-03-08": None,
            "2026-03-09": {"open": "2026-03-09T13:30:00+00:00", "close": "2026-03-09T20:00:00+00:00", "early_close": False},
        },
    }
    manifest = SessionManifest(document, digest(document))
    manifest.session_at(datetime(2026, 3, 6, 13, 35, tzinfo=timezone.utc)).check_resume_window(
        datetime(2026, 3, 6, 13, 35, tzinfo=timezone.utc))
    manifest.session_at(datetime(2026, 3, 9, 12, 35, tzinfo=timezone.utc)).check_resume_window(
        datetime(2026, 3, 9, 12, 35, tzinfo=timezone.utc))
    with pytest.raises(LifecycleBlocked):
        manifest.session_at(datetime(2026, 3, 10, 12, 35, tzinfo=timezone.utc))


def test_slow_status_and_location_result_maintain_owner_lease_without_recursive_guest_calls(dispatcher):
    d = dispatcher
    d.invoke()
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    native = d.arm.begin
    url = module.ARM_ROOT + "/subscriptions/00000000-0000-0000-0000-000000000001/providers/Microsoft.Compute/locations/eastus/operations/" + "a" * 32 + "?api-version=2024-11-01"

    def begin(action, request_id, script=None):
        status, headers, result = native(action, request_id, script)
        if script and "azure-stop-check" in script:
            d.arm.polls.extend([(200, {}, {"status": "InProgress"})] * 40)
            d.arm.polls.extend([(200, {}, {"status": "Succeeded"}), (200, {}, result)])
            return 202, {"azure-asyncoperation": url, "location": url.replace("a" * 32, "b" * 32)}, {}
        return status, headers, result

    d.arm.begin = begin
    assert d.invoke() == "deallocated"
    assert d.cloud.renew_counts["owner.json"] >= 8
    assert sum(script is not None and "azure-stop-check" in script for _, script in d.arm.actions) == 2
    assert not d.cloud.locked


def test_lost_deallocation_response_is_observed_without_retry_or_automatic_adoption(dispatcher):
    d = dispatcher
    d.invoke()
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    d.arm.lost = "deallocate"
    with pytest.raises(LifecycleBlocked):
        d.invoke()
    prior = d.cloud.get("owner.json")["recovery"]
    d.arm.power_state = "deallocated"
    with pytest.raises(LifecycleBlocked, match="operator reconciliation"):
        d.invoke()
    state = d.cloud.get("dispatch.json")
    assert state["sessions"]["2026-12-07"]["observed_power"] == "deallocated"
    assert state["sessions"]["2026-12-07"]["pending"]["uncertain"]
    assert d.cloud.get("owner.json")["recovery"] == prior
    assert d.cloud.get("owner.json")["paused"]
    assert sum(action == "deallocate" for action, _ in d.arm.actions) == 1


@pytest.mark.parametrize("method,code,count", [("GET", 302, 1), ("GET", 403, 1), ("GET", 429, 3), ("POST", 503, 1)])
def test_actual_arm_client_bounded_retries_never_escalate_or_repeat_post(method, code, count):
    import urllib.error

    arm = module.ArmClient(VM, SimpleNamespace(get_token=lambda scope: SimpleNamespace(token="synthetic")),
                           sleep=lambda seconds: None)
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            raise urllib.error.HTTPError(request.full_url, code, "synthetic", {}, None)

    arm.opener = Opener()
    with pytest.raises(LifecycleBlocked):
        if method == "GET":
            arm.power()
        else:
            arm.begin("start", "a" * 32)
    assert len(calls) == count
    assert all(VM in url for url in calls)


def test_token_retrieval_cannot_extend_expired_receipt_authority(dispatcher):
    d = dispatcher
    real_arm = module.ArmClient(VM, None)
    sent = []
    real_arm.opener = SimpleNamespace(open=lambda *args, **kwargs: sent.append(args))
    real_arm.credential = SimpleNamespace(get_token=lambda scope: (
        d.advance(301) or SimpleNamespace(token="synthetic")
    ))
    d.invoke()
    d.clock.value = datetime(2026, 12, 7, 21, 30, tzinfo=timezone.utc)
    native = d.arm.begin

    def begin(action, request_id, script=None):
        if action == "deallocate":
            real_arm.check, real_arm.before_post = d.arm.check, d.arm.before_post
            return real_arm.begin(action, request_id)
        return native(action, request_id, script)

    d.arm.begin = begin
    with pytest.raises(LifecycleBlocked):
        d.invoke()
    assert not sent
    assert d.cloud.get("dispatch.json")["blocked"]
