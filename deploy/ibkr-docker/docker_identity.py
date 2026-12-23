"""Offline pinned Gateway content verification across Docker image stores.

Policy/recovery identities remain config digests. Docker's store-dependent ID
is used only to bind containers after verifying the exported platform content.
No registry lookup, container creation/start or tag mutation is performed.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import tarfile
import tempfile
import time
from pathlib import Path

from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

GATEWAY_INDEX = "1e2236804ac949b789197c225a048c0c891c9958f948c87166226e5b647ff581"
GATEWAY_MANIFEST = "fc7aac782c1ee4b17c9ace1798f5e0caf38aac99f69eb72712a49059bd69df7a"
GATEWAY_CONFIG = "87f33ec21d08fa5352079b91f44e584b0acda1e1d58300d1a448e26c10edd2af"
GATEWAY_IMAGE = "ghcr.io/gnzsnz/ib-gateway:10.50.1f@sha256:" + GATEWAY_INDEX
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
MAX_METADATA = 1024 * 1024
MAX_CONTENT = 4 * 1024**3


def canonical_mounts(mounts):
    """Comparison-only bytes preserve every mount field; reject ambiguous targets."""
    if not isinstance(mounts, list):
        raise LifecycleBlocked("Complete retained mount array required")
    destinations, encoded = set(), []
    for mount in mounts:
        if (
            not isinstance(mount, dict)
            or any(not isinstance(mount.get(key), str)
                   for key in ("Type", "Source", "Destination", "Mode", "Propagation"))
            or not mount["Type"] or not mount["Destination"].startswith("/")
            or type(mount.get("RW")) is not bool or mount["Destination"] in destinations
        ):
            raise LifecycleBlocked("Unambiguous complete retained mount dictionaries required")
        destinations.add(mount["Destination"])
        try:
            encoded.append(json.dumps(mount, sort_keys=True, allow_nan=False).encode())
        except (TypeError, ValueError):
            raise LifecycleBlocked("JSON-native complete mount dictionaries required") from None
    return tuple(sorted(encoded))


def canonical_container_inspect(document):
    """Canonical comparison bytes; only the outer Mounts array is unordered."""
    required = {"id", "image", "state", "restart", "readonly", "command", "mounts"}
    if (
        not isinstance(document, dict) or not required <= document.keys()
        or any(not isinstance(document[key], str) or not document[key] for key in ("id", "image", "restart"))
        or type(document["readonly"]) is not bool
        or not isinstance(document["state"], dict)
        or any(type(document["state"].get(key)) is not bool
               for key in ("Running", "Restarting", "Dead", "OOMKilled"))
        or (document["command"] is not None and (
            not isinstance(document["command"], list)
            or any(not isinstance(item, str) for item in document["command"])
        ))
    ):
        raise LifecycleBlocked("Complete well-formed retained container inspection required")
    mounts = [row.decode() for row in canonical_mounts(document["mounts"])]
    try:
        return json.dumps({**document, "mounts": mounts}, sort_keys=True, allow_nan=False).encode()
    except (TypeError, ValueError):
        raise LifecycleBlocked("JSON-native complete container inspection required") from None


def gateway_image_ids(expected_config):
    if expected_config != GATEWAY_CONFIG:
        raise LifecycleBlocked("Gateway policy config differs from the reviewed platform pin")
    return frozenset(("sha256:" + GATEWAY_CONFIG, "sha256:" + GATEWAY_INDEX))


def verify_gateway_image(host, expected_config=GATEWAY_CONFIG):
    """Return the verified local Docker ID, never a replacement policy digest.

