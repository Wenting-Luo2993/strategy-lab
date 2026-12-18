"""Offline host/receipt contracts with real temporary SQLite and synthetic Docker/Blob."""

import copy
import importlib.util
import json
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_azure_controller import daily_shell, native_guest_envelope, module as controller

from test_azure_recovery_sets import MemoryStorage
from vibe.trading_bot.core.daily_lifecycle import Identity, LifecycleBlocked, digest
from vibe.trading_bot.core import shutdown_receipt
from vibe.trading_bot.core.recovery_sets import VerifiedRecoverySets, parse_manifest
from vibe.trading_bot.core.shutdown_snapshot import require_nonsecret_files, snapshot
from vibe.trading_bot.storage.sqlite_store import retained_sqlite_inventory

DIRECTORY = Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"
sys.path.insert(0, str(DIRECTORY))
try:
    spec = importlib.util.spec_from_file_location("azure_stop", DIRECTORY / "azure_stop.py")
    stop = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(stop)
finally:
    sys.path.remove(str(DIRECTORY))

NOW = datetime(2026, 12, 7, 22, tzinfo=timezone.utc)


@pytest.fixture
def stopped_host(tmp_path, monkeypatch, request):
    monkeypatch.setattr(stop, "verify_gateway_image", lambda host, expected: "sha256:" + expected)
    if os.name != "posix":
        pytest.skip("Native existing runtime lock and kernel boot evidence")
    data = tmp_path / "disk"
    roots = {
        "data/trading-bot": data / "data" / "trading-bot",
        "logs/trading-bot": data / "logs" / "trading-bot",
        "deployment": data / "deployment",
        "gateway/tws_settings": data / "state" / "tws_settings",
    }
    for root in roots.values():
        root.mkdir(parents=True)
    databases = {}
    for number in range(7):
        path = roots["data/trading-bot"] / f"db{number}.db"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("CREATE TABLE retained(value TEXT)")
            connection.execute("INSERT INTO retained VALUES ('original-history')")
            connection.commit()
        databases[f"data/trading-bot/{path.name}"] = retained_sqlite_inventory(path, None)
    (roots["data/trading-bot"] / ".azure-runtime.lock").touch(mode=0o600)
    (roots["logs/trading-bot"] / "bot.log").write_text("retained original log\n")
    (roots["gateway/tws_settings"] / "jts.ini").write_text("[synthetic-nonsecret-settings]\n")
    calendar = {
        "schema": 1, "calendar": "XNYS", "version": "synthetic", "first_day": "2026-12-07",
        "last_day": "2026-12-07", "sessions": {"2026-12-07": {
            "open": "2026-12-07T14:30:00+00:00", "close": "2026-12-07T21:00:00+00:00", "early_close": False,
        }},
    }
    runtime_policy = {
        "vm_id": "/subscriptions/synthetic/resourceGroups/rg/providers/Microsoft.Compute/virtualMachines/vm",
        "release_sha": "a" * 40, "image_sha": "b" * 64, "calendar": calendar, "storage": "syntheticstorage",
    }
    if getattr(request, "param", None) == "activated83":
        runtime_policy["release_sha"] = "83aae1f7592e6973680a41ef103aba9bd670d862"
    capital_settings = {"broker": {
        "capital_policy_v2_enabled": False, "capital_profile": "account_total",
        "capital_fraction": "1", "funding_policy": "broker_available_funds",
        "ib_account_id": "DU-SYNTHETIC", "observed_cad_acceptance": None,
    }}
    if getattr(request, "param", None) == "capital":
        calendar["last_day"] = "2026-12-08"
        calendar["sessions"]["2026-12-08"] = {
            "open": "2026-12-08T14:30:00+00:00", "close": "2026-12-08T21:00:00+00:00", "early_close": False,
        }
        runtime_policy.update(
            schema=1, data_uuid="1" * 36, settings_sha=digest(capital_settings), ruleset_sha="c" * 64,
        )
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    identity = Identity("2026-12-07", runtime_policy["vm_id"], boot, runtime_policy["release_sha"],
                        digest(runtime_policy), digest(calendar), 1, "b" * 64)
    owner = {
        "schema": 1, "owner_vm": identity.vm_id, "generation": 1, "paused": False, "armed": False,
        "release_sha": identity.release_sha, "config_sha": identity.config_sha,
        "image_sha": identity.image_sha, "calendar_sha": identity.calendar_sha,
        "observed_at": NOW.isoformat(),
        "admission": {"session": identity.session, "mode": "operator_session", "grant_id": "c" * 32},
    }
    binding = {"session": identity.session, "boot_id": boot, "policy": runtime_policy}
    policy = {
        "deadline_seconds": 300, "gateway_image_sha": "d" * 64,
        "gateway_nonsecret_files": ["gateway/tws_settings/jts.ini"],
        "gateway_restore_evidence_sha": "f" * 64,
    }
    storage = MemoryStorage()
    with __import__("tempfile").TemporaryDirectory() as directory:
        files = snapshot(
            {name: path for name, path in roots.items() if not name.startswith("gateway/")},
            {data.joinpath(*name.split("/")) for name in databases}, Path(directory), lambda: None,
        )
        checkpoint = VerifiedRecoverySets(storage).checkpoint(files, identity, NOW)
    raw = storage.read(checkpoint, 1048576)
    chain = {
        "schema": 1, "identity": asdict(identity),
        "checkpoint": {"manifest": checkpoint, "sha256": __import__("hashlib").sha256(raw).hexdigest()},
        "recorded_at": (NOW + timedelta(seconds=3)).isoformat(),
        "broker": {
            "observed_at": (NOW + timedelta(seconds=1)).isoformat(), "closed_at": (NOW + timedelta(seconds=2)).isoformat(),
            "flat_and_settled": True, "connection_generation": 2, "event_sequence": 2, "journal_sha": "e" * 64,
        },
        "fence": "closed", "databases": databases,
        "publication": {"classifications": {"pending": 1, "failed": 1}, "supplied_sources": {"classifications": {"pending": 1, "failed": 1}}},
        "sources": {name: "joined" for name in (
            "reports", "runtime", "health", "orders", "providers", "cache", "bars", "indicators", "logging", "risk", "sdk", "publisher",
        )},
    }
    trace = []
    documents = {}
    for name in (stop.BOT, stop.GATEWAY):
        documents[name] = {
            "id": name, "image": "sha256:" + ("b" if name == stop.BOT else "d") * 64,
            "restart": "no", "readonly": True, "command": ["run", "--azure-bootstrap", "synthetic.json"],
            "state": {
                "Running": True, "StartedAt": "original-start", "ExitCode": 0,
                "Restarting": False, "OOMKilled": False, "Dead": False,
            },
            "mounts": (
                [{"Source": str(root), "Destination": target} for root, target in (
                    (roots["data/trading-bot"], "/app/data"), (roots["logs/trading-bot"], "/app/logs"),
                    (roots["deployment"], "/run/strategy-lab/deployment"),
                )] if name == stop.BOT else [{
                    "Source": str(roots["gateway/tws_settings"]), "Destination": "/home/ibgateway/tws_settings",
                }]
            ),
        }
        for mount in documents[name]["mounts"]:
            mount.update(Type="bind", Mode="rw", RW=True, Propagation="rprivate")
    chain_path = roots["deployment"] / f"stop-{identity.sha}.json"
    clock = lambda: NOW + timedelta(seconds=4 if not documents[stop.BOT]["state"]["Running"] else 0)

    class Host:
        def inspect(self, name):
            return copy.deepcopy(documents[name])

        def stop_bot(self):
            trace.append("bot-stop")
            chain_path.write_text(json.dumps(chain))
            chain_path.chmod(0o600)
            documents[stop.BOT]["state"]["Running"] = False

        def stop_gateway(self):
            trace.append("gateway-stop")
            documents[stop.GATEWAY]["state"]["Running"] = False

        def logs(self, name, target):
            trace.append("logs:" + name)
            target.write_text("synthetic original container log\n")

    receipts = SimpleNamespace(publish=Mock(side_effect=lambda document: trace.append("receipt") or document["nonce"]))
    native_read = stop.read_regular_file

    def process_uid_read(path, *args, **kwargs):
        assert kwargs["expected_uid"] == 1000
        kwargs["expected_uid"] = os.getuid()
        return native_read(path, *args, **kwargs)

    monkeypatch.setattr(stop, "read_regular_file", process_uid_read)
    return SimpleNamespace(
        data=data, roots=roots, binding=binding, policy=policy, identity=identity, owner=owner,
        chain=chain, storage=storage, host=Host(), receipts=receipts, documents=documents, trace=trace, clock=clock,
        capital_settings=capital_settings,
    )


