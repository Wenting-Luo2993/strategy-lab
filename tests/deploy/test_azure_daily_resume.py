"""Exact bot/Gateway restore with real SQLite and retained post-backup history."""

import hashlib
import io
import importlib.util
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing, redirect_stdout
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_azure_controller import daily_shell, native_guest_envelope, module as controller
from test_azure_recovery_sets import MemoryStorage
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, digest
from vibe.trading_bot.core.recovery_sets import VerifiedRecoverySets
from vibe.trading_bot.core.shutdown_snapshot import snapshot

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Supported host requires native directory fsync/SQLite")
sys.path.insert(0, str(DIRECTORY))
try:
    spec = importlib.util.spec_from_file_location("azure_resume", DIRECTORY / "azure_resume.py")
    resume = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(resume)
finally:
    sys.path.remove(str(DIRECTORY))


@pytest.fixture
def recovery(tmp_path, monkeypatch):
    data = tmp_path / "disk"
    roots = resume.roots(data)
    for root in roots.values():
        root.mkdir(parents=True)
    databases = set()
    for number in range(6):
        path = roots["data/trading-bot"] / f"db{number}.db"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("CREATE TABLE retained(value TEXT)")
            connection.execute("INSERT INTO retained VALUES ('original-account-history')")
            connection.commit()
        databases.add(path)
    fence = roots["data/trading-bot"] / "local" / "daily_lifecycle.db"
    fence.parent.mkdir()
    with closing(sqlite3.connect(fence)) as connection:
        connection.execute("CREATE TABLE daily_lifecycle(session TEXT PRIMARY KEY, identity_sha TEXT, phase TEXT)")
        connection.execute("INSERT INTO daily_lifecycle VALUES ('2026-12-07', 'previous', 'closed')")
        connection.commit()
    databases.add(fence)
    (roots["logs/trading-bot"] / "bot.log").write_text("original-bot-log\n")
    (roots["deployment"] / "application-stop.json").write_text('{"schema":1,"synthetic":true}')
    (roots["gateway/tws_settings"] / "jts.ini").write_text("synthetic-commissioned-settings\n")
    for name in ("trading-bot", "ib-gateway"):
        (roots["logs/containers"] / f"{name}.jsonl").write_text("original-container-history\n")
    calendar = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic", "first_day": "2026-12-07",
        "last_day": "2026-12-08", "sessions": {
            day: {"open": day + "T14:30:00+00:00", "close": day + "T21:00:00+00:00", "early_close": False}
            for day in ("2026-12-07", "2026-12-08")
        },
    }
    policy = {"vm_id": "/subscriptions/synthetic/virtualMachines/vm", "calendar": calendar,
              "release_sha": "a" * 40, "image_sha": "b" * 64}
    identity = Identity("2026-12-07", policy["vm_id"], "old-boot", policy["release_sha"],
                        digest(policy), digest(calendar), 1, policy["image_sha"])

    class Storage(MemoryStorage):
        def materialize(self, name, target, size, sha256):
            body = self.objects[name]
            if len(body) != size or hashlib.sha256(body).hexdigest() != sha256:
                raise LifecycleBlocked("synthetic corrupt adopted component")
            with target.open("xb") as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
            target.chmod(0o600)

    storage = Storage()
    staging = tmp_path / "snapshot"
    staging.mkdir()
    files = snapshot(roots, databases, staging, lambda: None, gateway_files={"gateway/tws_settings/jts.ini"})
    name = VerifiedRecoverySets(storage).commit(files, identity, datetime(2026, 12, 7, 22, tzinfo=timezone.utc))
    adopted = {"manifest": name, "sha256": hashlib.sha256(storage.objects[name]).hexdigest()}
    # These writes are deliberately AFTER the manifest. They must survive in
    # the original archived tree, not be silently treated as adopted files.
    commit = roots["deployment"] / f"receipt-{identity.sha}.json"
    commit.write_text(json.dumps({"schema": 1, "receipt": {"backup": adopted}}))
    commit.chmod(0o600)
    (roots["deployment"] / "deploys.log").write_text("original stop succeeded\nlater receipt/control commit\n")
    native = resume.read_regular_file

    def local_uid_read(path, *args, **kwargs):
        assert kwargs["expected_uid"] == 1000
        kwargs["expected_uid"] = os.getuid() if os.name == "posix" else kwargs["expected_uid"]
        return native(path, *args, **kwargs)

    if os.name == "posix":
        monkeypatch.setattr(resume, "read_regular_file", local_uid_read)
    return SimpleNamespace(data=data, roots=roots, storage=storage, adopted=adopted, policy=policy,
                           identity=identity, commit=commit, fence=fence, target=datetime(2026, 12, 8, 13, 35, tzinfo=timezone.utc))


