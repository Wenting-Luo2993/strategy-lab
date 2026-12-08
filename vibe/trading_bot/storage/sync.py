"""Cloud database synchronization service."""

import asyncio
import gzip
import hashlib
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any

try:
    from azure.storage.blob import BlobClient, ContainerClient
    from azure.core import MatchConditions
    from azure.core.exceptions import AzureError, ResourceExistsError, ResourceNotFoundError
except ImportError:
    BlobClient = None
    ContainerClient = None

try:
    import boto3
except ImportError:
    boto3 = None


logger = logging.getLogger(__name__)


class CloudStorageProvider:
    """Abstract base class for cloud storage providers."""

    async def upload_file(self, local_path: str, remote_path: str) -> bool:
        """Upload file to cloud storage.

        Args:
            local_path: Local file path
            remote_path: Remote path in cloud

        Returns:
            True if successful
        """
        raise NotImplementedError

    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """Download file from cloud storage.

        Args:
            remote_path: Remote path in cloud
            local_path: Local file path to save

        Returns:
            True if successful
        """
        raise NotImplementedError

    async def get_file_info(self, remote_path: str) -> Optional[Dict[str, Any]]:
        """Get file metadata from cloud storage.

        Args:
            remote_path: Remote path in cloud

        Returns:
            Dict with file info (size, modified_time) or None if not found
        """
        raise NotImplementedError


class AzureBlobStorageProvider(CloudStorageProvider):
    """Azure Blob Storage provider for cloud sync."""

    def __init__(self, connection_string: str, container_name: str):
        """Initialize Azure provider.

        Args:
            connection_string: Azure connection string
            container_name: Container name

        Raises:
            ImportError: If azure-storage-blob not installed
        """
        if BlobClient is None:
            raise ImportError("azure-storage-blob required. Install with: pip install azure-storage-blob")

        self.connection_string = connection_string
        self.container_name = container_name

    async def upload_file(self, local_path: str, remote_path: str) -> bool:
        """Upload file to Azure Blob Storage."""
        try:
            with open(local_path, "rb") as data:
                blob_client = BlobClient.from_connection_string(
                    self.connection_string,
                    container_name=self.container_name,
                    blob_name=remote_path
                )
                blob_client.upload_blob(data, overwrite=True)
            logger.info(f"Uploaded to Azure: {remote_path}")
            return True
        except Exception as e:
            logger.error(f"Azure upload failed: {e}")
            return False

    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """Download file from Azure Blob Storage."""
        try:
            blob_client = BlobClient.from_connection_string(
                self.connection_string,
                container_name=self.container_name,
                blob_name=remote_path
            )

            with open(local_path, "wb") as file_stream:
                file_stream.write(blob_client.download_blob().readall())

            logger.info(f"Downloaded from Azure: {remote_path}")
            return True
        except Exception as e:
            logger.error(f"Azure download failed: {e}")
            return False

    async def get_file_info(self, remote_path: str) -> Optional[Dict[str, Any]]:
        """Get Azure blob metadata."""
        try:
            blob_client = BlobClient.from_connection_string(
                self.connection_string,
                container_name=self.container_name,
                blob_name=remote_path
            )
            properties = blob_client.get_blob_properties()

            return {
                "size": properties.size,
                "modified_time": properties.last_modified,
            }
        except Exception as e:
            logger.warning(f"Failed to get Azure blob info: {e}")
            return None


