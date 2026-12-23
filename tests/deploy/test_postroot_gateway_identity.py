"""Real pinned-content verification with synthetic Docker and native root state."""

import copy
import json
import os
import time
from types import SimpleNamespace

import pytest

from test_docker_identity import exported, identity
from test_missed_first_session import (
    NATIVE, azure_commission, azure_runtime, closure, expired_derived, expired_qualified,
    native_rollover, postroot, rollover,
)
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

pytest_plugins = ("test_missed_first_session",)


@pytest.fixture
def pinned_retirement(exported, monkeypatch, request):
    host, files, inspected = exported
    monkeypatch.setattr(azure_commission, "GATEWAY_ID", identity.GATEWAY_CONFIG)
    fixture = request.getfixturevalue("expired_qualified")
    import azure_stop
    original = azure_stop.DockerHost(azure_commission.DEPLOY, time.monotonic() + 90)

    def run(arguments):
        return host.run(arguments) if arguments[0] == "image" else original.run(arguments)

    monkeypatch.setattr(azure_stop, "DockerHost", lambda *args: SimpleNamespace(
        run=run, inspect=original.inspect, deadline=host.deadline))
    monkeypatch.setattr(postroot, "verify_gateway_image", identity.verify_gateway_image)
    return fixture, host, files, inspected


@NATIVE
@pytest.mark.parametrize("store", ["classic", "containerd"])
@pytest.mark.parametrize("fault", [None, "historical-gateway", "restored-gateway", "probe", "content", "mixed"])
def test_native_retirement_reads_actual_store_ids_only_with_verified_pinned_content(
    pinned_retirement, store, fault,
):
    fixture, host, files, inspected = pinned_retirement
    if store == "classic":
        inspected["Id"] = "sha256:" + identity.GATEWAY_CONFIG
        inspected.pop("Descriptor")
    active_path = fixture.postroot.directory / "commission" / "active.json"
    active = azure_runtime.read_reviewed_manifest(active_path)
    for index in (0, 2):
        active["containers"][index]["image"] = inspected["Id"]
    fixture.containers[active["containers"][2]["name"]]["image"] = inspected["Id"]
    if fault == "historical-gateway":
        active["containers"][0]["image"] = "sha256:" + "0" * 64
    elif fault == "restored-gateway":
        fixture.containers[active["containers"][2]["name"]]["image"] = "sha256:" + "0" * 64
    elif fault == "probe":
        active["containers"][1]["image"] = "sha256:" + "0" * 64
    elif fault == "content":
        files["blobs/sha256/" + identity.GATEWAY_CONFIG] += b"changed"
    elif fault == "mixed":
        active["containers"][0]["image"] = "sha256:" + (
            identity.GATEWAY_INDEX if store == "classic" else identity.GATEWAY_CONFIG)
    active_path.write_bytes(rollover.raw(active))
    before_active = active_path.read_bytes()
    before_cloud = copy.deepcopy(fixture.cloud.documents)
    if fault:
        with pytest.raises(LifecycleBlocked):
            closure.root_context(fixture.derived.path, postroot=True)
    else:
        context = closure.root_context(fixture.derived.path, postroot=True)
        assert context["postroot"] is True
        assert [row[:2] for row in host.calls] == [
            ["image", "inspect"], ["image", "save"], ["image", "inspect"],
        ]
    assert active_path.read_bytes() == before_active
    assert fixture.cloud.documents == before_cloud and fixture.calls == []