def restore(fixture, check=lambda: None):
    return resume.restore_exact(
        fixture.data, fixture.adopted, fixture.storage, "c" * 32,
        {"gateway/tws_settings/jts.ini"}, check, operator_session=True,
        runtime_policy=fixture.policy, clock=lambda: fixture.target,
    )


@pytest.mark.parametrize("stateless", [False, True])
def test_intentionally_empty_gateway_restore_requires_explicit_stateless_contract(recovery, tmp_path, stateless):
    r = recovery
    staging = tmp_path / "stateless-snapshot"
    staging.mkdir()
    files = snapshot(
        {name: path for name, path in r.roots.items() if not name.startswith("gateway/")},
        set(r.roots["data/trading-bot"].rglob("*.db")), staging, lambda: None,
    )
    name = VerifiedRecoverySets(r.storage).commit(files, r.identity, datetime(2026, 12, 7, 23, tzinfo=timezone.utc))
    adopted = {"manifest": name, "sha256": hashlib.sha256(r.storage.objects[name]).hexdigest()}
    original = (r.roots["gateway/tws_settings"] / "jts.ini").read_bytes()

    def execute():
        return resume.restore_exact(
            r.data, adopted, r.storage, "f" * 32, set(), lambda: None,
            operator_session=True, runtime_policy=r.policy, clock=lambda: r.target,
            stateless_gateway=stateless,
        )

    if stateless:
        assert execute() == digest({})
        assert not any(r.roots["gateway/tws_settings"].iterdir())
        assert (r.data / "history" / ("f" * 32) / "gateway" / "tws_settings" / "jts.ini").read_bytes() == original
        assert not any("/gateway/" in name for name in r.storage.objects if name.startswith(adopted["manifest"][:-13]))
    else:
        with pytest.raises(LifecycleBlocked, match="required configured root"):
            execute()
        assert (r.roots["gateway/tws_settings"] / "jts.ini").read_bytes() == original


@pytest.fixture
def first_host(recovery, tmp_path):
    r = recovery
    data = tmp_path / "virgin-disk"
    for path in resume.roots(data).values():
        path.mkdir(parents=True)
    identity = Identity("2026-12-08", r.policy["vm_id"], "new-boot", r.policy["release_sha"],
                        digest(r.policy), digest(r.policy["calendar"]), 1, r.policy["image_sha"])
    auth = {
        "schema": 1, "history_boundary": "new_history_no_oracle_import",
        "lineage_id": "6" * 32, "data_root": str(data),
        "account_id": "DU-SYNTHETIC", "dashboard_account_id": "dashboard-synthetic",
        "client_id": 201, "policy_sha": digest(r.policy), "owner_generation": 1,
        "session": identity.session, "grant_id": "7" * 32,
    }
    owner = {
        "schema": 1, "armed": False, "paused": False, "owner_vm": identity.vm_id,
        "generation": 1, "release_sha": identity.release_sha, "config_sha": identity.config_sha,
        "calendar_sha": identity.calendar_sha, "image_sha": identity.image_sha,
        "observed_at": r.target.isoformat(),
        "admission": {"session": identity.session, "mode": "operator_session", "grant_id": auth["grant_id"]},
        "first_install": auth, "recovery": None, "gateway_sha": digest({}),
    }
    return SimpleNamespace(recovery=r, data=data, identity=identity, auth=auth, owner=owner)


