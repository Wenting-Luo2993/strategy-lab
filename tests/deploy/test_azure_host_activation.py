"""Disposable native83/prepared-N handover; all Docker/cloud/broker data is synthetic."""

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_azure_host_package as package
from test_azure_host_package import (
    installed_host, installation, native_migration, native_wheels, preparation,
)
from test_missed_first_session import (
    NOW, azure_commission, azure_runtime, native_rollover, operator, original_probes, rollover,
)
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked, digest

REAL_SUDOERS = installation.sudoers
REAL_ABORT_CHECK = installation.check_abort_controls


def accepted_native_transport(fixture, profile):
    """Run real phase methods/OperatorRollover/ArmClient, replacing only HTTP."""
    original = fixture.operator.arm
    original.native_transport = True
    vm = fixture.instance.document["source_runtime"]["vm_id"]
    prefix = (operator.ARM_ROOT + "/subscriptions/" + vm.split("/")[2]
              + "/providers/Microsoft.Compute/locations/eastus/operations/")
    status_url = prefix + "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa?api-version=2024-11-01"
    result_url = prefix + "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb?api-version=2024-11-01&monitor=true"
    calls, results = [], []
    arm = operator.ArmClient(vm, None)

    def request(method, url, body=None, request_id=None):
        calls.append((method, url))
        if method == "POST":
            assert url.endswith("/runCommand?api-version=2024-11-01")
            code, _, result = original.begin("runCommand", request_id, body["script"][0])
            assert code == 200
            results.append(result)
            headers = {"Location": result_url} if profile != "async-only" else {}
            if profile != "location":
                headers["Azure-AsyncOperation"] = status_url
            return 202, headers, {}
        if "/instanceView?" in url:
            return 200, {}, {"statuses": [{"code": "PowerState/running"}]}
        if url == result_url:
            return 200, {}, results[-1]
        assert url == status_url
        return 200, {}, ({"status": "Succeeded", **results[-1]} if profile == "async-only"
                         else {"status": "Succeeded"})

    arm.request = request
    arm.check = fixture.operator.check
    fixture.operator.arm = arm
    return calls


