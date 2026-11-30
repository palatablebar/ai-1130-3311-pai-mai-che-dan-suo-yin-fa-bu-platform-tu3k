from copy import deepcopy

import pytest
from rebuild_console.lot_tombstones.service import execute, inspect, schema
from rebuild_console.lot_tombstones.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "visible_lot_events": [
        {
            "edition": 1,
            "lot": "B-17",
            "name": "银器 茶壶",
            "received": 1,
            "scope": "public",
            "state": "live",
            "valid": 1,
        },
        {
            "edition": 2,
            "lot": "B-17",
            "name": "",
            "received": 5,
            "scope": "public",
            "state": "withdrawn",
            "valid": 4,
        },
        {
            "edition": 1,
            "lot": "B-20",
            "name": "青瓷 细瓶",
            "received": 1,
            "scope": "public",
            "state": "live",
            "valid": 1,
        },
        {
            "edition": 1,
            "lot": "B-21",
            "name": "木雕 立像",
            "received": 7,
            "scope": "public",
            "state": "live",
            "valid": 7,
        },
        {
            "edition": 1,
            "lot": "B-22",
            "name": "银器 账目",
            "received": 8,
            "scope": "house",
            "state": "live",
            "valid": 8,
        },
    ]
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_lot_tombstones_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "tombstones") == ["B-17"]
    assert value_at(payload, "saleable_lots.0.lot") == "B-20"


def test_same_edition_cannot_publish_and_withdraw_at_the_same_time(inputs):
    amendment = {
        "visible_lot_events": [
            {"lot": "X", "edition": 1, "state": "live", "name": "盘", "scope": "public"},
            {"lot": "X", "edition": 1, "state": "withdrawn", "name": "", "scope": "public"},
        ]
    }
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "disputed_lots") == ["X"]
    assert value_at(payload, "saleable_lots") == []


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "lot_tombstones"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["visible_lot_events"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "visible_lot_events"
    assert "visible_lot_events" in schema()["required"]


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
