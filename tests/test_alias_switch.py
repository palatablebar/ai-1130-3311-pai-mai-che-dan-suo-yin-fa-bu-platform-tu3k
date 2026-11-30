from copy import deepcopy

import pytest
from rebuild_console.alias_switch.service import execute, inspect, schema
from rebuild_console.alias_switch.contracts import StageInputError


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
    "index_diff": {"missing": [], "added": ["B-21"], "loss": 0.0, "violations": []},
    "rollback_generation": "lots-g94",
    "disputed_lots": [],
    "deferred_lots": [],
    "tombstones": ["B-17"],
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_alias_switch_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "decision") == "SWITCH_INDEX_ALIAS"
    assert value_at(payload, "events.0.lot") == "B-17"
    assert value_at(payload, "rollback") == "lots-g94"


def test_alias_switch_requires_a_current_rollback_target(inputs):
    amendment = {"rollback_generation": ""}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"
    assert value_at(payload, "reasons") == ["ROLLBACK_NOT_READY"]


def test_protected_lot_stop_cannot_be_waived_by_lower_global_loss(inputs):
    amendment = {"index_diff": {"violations": ["PROTECTED_LOT_LOST"], "loss": 0}}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "decision") == "HOLD_INDEX_ALIAS"
    assert value_at(payload, "new_generation") == None


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "alias_switch"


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
