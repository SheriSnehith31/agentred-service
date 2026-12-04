"""Tests of the database URL handling (SQLite for development, PostgreSQL for production)."""
import pytest

from app.db import make_engine, normalize_url
from app.settings import get_settings


@pytest.mark.parametrize("raw,expected", [
    ("postgres://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
    ("postgresql://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ("sqlite:///./x.db", "sqlite:///./x.db"),
])
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_postgres_engine_is_built_without_connecting():
    """Building the engine must not need a running server; only the first query does."""
    engine = make_engine("postgresql://user:pw@localhost:5432/agentred")
    assert engine.dialect.name == "postgresql"
    assert engine.dialect.driver == "psycopg"


def test_sqlite_file_folder_is_created(tmp_path):
    engine = make_engine("sqlite:///%s/new/dir/a.db" % tmp_path)
    with engine.connect():
        pass
    assert (tmp_path / "new" / "dir" / "a.db").exists()


def test_settings_defaults_and_overrides(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("ENABLE_OLLAMA", raising=False)
    assert get_settings().database_url.startswith("sqlite")
    assert get_settings().enable_ollama is False
    monkeypatch.setenv("ENABLE_OLLAMA", "true")
    monkeypatch.setenv("S3_BUCKET", "b")
    s = get_settings()
    assert s.enable_ollama is True and s.s3_bucket == "b"