def execute(fixture):
    return stop.stop_and_backup(
        fixture.binding, fixture.policy, fixture.data, fixture.host, fixture.storage,
        fixture.receipts, lambda: fixture.owner, clock=fixture.clock,
        secrets=("synthetic-excluded-credential",),
    )


@pytest.mark.parametrize("stopped", [False, True])
def test_container_verification_ignores_only_mount_array_order(stopped_host, stopped):
    original = stopped_host.documents[stop.BOT]
    current = copy.deepcopy(original)
    current["mounts"].reverse()
    current["state"]["Running"] = not stopped
    stop.verify_container(current, original, stopped=stopped)


def test_stop_receipt_survives_reordered_mounts_at_each_fresh_inspection(stopped_host):
    fixture = stopped_host
    inspect = fixture.host.inspect
    reads = []

    def reordered(name):
        current = inspect(name)
        reads.append(name)
        if len(reads) % 2:
            current["mounts"].reverse()
        return current

    fixture.host.inspect = reordered
    execute(fixture)
    assert fixture.trace.index("bot-stop") < fixture.trace.index("gateway-stop") < fixture.trace.index("receipt")
    assert fixture.receipts.publish.call_count == 1


@pytest.mark.parametrize("stopped_host", ["activated83"], indirect=True)
@pytest.mark.parametrize("entry", ["direct", "activated", "original", "wrong-source"])
def test_full_runtime83_stop_chain_accepts_stable_new_host_binding_after_start(
    stopped_host, monkeypatch, tmp_path, entry, capsys, daily_shell,
):
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import install_azure_host as installer
    from azure_runtime import RetrievedSecrets, SECRET_TARGETS

    fixture = stopped_host
    fixture.owner["first_install"] = {"lineage_id": "a" * 32}
    evidence = {
        "schema": 1, "image_sha": fixture.policy["gateway_image_sha"],
        "files": fixture.policy["gateway_nonsecret_files"], "cold_login_restored": True,
        "credentials_excluded": True,
    }
    policy = {
        **fixture.policy, "schema": 1, "data_root": str(fixture.data),
        "data_uuid": "00000000-0000-0000-0000-000000000001",
        "binding": str(tmp_path / "binding.json"), "credentials_manifest": str(tmp_path / "credentials.json"),
        "gateway_restore_evidence_sha": digest(evidence),
    }
    record = {
        "release": "/synthetic/releases/" + "f" * 40,
        "runtime_sha256": digest(fixture.binding["policy"]),
        "authority_sha256": digest(installer.activation_authority(fixture.owner)),
        "session_sha256": digest({"session": fixture.binding["session"]}),
        "data_root": str(fixture.data),
        "data_sha256": digest({"data_root": str(fixture.data), "data_uuid": policy["data_uuid"]}),
    }
    fixture.owner.update(observed_at=NOW.isoformat(), operation_deadline=(NOW - timedelta(hours=8)).isoformat())
    reads = []
    inspect = fixture.host.inspect

    def owner():
        installer.verify_activated_binding(record, fixture.binding, policy, fixture.owner)
        reads.append("stable-authority")
        return fixture.owner

    def reordered(name):
        current = inspect(name)
        current["mounts"].reverse()
        return current

    fixture.host.inspect = reordered
    if entry == "direct":
        stop.stop_and_backup(
            fixture.binding, policy, fixture.data, fixture.host, fixture.storage, fixture.receipts,
            owner, clock=fixture.clock, secrets=("synthetic-excluded-credential",),
        )
    else:
        deploy = tmp_path / "deploy"
        deploy.mkdir()
        (deploy / "deploys.log").symlink_to(fixture.data / "deployment" / "deploys.log")
        # Only transport, root file reads and host-only platform observations are synthetic.
        documents = {
            "/etc/strategy-lab/azure-stop.json": policy, policy["binding"]: fixture.binding,
            "/etc/strategy-lab/gateway-restore-evidence.json": evidence, policy["credentials_manifest"]: {},
        }
        monkeypatch.setattr(stop, "os", SimpleNamespace(**dict(vars(os), getuid=lambda: 1000)))
        monkeypatch.setattr(stop, "read_reviewed_manifest", lambda path: documents[str(path)])
        monkeypatch.setattr(stop, "verify_data_mount", Mock())
        monkeypatch.setattr(stop, "verify_deploy_links", Mock())
        monkeypatch.setattr(stop, "validate_manifest", Mock())
        monkeypatch.setattr(installer, "HOST_ACTIVATION", tmp_path / "absent-activation.json")
        monkeypatch.setattr(installer, "HOST_ACTIVATION_STATE", tmp_path / "absent-activation-state")
        checkout = ("f" * 40 if entry == "activated" else fixture.identity.release_sha)
        git = Mock(return_value=SimpleNamespace(returncode=0, stdout=checkout + "\n"))
        monkeypatch.setattr(stop, "subprocess", SimpleNamespace(run=git))
        fixture.storage.close = Mock()
        fixture.receipts.close = Mock()
        monkeypatch.setattr(stop, "AzureRecoveryStorage", lambda *args: fixture.storage)
        monkeypatch.setattr(stop, "AzureStopReceipts", lambda *args: fixture.receipts)
        monkeypatch.setattr(stop, "AzureOwnerReader", lambda *args: SimpleNamespace(_read=owner))
        monkeypatch.setattr(stop, "DockerHost", lambda *args: fixture.host)
        monkeypatch.setattr(stop, "datetime", SimpleNamespace(now=lambda tz: fixture.clock()))
        monkeypatch.setattr(stop, "fetch_versions", lambda *args: RetrievedSecrets(
            {name: "synthetic-excluded-credential" for name in SECRET_TARGETS}, NOW, None,
        ))
        monkeypatch.setattr(stop.sys, "argv", ["azure_stop.py"])
        fixture.receipts.publish.side_effect = lambda document: (
            fixture.trace.append("receipt") or f"{document['identity']['session']}/{document['nonce']}.json"
        )
        capsys.readouterr()
        result = stop.main(deploy=deploy, activation=None if entry == "original" else record)
        output = capsys.readouterr()
        git.assert_called_once_with(
            ["git", "rev-parse", "HEAD"], cwd=deploy, capture_output=True, text=True, timeout=10,
        )
        if entry == "wrong-source":
            assert result == 1 and not fixture.trace and not fixture.receipts.publish.called
            return
        assert result == 0
        assert output.err == ""
        full = daily_shell("azure-stop", output.out)
        assert full.returncode == 0, full.stdout + full.stderr
        parsed = controller.guest_result(native_guest_envelope(full.stdout, full.stderr), "SL_STOP_RECEIPT")
        document = fixture.receipts.publish.call_args.args[0]
        assert parsed == {"name": f"{fixture.identity.session}/{document['nonce']}.json"}
        fixture.receipts.read = lambda name: document
        monkeypatch.setattr(stop.sys, "argv", ["azure_stop.py", "--verify-receipt", parsed["name"]])
        assert stop.main(deploy=deploy, activation=None if entry == "original" else record) == 0
        output = capsys.readouterr()
        full = daily_shell("azure-stop-check", output.out, output.err, receipt=parsed["name"])
        assert full.returncode == 0, full.stdout + full.stderr
        proof = controller.guest_result(native_guest_envelope(full.stdout, full.stderr), "SL_STOP_CONFIRMED")
        assert proof["identity_sha"] == fixture.identity.sha and proof["backup"] == document["backup"]
    assert reads and fixture.receipts.publish.call_count == 1
    assert fixture.trace.index("bot-stop") < fixture.trace.index("gateway-stop") < fixture.trace.index("receipt")


