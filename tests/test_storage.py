"""Tests of report storage: local disk and Amazon S3 (S3 is simulated by moto, nothing touches AWS)."""
import boto3
import pytest
from moto import mock_aws

from app.settings import Settings
from app.storage import LocalStorage, S3Storage, make_storage


def test_local_storage_round_trip(tmp_path):
    store = LocalStorage(str(tmp_path))
    key = store.put("run-1", "report.json", b'{"a": 1}')
    assert key == "run-1/report.json"
    assert store.get(key) == b'{"a": 1}'


def test_local_storage_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        LocalStorage(str(tmp_path)).get("nope/report.json")


def test_local_storage_blocks_path_traversal(tmp_path):
    with pytest.raises(ValueError):
        LocalStorage(str(tmp_path)).get("../../etc/passwd")


@mock_aws
def test_s3_storage_round_trip_and_prefix():
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="demo-bucket")
    store = S3Storage("demo-bucket", "reports", client=client)
    key = store.put("run-1", "report.md", b"# hello")
    assert store.get(key) == b"# hello"
    # The object really sits under the prefix inside the bucket.
    listing = client.list_objects_v2(Bucket="demo-bucket")
    assert [o["Key"] for o in listing["Contents"]] == ["reports/run-1/report.md"]


@mock_aws
def test_s3_storage_missing_object():
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket="demo-bucket")
    with pytest.raises(FileNotFoundError):
        S3Storage("demo-bucket", client=client).get("x/report.json")


def test_make_storage_picks_the_backend_from_settings(tmp_path):
    base = dict(database_url="sqlite://", api_key="k", s3_prefix="r", report_dir=str(tmp_path),
                work_dir=str(tmp_path), enable_ollama=False, max_rounds_cap=8)
    assert isinstance(make_storage(Settings(s3_bucket="", **base)), LocalStorage)
