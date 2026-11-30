import pytest

from rebuild_console.workflow import STAGES

from conftest import value_at


def test_service_routes_expose_every_business_contract(client):
    document = client.get("/openapi.json")
    assert document.status_code == 200
    paths = document.json()["paths"]
    assert "/api/run" in paths
    for stage in STAGES:
        assert f"/api/{stage}/inspect" in paths
        response = client.get(f"/api/{stage}/schema")
        assert response.status_code == 200
        schema = response.json()
        assert schema["stage"] == stage
        assert schema["required"]
        assert set(schema["required"]) == schema["fields"].keys()


@pytest.mark.parametrize("stage", STAGES)
def test_stage_endpoint_agrees_with_the_full_run(client, case, stage):
    inspection = client.post(f"/api/{stage}/inspect", json={})
    assert inspection.status_code == 200
    full_response = client.post("/api/run", json=case)
    assert full_response.status_code == 200
    expected = next(entry for entry in full_response.json()["stages"] if entry["stage"] == stage)
    assert inspection.json() == expected


def test_regular_case_yields_the_expected_business_decision(client):
    case_response = client.get("/api/scenarios/regular")
    assert case_response.status_code == 200
    response = client.post("/api/run", json=case_response.json()["values"])
    assert response.status_code == 200
    result = response.json()
    assert result["completed"] is True
    assert result["stage_count"] == 5
    for field, expected in {
        "decision": "SWITCH_INDEX_ALIAS",
        "events.0.lot": "B-17",
        "rollback": "lots-g94",
    }.items():
        assert value_at(result["result"], field) == expected


def test_exception_example_is_a_valid_document_with_a_distinct_decision(
    client, exception_case, case
):
    baseline = client.post("/api/run", json=case).json()["result"]
    response = client.post("/api/run", json=exception_case)
    assert response.status_code == 200
    reply = response.json()
    assert reply["completed"] is True
    assert reply["result"]["decision"] != baseline["decision"]


def test_an_incomplete_case_returns_machine_readable_field_error(client, case):
    first = "catalog_events"
    del case[first]
    response = client.post("/api/run", json=case)
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "INVALID_DOCUMENT",
        "stage": None,
        "fields": [{"field": first, "kind": "missing"}],
    }


def test_stage_payload_failures_identify_the_module(client):
    name = "auction_ingress"
    response = client.post(f"/api/{name}/inspect", json={"values": {}})
    assert response.status_code == 422
    problem = response.json()["detail"]
    assert problem["stage"] == name
    assert problem["code"] == "STAGE_INPUT_REJECTED"
    assert problem["fields"]


def test_caller_can_request_a_prefix_and_validate_its_receipt(client, case):
    run = client.post("/api/run", json=case, params={"stop_at": "auction_ingress"}).json()
    assert run["completed"] is False
    assert run["stage_count"] == 1
    confirm = client.post("/api/verify", json={"receipt": run, "source": case})
    assert confirm.status_code == 200
    assert confirm.json()["valid"] is True
    assert confirm.json()["source_checked"] is True


def test_unknown_stage_does_not_start_processing(client, case):
    response = client.post("/api/run", json=case, params={"stop_at": "obsolete"})
    assert response.status_code == 404
    assert response.json()["detail"]["stage"] == "obsolete"


def test_operational_handoff_matches_the_validated_receipt(client, case):
    response = client.post("/api/run", json=case)
    assert response.status_code == 200
    recorded = response.json()
    result = recorded["result"]
    expected = value_at(result["handoff"], "change_set.rollback_to")
    assert expected == "lots-g94"
    assert recorded["stages"][-1]["data"]["handoff"] == result["handoff"]
    receipt = {"receipt": recorded, "source": case}
    assert client.post("/api/verify", json=receipt).json()["valid"] is True


def test_exception_handoff_is_safe_for_the_downstream_operator(client, exception_case):
    response = client.post("/api/run", json=exception_case)
    assert response.status_code == 200
    recorded = response.json()
    handler = recorded["result"]["handoff"]
    assert value_at(handler, "change_set") == None
    manifest = client.get("/api/demo/exception").json()
    assert manifest["result"]["handoff"] == handler
    assert manifest["receipt_sha256"] == recorded["receipt_sha256"]


def test_field_catalog_reports_independent_stage_inputs(client):
    for name in STAGES:
        schema = client.get(f"/api/{name}/schema").json()
        example = client.post(f"/api/{name}/inspect", json={}).json()
        assert set(example["inputs"]) == set(schema["required"])
        assert example["observations"]
        assert not set(example["outputs"]).intersection({"stages", "receipt_sha256"})


from copy import deepcopy

import pytest

from rebuild_console.receipt import digest, verify
from rebuild_console.workflow import STAGES, WorkflowError, known_fields, probe, run


def test_decision_is_deterministic_under_key_reordering(case):
    permuted = dict(reversed(list(case.items())))
    initial = deepcopy(case)
    first = run(case)
    second = run(permuted)
    assert case == initial
    assert first["receipt_sha256"] == second["receipt_sha256"]
    assert first["source_sha256"] == digest(initial)
    assert first["result"] == second["result"]
    assert list(STAGES) == [record["stage"] for record in first["stages"]]