@pytest.mark.parametrize(("field", "value"), [
    ("Source", "/foreign/data"),
    ("RW", False),
    ("Security", {"changed": True}),
])
def test_reordered_mounts_cannot_hide_actual_changes_during_stop(stopped_host, field, value):
    fixture = stopped_host
    inspect = fixture.host.inspect

    def changed(name):
        current = inspect(name)
        if name == stop.BOT and current["state"]["Running"] is False:
            current["mounts"][0][field] = value
            current["mounts"].reverse()
        return current

    fixture.host.inspect = changed
    with pytest.raises(LifecycleBlocked):
        execute(fixture)
    assert fixture.trace == ["bot-stop"]
    fixture.receipts.publish.assert_not_called()
    assert fixture.documents[stop.GATEWAY]["state"]["Running"] is True
    assert (fixture.roots["deployment"] / stop.FAILURE_FILE).is_file()


@pytest.mark.parametrize("match", [True, False])
def test_stop_matches_verified_store_identity_without_rewriting_config_policy(stopped_host, monkeypatch, match):
    fixture = stopped_host
    local_id = "sha256:" + "1" * 64
    calls = []

    def verified(host, expected):
        assert host is fixture.host
        calls.append(expected)
        return local_id

    monkeypatch.setattr(stop, "verify_gateway_image", verified)
    if match:
        fixture.documents[stop.GATEWAY]["image"] = local_id
        execute(fixture)
        assert fixture.receipts.publish.called
    else:
        with pytest.raises(LifecycleBlocked, match="image differs"):
            execute(fixture)
        assert not fixture.receipts.publish.called
    assert calls == ["d" * 64]
    assert fixture.policy["gateway_image_sha"] == "d" * 64


