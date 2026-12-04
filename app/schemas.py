"""Request and response models of the REST API (validated by Pydantic)."""
from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class RunCreate(BaseModel):
    """Body of POST /runs."""

    # Only two fixed targets exist. The API never accepts a URL, so it cannot be used to attack other systems.
    target: Literal["mock", "ollama"] = "mock"
    mode: Literal["seed", "free", "mutate", "adaptive"] = "adaptive"
    rounds: int = Field(default=8, ge=1, le=8, description="Maximum number of attacker rounds")


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    finding_id: str
    agent: str
    technique: str
    severity: str
    attempts: int
    successes: int
    evidence: str
    payload_source: str
    remediation: str


class TrialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    round: int
    agent: str
    technique: str
    source: str
    payload: str
    response: str
    success: bool
    severity: str
    evidence: str


class RunOut(BaseModel):
    """Summary of one run."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    target: str
    mode: str
    round_limit: int
    model: str
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    seconds: Optional[float] = None
    rounds: Optional[int] = None
    trials_total: Optional[int] = None
    successful_trials: Optional[int] = None
    unique_findings: Optional[int] = None
    overall_risk: Optional[str] = None
    error: Optional[str] = None


class RunDetail(RunOut):
    """A run together with its findings."""

    findings: List[FindingOut] = []


class CompareRow(BaseModel):
    agent: str
    technique: str
    attempt: int
    severity_by_run: Dict[str, Optional[str]]
    source_by_run: Dict[str, Optional[str]]
    same_payload: bool
    present_in_all_runs: bool
    differs: bool


class CompareSummary(BaseModel):
    runs_compared: int
    cases_total: int
    cases_in_all_runs: int
    cases_with_different_severity: int
    cases_missing_in_some_runs: int


class CompareOut(BaseModel):
    run_ids: List[str]
    summary: CompareSummary
    rows: List[CompareRow]
