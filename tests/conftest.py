"""Shared test fixtures: a temporary database, temporary report storage and a ready API client."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

API_KEY = "test-key"


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Settings that point at a throw-away SQLite file and folders inside pytest's temp directory."""
    return Settings(
        database_url="sqlite:///%s" % (tmp_path / "test.db"),
        api_key=API_KEY,
        s3_bucket="",
        s3_prefix="reports",
        report_dir=str(tmp_path / "reports"),
        work_dir=str(tmp_path / "work"),
        enable_ollama=False,
        max_rounds_cap=8,
    )


@pytest.fixture
def client(settings) -> TestClient:
    """An API client that already sends the correct API key. Starting it runs the app's startup code."""
    with TestClient(create_app(settings)) as test_client:
        test_client.headers.update({"X-API-Key": API_KEY})
        yield test_client


@pytest.fixture
def anonymous_client(settings) -> TestClient:
    """An API client that sends no API key."""
    with TestClient(create_app(settings)) as test_client:
        yield test_client