@pytest.mark.parametrize("fault", [None, "no_authorization", "nonempty", "namespace", "generation", "interrupted"])
def test_first_host_preparation_is_explicit_virgin_and_create_once(first_host, fault):
    r = first_host.recovery
    data, identity, auth, owner = first_host.data, first_host.identity, first_host.auth, first_host.owner
    old_history = r.commit.read_bytes()
    sentinel = data / "data" / "trading-bot" / "old-journal.db"
    if fault == "nonempty":
        sentinel.write_bytes(b"must-not-be-overwritten")
    elif fault == "namespace":
        auth["data_root"] = "/mnt/another-lineage"
    elif fault == "generation":
        auth["owner_generation"] = 2
    elif fault == "interrupted":
        (data / "deployment" / resume.INTENT).write_bytes(b"partial-intent")
    selected = None if fault == "no_authorization" else auth
    if fault is None:
        result = resume.prepare_first_install(data, selected, r.policy, owner, identity, lambda: None, clock=lambda: r.target)
        assert result == digest({})
        intent = json.loads((data / "deployment" / resume.INTENT).read_bytes())
        assert intent["authorization"] == auth and intent["identity"] == asdict(identity)
        with pytest.raises(LifecycleBlocked, match="virgin"):
            resume.prepare_first_install(data, selected, r.policy, owner, identity, lambda: None, clock=lambda: r.target)
    else:
        with pytest.raises(LifecycleBlocked):
            resume.prepare_first_install(data, selected, r.policy, owner, identity, lambda: None, clock=lambda: r.target)
    assert r.commit.read_bytes() == old_history
    if sentinel.exists():
        assert sentinel.read_bytes() == b"must-not-be-overwritten"


@pytest.mark.parametrize("fault", [None, "nonempty", "helper-refusal"])
def test_bash_resume_records_result_only_after_first_install_helper(first_host, tmp_path, fault):
    """Execute the actual action; only host preflight/privilege and Git metadata are synthetic."""
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is required for deployment behavior validation")
    host = first_host
    deployment = host.data / "deployment"
    deploy = tmp_path / "checkout" / "deploy" / "ibkr-docker"
    deploy.mkdir(parents=True)
    log = deployment / "deploys.log"
    (deploy / "deploys.log").symlink_to(log)
    sentinel = host.data / "data" / "trading-bot" / "retained.db"
    if fault == "nonempty":
        sentinel.write_bytes(b"retained-history")
    context = tmp_path / "context.json"
    context.write_text(json.dumps({
        "data": str(host.data), "authorization": host.auth, "runtime": host.recovery.policy,
        "owner": host.owner, "identity": asdict(host.identity),
        "now": host.recovery.target.isoformat(), "fault": fault,
    }))
    helper = tmp_path / "helper.py"
    helper.write_text(
        "import json,sys\n"
        "from datetime import datetime\n"
        "from pathlib import Path\n"
        f"sys.path[:0] = {[str(DIRECTORY.parents[1]), str(DIRECTORY)]!r}\n"
        "import azure_resume as resume\n"
        "from vibe.trading_bot.core.daily_lifecycle import Identity\n"
        "context=json.loads(Path(sys.argv[1]).read_text())\n"
        "data=Path(context['data'])\n"
        "if context['fault']=='helper-refusal': raise SystemExit(37)\n"
        "resume.prepare_first_install(data,context['authorization'],context['runtime'],context['owner'],\n"
        "    Identity(**context['identity']),lambda:None,clock=lambda:datetime.fromisoformat(context['now']))\n"
        "assert (data/'deployment'/resume.INTENT).is_file()\n"
        "assert not (data/'deployment'/'deploys.log').exists(), 'launcher wrote before native intent'\n"
    )
    source = (DIRECTORY / "deploy.sh").read_text()
    before, dispatch = source.rsplit('\ncase "$ACTION" in\n', 1)
    seams = (
        "\nacquire_lock() { :; }\npreflight() { :; }\n"
        "git() { printf 'offline-revision\\n'; }\n"
        "sudo() {\n"
        '  [[ "$*" == "-n -- /usr/local/sbin/strategy-lab-azure-resume" ]] || return 99\n'
        f"  {shlex.quote(sys.executable)} {shlex.quote(str(helper))} {shlex.quote(str(context))}\n"
        "}\n"
    )
    script = deploy / "deploy.sh"
    script.write_text(before + seams + '\ncase "$ACTION" in\n' + dispatch)
    result = subprocess.run([bash, str(script), "azure-resume", "--yes"],
                            capture_output=True, text=True, timeout=30)
    recorded = log.read_text().splitlines()
    assert len(recorded) == 1
    if fault is None:
        assert result.returncode == 0, result.stderr
        assert "action=azure-resume result=completed" in recorded[0]
        assert json.loads((deployment / resume.INTENT).read_bytes())["authorization"] == host.auth
    else:
        assert result.returncode != 0
        assert "action=azure-resume result=failed" in recorded[0]
        assert "do not retry automatically" in result.stderr
        assert not (deployment / resume.INTENT).exists()
        if fault == "nonempty":
            assert "requires a virgin" in result.stderr
            assert sentinel.read_bytes() == b"retained-history"