class AzureRecoveryStorage:
    """Managed-identity immutable recovery, distinct from legacy mutable DB sync."""

    def __init__(self, storage_name: str, check=lambda: None):
        from vibe.trading_bot.core.azure_coordination import StorageManagedIdentity
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        if not isinstance(storage_name, str) or not re.fullmatch(r"[a-z0-9]{3,24}", storage_name):
            raise LifecycleBlocked("Explicit valid recovery storage account required")
        if ContainerClient is None:
            raise ImportError("azure-storage-blob is required for verified recovery")
        self.container = ContainerClient(
            account_url=f"https://{storage_name}.blob.core.windows.net",
            container_name="backups", credential=StorageManagedIdentity(),
            retry_total=0, retry_connect=0, retry_read=0, retry_status=0,
            connection_timeout=5, read_timeout=10,
            logging_enable=False, use_env_settings=False,
        )
        self._lease = None
        self._renewed_at = 0.0
        self._check = check

    @contextmanager
    def _operation(self):
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        try:
            yield
        except AzureError:
            raise LifecycleBlocked("Authenticated recovery storage operation failed") from None

    def _renew(self, *, required: bool = False) -> None:
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        self._check()
        if self._lease is None:
            if required:
                raise LifecycleBlocked("Exclusive recovery lease is required for mutations")
        elif time.monotonic() - self._renewed_at >= 20:
            self._lease.renew(timeout=10)
            self._renewed_at = time.monotonic()

    @contextmanager
    def exclusive(self):
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        if self._lease is not None:
            raise LifecycleBlocked("Recovery operation is already in progress")
        with self._operation():
            lock = self.container.get_blob_client("retention.lock")
            try:
                lock.upload_blob(b"", overwrite=False, timeout=10)
            except ResourceExistsError:
                pass  # The shared lease anchor already exists; never replace it.
            lease = lock.acquire_lease(lease_duration=60, timeout=10)
            self._lease = lease
            self._renewed_at = time.monotonic()
            try:
                yield
            finally:
                self._lease = None
                lease.release(timeout=10)

    def create(self, name: str, source: Path) -> None:
        with self._operation():
            self._renew(required=True)
            with source.open("rb") as stream:
                self.container.get_blob_client(name).upload_blob(
                    stream, length=source.stat().st_size, overwrite=False,
                    max_concurrency=1, timeout=10,
                    raw_response_hook=lambda response: self._renew(required=True),
                )

    def maintain_lease(self) -> None:
        with self._operation():
            self._renew(required=True)

    def read(self, name: str, limit: int) -> bytes:
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        with self._operation():
            self._renew()
            stream = self.container.get_blob_client(name).download_blob(
                offset=0, length=limit + 1, max_concurrency=1, timeout=10,
            )
            body = stream.readall()
            if len(body) > limit:
                raise LifecycleBlocked("Recovery document exceeds its bounded schema")
            return body

    def _verify_blob(self, blob, size: int, sha256: str) -> bool:
        actual_size, sha = 0, hashlib.sha256()
        self._renew()
        stream = blob.download_blob(max_concurrency=1, timeout=10)
        for chunk in stream.chunks():
            self._renew()
            actual_size += len(chunk)
            if actual_size > size:
                return False
            sha.update(chunk)
        return actual_size == size and sha.hexdigest() == sha256

    def verify(self, name: str, size: int, sha256: str) -> bool:
        with self._operation():
            return self._verify_blob(self.container.get_blob_client(name), size, sha256)

    def materialize(self, name: str, target: Path, size: int, sha256: str) -> None:
        """Stream one immutable adopted component to an exclusive staged file."""
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        with self._operation():
            self._renew()
            actual_size, checksum = 0, hashlib.sha256()
            stream = self.container.get_blob_client(name).download_blob(max_concurrency=1, timeout=10)
            with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as writer:
                for chunk in stream.chunks():
                    self._renew()
                    actual_size += len(chunk)
                    if actual_size > size:
                        raise LifecycleBlocked("Adopted recovery component exceeds its recorded size")
                    checksum.update(chunk)
                    writer.write(chunk)
                writer.flush()
                os.fsync(writer.fileno())
            if actual_size != size or checksum.hexdigest() != sha256:
                raise LifecycleBlocked("Adopted recovery component failed staged readback")
            target.chmod(0o600)
            from vibe.trading_bot.core.recovery_sets import file_digest
            if file_digest(target, self._renew) != (size, sha256):
                raise LifecycleBlocked("Adopted recovery file failed actual disk readback")
            self._renew()

    def list_names(self, prefix: str) -> list[str]:
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        with self._operation():
            self._renew()
            names = []
            for item in self.container.list_blobs(name_starts_with=prefix, timeout=10):
                self._renew()
                names.append(item.name)
                if len(names) > 100000:
                    raise LifecycleBlocked("Recovery inventory exceeds its bounded policy")
            return names

    def delete(self, name: str, size: int, sha256: str) -> None:
        from vibe.trading_bot.core.daily_lifecycle import LifecycleBlocked

        with self._operation():
            self._renew(required=True)
            blob = self.container.get_blob_client(name)
            properties = blob.get_blob_properties(timeout=10)
            if not self._verify_blob(blob, size, sha256):
                raise LifecycleBlocked("Superseded recovery object changed before deletion")
            references = []
            for item in self.container.list_blobs(
                name_starts_with=name, include=["versions", "snapshots"], timeout=10,
            ):
                self._renew(required=True)
                if item.name != name:
                    continue
                version, snapshot = item.get("version_id"), item.get("snapshot")
                if version or snapshot:
                    reference = self.container.get_blob_client(name, snapshot=snapshot, version_id=version)
                    if not self._verify_blob(reference, size, sha256):
                        raise LifecycleBlocked("Unreconciled recovery version/snapshot blocks pruning")
                    references.append(reference)
            self._renew(required=True)
            blob.delete_blob(
                delete_snapshots="include", etag=properties.etag,
                match_condition=MatchConditions.IfNotModified, timeout=10,
            )
            for reference in references:
                self._renew(required=True)
                try:
                    reference.delete_blob(timeout=10)
                except ResourceNotFoundError:
                    pass  # Base deletion can already remove the verified snapshots.

    def close(self) -> None:
        self.container.close()


