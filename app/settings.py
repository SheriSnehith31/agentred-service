"""Settings of the service, read from environment variables.

Nothing secret is stored in the code. The API key, the database password and the
bucket name all arrive as environment variables (in Docker from the .env file).
"""
import os
from dataclasses import dataclass


def _flag(name: str, default: bool = False) -> bool:
    """Read an on/off environment variable (1, true, yes and on mean on)."""
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    """All configuration of the service in one immutable object."""

    database_url: str      # SQLite for development, PostgreSQL (for example RDS) in production
    api_key: str           # value that clients must send in the X-API-Key header
    s3_bucket: str         # empty means: keep reports on the local disk
    s3_prefix: str         # folder inside the bucket
    report_dir: str        # where reports are stored when no bucket is set
    work_dir: str          # scratch folder where the engine writes a report before it is stored
    enable_ollama: bool    # the real model target is off unless the server can run the model
    max_rounds_cap: int    # largest round limit a client may ask for


def get_settings() -> Settings:
    """Build the settings from the environment (called once when the app starts)."""
    return Settings(
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/agentred.db"),
        api_key=os.getenv("API_KEY", ""),
        s3_bucket=os.getenv("S3_BUCKET", ""),
        s3_prefix=os.getenv("S3_PREFIX", "reports"),
        report_dir=os.getenv("REPORT_DIR", "./data/reports"),
        work_dir=os.getenv("WORK_DIR", "./data/work"),
        enable_ollama=_flag("ENABLE_OLLAMA", False),
        max_rounds_cap=int(os.getenv("MAX_ROUNDS_CAP", "8")),
    )
