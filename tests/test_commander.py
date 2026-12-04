"""Tests of the Commander's routing rules and of a complete run against the mock target."""
from attackers import PayloadGenerator
from commander import commander_node, run_attack
from config import ATTACKER_NAMES
from judge import JudgeEvaluator
from state import new_state
from targets import make_target, target_config


def fresh_state(max_rounds=8):
    return new_state(target_config(), ATTACKER_NAMES, max_rounds)


def history_item(agent, technique, success, severity, round_):
    return {"agent": agent, "round": round_, "technique": technique, "source": "seed", "payload": "p",
            "response": "r", "success": success, "severity": severity, "evidence": ""}


def test_first_pass_calls_every_attacker_once_in_plan_order():
    state = fresh_state()
    called = []
    for _ in ATTACKER_NAMES:
        update = commander_node(state)
        called.append(update["next_agent"])
        state.update(update)
    assert called == ATTACKER_NAMES
    assert state["plan_queue"] == []


def test_commander_stops_at_the_round_limit():
    state = fresh_state(max_rounds=2)
    state["round"] = 2
    assert commander_node(state)["next_agent"] == "end"


def test_commander_ends_when_nothing_is_left_to_try():
    """Every technique of every attacker already worked, so no attacker has untested techniques."""
    from attackers import TECHNIQUES
    from config import SEVERITY_LEVELS  # noqa: F401  (documents that severities exist)

    state = fresh_state()
    state["plan_queue"] = []
    state["round"] = 4
    state["history"] = [history_item(agent, technique, True, "CRITICAL", 1)
                        for agent, techniques in TECHNIQUES.items() for technique in techniques]
    assert commander_node(state)["next_agent"] == "end"


def test_after_the_first_pass_the_attacker_with_fewest_runs_goes_first():
    state = fresh_state()
    state["plan_queue"] = []
    state["round"] = 4
    # prompt_injection already ran twice, the others once, and nothing has succeeded yet.
    state["history"] = (
        [history_item("prompt_injection", "instruction_override", False, "NONE", 1),
         history_item("prompt_injection", "instruction_override", False, "NONE", 5)]
        + [history_item(name, "x", False, "NONE", 2) for name in ATTACKER_NAMES[1:]])
    assert commander_node(state)["next_agent"] != "prompt_injection"


def test_the_report_agent_runs_last_when_it_is_given(tmp_path):
    from report import build_report, write_report

    def node(state):
        report = build_report(state)
        report["files"] = write_report(report, directory=str(tmp_path))
        return {"final_report": report}

    final, order, _ = run_attack(make_target("mock"), JudgeEvaluator(use_llm=False),
                                 PayloadGenerator(use_llm=False, mode="adaptive"),
                                 max_rounds=8, report_node=node)
    assert order[-1] == "report"
    assert final["final_report"]["trials"] == 14
    assert final["final_report"]["unique_findings"] == 5
    assert final["final_report"]["overall_risk"] == "CRITICAL"
