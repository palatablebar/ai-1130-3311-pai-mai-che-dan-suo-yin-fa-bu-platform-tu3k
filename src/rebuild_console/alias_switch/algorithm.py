from .contracts import AliasSwitch
from hashlib import sha256
import json


def calculate(request: AliasSwitch) -> dict:
    lot_postings = request.lot_postings
    index_diff = request.index_diff
    rollback_generation = request.rollback_generation
    disputed_lots = request.disputed_lots
    deferred_lots = request.deferred_lots
    tombstones = request.tombstones
    reasons = list(index_diff["violations"])
    if disputed_lots:
        reasons.append("UNRESOLVED_LOT_EDITION")
    if not rollback_generation.strip():
        reasons.append("ROLLBACK_NOT_READY")
    content = json.dumps(
        lot_postings, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    fingerprint = sha256(content).hexdigest()
    events = [{"lot": entry, "event": "撤拍生效"} for entry in tombstones]
    events.extend({"lot": entry, "event": "待水位"} for entry in deferred_lots)
    outcome = {
        "decision": "HOLD_INDEX_ALIAS" if reasons else "SWITCH_INDEX_ALIAS",
        "new_generation": None if reasons else fingerprint[:12],
        "rollback": rollback_generation,
        "fingerprint": fingerprint,
        "comparison": index_diff,
        "events": events,
        "reasons": reasons,
    }
    outcome["handoff"] = handoff(request, outcome)
    return outcome


def review(request: AliasSwitch, output: dict) -> dict:
    if not (bool(output["new_generation"]) != bool(output["reasons"])):
        raise ValueError("alias_switch" + " 结果无法与业务输入对账")
    result = {
        "withdrawal_log_count": len(output["events"]),
        "can_roll_back": bool(output["rollback"]),
        "promotable_candidate": output["new_generation"] is not None,
    }
    return result


def handoff(request: AliasSwitch, outcome: dict) -> dict:
    """发布交班时拆分索引切换与回退说明，明确不会重新上架的撤拍拍品。"""
    withdrawn = sorted({row["lot"] for row in outcome["events"] if row["event"] == "撤拍生效"})
    if not outcome["new_generation"]:
        return {
            "change_set": None,
            "retired_lots": withdrawn,
            "keep_alias": outcome["rollback"] or None,
            "traffic_action": "保持当前拍卖索引",
        }
    return {
        "change_set": {
            "alias": "auction-catalog",
            "target": outcome["new_generation"],
            "expected_sha": outcome["fingerprint"],
            "rollback_to": outcome["rollback"],
        },
        "candidate_terms": len(request.lot_postings),
        "new_lots_to_probe": outcome["comparison"].get("added", []),
        "retired_lots": withdrawn,
        "traffic_action": "切换时保留撤拍标记",
    }