def test_mutated_stage_result_is_identified_when_rechecking(case):
    sealed = run(case)
    sealed["stages"][0]["data"]["forged_fact"] = True
    explanation = verify(sealed, case)
    assert explanation["valid"] is False
    assert explanation["receipt_match"] is False
    assert explanation["source_match"] is True
    assert explanation["damaged_stages"] == ["auction_ingress"]


def test_verification_distinguishes_source_amendment_from_receipt_damage(case):
    sealed = run(case)
    replacement = {**case, "new_fact": "recorded elsewhere"}
    status = verify(sealed, replacement)
    assert status["valid"] is False
    assert status["receipt_match"] is True
    assert status["source_checked"] is True
    assert status["source_match"] is False
    assert status["damaged_stages"] == []


def test_undeclared_fields_cannot_replace_a_stage_result(case):
    accidental = {**case, "decision": "signed-off"}
    with pytest.raises(WorkflowError) as problem:
        run(accidental)
    assert problem.value.code == "INVALID_DOCUMENT"
    assert problem.value.fields == [{"field": "decision", "kind": "unexpected"}]
    assert sorted(case) == known_fields()


def test_workflow_stage_output_matches_independent_probe(case):
    stage = "alias_switch"
    result = run(case)
    derived = probe(stage, None)
    assert derived["data"] == result["result"]
    assert derived["output_sha256"] == result["stages"][-1]["output_sha256"]
    assert result["completed"] is True


import io
import json

from rebuild_console.cli import main
from rebuild_console.workflow import run


def test_decision_subcommand_reads_stdin_and_uses_the_same_business_pipeline(
    case, monkeypatch, capsys
):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(case)))
    status = main(["switch-lot-index", "--input", "-"])
    captured = capsys.readouterr()
    assert status == 0
    assert captured.err == ""
    assert json.loads(captured.out) == run(case)


def test_replay_emits_summary_without_losing_the_decision(capsys, exception_case):
    status = main(["switch-lot-index", "--case", "exception", "--summary"])
    output = json.loads(capsys.readouterr().out)
    expected = run(exception_case)
    assert status == 0
    assert set(output) == {"completed", "result", "receipt_sha256"}
    assert output["result"] == expected["result"]
    assert output["receipt_sha256"] == expected["receipt_sha256"]


def test_verification_detects_a_modified_receipt(case, tmp_path, capsys):
    receipt = run(case)
    receipt["receipt_sha256"] = "0" * 64
    receipt_path = tmp_path / "decision.json"
    receipt_path.write_text(json.dumps(receipt))
    code = main(["verify", str(receipt_path)])
    assert code == 1
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["receipt_match"] is False
    assert inspected["source_checked"] is False


def test_malformed_file_is_reported_as_structured_error(tmp_path, capsys):
    source = tmp_path / "bad.json"
    source.write_text('{"entry":')
    status = main(["switch-lot-index", "--input", str(source)])
    streams = capsys.readouterr()
    assert status == 2
    assert streams.out == ""
    assert json.loads(streams.err)["error"] == "无法读取 JSON 单据"


def test_inspect_subcommand_lists_independent_stage_outputs(capsys):
    status = main(["inspect", "auction_ingress"])
    artifact = json.loads(capsys.readouterr().out)
    assert status == 0
    assert artifact["stage"] == "auction_ingress"
    assert artifact["inputs"]
    assert artifact["outputs"] == sorted(artifact["data"])


import io

import pytest

from rebuild_console.documents import (
    DocumentError,
    MAX_DOCUMENT_CHARS,
    read_file,
    read_scenario,
    read_stream,
)


def test_duplicate_nested_fields_are_rejected_before_ingestion():
    with pytest.raises(DocumentError, match="重复字段"):
        read_stream(io.StringIO('{"outer": {"id": 1, "id": 2}}'))


@pytest.mark.parametrize("postfix", ["NaN", "Infinity", "-Infinity"])
def test_json_non_finite_values_are_rejected(postfix):
    with pytest.raises(DocumentError, match="无效数值"):
        read_stream(io.StringIO('{"value":' + postfix + "}"))


def test_array_cannot_stand_in_for_a_business_document():
    with pytest.raises(DocumentError, match="根节点"):
        read_stream(io.StringIO('[{"one": 1}]'))


def test_payload_limit_is_checked_before_json_parsing():
    binary_body = " " * (MAX_DOCUMENT_CHARS + 1)
    with pytest.raises(DocumentError, match="超过允许大小"):
        read_stream(io.StringIO(binary_body))


def test_file_loader_accepts_utf8_bom_from_export_tools(tmp_path):
    path = tmp_path / "utf8.json"
    path.write_text('{"柜台": "临时受理"}', encoding="utf-8-sig")
    assert read_file(path) == {"柜台": "临时受理"}


def test_demo_scenario_names_are_finite_and_cannot_escape_data_directory():
    with pytest.raises(DocumentError, match="找不到业务单据"):
        read_scenario("../../outside")