def test_first_install_resume_checkpoint_requires_committed_application_genesis(first_host, monkeypatch):
    host = first_host
    identity = Identity(
        host.identity.session, host.identity.vm_id, Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        host.identity.release_sha, host.identity.config_sha, host.identity.calendar_sha,
        host.identity.owner_generation, host.identity.image_sha,
    )
    clock = SimpleNamespace(now=lambda tz: host.recovery.target)
    monkeypatch.setattr(resume, "datetime", clock)
    resume.prepare_first_install(
        host.data, host.auth, host.recovery.policy, host.owner, identity, lambda: None,
    )
    local = host.data / "data" / "trading-bot" / "local"
    local.mkdir()
    with closing(sqlite3.connect(local / "daily_lifecycle.db")) as connection:
        connection.execute("CREATE TABLE daily_lifecycle(session TEXT PRIMARY KEY, identity_sha TEXT, phase TEXT)")
        connection.execute("INSERT INTO daily_lifecycle VALUES (?,?,'resumed')", (identity.session, identity.sha))
        connection.commit()
    binding = {
        "policy": host.recovery.policy, "session": identity.session, "boot_id": identity.boot_id,
        "grant_id": host.auth["grant_id"], "first_install": host.auth,
    }
    reader = SimpleNamespace(_read=lambda: host.owner)
    containers = SimpleNamespace(inspect=lambda name: {"state": {"Running": True}})
    with pytest.raises(resume.InitializationPending, match="not committed"):
        resume.session_initialized(DIRECTORY, host.data, binding, reader, containers)
    resume.create_once(host.data / "deployment" / resume.COMMITTED, json.dumps({
        "identity": asdict(identity), "authorization": host.auth, "status": "stores_initialized_entries_closed",
    }).encode())
    assert resume.session_initialized(DIRECTORY, host.data, binding, reader, containers) == identity


def test_exact_restore_retains_late_receipt_controls_and_actual_database_history(recovery):
    r = recovery
    prior = r.commit.read_bytes()
    result = restore(r)
    assert len(result) == 64
    assert not r.commit.exists()
    archive = r.data / "history" / ("c" * 32)
    assert (archive / "deployment" / r.commit.name).read_bytes() == prior
    assert "later receipt/control commit" in (archive / "deployment" / "deploys.log").read_text()
    evidence = json.loads((archive / "archive-manifest.json").read_bytes())
    assert evidence["recovery"] == r.adopted
    assert "deployment/" + r.commit.name in evidence["files"]
    with closing(sqlite3.connect(r.roots["data/trading-bot"] / "db0.db")) as connection:
        assert connection.execute("SELECT value FROM retained").fetchall() == [("original-account-history",)]
    with closing(sqlite3.connect(r.fence)) as connection:
        assert connection.execute("SELECT session,phase FROM daily_lifecycle").fetchall() == [("2026-12-07", "closed")]
    assert (r.roots["gateway/tws_settings"] / "jts.ini").read_text() == "synthetic-commissioned-settings\n"
    with pytest.raises(LifecycleBlocked, match="already attempted"):
        restore(r)


@pytest.mark.parametrize("fault", [None, "missing_in_backup", "changed_lineage", "partial_genesis", "missing_recovery"])
def test_normal_restore_retains_genesis_and_never_uses_it_as_repair_authority(recovery, tmp_path, fault):
    r = recovery
    for name in (resume.INTENT, resume.STARTED, resume.COMMITTED):
        (r.roots["deployment"] / name).write_text(json.dumps({"schema": 1, "lineage_id": "8" * 32, "kind": name}))
    staging = tmp_path / "genesis-backup"
    staging.mkdir()
    files = snapshot(
        r.roots, {path for root in r.roots.values() for path in root.rglob("*.db")},
        staging, lambda: None, gateway_files={"gateway/tws_settings/jts.ini"},
    )
    if fault == "missing_in_backup":
        files.pop("deployment/" + resume.COMMITTED)
    name = VerifiedRecoverySets(r.storage).commit(files, r.identity, datetime(2026, 12, 7, 22, tzinfo=timezone.utc))
    r.adopted = {"manifest": name, "sha256": hashlib.sha256(r.storage.objects[name]).hexdigest()}
    if fault == "changed_lineage":
        (r.roots["deployment"] / resume.COMMITTED).write_bytes(b"another-lineage")
    elif fault == "partial_genesis":
        (r.roots["deployment"] / resume.STARTED).unlink()
    elif fault == "missing_recovery":
        r.adopted = None
    retained = {path: path.read_bytes() for root in r.roots.values() for path in root.rglob("*") if path.is_file()}
    if fault is None:
        restore(r)
        assert all(path.read_bytes() == raw for path, raw in retained.items() if path.name in {
            resume.INTENT, resume.STARTED, resume.COMMITTED,
        })
    else:
        with pytest.raises(LifecycleBlocked):
            restore(r)
        assert all(path.read_bytes() == raw for path, raw in retained.items())