@pytest.fixture
def closed_activation(native_rollover, monkeypatch, native_wheels, request):
    fixture = native_rollover
    temporary = tempfile.TemporaryDirectory(prefix="sl-host-activation-")
    request.addfinalizer(temporary.cleanup)
    directory = Path(temporary.name)
    directory.chmod(0o755)
    # Model a runner home that root can read but the installed deployment UID cannot.
    private = directory / "private-ci-origin"
    private.mkdir(mode=0o700)
    source = package.DIRECTORY.parents[1]
    origin = private / "repo"
    subprocess.run([
        "git", "-c", f"safe.directory={source}", "clone", "-q", "--shared",
        str(source), str(origin),
    ], check=True, env=installation.BUILD_ENV)
    monkeypatch.setattr(package, "DIRECTORY", origin / "deploy" / "ibkr-docker")
    monkeypatch.setattr(installation, "sudoers", REAL_SUDOERS)
    monkeypatch.setattr(installation, "check_abort_controls", REAL_ABORT_CHECK)
    host = installed_host(directory, monkeypatch, native_wheels, request, installation.UNUSED_FIRST_SHA)
    monkeypatch.setattr(installation, "DAILY_POLICY", rollover.DAILY)
    monkeypatch.setattr(installation, "BOOTSTRAP", rollover.BOOTSTRAP)
    monkeypatch.setattr(installation, "HOST_ACTIVATION", rollover.DAILY.with_name("activation.json"))
    monkeypatch.setattr(installation, "HOST_ACTIVATION_REVIEW", rollover.DAILY.with_name("activation-review.json"))
    monkeypatch.setattr(installation, "HOST_ACTIVATION_STATE", host.root / "host-activation")
    monkeypatch.setattr(installation, "DEPLOY_LOCK", host.root / "deploy.lock")
    monkeypatch.setattr(rollover, "ABORT", host.root / "bin" / "rollover-abort")
    review, selection = fixture.instance.review, fixture.instance.document
    selection.update(helper_release=host.sha, previous_tree_sha256=host.before, previous_lock_sha256=host.pin)
    fixture.instance.helper_release = host.sha
    if request.node.callspec.params.get("probes", False):
        selection["preparation"] = {
            "schema": 1, "previous_retirement_sha256": None,
            "artifacts": original_probes(fixture.receipts, fixture.backups),
        }
    original = next(iter(fixture.containers.values()))
    for number in range(1, 10):
        fixture.containers[f"sl-commission-{number:032x}-initial-probe"] = {
            **copy.deepcopy(original), "id": f"{number:064x}",
        }
    config = "sl-first-settings-" + selection["attempt_id"]
    fixture.containers[config] = {**copy.deepcopy(original), "id": "9" * 64}
    review["containers"] = copy.deepcopy(fixture.containers)
    rollover.POLICY.write_bytes(rollover.raw(review))
    artifact = "first-session-reviews/" + selection["attempt_id"] + ".encrypted.json"
    fixture.receipts.documents[artifact] = {"ciphertext": "synthetic-encrypted-settings"}
    derived = rollover.CONTROL / ("review-" + selection["attempt_id"])
    derived.mkdir(mode=0o700)
    (derived / "derived.json").write_bytes(rollover.raw({
        "schema": 1, "review_sha": digest(review),
        "encrypted_sha256": hashlib.sha256(rollover.raw(fixture.receipts.documents[artifact])).hexdigest(),
    }))
    (derived / "derived.json").chmod(0o600)
    fixture.instance.review_artifact = artifact
    real_run = subprocess.run
    real_write = installation.write_new

    def scoped_write(path, body, mode):
        assert any(path.is_relative_to(root) for root in (directory, rollover.CONTROL, rollover.POLICY.parent))
        return real_write(path, body, mode)

    monkeypatch.setattr(installation, "write_new", scoped_write)

    def run(command, **kwargs):
        if command[-1] == "--first-session-rollover-inspect":
            return SimpleNamespace(returncode=0)
        if command[0] == "systemctl":
            assert command[1] == "show", "Source tests never change host units"
            return SimpleNamespace(returncode=0, stdout=b"LoadState=not-found\nActiveState=inactive\n")
        return real_run(command, **kwargs)

    monkeypatch.setattr(installation.subprocess, "run", run)
    installation.prepare_missed_first_sidecar(host.bundle, host.sha)
    (rollover.CONTROL / "operation.lock").touch(mode=0o600)
    transport = request.node.callspec.params.get("phase_transport")
    http_calls = accepted_native_transport(fixture, transport) if transport else []
    fixture.operator.run("qualify")
    fixture.instance.workspace.chmod(0o700)
    entries = []
    for number, (phase, service) in enumerate((
        ("initial", "gateway"), ("initial", "probe"), ("restored", "gateway"), ("restored", "probe"),
    ), 20):
        name = f"sl-commission-{selection['attempt_id']}-{phase}-{service}"
        image = azure_commission.GATEWAY_ID if service == "gateway" else selection["source_runtime"]["image_sha"]
        row = {**copy.deepcopy(original), "id": f"{number:064x}", "image": "sha256:" + image}
        row["state"].update(ExitCode=0, StartedAt="synthetic-original", FinishedAt="synthetic-stopped")
        fixture.containers[name] = row
        entries.append({"name": name, "image": row["image"], "id": row["id"]})
    active = fixture.instance.directory / "commission"
    active.mkdir(mode=0o700)
    (active / "active.json").write_bytes(rollover.raw({
        "schema": 1, "attempt_id": selection["attempt_id"], "data_root": str(fixture.instance.root),
        "data_uuid": selection["source_runtime"]["data_uuid"], "containers": entries,
        "expires_at": selection["expires_at"], "supervisor_pid": 2147483647,
        "supervisor_boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
    }))
    (active / "active.json").chmod(0o600)
    qualified = azure_runtime.read_reviewed_manifest(fixture.instance.directory / "qualified.json")
    rollover.APPROVAL.write_bytes(rollover.raw({
        "schema": 1, "review_sha": digest(review), "evidence_sha": qualified["evidence_sha"],
        "independently_reviewed": True,
    }))
    rollover.APPROVAL.chmod(0o600)
    fixture.operator.run("adopt")
    fixture.operator.run("release")

    class ActivationClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW + timedelta(minutes=20)

    monkeypatch.setattr(installation, "datetime", ActivationClock)
    fixture.cloud.leased = False
    for cloud in (fixture.cloud, fixture.receipts, fixture.backups):
        cloud.close = lambda: None
    import azure.storage.blob
    import azure_stop
    import docker_identity
    from vibe.trading_bot.core import azure_coordination

    monkeypatch.setattr(azure.storage.blob, "ContainerClient",
                        lambda url, container, **kwargs: {
                            "control": fixture.cloud, "receipts": fixture.receipts, "backups": fixture.backups,
                        }[container])
    monkeypatch.setattr(azure_coordination, "read_json_url",
                        lambda *args: {"resourceId": selection["source_runtime"]["vm_id"]})
    monkeypatch.setattr(docker_identity, "verify_gateway_image", lambda host: "sha256:" + azure_commission.GATEWAY_ID)
    real_host = fixture.instance.host

    def docker_run(arguments):
        if arguments[0] == "inspect":
            name = arguments[-1]
            row = real_host.inspect(name)
            return json.dumps({**row, "name": "/" + name,
                               "labels": {"strategy-lab.commission": selection["attempt_id"]}, "restart_count": 0})
        if arguments[0] == "image":
            return (selection["source_runtime"]["release_sha"] if "revision" in arguments[3]
                    else "sha256:" + selection["source_runtime"]["image_sha"])
        return "\n".join(fixture.containers) if arguments[0] == "container" else ""

    real_host.run = docker_run
    monkeypatch.setattr(azure_stop, "DockerHost", lambda *args: real_host)
    # Preserve the original selector instead of deleting it to select daily mode.
    installation.COMMISSION_POLICY.write_bytes(rollover.raw(review["commission"]))
    installation.COMMISSION_POLICY.chmod(0o600)
    snapshot = installation.activation_snapshot(host.sha)
    approval = {
        "schema": 1, "activation_id": "e" * 32,
        "expires_at": (ActivationClock.now() + timedelta(minutes=5)).isoformat(),
        "snapshot_sha256": digest(snapshot), "independently_reviewed": True,
    }
    installation.HOST_ACTIVATION_REVIEW.write_bytes(rollover.raw(approval))
    installation.HOST_ACTIVATION_REVIEW.chmod(0o600)
    return SimpleNamespace(host=host, rollover=fixture, snapshot=snapshot, real_run=real_run,
                           http_calls=http_calls)


