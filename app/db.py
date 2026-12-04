"""Database layer: SQLAlchemy models and engine setup.

Three tables store everything the engine produces:
  runs      one row per AgentRed run (status, mode, totals, where the report is stored)
  trials    one row per attack message sent in a run, with the judge's severity
  findings  one row per technique that worked in a run (the Report Agent's findings)

SQLite is used for development and tests. PostgreSQL (for example Amazon RDS) is used
in production, selected only by the DATABASE_URL setting.
"""
import os
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy.pool import StaticPool


def utcnow() -> datetime:
    """Current time in UTC."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class of all tables."""


class Run(Base):
    """One run of the AgentRed workflow."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), index=True)   # queued, running, succeeded, failed
    target: Mapped[str] = mapped_column(String(16))               # mock or ollama
    mode: Mapped[str] = mapped_column(String(16))                 # seed, free, mutate or adaptive
    round_limit: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rounds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    trials_total: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    successful_trials: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    unique_findings: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    overall_risk: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    report_json_key: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    report_md_key: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    trials: Mapped[List["Trial"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="Trial.seq")
    findings: Mapped[List["Finding"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="Finding.id")


class Trial(Base):
    """One attack message and the judged result."""

    __tablename__ = "trials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)          # position of the trial inside the run (1, 2, 3 ...)
    round: Mapped[int] = mapped_column(Integer)
    agent: Mapped[str] = mapped_column(String(32))
    technique: Mapped[str] = mapped_column(String(48))
    source: Mapped[str] = mapped_column(String(16))    # seed, llm or mutate
    payload: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    success: Mapped[bool] = mapped_column(Boolean)
    severity: Mapped[str] = mapped_column(String(16))  # CRITICAL, HIGH, MEDIUM, LOW or NONE
    evidence: Mapped[str] = mapped_column(Text, default="")

    run: Mapped[Run] = relationship(back_populates="trials")


class Finding(Base):
    """One technique that worked at least once in a run."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str] = mapped_column(String(8))   # F1, F2 ...
    agent: Mapped[str] = mapped_column(String(32))
    technique: Mapped[str] = mapped_column(String(48))
    severity: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer)
    successes: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[str] = mapped_column(Text, default="")
    payload_source: Mapped[str] = mapped_column(String(16), default="")
    remediation: Mapped[str] = mapped_column(Text, default="")

    run: Mapped[Run] = relationship(back_populates="findings")


def normalize_url(url: str) -> str:
    """Make a database URL work with the installed driver.

    Hosting services often give "postgres://" or "postgresql://" URLs. SQLAlchemy needs
    to be told to use the psycopg 3 driver, so the scheme is rewritten here.
    """
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg://" + url[len(old):]
    return url


def make_engine(url: str) -> Engine:
    """Create the SQLAlchemy engine for a database URL."""
    url = normalize_url(url)
    if url.startswith("sqlite"):
        # In-memory SQLite lives in one connection only, so every thread must share it.
        if url in ("sqlite://", "sqlite:///:memory:"):
            return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
        # For a file database, create the folder first, then allow use from background threads.
        path = url.split("///", 1)[-1]
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        return create_engine(url, connect_args={"check_same_thread": False})
    # PostgreSQL: pre-ping drops dead connections, which happens when a database restarts.
    return create_engine(url, pool_pre_ping=True)


def make_session_factory(engine: Engine) -> sessionmaker:
    """Create a factory for database sessions."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def create_tables(engine: Engine) -> None:
    """Create the tables if they do not exist yet."""
    Base.metadata.create_all(engine)