@pytest.mark.parametrize("fault", ["current_attempt", "corrupt_object", "missing_gateway", "deadline", "prior_failure"])
def test_restore_failure_preserves_originals_and_never_normalizes_candidates(recovery, fault):
    r = recovery
    original = r.commit.read_bytes()
    if fault == "current_attempt":
        with closing(sqlite3.connect(r.fence)) as connection:
            connection.execute("INSERT INTO daily_lifecycle VALUES ('2026-12-08', 'attempted', 'entries_closed')")
            connection.commit()
    elif fault in {"corrupt_object", "missing_gateway"}:
        prefix = r.adopted["manifest"].removesuffix("manifest.json")
        name = prefix + ("data/trading-bot/db0.db" if fault == "corrupt_object" else "gateway/tws_settings/jts.ini")
        if fault == "corrupt_object":
            r.storage.objects[name] = b"foreign history"
        else:
            del r.storage.objects[name]
    elif fault == "prior_failure":
        (r.data / "runtime").mkdir()
        (r.data / "runtime" / "resume-failed.json").write_text("{}")
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if fault == "deadline" and calls > 5:
            raise LifecycleBlocked("original deadline expired")

    with pytest.raises((LifecycleBlocked, KeyError)):
        restore(r, check)
    assert r.commit.read_bytes() == original
    with closing(sqlite3.connect(r.roots["data/trading-bot"] / "db0.db")) as connection:
        assert connection.execute("SELECT value FROM retained").fetchone()[0] == "original-account-history"


def test_partial_promotion_keeps_original_roots_and_refuses_reuse(recovery, monkeypatch):
    r = recovery
    native = resume.os.rename
    calls = 0

    def fail(source, target):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise OSError("synthetic disk failure after first root promotion")
        return native(source, target)

    monkeypatch.setattr(resume.os, "rename", fail)
    with pytest.raises(OSError):
        restore(r)
    assert (r.data / "history" / ("c" * 32) / "data" / "trading-bot" / "db0.db").exists()
    assert r.commit.exists()
    with pytest.raises(LifecycleBlocked, match="already attempted"):
        restore(r)


@pytest.mark.parametrize("changed", [False, True])
def test_scheduled_restore_requires_reconciled_post_backup_receipt(recovery, changed):
    r = recovery
    if changed:
        r.commit.write_text(json.dumps({"schema": 1, "receipt": {"backup": {"manifest": r.adopted["manifest"], "sha256": "0" * 64}}}))
        r.commit.chmod(0o600)
    arguments = (
        r.data, r.adopted, r.storage, "d" * 32, {"gateway/tws_settings/jts.ini"}, lambda: None,
    )
    if changed:
        with pytest.raises(LifecycleBlocked, match="does not reconcile"):
            resume.restore_exact(*arguments, runtime_policy=r.policy, clock=lambda: r.target)
        assert r.commit.exists()
    else:
        resume.restore_exact(*arguments, runtime_policy=r.policy, clock=lambda: r.target)
        assert (r.data / "history" / ("d" * 32) / "deployment" / r.commit.name).exists()