Classic exports omit the registry manifest: the independently reviewed
index/amd64-manifest/config tuple pins their config and ordered diff IDs.
Containerd exports must additionally prove the original index/manifest blobs.
Both paths hash the actual config and every uncompressed filesystem layer.
"""
    allowed = gateway_image_ids(expected_config)
    before = json.loads(host.run(["image", "inspect", "--format", "{{json .}}", GATEWAY_IMAGE]))
    actual = before.get("Id")
    descriptor = before.get("Descriptor")
    indexed = actual == "sha256:" + GATEWAY_INDEX
    if (
        actual not in allowed
        or before.get("Os") != "linux" or before.get("Architecture") != "amd64"
        or GATEWAY_IMAGE.split("@")[0].rsplit(":", 1)[0] + "@sha256:" + GATEWAY_INDEX
        not in before.get("RepoDigests", [])
        or (indexed and (
            not isinstance(descriptor, dict) or descriptor.get("digest") != actual
            or descriptor.get("mediaType") != OCI_INDEX
        ))
        or (descriptor is not None and not indexed and (
            descriptor.get("digest") != "sha256:" + GATEWAY_MANIFEST
            or descriptor.get("mediaType") != OCI_MANIFEST
        ))
    ):
        raise LifecycleBlocked("Local Gateway index/platform/store identity differs")
    with tempfile.TemporaryDirectory(prefix="strategy-lab-image-") as directory:
        path = Path(directory) / "gateway.tar"
        host.run(["image", "save", "--output", str(path), GATEWAY_IMAGE])
        verify_gateway_archive(path, before, deadline=host.deadline)
    if json.loads(host.run(["image", "inspect", "--format", "{{json .}}", GATEWAY_IMAGE])) != before:
        raise LifecycleBlocked("Gateway image changed during content verification")
    return actual


def verify_gateway_archive(path, inspected, *, deadline):
    """Read an untrusted docker-save archive without extracting any path."""
    def check():
        if time.monotonic() >= deadline:
            raise LifecycleBlocked("Gateway content verification deadline expired")

    check()
    if path.stat().st_size > MAX_CONTENT:
        raise LifecycleBlocked("Gateway export exceeds the content bound")
    with tarfile.open(path, mode="r:") as archive:
        members = {}
        for member in archive:
            check()
            name = member.name
            if (
                name in members or name.startswith("/") or "\\" in name
                or ".." in name.split("/") or not (member.isfile() or member.isdir())
                or len(members) >= 4096
            ):
                raise LifecycleBlocked("Gateway export has ambiguous or unsupported members")
            members[name] = member

        def stream(name):
            member = members.get(name)
            if member is None or not member.isfile():
                raise LifecycleBlocked("Gateway export content is missing")
            return archive.extractfile(member)

        def document(name, expected=None):
            with stream(name) as source:
                body = source.read(MAX_METADATA + 1)
            if len(body) > MAX_METADATA or (expected and hashlib.sha256(body).hexdigest() != expected):
                raise LifecycleBlocked("Gateway index/manifest/config content digest differs")
            return json.loads(body)

        def blob(checksum):
            return "blobs/sha256/" + checksum

        rows = document("manifest.json")
        if not isinstance(rows, list):
            raise LifecycleBlocked("Gateway export manifest required")
        selected = [row for row in rows if row.get("Config") in (
            GATEWAY_CONFIG + ".json", blob(GATEWAY_CONFIG),
        )]
        if len(selected) != 1:
            raise LifecycleBlocked("Exactly one reviewed Gateway platform config required")
        row = selected[0]
        config = document(row["Config"], GATEWAY_CONFIG)
        rootfs = config.get("rootfs", {})
        diff_ids = rootfs.get("diff_ids")
        if (
            config.get("os") != "linux" or config.get("architecture") != "amd64"
            or rootfs.get("type") != "layers" or not isinstance(diff_ids, list) or not diff_ids
            or any(not isinstance(value, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None
                   for value in diff_ids)
            or inspected.get("RootFS") != {"Type": "layers", "Layers": diff_ids}
            or not isinstance(row.get("Layers"), list) or len(row["Layers"]) != len(diff_ids)
            or len(set(row["Layers"])) != len(diff_ids)
        ):
            raise LifecycleBlocked("Gateway selected config/platform/rootfs differs")
        manifest_layers = None
        if inspected["Id"] == "sha256:" + GATEWAY_INDEX:
            index = document(blob(GATEWAY_INDEX), GATEWAY_INDEX)
            platforms = [item for item in index.get("manifests", [])
                         if item.get("platform") == {"os": "linux", "architecture": "amd64"}]
            if (
                index.get("schemaVersion") != 2 or index.get("mediaType") != OCI_INDEX
                or len(platforms) != 1 or platforms[0].get("digest") != "sha256:" + GATEWAY_MANIFEST
                or platforms[0].get("mediaType") != OCI_MANIFEST
            ):
                raise LifecycleBlocked("Gateway index does not select the reviewed amd64 manifest")
            manifest = document(blob(GATEWAY_MANIFEST), GATEWAY_MANIFEST)
            if (
                manifest.get("schemaVersion") != 2 or manifest.get("mediaType") != OCI_MANIFEST
                or manifest.get("config", {}).get("digest") != "sha256:" + GATEWAY_CONFIG
                or len(manifest.get("layers", [])) != len(diff_ids)
            ):
                raise LifecycleBlocked("Gateway selected manifest/config differs")
            manifest_layers = manifest["layers"]
        total = 0
        for position, (name, expected) in enumerate(zip(row["Layers"], diff_ids)):
            with stream(name) as source:
                if manifest_layers is not None:
                    pinned = manifest_layers[position]["digest"]
                    if name != "blobs/sha256/" + pinned.removeprefix("sha256:"):
                        raise LifecycleBlocked("Gateway exported layer differs from the selected manifest")
                    raw = hashlib.sha256()
                    while chunk := source.read(1024 * 1024):
                        check()
                        raw.update(chunk)
                    if "sha256:" + raw.hexdigest() != pinned:
                        raise LifecycleBlocked("Gateway compressed layer digest differs from the selected manifest")
                    source.seek(0)
                compressed = source.read(2) == b"\x1f\x8b"
                source.seek(0)
                content = gzip.GzipFile(fileobj=source) if compressed else source
                try:
                    checksum = hashlib.sha256()
                    while chunk := content.read(1024 * 1024):
                        check()
                        total += len(chunk)
                        if total > MAX_CONTENT:
                            raise LifecycleBlocked("Gateway layers exceed the content bound")
                        checksum.update(chunk)
                finally:
                    if compressed:
                        content.close()
            if "sha256:" + checksum.hexdigest() != expected:
                raise LifecycleBlocked("Gateway exported layer content differs from the pinned config")


def main():
    from azure_stop import DockerHost

    try:
        identity = verify_gateway_image(DockerHost(Path(__file__).parent, time.monotonic() + 180))
    except (LifecycleBlocked, OSError, ValueError, KeyError, TypeError, tarfile.TarError) as error:
        raise SystemExit(f"Gateway identity verification failed ({type(error).__name__}); no container started") from None
    print("Pinned Gateway platform/config/content verified; local Docker ID " + identity)


if __name__ == "__main__":
    main()
