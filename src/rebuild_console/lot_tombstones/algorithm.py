from .contracts import LotTombstones
from collections import defaultdict


def calculate(request: LotTombstones) -> dict:
    visible_lot_events = request.visible_lot_events
    versions = defaultdict(dict)
    conflicts = set()
    for entry in visible_lot_events:
        row = {key: entry[key] for key in ("lot", "edition", "state", "name", "scope")}
        earlier = versions[row["lot"]].setdefault(row["edition"], row)
        if earlier != row:
            conflicts.add((row["lot"], row["edition"]))
    retired, valid, disputed = [], [], []
    for identity, history in sorted(versions.items()):
        newest = max(history)
        current = history[newest]
        if (identity, newest) in conflicts:
            disputed.append(identity)
        elif current["state"] == "withdrawn":
            retired.append(identity)
        else:
            valid.append(current)
    return {"saleable_lots": valid, "tombstones": retired, "disputed_lots": disputed}


def review(request: LotTombstones, output: dict) -> dict:
    if not (
        len({row["lot"] for row in request.visible_lot_events})
        == len(output["saleable_lots"]) + len(output["tombstones"]) + len(output["disputed_lots"])
    ):
        raise ValueError("lot_tombstones" + " 结果无法与业务输入对账")
    result = {
        "saleable_lot_count": len(output["saleable_lots"]),
        "retired_lot_count": len(output["tombstones"]),
        "edition_collision_count": len(output["disputed_lots"]),
    }
    return result
