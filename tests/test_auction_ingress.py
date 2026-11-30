from copy import deepcopy

import pytest
from rebuild_console.auction_ingress.service import execute, inspect, schema
from rebuild_console.auction_ingress.contracts import StageInputError


from conftest import value_at


BASE_INPUT = {
    "catalog_events": [
        {
            "lot": "B-17",
            "edition": 1,
            "received": 1,
            "valid": 1,
            "state": "live",
            "name": "银器 茶壶",
            "scope": "public",
        },
        {
            "lot": "B-17",
            "edition": 2,
            "received": 5,
            "valid": 4,
            "state": "withdrawn",
            "name": "",
            "scope": "public",
        },
        {
            "lot": "B-20",
            "edition": 1,
            "received": 1,
            "valid": 1,
            "state": "live",
            "name": "青瓷 细瓶",
            "scope": "public",
        },
        {
            "lot": "B-21",
            "edition": 1,
            "received": 7,
            "valid": 7,
            "state": "live",
            "name": "木雕 立像",
            "scope": "public",
        },
        {
            "lot": "B-22",
            "edition": 1,
            "received": 8,
            "valid": 8,
            "state": "live",
            "name": "银器 账目",
            "scope": "house",
        },
    ],
    "frozen_at": 9,
}


@pytest.fixture
def inputs():
    return deepcopy(BASE_INPUT)


def test_auction_ingress_reference(inputs):
    payload = execute(inputs)
    assert value_at(payload, "visible_lot_events.1.state") == "withdrawn"
    assert value_at(payload, "deferred_lots") == []


def test_delayed_withdrawal_is_excluded_from_old_generation(inputs):
    amendment = {"frozen_at": 4}
    inputs.update(amendment)
    payload = execute(inputs)
    assert value_at(payload, "deferred_lots") == ["B-17", "B-21", "B-22"]


def test_receipt_covers_only_relevant_fields(inputs):
    first = inspect(inputs)
    unrelated = {**inputs, "unused_field_from_other_stage": [8, 3, 1]}
    second = inspect(unrelated)
    assert first == second
    assert first["data"] == execute(inputs)
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64
    assert first["stage"] == "auction_ingress"


def test_schema_identifies_missing_inputs(inputs):
    del inputs["catalog_events"]
    with pytest.raises(StageInputError) as problem:
        inspect(inputs)
    assert problem.value.fields[0]["field"] == "catalog_events"
    assert "catalog_events" in schema()["required"]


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