class S3StorageProvider(CloudStorageProvider):
    """AWS S3 provider for cloud sync."""

    def __init__(self, bucket_name: str, region: str = "us-east-1"):
        """Initialize S3 provider.

        Args:
            bucket_name: S3 bucket name
            region: AWS region

        Raises:
            ImportError: If boto3 not installed
        """
        if boto3 is None:
            raise ImportError("boto3 required. Install with: pip install boto3")

        self.bucket_name = bucket_name
        self.s3_client = boto3.client("s3", region_name=region)

    async def upload_file(self, local_path: str, remote_path: str) -> bool:
        """Upload file to S3."""
        try:
            self.s3_client.upload_file(local_path, self.bucket_name, remote_path)
            logger.info(f"Uploaded to S3: {remote_path}")
            return True
        except Exception as e:
            logger.error(f"S3 upload failed: {e}")
            return False

    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """Download file from S3."""
        try:
            self.s3_client.download_file(self.bucket_name, remote_path, local_path)
            logger.info(f"Downloaded from S3: {remote_path}")
            return True
        except Exception as e:
            logger.error(f"S3 download failed: {e}")
            return False

    async def get_file_info(self, remote_path: str) -> Optional[Dict[str, Any]]:
        """Get S3 object metadata."""
        try:
            response = self.s3_client.head_object(Bucket=self.bucket_name, Key=remote_path)
            return {
                "size": response["ContentLength"],
                "modified_time": response["LastModified"],
            }
        except Exception as e:
            logger.warning(f"Failed to get S3 object info: {e}")
            return None


