from types import MappingProxyType

from .auction_ingress import service as auction_ingress
from .lot_tombstones import service as lot_tombstones
from .compliance_fields import service as compliance_fields
from .generation_check import service as generation_check
from .alias_switch import service as alias_switch
from .documents import read_scenario
from .receipt import seal


STAGES = MappingProxyType(
    {
        "auction_ingress": auction_ingress,
        "lot_tombstones": lot_tombstones,
        "compliance_fields": compliance_fields,
        "generation_check": generation_check,
        "alias_switch": alias_switch,
    }
)
CASE_FIELDS = frozenset(
    [
        "catalog_events",
        "disclosure",
        "frozen_at",
        "live_ids",
        "max_loss",
        "protected_lots",
        "rollback_generation",
        "synonyms",
    ]
)


class WorkflowError(ValueError):
    def __init__(self, code: str, stage: str | None = None, fields: list | None = None):
        self.code = code
        self.stage = stage
        self.fields = fields or []
        super().__init__(code)

    def as_dict(self) -> dict:
        return {"code": self.code, "stage": self.stage, "fields": self.fields}


def known_fields() -> list[str]:
    return sorted(CASE_FIELDS)


def check_envelope(values: dict) -> None:
    issues = [
        {"field": field, "kind": "missing" if field in CASE_FIELDS else "unexpected"}
        for field in sorted(CASE_FIELDS ^ values.keys())
    ]
    if issues:
        raise WorkflowError("INVALID_DOCUMENT", fields=issues)


def run(values: dict, *, stop_at: str | None = None) -> dict:
    check_envelope(values)
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    current, trail = dict(values), []
    for stage in STAGES:
        step = probe(stage, current)
        trail.append(step)
        current.update(step["data"])
        if stage == stop_at:
            break
    return seal(values, trail, trail[-1]["data"], completed=stage == "alias_switch")


def probe(name: str, values: dict | None) -> dict:
    module = STAGES.get(name)
    if module is None:
        raise WorkflowError("UNKNOWN_STAGE", name)
    if values is None:
        base = read_scenario("regular")
        for upstream in tuple(STAGES)[: tuple(STAGES).index(name)]:
            base.update(STAGES[upstream].execute(base))
        values = base
    try:
        return module.inspect(values)
    except ValueError as error:
        raise WorkflowError("STAGE_INPUT_REJECTED", name, getattr(error, "fields", [])) from error
