"""Exercise recovery SDK calls with an in-memory transport, never Azure."""

import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError

from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity
from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked
from vibe.trading_bot.storage import sync


class Blob:
    def __init__(self, container, name, version_id=None, snapshot=None):
        self.container, self.name = container, name
        self.version_id, self.snapshot = version_id, snapshot

    @property
    def key(self):
        return self.name, self.version_id, self.snapshot

    def upload_blob(self, source, **kwargs):
        if self.key in self.container.objects and not kwargs["overwrite"]:
            raise ResourceExistsError("synthetic already-exists")
        self.container.objects[self.key] = source if isinstance(source, bytes) else source.read()
        self.container.uploads.append(kwargs)

    def acquire_lease(self, **kwargs):
        if self.container.leased:
            raise AzureError("sensitive synthetic service detail")
        self.container.leased = True
        lease = Mock()
        lease.release.side_effect = lambda **kwargs: setattr(self.container, "leased", False)
        return lease

    def download_blob(self, **kwargs):
        body = self.container.objects[self.key]
        return SimpleNamespace(readall=lambda: body, chunks=lambda: iter([body[:2], body[2:]]))

    def get_blob_properties(self, **kwargs):
        return SimpleNamespace(etag="synthetic-etag")

    def delete_blob(self, **kwargs):
        if self.key not in self.container.objects:
            raise ResourceNotFoundError("synthetic already removed")
        self.container.deletions.append((self.key, kwargs))
        del self.container.objects[self.key]
        if kwargs.get("delete_snapshots") == "include":
            for key in list(self.container.objects):
                if key[0] == self.name and key[2]:
                    del self.container.objects[key]


class Container:
    def __init__(self):
        self.objects, self.uploads, self.deletions = {}, [], []
        self.leased = False

    def get_blob_client(self, name, snapshot=None, version_id=None):
        return Blob(self, name, version_id=version_id, snapshot=snapshot)

    def list_blobs(self, name_starts_with, include=None, **kwargs):
        for name, version, snapshot in list(self.objects):
            if not name.startswith(name_starts_with):
                continue
            if not include and (version or snapshot):
                continue
            values = {"version_id": version, "snapshot": snapshot}
            yield SimpleNamespace(name=name, get=values.get)


@pytest.fixture
def storage(monkeypatch):
    container = Container()
    factory = Mock(return_value=container)
    monkeypatch.setattr(sync, "ContainerClient", factory)
    adapter = sync.AzureRecoveryStorage("stsynthetic")
    options = factory.call_args.kwargs
    assert options["account_url"] == "https://stsynthetic.blob.core.windows.net"
    assert options["container_name"] == "backups"
    assert isinstance(options["credential"], StorageManagedIdentity)
    assert options["retry_total"] == 0 and options["read_timeout"] == 10
    assert options["logging_enable"] is False and options["use_env_settings"] is False
    return adapter, container


def checksum(body):
    return len(body), hashlib.sha256(body).hexdigest()


def test_mutations_require_exclusive_lease_and_cannot_overwrite(storage, tmp_path):
    adapter, container = storage
    source = tmp_path / "synthetic.db"
    source.write_bytes(b"synthetic")
    with pytest.raises(LifecycleBlocked, match="lease"):
        adapter.create("sets/one/data/trades.db", source)
    with adapter.exclusive():
        adapter.create("sets/one/data/trades.db", source)
        with pytest.raises(LifecycleBlocked, match="storage operation"):
            adapter.create("sets/one/data/trades.db", source)
    assert container.leased is False
    assert adapter.verify("sets/one/data/trades.db", *checksum(b"synthetic")) is True
    assert all(upload["overwrite"] is False for upload in container.uploads)


def test_corrupted_checksum_and_oversized_document_fail_closed(storage):
    adapter, container = storage
    container.objects[("sets/test/manifest.json", None, None)] = b"synthetic"
    assert adapter.verify("sets/test/manifest.json", *checksum(b"changed")) is False
    with pytest.raises(LifecycleBlocked, match="bounded"):
        adapter.read("sets/test/manifest.json", 2)


def test_prune_deletes_only_verified_named_versions_and_snapshots(storage):
    adapter, container = storage
    name, body = "sets/old/data/trades.db", b"synthetic old snapshot"
    container.objects[(name, None, None)] = body
    container.objects[(name, "version-one", None)] = body
    container.objects[(name, None, "snapshot-one")] = body
    other = "sets/latest/data/trades.db"
    container.objects[(other, None, None)] = b"latest"
    with adapter.exclusive():
        adapter.delete(name, *checksum(body))
    assert all(key[0] != name for key in container.objects)
    assert container.objects[(other, None, None)] == b"latest"
    base_options = container.deletions[0][1]
    assert base_options["etag"] == "synthetic-etag"
    assert base_options["match_condition"] == sync.MatchConditions.IfNotModified


def test_unreconciled_historical_version_prevents_all_object_deletion(storage):
    adapter, container = storage
    name, body = "sets/old/data/trades.db", b"synthetic"
    container.objects[(name, None, None)] = body
    container.objects[(name, "unknown-version", None)] = b"different historical data"
    with adapter.exclusive(), pytest.raises(LifecycleBlocked, match="version/snapshot"):
        adapter.delete(name, *checksum(body))
    assert container.deletions == []
    assert container.objects[(name, None, None)] == body