@native_migration
@pytest.mark.parametrize("native_rollover,phase_transport", [
    ("activation", "location"), ("activation", "two-headers"), ("activation", "async-only"),
    ("large-intent-activation", "two-headers"),
], indirect=["native_rollover"])
def test_activation_accepts_actual_operator_completed_native_202_phases(closed_activation, phase_transport):
    fixture = closed_activation
    before_calls = list(fixture.http_calls)
    phases = [
        fixture.rollover.cloud.documents[fixture.rollover.operator.prefix + "/" + phase + ".json"]
        for phase in ("qualify", "adopt", "release")
    ]
    assert all(row["accepted_status"] == 202 and type(row["accepted_status"]) is int for row in phases)
    assert all(row["status_required"] is (phase_transport != "location") for row in phases)
    assert all((row["result_url"] is None) is (phase_transport == "async-only") for row in phases)
    assert [row["action"] for row in phases] == ["qualify", "adopt", "release"]
    assert all(row["state"] == "completed" for row in phases)
    assert sum(method == "POST" for method, _ in before_calls) == 3
    assert installation.activation_snapshot(fixture.host.sha) == fixture.snapshot
    assert fixture.http_calls == before_calls


@native_migration
@pytest.mark.parametrize("native_rollover", ["activation"], indirect=True)
@pytest.mark.parametrize("phase_transport", ["two-headers"])
@pytest.mark.parametrize("fault", [
    "boolean-status", "wrong-status", "nonboolean-required", "missing-required",
    "missing-operation", "false-with-different-urls", "foreign-operation", "foreign-result",
    "extra-query", "wrong-result", "wrong-review",
])
def test_activation_refuses_malformed_actual_operator_completed_202_records_without_http_or_writes(
    closed_activation, phase_transport, fault,
):
    fixture = closed_activation
    row = fixture.rollover.cloud.documents[fixture.rollover.operator.prefix + "/qualify.json"]
    if fault == "boolean-status":
        row["accepted_status"] = True
    elif fault == "wrong-status":
        row["accepted_status"] = 200
    elif fault == "nonboolean-required":
        row["status_required"] = "true"
    elif fault == "missing-required":
        del row["status_required"]
    elif fault == "missing-operation":
        row["operation_url"] = None
    elif fault == "false-with-different-urls":
        row["status_required"] = False
    elif fault in {"foreign-operation", "foreign-result"}:
        row["operation_url" if fault == "foreign-operation" else "result_url"] = "https://foreign.invalid/op"
    elif fault == "extra-query":
        row["result_url"] += "&unbound=true"
    elif fault == "wrong-result":
        row["result"]["evidence_sha"] = "0" * 64
    else:
        row["review_sha"] = "0" * 64
    before = copy.deepcopy(fixture.rollover.cloud.documents)
    before_calls = list(fixture.http_calls)
    with pytest.raises((LifecycleBlocked, installation.PreparationBlocked)):
        installation.activation_snapshot(fixture.host.sha)
    assert fixture.http_calls == before_calls and fixture.rollover.cloud.documents == before


