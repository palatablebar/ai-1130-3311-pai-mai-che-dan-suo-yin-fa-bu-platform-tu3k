from copy import deepcopy

import pytest
from rebuild_console.generation_check.service import execute, inspect, schema
from rebuild_console.generation_check.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "lot_postings": {
        "木雕": ["B-21"],
        "立像": ["B-21"],
        "细瓶": ["B-20"],
        "造像": ["B-21"],
        "长颈瓶": ["B-20"],
        "青瓷": ["B-20"],
    },
    "public_lots": ["B-20", "B-21"],
    "live_ids": ["B-17", "B-20"],
    "tombstones": ["B-17"],
    "max_loss": 0.5,
    "protected_lots": ["B-20"],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_generation_check_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "index_diff.added") == ["B-21"]
    assert value_at(payload, "index_diff.loss") == 0.0


def test_no_eligible_previous_lots_does_not_divide_by_zero(inputs):
    amendment = {"live_ids": ["B-17"]}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "index_diff.loss") == 0
    assert value_at(payload, "index_diff.missing") == []


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "generation_check"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["lot_postings"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "lot_postings"
    assert "lot_postings" in schema()["required"]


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