class DatabaseSync:
    """Manages periodic synchronization of trade database to cloud storage."""

    def __init__(
        self,
        storage: CloudStorageProvider,
        db_path: str,
        remote_path: str = "trades.db",
        compress: bool = True,
    ):
        """Initialize database sync service.

        Args:
            storage: Cloud storage provider
            db_path: Local database path
            remote_path: Remote path in cloud
            compress: Whether to compress before upload
        """
        self.storage = storage
        self.db_path = Path(db_path)
        self.remote_path = remote_path
        self.compress = compress

        # Metrics
        self.last_sync_time: Optional[datetime] = None
        self.last_sync_success: bool = False
        self.total_syncs: int = 0
        self.successful_syncs: int = 0

    async def upload(self) -> bool:
        """Upload database to cloud storage.

        Returns:
            True if successful
        """
        if not self.db_path.exists():
            logger.warning(f"Database file not found: {self.db_path}")
            return False

        try:
            # Compress if needed
            if self.compress:
                upload_path = await self._compress_db()
            else:
                upload_path = str(self.db_path)

            # Upload to cloud
            success = await self.storage.upload_file(upload_path, self.remote_path)

            # Track metrics
            self.total_syncs += 1
            if success:
                self.successful_syncs += 1
                self.last_sync_success = True
            else:
                self.last_sync_success = False

            self.last_sync_time = datetime.utcnow()

            # Clean up compressed file if we created one
            if self.compress:
                try:
                    os.remove(upload_path)
                except Exception as e:
                    logger.warning(f"Failed to cleanup compressed file: {e}")

            return success

        except Exception as e:
            logger.error(f"Database upload failed: {e}", exc_info=True)
            self.total_syncs += 1
            self.last_sync_success = False
            self.last_sync_time = datetime.utcnow()
            return False

    async def download(self, force: bool = False) -> bool:
        """Download database from cloud storage if newer than local.

        Args:
            force: Force download even if local is newer

        Returns:
            True if successful (or if local is already newer)
        """
        try:
            # Get remote file info
            remote_info = await self.storage.get_file_info(self.remote_path)

            if remote_info is None:
                logger.warning("Remote database file not found")
                return False

            # Check if remote is newer
            if not force and self.db_path.exists():
                local_mtime = datetime.fromtimestamp(self.db_path.stat().st_mtime)
                remote_mtime = remote_info["modified_time"]

                if isinstance(remote_mtime, int):
                    remote_mtime = datetime.fromtimestamp(remote_mtime)

                if local_mtime >= remote_mtime:
                    logger.info("Local database is up-to-date")
                    return True

            # Download from cloud
            temp_path = str(self.db_path) + ".tmp"
            success = await self.storage.download_file(self.remote_path, temp_path)

            if not success:
                return False

            # Decompress if needed
            if self.compress and self.remote_path.endswith(".gz"):
                try:
                    with gzip.open(temp_path, "rb") as f_in:
                        with open(self.db_path, "wb") as f_out:
                            f_out.write(f_in.read())
                    os.remove(temp_path)
                except Exception as e:
                    logger.error(f"Failed to decompress database: {e}")
                    return False
            else:
                # Move temp file to actual location
                try:
                    os.replace(temp_path, self.db_path)
                except Exception as e:
                    logger.error(f"Failed to move downloaded file: {e}")
                    return False

            logger.info("Database download and extract successful")
            return True

        except Exception as e:
            logger.error(f"Database download failed: {e}", exc_info=True)
            return False

    async def sync(self) -> bool:
        """Upload database to cloud (main sync operation).

        Returns:
            True if successful
        """
        return await self.upload()

    async def _compress_db(self) -> str:
        """Compress database file for upload.

        Returns:
            Path to compressed file
        """
        compressed_path = str(self.db_path) + ".gz"

        try:
            with open(self.db_path, "rb") as f_in:
                with gzip.open(compressed_path, "wb") as f_out:
                    f_out.write(f_in.read())

            logger.info(f"Database compressed: {self.db_path} -> {compressed_path}")
            return compressed_path

        except Exception as e:
            logger.error(f"Compression failed: {e}")
            raise

    def get_metrics(self) -> Dict[str, Any]:
        """Get sync metrics.

        Returns:
            Dictionary with sync statistics
        """
        success_rate = (
            (self.successful_syncs / self.total_syncs * 100)
            if self.total_syncs > 0
            else 0.0
        )

        return {
            "last_sync_time": self.last_sync_time.isoformat() if self.last_sync_time else None,
            "last_sync_success": self.last_sync_success,
            "total_syncs": self.total_syncs,
            "successful_syncs": self.successful_syncs,
            "success_rate_pct": success_rate,
        }