def test_stateless_stop_retains_generated_gateway_locally_but_never_uploads_it(stopped_host):
    fixture = stopped_host
    fixture.policy.update(gateway_recovery_mode="stateless-cold-login-v1", gateway_nonsecret_files=[])
    path = fixture.roots["gateway/tws_settings"] / "opaque-token"
    path.write_bytes(b"synthetic-excluded-credential")
    execute(fixture)
    receipt = fixture.receipts.publish.call_args.args[0]
    manifest = VerifiedRecoverySets(fixture.storage).verify(receipt["backup"]["manifest"])
    assert not any(name.startswith("gateway/") for name in manifest["files"])
    assert path.read_bytes() == b"synthetic-excluded-credential"
    assert "logs/containers/ib-gateway.jsonl" in manifest["files"]
    assert sum(name.endswith(".db") for name in manifest["files"]) == 7


def test_stopped_writer_chain_preserves_and_restores_full_inventory_before_receipt(stopped_host):
    fixture = stopped_host
    execute(fixture)
    assert fixture.trace[:2] == ["bot-stop", "gateway-stop"] and fixture.trace[-1] == "receipt"
    receipt = fixture.receipts.publish.call_args.args[0]
    manifest = VerifiedRecoverySets(fixture.storage).verify(receipt["backup"]["manifest"])
    assert "gateway/tws_settings/jts.ini" in manifest["files"]
    assert "logs/containers/ib-gateway.jsonl" in manifest["files"]
    assert "logs/containers/trading-bot.jsonl" in manifest["files"]
    prefix = receipt["backup"]["manifest"].removesuffix("manifest.json")
    restored = fixture.data / "restore.db"
    restored.write_bytes(fixture.storage.objects[prefix + "data/trading-bot/db0.db"])
    original = restored.read_bytes()
    with closing(sqlite3.connect(restored.as_uri() + "?mode=ro", uri=True)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert connection.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert connection.execute("SELECT value FROM retained").fetchall() == [("original-history",)]
    assert restored.read_bytes() == original
    assert not any(Path(str(restored) + suffix).exists() for suffix in ("-wal", "-shm"))
    assert receipt["application_sha"] and receipt["expires_at"] != fixture.chain["broker"]["observed_at"]
    shutdown_receipt.verify_receipt(receipt, fixture.identity, fixture.owner, fixture.clock())
    stop.verify_stopped_receipt(receipt, fixture.data, fixture.host, fixture.storage, lambda: fixture.owner, clock=fixture.clock)


@pytest.mark.parametrize("stopped_host", ["capital"], indirect=True)
@pytest.mark.parametrize("fault", [None, "backup", "chain", "writer"])
def test_native_capital_transition_requires_complete_authenticated_stopped_predecessor(
    stopped_host, monkeypatch, fault,
):
    if os.getuid() != 0:
        pytest.skip("Root/UID1000 private receipt ownership contract")
    monkeypatch.syspath_prepend(str(DIRECTORY))
    import capital_requalification as capital
    import azure_resume

    f = stopped_host
    for path in azure_resume.roots(f.data).values():
        path.mkdir(parents=True, exist_ok=True)
    execute(f)
    receipt = f.receipts.publish.call_args.args[0]
    source = f.binding["policy"]
    selected = copy.deepcopy(f.capital_settings)
    selected["broker"].update(capital_policy_v2_enabled=True, capital_profile="cad_equity")
    target = {**source, "settings_sha": digest(selected)}
    f.owner.update(paused=True, recovery=receipt["backup"])
    owner_before = copy.deepcopy(f.owner)
    policy = {
        "attempt_id": "2" * 32, "expires_at": (NOW + timedelta(minutes=14)).isoformat(),
        "release_sha": target["release_sha"], "bot_image_sha": target["image_sha"],
        "storage": target["storage"], "vm_id": target["vm_id"], "data_uuid": target["data_uuid"],
    }
    authorization = {
        "schema": 1, "attempt_id": policy["attempt_id"], "expires_at": policy["expires_at"],
        "source_runtime": source, "target_runtime": target,
        "source_settings": f.capital_settings, "target_settings": selected,
        "source_owner": {key: value for key, value in f.owner.items() if key != "observed_at"},
        "recovery": receipt["backup"], "target_session": "2026-12-08",
        "history_sha": "0" * 64, "stopped_history_reviewed": True,
    }
    instance = capital.Transition(
        authorization, policy, f.data, f.host, SimpleNamespace(_read=lambda: f.owner), f.storage,
    )
    for path in (f.data / "deployment").iterdir():
        if path.name.startswith(("receipt-", "stop-")):
            os.chown(path, 1000, 1000)
    authorization["history_sha"] = instance.history()

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(capital, "datetime", Clock)
    if fault == "backup":
        name = receipt["backup"]["manifest"].removesuffix("manifest.json") + "data/trading-bot/db0.db"
        f.storage.objects[name] = b"corrupted retained database"
    elif fault == "chain":
        chain_path = f.data / "deployment" / f"stop-{f.identity.sha}.json"
        chain_path.write_bytes(b"{}")
    elif fault == "writer":
        f.documents[stop.BOT]["state"]["Running"] = True
    if fault is None:
        instance.prepare()
        instance.require_target({"runtime_policy": target})
        assert instance.original_containers
    else:
        with pytest.raises(LifecycleBlocked):
            instance.prepare()
    assert f.owner == owner_before
    assert not (f.data / "commissioning").exists()


@pytest.mark.parametrize("fault", [
    "bot_failure", "gateway_failure", "unsafe", "late_disconnect", "dead_letter",
    "changed_database", "unclassified_gateway", "upload", "readback", "receipt",
])
def test_representative_stop_failures_never_publish_success_or_repair_history(stopped_host, monkeypatch, fault):
    fixture = stopped_host
    original_bot, original_gateway = fixture.host.stop_bot, fixture.host.stop_gateway
    if fault in {"unsafe", "late_disconnect", "dead_letter"}:
        if fault == "unsafe":
            fixture.chain["broker"]["flat_and_settled"] = False
        elif fault == "late_disconnect":
            fixture.chain["broker"]["observed_at"] = (NOW - timedelta(seconds=4)).isoformat()
        else:
            fixture.chain["publication"]["classifications"]["dead_letter"] = 1
    elif fault == "bot_failure":
        def failed_bot():
            original_bot()
            fixture.documents[stop.BOT]["state"]["ExitCode"] = 137
        monkeypatch.setattr(fixture.host, "stop_bot", failed_bot)
    elif fault == "receipt":
        fixture.receipts.publish.side_effect = OSError("synthetic receipt service unavailable")
    else:
        def changed_gateway():
            if fault == "gateway_failure":
                raise RuntimeError("synthetic incomplete Gateway stop")
            original_gateway()
            if fault == "changed_database":
                with closing(sqlite3.connect(fixture.roots["data/trading-bot"] / "db0.db")) as connection:
                    connection.execute("UPDATE retained SET value='changed-after-stop'")
                    connection.commit()
            elif fault == "unclassified_gateway":
                (fixture.roots["gateway/tws_settings"] / "unknown-token-file").write_text("synthetic")
            elif fault == "upload":
                fixture.storage.fail_upload = True
            elif fault == "readback":
                fixture.storage.corrupt_readback = True
        monkeypatch.setattr(fixture.host, "stop_gateway", changed_gateway)
    with pytest.raises((LifecycleBlocked, OSError, RuntimeError)):
        execute(fixture)
    assert "receipt" not in fixture.trace
    assert (fixture.roots["deployment"] / stop.FAILURE_FILE).is_file()
    assert (fixture.roots["logs/trading-bot"] / "bot.log").read_text() == "retained original log\n"
    assert (fixture.roots["gateway/tws_settings"] / "jts.ini").read_text() == "[synthetic-nonsecret-settings]\n"
    if fault in {"unsafe", "late_disconnect", "dead_letter", "bot_failure"}:
        assert fixture.documents[stop.GATEWAY]["state"]["Running"] is True


def test_provisional_checkpoint_cannot_be_adopted_as_completed_recovery(stopped_host):
    fixture = stopped_host
    name = fixture.chain["checkpoint"]["manifest"]
    raw = fixture.storage.read(name, 1048576)
    with pytest.raises(LifecycleBlocked):
        parse_manifest(raw, name)
    with pytest.raises(LifecycleBlocked):
        VerifiedRecoverySets(fixture.storage).prune(name)


def test_missing_history_and_credentials_refuse_before_final_upload(stopped_host):
    fixture = stopped_host
    (fixture.roots["gateway/tws_settings"] / "tws_password").write_text("synthetic-not-a-secret")
    with pytest.raises(LifecycleBlocked, match="non-secret"):
        execute(fixture)
    fixture.receipts.publish.assert_not_called()


def test_missing_configured_gateway_history_cannot_be_silently_omitted(stopped_host):
    fixture = stopped_host
    (fixture.roots["gateway/tws_settings"] / "jts.ini").unlink()
    with pytest.raises(LifecycleBlocked, match="classification"):
        execute(fixture)
    fixture.receipts.publish.assert_not_called()


def test_failed_mount_never_writes_failure_history_into_an_unverified_shadow(stopped_host):
    fixture = stopped_host

    def missing_mount():
        raise LifecycleBlocked("Synthetic data mount unavailable")

    with pytest.raises(LifecycleBlocked, match="mount"):
        stop.stop_and_backup(
            fixture.binding, fixture.policy, fixture.data, fixture.host, fixture.storage,
            fixture.receipts, lambda: fixture.owner, clock=fixture.clock, check_mount=missing_mount,
            secrets=("synthetic-excluded-credential",),
        )
    assert fixture.trace == []
    assert not (fixture.roots["deployment"] / stop.FAILURE_FILE).exists()
    fixture.receipts.publish.assert_not_called()

@pytest.mark.parametrize("mutation", ["expired", "boot", "owner", "nonce", "checkpoint", "order", "deadline", "generation_type"])
def test_receipt_rejects_stale_wrong_identity_and_nonfinal_backups(stopped_host, mutation):
    fixture = stopped_host
    execute(fixture)
    receipt = copy.deepcopy(fixture.receipts.publish.call_args.args[0])
    now = fixture.clock()
    owner = copy.deepcopy(fixture.owner)
    if mutation == "expired":
        now += timedelta(minutes=6)
        owner["observed_at"] = now.isoformat()
    elif mutation == "boot":
        receipt["identity"]["boot_id"] = "other-boot"
    elif mutation == "owner":
        owner["generation"] += 1
    elif mutation == "nonce":
        receipt["nonce"] = True
    elif mutation == "checkpoint":
        receipt["backup"]["manifest"] = fixture.chain["checkpoint"]["manifest"]
    elif mutation == "order":
        receipt["gateway_stopped_at"] = (NOW - timedelta(seconds=1)).isoformat()
    elif mutation == "generation_type":
        receipt["identity"]["owner_generation"] = True
    else:
        receipt["completed_by"] = now.isoformat()
    with pytest.raises(LifecycleBlocked):
        shutdown_receipt.verify_receipt(receipt, fixture.identity, owner, now)


@pytest.mark.parametrize("fault", ["failed_readback", "missing_commit", "restart", "backup_lost", "failed_stop"])
def test_published_receipt_is_not_authority_without_fresh_original_guest_barrier(stopped_host, fault):
    fixture = stopped_host
    execute(fixture)
    receipt = fixture.receipts.publish.call_args.args[0]
    if fault == "missing_commit":
        (fixture.roots["deployment"] / f"receipt-{fixture.identity.sha}.json").unlink()
    elif fault == "restart":
        fixture.documents[stop.BOT]["state"]["Running"] = True
    elif fault == "backup_lost":
        fixture.storage.corrupt_readback = True
    else:
        stop.mark_failed(fixture.data)
    with pytest.raises((LifecycleBlocked, RuntimeError, OSError)):
        stop.verify_stopped_receipt(
            receipt, fixture.data, fixture.host, fixture.storage, lambda: fixture.owner, clock=fixture.clock,
        )


def test_receipt_publication_readback_failure_leaves_no_usable_guest_confirmation(stopped_host):
    fixture = stopped_host
    published = []

    def ambiguous_upload(document):
        published.append(document)
        raise LifecycleBlocked("Synthetic upload acknowledged then readback failed")

    fixture.receipts.publish.side_effect = ambiguous_upload
    with pytest.raises(LifecycleBlocked):
        execute(fixture)
    assert len(published) == 1
    with pytest.raises(LifecycleBlocked):
        stop.verify_stopped_receipt(
            published[0], fixture.data, fixture.host, fixture.storage, lambda: fixture.owner, clock=fixture.clock,
        )


@pytest.mark.parametrize("mutation", ["extra", "relative", "uuid", "image", "duplicate", "credential", "duration"])
def test_reviewed_stop_policy_rejects_unsafe_configurations(tmp_path, mutation):
    policy = {
        "schema": 1, "binding": str(tmp_path / "binding.json"), "data_root": str(tmp_path / "data"),
        "credentials_manifest": str(tmp_path / "credentials.json"),
        "data_uuid": "12345678-1234-1234-1234-123456789abc", "gateway_image_sha": "d" * 64,
        "gateway_nonsecret_files": ["gateway/tws_settings/jts.ini"], "gateway_restore_evidence_sha": "e" * 64,
        "deadline_seconds": 300,
    }
    stop.validate_stop_policy(policy)
    if mutation == "extra":
        policy["credentials"] = "synthetic"
    elif mutation == "relative":
        policy["binding"] = "relative"
    elif mutation == "uuid":
        policy["data_uuid"] = True
    elif mutation == "image":
        policy["gateway_image_sha"] = "latest"
    elif mutation == "duplicate":
        policy["gateway_nonsecret_files"] *= 2
    elif mutation == "credential":
        policy["gateway_nonsecret_files"] = ["gateway/tws_settings/tws_password"]
    else:
        policy["deadline_seconds"] = True
    with pytest.raises(LifecycleBlocked):
        stop.validate_stop_policy(policy)


def test_upload_deadline_preserves_checkpoint_and_never_publishes_final_authority(stopped_host, monkeypatch):
    fixture = stopped_host
    ticks = [0.0]
    monkeypatch.setattr(stop, "time", SimpleNamespace(monotonic=lambda: ticks[0]))
    original = fixture.storage.create

    def late_create(name, path):
        original(name, path)
        if name.startswith("sets/"):
            ticks[0] = 301

    monkeypatch.setattr(fixture.storage, "create", late_create)
    with pytest.raises(LifecycleBlocked, match="deadline"):
        execute(fixture)
    assert fixture.chain["checkpoint"]["manifest"] in fixture.storage.objects
    assert not any(name.startswith("sets/") and name.endswith("manifest.json") for name in fixture.storage.objects)
    fixture.receipts.publish.assert_not_called()


@pytest.mark.parametrize("fault", [None, "guest_failed", "expired_during_guest", "owner_paused"])
def test_single_use_claim_holds_owner_and_requires_fresh_guest_before_arm(stopped_host, monkeypatch, fault):
    from azure.core.exceptions import ResourceExistsError

    fixture = stopped_host
    execute(fixture)
    receipt = fixture.receipts.publish.call_args.args[0]
    name = f"{fixture.identity.session}/{receipt['nonce']}.json"
    now = [fixture.clock()]
    clock = Mock(wraps=datetime)
    clock.now.side_effect = lambda *args: now[0]
    monkeypatch.setattr(shutdown_receipt, "datetime", clock)
    held, renewed, confirmations = [False], [], []
    owner = copy.deepcopy(fixture.owner)
    control_objects = {"owner.json": json.dumps(owner).encode()}
    receipt_objects = {name: json.dumps(receipt).encode()}

    class Lease:
        def renew(self, **kwargs):
            assert held[0]
            renewed.append(True)

    class Blob:
        def __init__(self, objects, key):
            self.objects, self.key = objects, key

        @contextmanager
        def acquire_lease(self, **kwargs):
            assert not held[0] and kwargs["lease_duration"] == 60
            held[0] = True
            try:
                yield Lease()
            finally:
                held[0] = False

        def download_blob(self, **kwargs):
            assert held[0]
            return SimpleNamespace(readall=lambda: self.objects[self.key])

        def upload_blob(self, body, **kwargs):
            assert held[0] and kwargs["overwrite"] is False
            if self.key in self.objects:
                raise ResourceExistsError("synthetic immutable claim exists")
            self.objects[self.key] = body
            if fault == "owner_paused":
                owner["paused"] = True
                control_objects["owner.json"] = json.dumps(owner).encode()

    control = SimpleNamespace(get_blob_client=lambda key: Blob(control_objects, key))
    receipts = SimpleNamespace(get_blob_client=lambda key: Blob(receipt_objects, key))

    def confirm(document):
        assert held[0]
        confirmations.append(True)
        if fault == "guest_failed":
            return False
        if fault == "expired_during_guest":
            now[0] += timedelta(minutes=6)
        stop.verify_stopped_receipt(
            document, fixture.data, fixture.host, fixture.storage, lambda: fixture.owner, clock=fixture.clock,
        )
        return True

    if fault is None:
        with shutdown_receipt.claim_receipt(control, receipts, name, fixture.identity, now[0], confirm) as (document, renew):
            assert held[0] and document == receipt
            renew()
        assert len(confirmations) == 2
    else:
        with pytest.raises(LifecycleBlocked):
            with shutdown_receipt.claim_receipt(control, receipts, name, fixture.identity, now[0], confirm):
                pytest.fail("Unsafe claim cannot reach ARM caller")
    assert not held[0] and renewed
    before = dict(control_objects)
    with pytest.raises(LifecycleBlocked):
        with shutdown_receipt.claim_receipt(control, receipts, name, fixture.identity, now[0], confirm):
            pytest.fail("Claim replay cannot reach ARM caller")
    assert control_objects == before


@pytest.mark.parametrize("location", ["ordinary", "cross_chunk", "gateway", "docker_log"])
def test_known_credentials_never_enter_recovery_or_success_receipt(tmp_path, stopped_host, location):
    fixture = stopped_host
    secret = "synthetic-excluded-credential"
    if location in {"ordinary", "cross_chunk"}:
        path = tmp_path / "candidate"
        prefix = b"x" * (1048576 - 5) if location == "cross_chunk" else b""
        path.write_bytes(prefix + secret.encode())
        with pytest.raises(LifecycleBlocked, match="excluded credential"):
            require_nonsecret_files({"logs/candidate": path}, (secret,), lambda: None)
    else:
        if location == "gateway":
            (fixture.roots["gateway/tws_settings"] / "jts.ini").write_text(secret)
        else:
            fixture.host.logs = lambda name, target: target.write_text(secret)
        with pytest.raises(LifecycleBlocked, match="excluded credential"):
            execute(fixture)
        fixture.receipts.publish.assert_not_called()