@native_migration
@pytest.mark.parametrize("failure", [None, "abort-control", "completion"])
@pytest.mark.parametrize("native_rollover,probes", [("activation", False), ("historical-activation", True)],
                         indirect=["native_rollover"])
def test_actual_unused83_host_handover_is_pinned_and_partial_failure_is_sticky(
    closed_activation, monkeypatch, failure, probes,
):
    fixture = closed_activation
    host = fixture.host
    rules = {path: path.read_bytes() for path in (host.sudoers, host.sudoers.with_name("strategy-lab-azure-commission-abort"))}
    policies = {name: Path(name).read_bytes() for name in fixture.snapshot["files"]}
    original_replace = installation.os.replace
    original_write = installation.write_new

    def replace(source, target):
        if failure == "abort-control" and target == host.wrapper.with_name("strategy-lab-azure-commission-abort"):
            raise OSError("synthetic interrupted second control")
        return original_replace(source, target)

    def write(path, body, mode):
        if failure == "completion" and path == installation.HOST_ACTIVATION.with_suffix(".committed.json"):
            raise OSError("synthetic unavailable completion barrier")
        return original_write(path, body, mode)

    monkeypatch.setattr(installation.os, "replace", replace)
    monkeypatch.setattr(installation, "write_new", write)
    if failure:
        with pytest.raises(OSError):
            installation.activate_unused_first_host(host.sha)
        assert not installation.HOST_ACTIVATION.with_suffix(".committed.json").exists()
        blocked = fixture.real_run(
            [str(host.target / "venv/bin/python"), "-I", "-B", str(host.target / "stop_launcher.py"), "--verify-host"],
            user=1000, group=1000, extra_groups=(), cwd="/", env=installation.BUILD_ENV,
            capture_output=True, timeout=90,
        )
        assert blocked.returncode == 1
    else:
        original_review = installation.HOST_ACTIVATION_REVIEW.read_bytes()
        expired = json.loads(original_review)
        expired["expires_at"] = NOW.isoformat()
        installation.HOST_ACTIVATION_REVIEW.write_bytes(rollover.raw(expired))
        with pytest.raises(preparation.PreparationBlocked, match="deadline"):
            installation.activate_unused_first_host(host.sha)
        installation.HOST_ACTIVATION_REVIEW.write_bytes(original_review)
        assert not installation.HOST_ACTIVATION_STATE.exists()
        prepared_environment = host.target / "venv" / "pyvenv.cfg"
        original_environment = prepared_environment.read_bytes()
        prepared_environment.write_bytes(original_environment + b"\nforeign = true\n")
        with pytest.raises(preparation.PreparationBlocked):
            installation.activate_unused_first_host(host.sha)
        prepared_environment.write_bytes(original_environment)
        assert not installation.HOST_ACTIVATION_STATE.exists()
        original_owner = copy.deepcopy(fixture.rollover.cloud.documents["owner.json"])
        fixture.rollover.cloud.documents["owner.json"]["config_sha"] = "0" * 64
        with pytest.raises(preparation.PreparationBlocked):
            installation.activate_unused_first_host(host.sha)
        assert not installation.HOST_ACTIVATION_STATE.exists()
        fixture.rollover.cloud.documents["owner.json"] = original_owner
        for forbidden in ("first-installs/foreign.json", "dispatchers/foreign.json", "sessions/foreign.json"):
            fixture.rollover.cloud.documents[forbidden] = {"schema": 1}
            with pytest.raises(preparation.PreparationBlocked):
                installation.activate_unused_first_host(host.sha)
            del fixture.rollover.cloud.documents[forbidden]
            assert not installation.HOST_ACTIVATION_STATE.exists()
        rollover.BOOTSTRAP.write_bytes(b"synthetic-partial-bootstrap")
        with pytest.raises(preparation.PreparationBlocked):
            installation.activate_unused_first_host(host.sha)
        rollover.BOOTSTRAP.unlink()
        assert not installation.HOST_ACTIVATION_STATE.exists()
        installation.activate_unused_first_host(host.sha)
        record = azure_runtime.read_reviewed_manifest(installation.HOST_ACTIVATION)
        assert record["state"] == "completed" and record["runtime_sha256"] == digest(
            fixture.rollover.instance.document["target_runtime"],
        )
        assert host.wrapper.read_bytes() == installation.wrapper(host.target).encode()
        assert len(fixture.snapshot["containers"]) == 15
        script = f"""
import sys, json, subprocess
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace
sys.path[:0] = [{str(host.target / 'source/deploy/ibkr-docker')!r}, {str(host.target / 'source')!r}]
import install_azure_host as h, azure_resume as r, azure_commission as c
h.RELEASES = Path({str(installation.RELEASES)!r})
h.REPO = Path({str(installation.REPO)!r})
h.WRAPPER = Path({str(installation.WRAPPER)!r})
h.SUDOERS = Path({str(installation.SUDOERS)!r})
h.DAILY_POLICY = Path({str(rollover.DAILY)!r})
h.HOST_ACTIVATION = Path({str(installation.HOST_ACTIVATION)!r})
h.HOST_ACTIVATION_STATE = Path({str(installation.HOST_ACTIVATION_STATE)!r})
r.DAILY_POLICY = h.DAILY_POLICY
c.POLICY = Path({str(installation.COMMISSION_POLICY)!r})
class DailySelected(BaseException): pass
def selected(*args): raise DailySelected()
def wrong(*args): raise AssertionError("Retained commissioning must not run")
r.AzureOwnerReader = lambda storage: SimpleNamespace(_read=selected)
c.main = wrong
sys.argv = ["launcher.py"]
def verify_host():
    return subprocess.run(
        [{str(host.target / 'venv/bin/python')!r}, "-I", "-B",
         {str(host.target / 'stop_launcher.py')!r}, "--verify-host"],
        user=1000, group=1000, extra_groups=(), cwd="/", env=h.BUILD_ENV,
        capture_output=True, timeout=90,
    )
assert verify_host().returncode == 0
for hour, minute in [(13,30), (21,30)]:
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None): return datetime(2026,12,17,hour,minute,tzinfo=timezone.utc)
    h.datetime = Clock
    r.datetime = Clock
    h.root_activation_gate()
    try: r.main()
    except DailySelected: pass
    else: raise AssertionError("Valid completed mapping must select the daily path")
original = h.HOST_ACTIVATION.read_bytes()
for mutation in ["missing", "malformed"]:
    if mutation == "missing": h.HOST_ACTIVATION.unlink()
    else: h.HOST_ACTIVATION.write_bytes(b"{{malformed")
    assert r.main() == 1
    assert verify_host().returncode == 1
    h.HOST_ACTIVATION.write_bytes(original)
    h.HOST_ACTIVATION.chmod(0o644)
print("installed-selector-gates-ok")
"""
        result = fixture.real_run(
            [str(host.target / "venv/bin/python"), "-I", "-B", "-c", script],
            env=installation.BUILD_ENV, check=True, capture_output=True, text=True, timeout=90,
        )
        assert result.stdout.strip() == "installed-selector-gates-ok"
    for path, body in rules.items():
        assert path.read_bytes() == body, "No new or broader root grant"
    assert policies == {name: Path(name).read_bytes() for name in policies}
    assert installation.tree_digest(host.old) == host.before
    assert installation.tree_digest(host.target) == fixture.snapshot["helper_tree_sha256"]
    with pytest.raises(preparation.PreparationBlocked, match="already attempted"):
        installation.activate_unused_first_host(host.sha)


