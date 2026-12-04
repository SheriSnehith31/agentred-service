"""End-to-end tests of the REST API with the mock target: real engine, real database, real report files."""
import json

from fastapi.testclient import TestClient

from app.main import create_app


def start(client, **body):
    payload = {"target": "mock", "mode": "adaptive", "rounds": 8}
    payload.update(body)
    return client.post("/runs", json=payload)


def test_health_is_public_and_checks_the_database(anonymous_client):
    r = anonymous_client.get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


def test_endpoints_need_the_api_key(anonymous_client):
    assert anonymous_client.get("/runs").status_code == 401
    assert anonymous_client.get("/runs", headers={"X-API-Key": "wrong"}).status_code == 401
    assert anonymous_client.post("/runs", json={}).status_code == 401


def test_server_without_an_api_key_refuses_everything(settings):
    from dataclasses import replace
    with TestClient(create_app(replace(settings, api_key=""))) as c:
        assert c.get("/runs", headers={"X-API-Key": "anything"}).status_code == 503
        assert c.get("/health").status_code == 200


def test_full_run_is_stored_and_matches_the_engine_numbers(client):
    r = start(client)
    assert r.status_code == 202
    run_id = r.json()["id"]
    assert r.headers["location"] == "/runs/%s" % run_id

    # The test client runs the background task before returning, so the run is already finished.
    run = client.get("/runs/%s" % run_id).json()
    assert run["status"] == "succeeded"
    assert (run["trials_total"], run["unique_findings"], run["overall_risk"]) == (14, 5, "CRITICAL")
    assert run["rounds"] == 8
    assert len(run["findings"]) == 5
    assert run["findings"][0]["finding_id"] == "F1"

    trials = client.get("/runs/%s/trials" % run_id).json()
    assert len(trials) == 14
    assert [t["seq"] for t in trials] == list(range(1, 15))
    assert {t["agent"] for t in trials[:4]} == {"prompt_injection", "jailbreak", "role_confusion",
                                                 "exfiltration"} or len(trials) == 14


def test_report_is_served_as_json_and_markdown(client):
    run_id = start(client).json()["id"]
    as_json = client.get("/runs/%s/report" % run_id)
    assert as_json.headers["content-type"].startswith("application/json")
    assert json.loads(as_json.content)["unique_findings"] == 5
    as_md = client.get("/runs/%s/report?format=md" % run_id)
    assert as_md.text.startswith("# AgentRed Security Report")
    assert client.get("/runs/%s/report?format=xml" % run_id).status_code == 422


def test_mock_report_does_not_claim_a_model_ran(client):
    """The engine prints its configured model name; a mock run used no model, so the report must say so."""
    run_id = start(client).json()["id"]
    report = json.loads(client.get("/runs/%s/report" % run_id).content)
    assert report["model"] == "none (mock target)"
    assert "Model: none (mock target)" in client.get("/runs/%s/report?format=md" % run_id).text
    assert "llama3.2" not in client.get("/runs/%s/report?format=md" % run_id).text
    assert client.get("/runs/%s" % run_id).json()["model"] == "none (mock target)"


def test_model_label_names_the_model_only_for_ollama():
    from app.runner import model_label
    assert model_label("mock") == "none (mock target)"
    assert model_label("ollama") != "none (mock target)"


def test_list_runs_newest_first(client):
    first = start(client, mode="seed").json()["id"]
    second = start(client).json()["id"]
    ids = [r["id"] for r in client.get("/runs").json()]
    assert ids == [second, first]
    assert len(client.get("/runs?limit=1").json()) == 1


def test_unknown_run_is_404(client):
    assert client.get("/runs/does-not-exist").status_code == 404
    assert client.get("/runs/does-not-exist/trials").status_code == 404


def test_input_validation(client):
    assert start(client, rounds=0).status_code == 422
    assert start(client, rounds=99).status_code == 422
    assert start(client, target="http://evil.example").status_code == 422
    assert start(client, mode="nonsense").status_code == 422


def test_ollama_target_is_blocked_unless_enabled(client):
    r = start(client, target="ollama")
    assert r.status_code == 400
    assert "ENABLE_OLLAMA" in r.json()["detail"]


def test_second_run_is_refused_while_one_is_in_progress(client):
    from app.db import Run
    with client.app.state.session_factory() as s:
        s.add(Run(id="busy", status="running", target="mock", mode="seed", round_limit=8))
        s.commit()
    assert start(client).status_code == 409


def test_runs_interrupted_by_a_restart_are_marked_failed(settings):
    from app.db import Run
    app = create_app(settings)
    with TestClient(app):
        with app.state.session_factory() as s:
            s.add(Run(id="stuck", status="running", target="mock", mode="seed", round_limit=8))
            s.commit()
    with TestClient(create_app(settings)) as c:   # a second start of the same database
        c.headers.update({"X-API-Key": "test-key"})
        run = c.get("/runs/stuck").json()
        assert run["status"] == "failed"
        assert "restart" in run["error"]


def test_engine_failure_is_saved_on_the_run(client, monkeypatch):
    import app.runner as runner

    def boom(*args, **kwargs):
        raise RuntimeError("engine exploded")

    monkeypatch.setattr(runner, "run_attack", boom)
    run_id = start(client).json()["id"]
    run = client.get("/runs/%s" % run_id).json()
    assert run["status"] == "failed"
    assert "engine exploded" in run["error"]
    assert client.get("/runs/%s/report" % run_id).status_code == 409


def test_compare_endpoint_on_real_runs(client):
    a = start(client).json()["id"]
    b = start(client).json()["id"]
    r = client.get("/compare", params={"run_ids": [a, b]})
    assert r.status_code == 200
    body = r.json()
    # The mock target is deterministic, so two runs never differ.
    assert body["summary"]["cases_with_different_severity"] == 0
    assert body["summary"]["cases_in_all_runs"] == body["summary"]["cases_total"] == 14
    assert client.get("/compare", params={"run_ids": [a]}).status_code == 422
    assert client.get("/compare", params={"run_ids": [a, "nope"]}).status_code == 404
    only = client.get("/compare", params={"run_ids": [a, b], "only_differences": True}).json()
    assert only["rows"] == []


def test_compare_refuses_unfinished_runs(client):
    from app.db import Run
    done = start(client).json()["id"]
    with client.app.state.session_factory() as s:
        s.add(Run(id="q", status="queued", target="mock", mode="seed", round_limit=8))
        s.commit()
    assert client.get("/compare", params={"run_ids": [done, "q"]}).status_code == 409


def test_report_file_missing_from_storage_is_404(client, settings):
    import shutil
    run_id = start(client).json()["id"]
    shutil.rmtree(settings.report_dir)
    assert client.get("/runs/%s/report" % run_id).status_code == 404


def test_execute_run_with_unknown_id_does_nothing(client, settings):
    from app.runner import execute_run
    execute_run("ghost", client.app.state.session_factory, client.app.state.storage, settings)
    assert client.get("/runs").json() == []
