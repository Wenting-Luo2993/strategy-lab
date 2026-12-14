"""Synthetic Docker save/inspect contracts, not actual Docker29 integration."""

import copy
import gzip
import hashlib
import io
import json
import sys
import tarfile
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "deploy" / "ibkr-docker"))
try:
    import docker_identity as identity
finally:
    sys.path.pop(0)

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked


@pytest.fixture
def exported(tmp_path, monkeypatch):
    def body(value):
        return json.dumps(value, sort_keys=True).encode()

    def sha(value):
        return hashlib.sha256(value).hexdigest()

    layer = b"synthetic immutable uncompressed layer content"
    compressed = gzip.compress(layer)
    config = body({"os": "linux", "architecture": "amd64",
                   "rootfs": {"type": "layers", "diff_ids": ["sha256:" + sha(layer)]}})
    config_sha = sha(config)
    manifest = body({
        "schemaVersion": 2, "mediaType": identity.OCI_MANIFEST,
        "config": {"digest": "sha256:" + config_sha},
        "layers": [{"digest": "sha256:" + sha(compressed)}],
    })
    manifest_sha = sha(manifest)
    index = body({
        "schemaVersion": 2, "mediaType": identity.OCI_INDEX,
        "manifests": [{"digest": "sha256:" + manifest_sha, "mediaType": identity.OCI_MANIFEST,
                       "platform": {"os": "linux", "architecture": "amd64"}}],
    })
    index_sha = sha(index)
    reference = "example.invalid/gateway:fixed@sha256:" + index_sha
    for key, value in (("GATEWAY_CONFIG", config_sha), ("GATEWAY_MANIFEST", manifest_sha),
                       ("GATEWAY_INDEX", index_sha), ("GATEWAY_IMAGE", reference)):
        monkeypatch.setattr(identity, key, value)
    files = {
        "blobs/sha256/" + index_sha: index,
        "blobs/sha256/" + manifest_sha: manifest,
        "blobs/sha256/" + config_sha: config,
        "blobs/sha256/" + sha(compressed): compressed,
        "manifest.json": body([{"Config": "blobs/sha256/" + config_sha,
                                "Layers": ["blobs/sha256/" + sha(compressed)]}]),
    }
    inspected = {
        "Id": "sha256:" + index_sha,
        "Descriptor": {"digest": "sha256:" + index_sha, "mediaType": identity.OCI_INDEX},
        "Os": "linux", "Architecture": "amd64",
        "RepoDigests": ["example.invalid/gateway@sha256:" + index_sha],
        "RootFS": {"Type": "layers", "Layers": ["sha256:" + sha(layer)]},
    }

    class Host:
        deadline = time.monotonic() + 60

        def __init__(self):
            self.calls = []
            self.inspections = 0
            self.changed = False
            self.export_path = None

        def run(self, args):
            self.calls.append(args)
            if args[:2] == ["image", "inspect"]:
                self.inspections += 1
                result = copy.deepcopy(inspected)
                if self.changed and self.inspections > 1:
                    result["Id"] = "sha256:" + "0" * 64
                return json.dumps(result)
            assert args[:3] == ["image", "save", "--output"]
            self.export_path = Path(args[3])
            with tarfile.open(self.export_path, "w") as archive:
                for name, value in files.items():
                    item = tarfile.TarInfo(name)
                    item.size = len(value)
                    archive.addfile(item, io.BytesIO(value))
            return ""

    return Host(), files, inspected


@pytest.mark.parametrize("store", ["docker29", "classic"])
def test_verified_platform_content_keeps_config_policy_separate_from_local_store_id(exported, store):
    host, files, inspected = exported
    if store == "classic":
        inspected["Id"] = "sha256:" + identity.GATEWAY_CONFIG
        inspected.pop("Descriptor")
        # Classic save does not retain original registry index/manifest blobs.
        del files["blobs/sha256/" + identity.GATEWAY_INDEX]
        del files["blobs/sha256/" + identity.GATEWAY_MANIFEST]
        config = files.pop("blobs/sha256/" + identity.GATEWAY_CONFIG)
        row = json.loads(files["manifest.json"])[0]
        layer = gzip.decompress(files.pop(row["Layers"][0]))
        files.update({identity.GATEWAY_CONFIG + ".json": config, "layer/layer.tar": layer})
        files["manifest.json"] = json.dumps([{
            "Config": identity.GATEWAY_CONFIG + ".json", "Layers": ["layer/layer.tar"],
        }]).encode()
    result = identity.verify_gateway_image(host, identity.GATEWAY_CONFIG)
    assert result == inspected["Id"]
    assert host.export_path is not None and not host.export_path.exists()
    assert [call[:2] for call in host.calls] == [["image", "inspect"], ["image", "save"], ["image", "inspect"]]
    with pytest.raises(LifecycleBlocked, match="policy config"):
        identity.verify_gateway_image(host, "0" * 64)