@pytest.mark.parametrize("content", [b"one-history", b"foreign!!!!", b"one-history-plus"])
def test_actual_storage_adapter_materializes_only_complete_verified_chunks(tmp_path, monkeypatch, content):
    from vibe.trading_bot.storage import sync

    expected = b"one-history"
    target = tmp_path / "component"

    def chunks():
        assert target.stat().st_mode & 0o077 == 0
        yield content[:3]
        yield content[3:]

    blob = SimpleNamespace(download_blob=lambda **kwargs: SimpleNamespace(chunks=chunks))
    monkeypatch.setattr(sync, "ContainerClient", lambda **kwargs: SimpleNamespace(
        get_blob_client=lambda name: blob, close=lambda: None,
    ))
    storage = sync.AzureRecoveryStorage("syntheticstorage")
    try:
        if content == expected:
            storage.materialize("sets/synthetic/component", target, len(expected), hashlib.sha256(expected).hexdigest())
            assert target.read_bytes() == expected
            with pytest.raises(FileExistsError):
                storage.materialize("sets/synthetic/component", target, len(expected), hashlib.sha256(expected).hexdigest())
            assert target.read_bytes() == expected
        else:
            with pytest.raises(LifecycleBlocked):
                storage.materialize("sets/synthetic/component", target, len(expected), hashlib.sha256(expected).hexdigest())
    finally:
        storage.close()


@pytest.mark.parametrize("fault", [None, "gateway_exit", "deadline", "owner", "late"])
def test_actual_start_path_orders_gateway_before_bot_and_keeps_failure_fence(
    recovery, monkeypatch, capsys, fault, daily_shell,
):
    from datetime import timedelta
    from vibe.trading_bot.core.daily_lifecycle import SessionManifest

    r = recovery
    r.policy = {**r.policy, "storage": "syntheticstorage", "data_uuid": "1" * 36}
    now = SimpleNamespace(value=r.target)

    class HostDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            now.value += timedelta(milliseconds=1)
            return now.value

    monkeypatch.setattr(resume, "datetime", HostDateTime)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    identity = Identity("2026-12-08", r.policy["vm_id"], boot, r.policy["release_sha"],
                        digest(r.policy), digest(r.policy["calendar"]), 1, r.policy["image_sha"])
    owner = {
        "schema": 1, "owner_vm": identity.vm_id, "generation": 1, "paused": False, "armed": True,
        "release_sha": identity.release_sha, "config_sha": identity.config_sha,
        "calendar_sha": identity.calendar_sha, "image_sha": identity.image_sha,
        "observed_at": now.value.isoformat(), "operation_deadline": (now.value + timedelta(minutes=10)).isoformat(),
        "admission": {"mode": "scheduled", "session": identity.session, "grant_id": "e" * 32},
    }
    binding = {"policy": r.policy, "session": identity.session, "boot_id": boot, "grant_id": "e" * 32}
    session = SessionManifest(r.policy["calendar"], digest(r.policy["calendar"])).session_at(now.value)
    def read_owner():
        now.value += timedelta(seconds=1)
        return {**owner, "observed_at": now.value.isoformat()}

    reader = SimpleNamespace(_read=read_owner)
    deploy = Path("/opt/strategy-lab/deploy/ibkr-docker")
    monkeypatch.setattr(resume, "load_context", lambda: (
        {"runtime_policy": r.policy}, {}, deploy, r.data, reader, owner, identity, session,
    ))
    monkeypatch.setattr(resume, "read_reviewed_manifest", lambda path: binding)
    (r.data / "runtime").mkdir()
    commands = []
    running = set()

    class Host:
        def __init__(self, *args):
            self.running = running

        def run(self, command):
            commands.append(command)
            if command[-1] == "ib-gateway":
                self.running.add(resume.GATEWAY)
            else:
                self.running.add(resume.BOT)
                with closing(sqlite3.connect(r.fence)) as connection:
                    connection.execute("INSERT INTO daily_lifecycle VALUES (?,?,'resumed')", (identity.session, identity.sha))
                    connection.commit()

        def inspect(self, name):
            if name == resume.GATEWAY:
                if fault == "deadline":
                    owner["operation_deadline"] = now.value.isoformat()
                elif fault == "owner":
                    owner["generation"] = 2
                elif fault == "late":
                    now.value += timedelta(hours=1)
            return {"state": {"Running": name in self.running and fault != "gateway_exit",
                              "Health": {"Status": "healthy"}}}

    monkeypatch.setattr(resume, "DockerHost", Host)
    if fault is None:
        monkeypatch.syspath_prepend(str(DIRECTORY))
        import capital_requalification
        import azure_commission
        import install_azure_host as installation

        monkeypatch.setattr(installation, "HOST_ACTIVATION", r.data / "absent-activation")
        monkeypatch.setattr(installation, "HOST_ACTIVATION_STATE", r.data / "absent-activation-state")
        monkeypatch.setattr(capital_requalification, "POLICY", r.data / "absent-capital")
        monkeypatch.setattr(azure_commission, "POLICY", r.data / "absent-commission")
        monkeypatch.setattr(resume, "BOOTSTRAP", r.data / "root-bootstrap.json")
        monkeypatch.setattr(resume, "os", SimpleNamespace(**dict(vars(os), getuid=lambda: 0)))
        monkeypatch.setattr(resume, "AzureOwnerReader", lambda *args: reader)
        monkeypatch.setattr(resume, "read_reviewed_manifest", lambda path: (
            {"runtime_policy": r.policy, "data_root": str(r.data)} if path == resume.DAILY_POLICY else binding
        ))
        children = []
        def child(script, action, timeout):
            assert script == str(Path(resume.__file__).resolve()) and 0 < timeout <= 600
            children.append(action)
            if action == "--prepare":
                return 0, json.dumps(binding).encode()
            assert action == "--start"
            output = io.StringIO()
            with redirect_stdout(output):
                resume.start_user()
            return 0, output.getvalue().encode()
        monkeypatch.setattr(resume, "deployment_child", child)
        monkeypatch.setattr(resume.sys, "argv", ["launcher.py"])
        capsys.readouterr()
        assert resume.main() == 0
        output = capsys.readouterr()
        assert output.err == "" and children == ["--prepare", "--start"]
        full = daily_shell("azure-resume", output.out)
        assert full.returncode == 0, full.stdout + full.stderr
        proof = controller.guest_result(native_guest_envelope(full.stdout, full.stderr), "SL_RESUMED")
        assert proof == {"identity": asdict(identity), "grant_id": binding["grant_id"]}
        monkeypatch.setattr(resume, "os", SimpleNamespace(**dict(vars(os), getuid=lambda: 1000)))
        monkeypatch.setattr(resume, "DEPLOY", deploy)
        monkeypatch.setattr(resume, "verify_data_mount", lambda *args: None)
        monkeypatch.setattr(resume.sys, "argv", ["azure_resume.py", "--check"])
        assert resume.main() == 0
        output = capsys.readouterr()
        full = daily_shell("azure-session-check", output.out, output.err)
        assert full.returncode == 0, full.stdout + full.stderr
        assert controller.guest_result(
            native_guest_envelope(full.stdout, full.stderr), "SL_SESSION_INITIALIZED",
        ) == {"identity_sha": identity.sha, "entry_admission_verified": False}
        assert [command[-1] for command in commands] == ["ib-gateway", "trading-bot"]
        assert all("--no-build" in command and command[command.index("--pull") + 1] == "never" for command in commands)
    else:
        with pytest.raises(LifecycleBlocked):
            resume.start_user()
        assert [command[-1] for command in commands] == ["ib-gateway"]
    assert (r.data / "runtime" / ("start-" + "e" * 32 + ".json")).exists()
    with pytest.raises(LifecycleBlocked, match="already attempted"):
        resume.start_user()


