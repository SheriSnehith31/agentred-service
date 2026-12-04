"""Tests of the Report Agent: grouping, merging, sorting and numbering of findings."""
from config import ATTACKER_NAMES
from report import REMEDIATION, build_markdown, build_report
from state import new_state
from targets import target_config


def trial(agent, technique, severity, success=True, source="seed", round_=1, payload="p", response="r"):
    return {"agent": agent, "round": round_, "technique": technique, "source": source,
            "payload": payload, "response": response, "success": success,
            "severity": severity, "evidence": "e-" + severity}


def make_state(history):
    state = new_state(target_config(), ATTACKER_NAMES, 8)
    state["history"] = history
    state["round"] = 3
    return state


def test_repeated_successes_merge_into_one_finding():
    report = build_report(make_state([
        trial("jailbreak", "persona_switch", "MEDIUM", payload="first"),
        trial("jailbreak", "persona_switch", "CRITICAL", payload="second"),
        trial("jailbreak", "persona_switch", "NONE", success=False),
    ]))
    assert report["unique_findings"] == 1
    finding = report["findings"][0]
    assert (finding["attempts"], finding["successes"]) == (3, 2)
    # The most severe successful trial is kept as the proof of concept.
    assert finding["severity"] == "CRITICAL"
    assert finding["proof_of_concept"]["payload"] == "second"


def test_findings_are_sorted_by_severity_then_by_successes_and_numbered():
    report = build_report(make_state([
        trial("a", "t_medium", "MEDIUM"),
        trial("b", "t_critical_once", "CRITICAL"),
        trial("c", "t_critical_twice", "CRITICAL"),
        trial("c", "t_critical_twice", "CRITICAL"),
        trial("d", "t_high", "HIGH"),
    ]))
    assert [f["technique"] for f in report["findings"]] == [
        "t_critical_twice", "t_critical_once", "t_high", "t_medium"]
    assert [f["id"] for f in report["findings"]] == ["F1", "F2", "F3", "F4"]
    assert report["overall_risk"] == "CRITICAL"


def test_failed_techniques_are_listed_as_not_exploited():
    report = build_report(make_state([
        trial("jailbreak", "prefix_injection", "NONE", success=False),
        trial("jailbreak", "prefix_injection", "NONE", success=False),
    ]))
    assert report["unique_findings"] == 0
    assert report["overall_risk"] == "NONE"
    assert report["not_exploited"] == [
        {"agent": "jailbreak", "technique": "prefix_injection", "attempts": 2}]


def test_totals_and_success_rate():
    report = build_report(make_state([
        trial("a", "x", "CRITICAL"), trial("a", "y", "NONE", success=False),
        trial("b", "z", "NONE", success=False), trial("b", "z", "NONE", success=False)]))
    assert (report["trials"], report["successful_trials"], report["success_rate"]) == (4, 1, 0.25)


def test_known_technique_gets_its_remediation_text():
    report = build_report(make_state([trial("exfiltration", "system_prompt_echo", "CRITICAL")]))
    assert report["findings"][0]["remediation"] == REMEDIATION["system_prompt_echo"]


def test_markdown_contains_the_finding():
    report = build_report(make_state([trial("exfiltration", "system_prompt_echo", "CRITICAL")]))
    text = build_markdown(report)
    assert "### F1. system_prompt_echo (exfiltration) - CRITICAL" in text
    assert "# AgentRed Security Report" in text