@pytest.mark.parametrize("fault", [
    "id", "descriptor", "descriptor-type", "os", "arch", "repo", "rootfs",
    "missing-index", "index", "missing-manifest", "manifest", "config", "layer",
    "missing-layer", "duplicate-config", "unsafe-path", "changed", "deadline",
])
def test_index_and_reported_architecture_never_replace_verified_platform_content(exported, fault):
    host, files, inspected = exported
    if fault == "id":
        inspected["Id"] = "sha256:" + "0" * 64
    elif fault == "descriptor":
        inspected["Descriptor"]["digest"] = "sha256:" + "0" * 64
    elif fault == "descriptor-type":
        inspected["Descriptor"]["mediaType"] = identity.OCI_MANIFEST
    elif fault in ("os", "arch", "repo"):
        inspected[{"os": "Os", "arch": "Architecture", "repo": "RepoDigests"}[fault]] = {
            "os": "windows", "arch": "arm64", "repo": [],
        }[fault]
    elif fault == "rootfs":
        inspected["RootFS"]["Layers"] = ["sha256:" + "0" * 64]
    elif fault in ("missing-index", "index", "missing-manifest", "manifest", "config"):
        key = "blobs/sha256/" + {
            "missing-index": identity.GATEWAY_INDEX, "index": identity.GATEWAY_INDEX,
            "missing-manifest": identity.GATEWAY_MANIFEST, "manifest": identity.GATEWAY_MANIFEST,
            "config": identity.GATEWAY_CONFIG,
        }[fault]
        if fault.startswith("missing"):
            del files[key]
        else:
            files[key] += b" "
    elif fault in ("layer", "missing-layer"):
        key = json.loads(files["manifest.json"])[0]["Layers"][0]
        if fault == "layer":
            files[key] = gzip.compress(b"foreign content")
        else:
            del files[key]
    elif fault == "duplicate-config":
        row = json.loads(files["manifest.json"])[0]
        files["manifest.json"] = json.dumps([row, row]).encode()
    elif fault == "unsafe-path":
        files["../foreign"] = b"never extract"
    elif fault == "changed":
        host.changed = True
    else:
        host.deadline = 0
    with pytest.raises(LifecycleBlocked):
        identity.verify_gateway_image(host, identity.GATEWAY_CONFIG)
    if host.export_path is not None:
        assert not host.export_path.exists()


@pytest.mark.parametrize("fault", ["platform", "manifest-selection", "config-selection", "layer-selection"])
def test_valid_metadata_hashes_still_require_the_exact_selected_platform_chain(exported, monkeypatch, fault):
    host, files, inspected = exported
    index_name = "blobs/sha256/" + identity.GATEWAY_INDEX
    index = json.loads(files.pop(index_name))
    if fault == "platform":
        index["manifests"][0]["platform"]["architecture"] = "arm64"
    elif fault == "manifest-selection":
        index["manifests"][0]["digest"] = "sha256:" + "0" * 64
    else:
        manifest_name = "blobs/sha256/" + identity.GATEWAY_MANIFEST
        manifest = json.loads(files.pop(manifest_name))
        if fault == "config-selection":
            manifest["config"]["digest"] = "sha256:" + "0" * 64
        else:
            manifest["layers"][0]["digest"] = "sha256:" + "0" * 64
        body = json.dumps(manifest, sort_keys=True).encode()
        checksum = hashlib.sha256(body).hexdigest()
        monkeypatch.setattr(identity, "GATEWAY_MANIFEST", checksum)
        files["blobs/sha256/" + checksum] = body
        index["manifests"][0]["digest"] = "sha256:" + checksum
    body = json.dumps(index, sort_keys=True).encode()
    checksum = hashlib.sha256(body).hexdigest()
    monkeypatch.setattr(identity, "GATEWAY_INDEX", checksum)
    monkeypatch.setattr(identity, "GATEWAY_IMAGE", "example.invalid/gateway:fixed@sha256:" + checksum)
    files["blobs/sha256/" + checksum] = body
    inspected["Id"] = "sha256:" + checksum
    inspected["Descriptor"]["digest"] = inspected["Id"]
    inspected["RepoDigests"] = ["example.invalid/gateway@sha256:" + checksum]
    with pytest.raises(LifecycleBlocked):
        identity.verify_gateway_image(host, identity.GATEWAY_CONFIG)