@pytest.mark.parametrize("field", ["generation", "first_install", "admission", "release_sha", "config_sha"])
def test_active_authority_ignores_only_lifecycle_observation_fields(field):
    owner = {
        "owner_vm": "synthetic-vm", "generation": 2, "release_sha": installation.UNUSED_FIRST_SHA,
        "config_sha": "1" * 64, "calendar_sha": "2" * 64, "image_sha": "3" * 64,
        "admission": {"session": "2026-12-17", "mode": "operator_session", "grant_id": "a" * 32},
        "first_install": {"lineage_id": "b" * 32},
    }
    runtime = {"release_sha": installation.UNUSED_FIRST_SHA}
    policy = {"data_root": "/synthetic/data", "data_uuid": "synthetic-uuid"}
    record = {
        "runtime_sha256": digest(runtime), "session_sha256": digest({"session": "2026-12-17"}),
        "authority_sha256": digest(installation.activation_authority(owner)),
        "data_root": policy["data_root"], "data_sha256": digest(policy),
    }
    current = {**owner, "observed_at": "2026-12-17T21:30:00+00:00",
               "operation_deadline": "2026-12-17T13:40:00+00:00", "armed": False, "paused": False}
    binding = {"policy": runtime, "session": "2026-12-17"}
    installation.verify_activated_binding(record, binding, policy, current)
    current[field] = None
    with pytest.raises(preparation.PreparationBlocked):
        installation.verify_activated_binding(record, binding, policy, current)
