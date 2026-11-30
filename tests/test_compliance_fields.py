from copy import deepcopy

import pytest
from rebuild_console.compliance_fields.service import execute, inspect, schema
from rebuild_console.compliance_fields.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "saleable_lots": [
        {"lot": "B-20", "edition": 1, "state": "live", "name": "青瓷 细瓶", "scope": "public"},
        {"lot": "B-21", "edition": 1, "state": "live", "name": "木雕 立像", "scope": "public"},
        {"lot": "B-22", "edition": 1, "state": "live", "name": "银器 账目", "scope": "house"},
    ],
    "disclosure": ["public"],
    "synonyms": {"细瓶": ["长颈瓶"], "立像": ["造像"]},
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_compliance_fields_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "lot_postings.长颈瓶") == ["B-20"]
    assert value_at(payload, "private_lot_count") == 1


def test_hidden_lots_are_never_in_any_posting(inputs):
    amendment = {"disclosure": []}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "lot_postings") == {}
    assert value_at(payload, "public_lots") == []


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "compliance_fields"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["saleable_lots"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "saleable_lots"
    assert "saleable_lots" in schema()["required"]


def test_stage_observations_are_present_and_stable(inputs):
    stage_record = inspect(inputs)
    assert stage_record["observations"]
    assert stage_record["observations"] == inspect(inputs)["observations"]


def test_stage_never_mutates_the_request(inputs):
    pristine = deepcopy(inputs)
    first = execute(inputs)
    second = execute(inputs)
    assert inputs == pristine
    assert first == second
    assert first is not second
