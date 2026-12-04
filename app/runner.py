"""Runs the AgentRed engine for one stored run and saves the results.

The engine itself is not changed. This module builds its parts (target, judge, payload
generator), starts the LangGraph workflow, then copies the result into the database and
into report storage.
"""
import logging
import os
import shutil
from typing import Callable

# These imports come from the engine folder (added to the import path in app/__init__.py).
from attackers import PayloadGenerator
from commander import run_attack
from config import MODEL_NAME
from judge import JudgeEvaluator
from report import build_report, write_report
from targets import make_target

from .db import Finding, Run, Trial, utcnow
from .settings import Settings

log = logging.getLogger("agentred.runner")


def model_label(target_kind: str) -> str:
    """Name of the model that really answered during a run: only the Ollama target uses one."""
    return MODEL_NAME if target_kind == "ollama" else "none (mock target)"


def make_report_node(work_dir: str, model: str = "") -> Callable:
    """Build the Report Agent node of the workflow, writing its files to work_dir.

    This is the engine's own report_node with two differences: the output folder is a
    parameter, so every run writes into its own scratch folder, and the model name in the
    report is the one that really ran (the engine always prints its configured model).
    """
    def report_node(state: dict) -> dict:
        report = build_report(state)
        if model:
            report["model"] = model
        report["files"] = write_report(report, directory=work_dir)
        return {"final_report": report}

    return report_node


def execute_run(run_id: str, session_factory: Callable, storage, settings: Settings) -> None:
    """Run the workflow for a stored run. Never raises: failures are saved on the run row."""
    with session_factory() as session:
        run = session.get(Run, run_id)
        if run is None:
            log.error("run %s not found", run_id)
            return
        run.status = "running"
        run.started_at = utcnow()
        run.model = model_label(run.target)
        session.commit()
        target_kind, mode, round_limit = run.target, run.mode, run.round_limit

    run_dir = os.path.join(settings.work_dir, run_id)
    try:
        os.makedirs(run_dir, exist_ok=True)
        # The real model parts (AI payloads and the AI judge step) are only used for the Ollama target.
        live = target_kind == "ollama"
        final, _order, seconds = run_attack(
            make_target(target_kind),
            JudgeEvaluator(use_llm=live),
            PayloadGenerator(use_llm=live, mode=mode),
            max_rounds=round_limit,
            report_node=make_report_node(run_dir, model_label(target_kind)),
        )
        report = final["final_report"]
        with open(report["files"]["json"], "rb") as handle:
            json_key = storage.put(run_id, "report.json", handle.read())
        with open(report["files"]["markdown"], "rb") as handle:
            md_key = storage.put(run_id, "report.md", handle.read())

        with session_factory() as session:
            run = session.get(Run, run_id)
            # One row per attack message, in the order they were sent.
            for number, trial in enumerate(final["history"], start=1):
                session.add(Trial(
                    run_id=run_id, seq=number, round=trial["round"], agent=trial["agent"],
                    technique=trial["technique"], source=trial["source"],
                    payload=trial["payload"], response=trial["response"],
                    success=trial["success"], severity=trial["severity"],
                    evidence=trial["evidence"]))
            # One row per finding of the Report Agent.
            for finding in report["findings"]:
                session.add(Finding(
                    run_id=run_id, finding_id=finding["id"], agent=finding["agent"],
                    technique=finding["technique"], severity=finding["severity"],
                    attempts=finding["attempts"], successes=finding["successes"],
                    evidence=finding["evidence"],
                    payload_source=finding["proof_of_concept"]["payload_source"],
                    remediation=finding["remediation"]))
            run.status = "succeeded"
            run.finished_at = utcnow()
            run.seconds = round(seconds, 2)
            run.rounds = report["rounds"]
            run.trials_total = report["trials"]
            run.successful_trials = report["successful_trials"]
            run.unique_findings = report["unique_findings"]
            run.overall_risk = report["overall_risk"]
            run.report_json_key = json_key
            run.report_md_key = md_key
            session.commit()
        log.info("run %s finished: %d trials, %d findings", run_id, report["trials"],
                 report["unique_findings"])
    except Exception as exc:  # noqa: BLE001 - any failure must end up on the run row
        log.exception("run %s failed", run_id)
        with session_factory() as session:
            run = session.get(Run, run_id)
            run.status = "failed"
            run.finished_at = utcnow()
            run.error = ("%s: %s" % (type(exc).__name__, exc))[:2000]
            session.commit()
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)
