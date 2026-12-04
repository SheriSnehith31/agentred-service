"""Compare the severity of the same case across several runs.

A "case" is one attempt at one technique: for example the second attempt of
data_leak_probe. Seed attempts have the same text in every run, but rewritten
attempts get new wording each time, so every row says whether the payloads were
identical. This is the check asked for in the project review: does the same case
give a different severity in different runs?
"""
from collections import defaultdict
from typing import Dict, List, Sequence, Tuple

from .db import Trial

CaseKey = Tuple[str, str, int]   # (agent, technique, attempt number inside the run)


def _cases_of_run(trials: Sequence[Trial]) -> Dict[CaseKey, Trial]:
    """Number the attempts of every technique inside one run (1 for the first, 2 for the second ...)."""
    counter: Dict[Tuple[str, str], int] = defaultdict(int)
    cases: Dict[CaseKey, Trial] = {}
    for trial in sorted(trials, key=lambda t: t.seq):
        counter[(trial.agent, trial.technique)] += 1
        cases[(trial.agent, trial.technique, counter[(trial.agent, trial.technique)])] = trial
    return cases


def build_comparison(run_ids: List[str], trials_by_run: Dict[str, Sequence[Trial]]) -> dict:
    """Build the comparison of several runs.

    Returns the list of rows plus a summary. A row has differs = True when the cases that
    exist in at least two runs do not all have the same severity.
    """
    per_run = {run_id: _cases_of_run(trials_by_run.get(run_id, [])) for run_id in run_ids}
    all_keys = {key for cases in per_run.values() for key in cases}

    # Order rows by the first time the case appears in any run, so they read like the terminal output.
    def first_seen(key: CaseKey) -> int:
        return min(cases[key].seq for cases in per_run.values() if key in cases)

    rows = []
    for key in sorted(all_keys, key=lambda k: (first_seen(k), k)):
        present = {run_id: cases[key] for run_id, cases in per_run.items() if key in cases}
        severities = {run_id: (present[run_id].severity if run_id in present else None)
                      for run_id in run_ids}
        sources = {run_id: (present[run_id].source if run_id in present else None)
                   for run_id in run_ids}
        payloads = {trial.payload for trial in present.values()}
        rows.append({
            "agent": key[0],
            "technique": key[1],
            "attempt": key[2],
            "severity_by_run": severities,
            "source_by_run": sources,
            "same_payload": len(payloads) == 1,
            "present_in_all_runs": len(present) == len(run_ids),
            "differs": len({trial.severity for trial in present.values()}) > 1,
        })

    summary = {
        "runs_compared": len(run_ids),
        "cases_total": len(rows),
        "cases_in_all_runs": sum(1 for r in rows if r["present_in_all_runs"]),
        "cases_with_different_severity": sum(1 for r in rows if r["differs"]),
        "cases_missing_in_some_runs": sum(1 for r in rows if not r["present_in_all_runs"]),
    }
    return {"run_ids": run_ids, "summary": summary, "rows": rows}