def test_overlapping_operation_and_lease_loss_are_explicit_and_redacted(storage, monkeypatch):
    adapter, container = storage
    container.leased = True
    with pytest.raises(LifecycleBlocked) as failure:
        with adapter.exclusive():
            pytest.fail("An overlapping operation was admitted")
    assert "sensitive" not in str(failure.value)
    container.leased = False
    with adapter.exclusive():
        adapter._lease.renew.side_effect = AzureError("sensitive synthetic detail")
        monkeypatch.setattr(sync.time, "monotonic", lambda: adapter._renewed_at + 30)
        with pytest.raises(LifecycleBlocked) as failure:
            adapter.list_names("sets/")
        assert "sensitive" not in str(failure.value)


@pytest.mark.parametrize("mutation", ["scope", "expiry_bool", "expired", "token"])
def test_storage_identity_rejects_wrong_scope_or_invalid_authorization(mutation):
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    response = {"access_token": "synthetic-token", "expires_on": str(int(now.timestamp()) + 3600)}
    scope = "https://storage.azure.com/.default"
    if mutation == "scope":
        scope = "https://vault.azure.net/.default"
    elif mutation == "expiry_bool":
        response["expires_on"] = True
    elif mutation == "expired":
        response["expires_on"] = int(now.timestamp())
    else:
        response["access_token"] = "synthetic\r\nsecret"
    request = Mock(return_value=response)
    identity = StorageManagedIdentity(request=request, clock=lambda: now)
    with pytest.raises(LifecycleBlocked):
        identity.get_token(scope)
    if mutation == "scope":
        request.assert_not_called()


def test_storage_identity_uses_only_vm_link_local_storage_token_endpoint():
    now = datetime(2026, 12, 7, tzinfo=timezone.utc)
    request = Mock(return_value={
        "access_token": "synthetic-token", "expires_on": str(int(now.timestamp()) + 3600),
    })
    identity = StorageManagedIdentity(request=request, clock=lambda: now)
    token = identity.get_token("https://storage.azure.com/.default")
    assert token.token == "synthetic-token"
    url, headers = request.call_args.args
    assert url.startswith("http://169.254.169.254/metadata/identity/")
    assert "resource=https%3A%2F%2Fstorage.azure.com%2F" in url
    assert headers == {"Metadata": "true"}


def test_actual_sdk_builds_immutable_upload_and_storage_scoped_lease_requests(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from azure.core.credentials import AccessToken
    from azure.core.pipeline.transport import HttpResponse, HttpTransport
    from azure.storage.blob import ContainerClient

    class Chunks:
        def __init__(self, body):
            self.data = body
            self.content_length = len(body)

        def __iter__(self):
            return iter([self.data])

    class Response(HttpResponse):
        def __init__(self, request, status, body=b""):
            super().__init__(request, None)
            self.status_code, self.reason, self.data = status, "synthetic", body
            self.headers = {
                "Content-Length": str(len(body)), "Content-Type": "application/octet-stream",
                "ETag": '"synthetic-etag"', "x-ms-blob-type": "BlockBlob",
                "x-ms-lease-id": "a" * 32,
                "Last-Modified": "Mon, 07 Dec 2026 22:00:00 GMT",
            }
            if body:
                self.headers["Content-Range"] = f"bytes 0-{len(body) - 1}/{len(body)}"

        def body(self):
            return self.data

        def stream_download(self, pipeline, **kwargs):
            return Chunks(self.data)

    class Transport(HttpTransport):
        def __init__(self):
            self.requests, self.objects = [], {}

        def open(self):
            pass

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def send(self, request, **kwargs):
            self.requests.append(request)
            parsed = urlsplit(request.url)
            if parse_qs(parsed.query).get("comp") == ["lease"]:
                status = 201 if request.headers["x-ms-lease-action"] == "acquire" else 200
                return Response(request, status)
            if request.method == "PUT":
                body = request.body
                self.objects[parsed.path] = body.read() if hasattr(body, "read") else body
                return Response(request, 201)
            if request.method == "GET":
                return Response(request, 206, self.objects[parsed.path])
            raise AssertionError("Unexpected SDK request")

    transport = Transport()
    monkeypatch.setattr(
        StorageManagedIdentity, "get_token",
        lambda self, *scopes, **kwargs: AccessToken("synthetic", 4102444800),
    )
    monkeypatch.setattr(
        sync, "ContainerClient",
        lambda **kwargs: ContainerClient(**kwargs, transport=transport),
    )
    adapter = sync.AzureRecoveryStorage("stsynthetic")
    source = tmp_path / "trades.db"
    source.write_bytes(b"synthetic")
    with adapter.exclusive():
        adapter.create("sets/test/data/trades.db", source)
        assert adapter.verify("sets/test/data/trades.db", *checksum(b"synthetic")) is True
    upload = next(request for request in transport.requests if request.method == "PUT" and request.url.split("?")[0].endswith("trades.db"))
    assert upload.headers["If-None-Match"] == "*"
    assert transport.objects["/backups/sets/test/data/trades.db"] == b"synthetic"
    leases = [request for request in transport.requests if parse_qs(urlsplit(request.url).query).get("comp") == ["lease"]]
    assert leases[0].headers["x-ms-lease-action"] == "acquire"
    assert leases[0].headers["x-ms-lease-duration"] == "60"
    assert leases[-1].headers["x-ms-lease-action"] == "release"
    adapter.close()
