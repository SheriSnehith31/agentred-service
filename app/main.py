"""The REST API of AgentRed Service.

Start it with:  uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
Interactive documentation (Swagger UI) is served at /docs.
"""
import logging
import threading
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Callable, List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Request, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import __version__
from .compare import build_comparison
from .db import Run, Trial, create_tables, make_engine, make_session_factory, utcnow
from .runner import execute_run
from .schemas import CompareOut, RunCreate, RunDetail, RunOut, TrialOut
from .security import require_api_key
from .settings import Settings, get_settings
from .storage import make_storage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("agentred.api")


def create_app(settings: Optional[Settings] = None, session_factory: Optional[Callable] = None,
               storage=None) -> FastAPI:
    """Build the FastAPI application. The arguments exist so that tests can plug in their own parts."""
    settings = settings or get_settings()
    engine = None
    if session_factory is None:
        engine = make_engine(settings.database_url)
        session_factory = make_session_factory(engine)
    storage = storage or make_storage(settings)
    start_lock = threading.Lock()   # makes "check that nothing is running, then add a run" one step

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Create the tables, and mark runs that were interrupted by a restart as failed.
        create_tables(session_factory.kw["bind"])
        with session_factory() as session:
            stale = session.scalars(select(Run).where(Run.status.in_(["queued", "running"]))).all()
            for run in stale:
                run.status = "failed"
                run.error = "interrupted by a server restart"
                run.finished_at = utcnow()
            session.commit()
        yield

    app = FastAPI(
        title="AgentRed Service",
        version=__version__,
        description="REST API around AgentRed, a multi-agent LLM red teaming system. "
                    "Start a run, read its trials, findings and report, and compare runs.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.storage = storage

    def get_session(request: Request):
        """Give every request its own database session."""
        with request.app.state.session_factory() as session:
            yield session

    Db = Annotated[Session, Depends(get_session)]
    protected = [Depends(require_api_key)]

    # ------------------------------------------------------------------ health
    @app.get("/health", tags=["system"])
    def health(session: Db) -> dict:
        """Liveness and database check, used by Docker and by the deployment pipeline."""
        session.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok", "version": __version__}

    # ------------------------------------------------------------------ runs
    @app.post("/runs", status_code=202, response_model=RunOut, dependencies=protected, tags=["runs"])
    def start_run(body: RunCreate, background: BackgroundTasks, response: Response,
                  session: Db) -> Run:
        """Start a run in the background and return at once. Poll GET /runs/{id} for the result."""
        if body.target == "ollama" and not settings.enable_ollama:
            raise HTTPException(status_code=400,
                                detail="the ollama target is disabled (set ENABLE_OLLAMA=true)")
        if body.rounds > settings.max_rounds_cap:
            raise HTTPException(status_code=422,
                                detail="rounds may not be larger than %d" % settings.max_rounds_cap)
        with start_lock:
            busy = session.scalar(select(func.count()).select_from(Run)
                                  .where(Run.status.in_(["queued", "running"])))
            if busy:
                raise HTTPException(status_code=409, detail="another run is still in progress")
            # With the mock target the AI parts are off, so only seed payloads are sent. The mode still
            # decides whether a technique that already worked is skipped (adaptive) or repeated.
            run = Run(id=str(uuid.uuid4()), status="queued", target=body.target, mode=body.mode,
                      round_limit=body.rounds, model="")
            session.add(run)
            session.commit()
        background.add_task(execute_run, run.id, session_factory, storage, settings)
        response.headers["Location"] = "/runs/%s" % run.id
        return run

    @app.get("/runs", response_model=List[RunOut], dependencies=protected, tags=["runs"])
    def list_runs(session: Db, limit: int = Query(20, ge=1, le=100),
                  offset: int = Query(0, ge=0)) -> List[Run]:
        """List runs, newest first."""
        return list(session.scalars(
            select(Run).order_by(Run.created_at.desc()).limit(limit).offset(offset)))

    @app.get("/runs/{run_id}", response_model=RunDetail, dependencies=protected, tags=["runs"])
    def get_run(run_id: str, session: Db) -> Run:
        """One run with its findings."""
        return _run_or_404(session, run_id)

    @app.get("/runs/{run_id}/trials", response_model=List[TrialOut], dependencies=protected,
             tags=["runs"])
    def get_trials(run_id: str, session: Db) -> List[Trial]:
        """Every attack message of a run, in the order it was sent."""
        run = _run_or_404(session, run_id)
        return list(run.trials)

    @app.get("/runs/{run_id}/report", dependencies=protected, tags=["runs"])
    def get_report(run_id: str, session: Db, format: str = Query("json", pattern="^(json|md)$")):
        """The report written by the Report Agent, as JSON or Markdown."""
        run = _run_or_404(session, run_id)
        if run.status != "succeeded":
            raise HTTPException(status_code=409, detail="the run has no report (status: %s)" % run.status)
        key = run.report_json_key if format == "json" else run.report_md_key
        try:
            data = storage.get(key)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="report file not found in storage") from None
        media = "application/json" if format == "json" else "text/markdown"
        return Response(content=data, media_type=media)

    # ------------------------------------------------------------------ compare
    @app.get("/compare", response_model=CompareOut, dependencies=protected, tags=["analysis"])
    def compare(session: Db, run_ids: Annotated[List[str], Query(min_length=2, max_length=10)],
                only_differences: bool = False) -> dict:
        """Compare the severity of the same case (technique and attempt number) across runs."""
        runs = {rid: _run_or_404(session, rid) for rid in run_ids}
        for rid, run in runs.items():
            if run.status != "succeeded":
                raise HTTPException(status_code=409,
                                    detail="run %s has not finished (status: %s)" % (rid, run.status))
        result = build_comparison(run_ids, {rid: run.trials for rid, run in runs.items()})
        if only_differences:
            result["rows"] = [r for r in result["rows"] if r["differs"]]
        return result

    return app


def _run_or_404(session: Session, run_id: str) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="run not found")
    return run


# Start the server with the application factory, so that importing this module has no side effects:
#   uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
