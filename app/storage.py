"""Report storage: the local disk in development, Amazon S3 in production.

Both classes have the same two methods, put() and get(), so the rest of the service does
not care where a report lives. Which one is used depends only on whether S3_BUCKET is set.
"""
import os
from typing import Optional

from .settings import Settings


class LocalStorage:
    """Keeps report files in a folder on the local disk."""

    def __init__(self, root: str):
        self.root = os.path.abspath(root)

    def put(self, run_id: str, name: str, data: bytes) -> str:
        """Store a file and return its key, which is "<run id>/<file name>"."""
        key = "%s/%s" % (run_id, name)
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return key

    def get(self, key: str) -> bytes:
        """Read a stored file. Raises FileNotFoundError if it does not exist."""
        with open(self._path(key), "rb") as handle:
            return handle.read()

    def _path(self, key: str) -> str:
        """Turn a key into a path and refuse keys that point outside the storage folder."""
        path = os.path.abspath(os.path.join(self.root, key))
        if os.path.commonpath([self.root, path]) != self.root:
            raise ValueError("invalid storage key")
        return path


class S3Storage:
    """Keeps report files in an Amazon S3 bucket (credentials come from the AWS environment)."""

    def __init__(self, bucket: str, prefix: str = "reports", client: Optional[object] = None):
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        if client is None:
            # Imported here so that local development does not need AWS configuration.
            import boto3

            client = boto3.client("s3")
        self.client = client

    def put(self, run_id: str, name: str, data: bytes) -> str:
        """Upload a file and return its key inside the prefix."""
        key = "%s/%s" % (run_id, name)
        content_type = "application/json" if name.endswith(".json") else "text/markdown"
        self.client.put_object(Bucket=self.bucket, Key=self._full(key), Body=data,
                               ContentType=content_type)
        return key

    def get(self, key: str) -> bytes:
        """Download a file. Raises FileNotFoundError if the object does not exist."""
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=self._full(key))
        except self.client.exceptions.NoSuchKey as exc:
            raise FileNotFoundError(key) from exc
        return result["Body"].read()

    def _full(self, key: str) -> str:
        return "%s/%s" % (self.prefix, key) if self.prefix else key


def make_storage(settings: Settings):
    """Pick S3 when a bucket is configured, otherwise the local disk."""
    if settings.s3_bucket:
        return S3Storage(settings.s3_bucket, settings.s3_prefix)
    return LocalStorage(settings.report_dir)
