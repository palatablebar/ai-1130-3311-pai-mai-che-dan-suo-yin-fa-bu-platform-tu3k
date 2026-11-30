from hashlib import sha256
from hmac import compare_digest
import json

FORMAT = "rebuild_console/v1"


def digest(value) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return sha256(encoded.encode()).hexdigest()


def seal(inputs, stages, result, *, completed):
    record = dict(
        format=FORMAT,
        source_sha256=digest(inputs),
        stages=stages,
        stage_count=len(stages),
        completed=completed,
        result=result,
    )
    return dict(record, receipt_sha256=digest(record))


def verify(receipt, inputs=None):
    record = receipt.copy()
    claim = record.pop("receipt_sha256", "")
    matches = compare_digest(digest(record), claim)
    evidence = record.get("stages", [])
    if not evidence:
        raise ValueError("收据缺少阶段凭据")
    damaged = [
        stage["stage"] for stage in evidence if digest(stage["data"]) != stage["output_sha256"]
    ]
    source_ok = inputs is None or digest(inputs) == record.get("source_sha256")
    format_ok = (record.get("format"), record.get("stage_count"), record.get("result")) == (
        FORMAT,
        len(evidence),
        evidence[-1]["data"],
    )
    return dict(
        valid=matches and not damaged and source_ok and format_ok,
        receipt_match=matches,
        source_checked=inputs is not None,
        source_match=source_ok,
        damaged_stages=damaged,
    )