def retirement_failure(monkeypatch, capsys, action):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import first_session_postroot

    monkeypatch.setattr(first_session_postroot, "main", action)
    monkeypatch.setattr(resume, "os", SimpleNamespace(**dict(vars(os), name="posix", getuid=lambda: 0)))
    monkeypatch.setattr(resume.sys, "argv", ["azure_resume.py", "--first-session-retirement-observe"])
    assert resume.main() == 1
    return capsys.readouterr()


def test_retirement_failure_reports_only_deepest_reviewed_site(monkeypatch, capsys, tmp_path):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import first_session_postroot

    def secret_failure(_action):
        first_session_postroot.read(tmp_path / "PRIVATE-RETIREMENT-VALUE")

    output = retirement_failure(monkeypatch, capsys, secret_failure)
    assert output.out == ""
    assert re.fullmatch(
        r"Finite retirement observation failed \(FileNotFoundError at install_azure_host\.py:[1-9]\d*\); "
        r"preserve original authority, evidence and sticky progress; no replay\.\n", output.err,
    )


def test_retirement_failure_without_trusted_site_keeps_generic_output(monkeypatch, capsys):
    def untrusted_failure(_action):
        raise RuntimeError("PRIVATE-UNTRUSTED-MESSAGE")

    output = retirement_failure(monkeypatch, capsys, untrusted_failure)
    assert output.out == ""
    assert output.err == (
        "Finite retirement observation failed (RuntimeError); "
        "preserve original authority, evidence and sticky progress; no replay.\n"
    )
