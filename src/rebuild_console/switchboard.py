"""索引切换单的在线执行与回退。

工作台签发的切换单（`alias_switch` 的 `handoff.change_set`）在这里落到在线
检索：执行切换、应用晚到的撤拍、复核受保护拍品的公告更正，切换失败时回退
旧代际。撤拍屏蔽标记跨代际保留，已撤拍品不会因回退重新上架。
"""

import os
from pathlib import Path

from . import documents
from .compliance_fields.algorithm import index_terms
from .receipt import digest

SERVING = "SERVING"
SWITCHED = "SWITCHED"
ROLLED_BACK = "ROLLED_BACK"

STATE_FILE = "switchboard_state.json"


class SwitchOrderError(ValueError):
    """切换单的执行或回退被在线状态拒绝。"""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(code)

    def as_dict(self) -> dict:
        return {"code": self.code, "detail": self.detail}


def default_state() -> dict:
    directory = Path(os.getenv("CASE_DATA_DIR", documents.DEFAULT_DIR))
    return documents.read_file(directory / STATE_FILE)


def create_board() -> "Switchboard":
    return Switchboard(default_state())


class Switchboard:
    """在线别名：持有各代际倒排与撤拍屏蔽标记，承接已签发的切换单。"""

    def __init__(self, state: dict):
        try:
            self.alias = state["alias"]
            self.live = state["live"]
            generations = state["generations"]
            self.disclosure = frozenset(state["disclosure"])
            self.synonyms = dict(state["synonyms"])
            self.protected_lots = frozenset(state["protected_lots"])
        except (KeyError, TypeError) as error:
            raise SwitchOrderError("STATE_INVALID", f"在线状态缺少字段 {error}") from error
        if self.live not in generations:
            raise SwitchOrderError("STATE_INVALID", "当前代际不在已知代际中")
        self.generations = {
            name: {term: sorted({*lots}) for term, lots in postings.items()}
            for name, postings in generations.items()
        }
        self.tombstones = set()
        self.status = SERVING
        self.order = None
        self.history = []

    def describe(self) -> dict:
        return {
            "alias": self.alias,
            "live": self.live,
            "status": self.status,
            "tombstones": sorted(self.tombstones),
            "order": dict(self.order) if self.order else None,
            "history": [dict(entry) for entry in self.history],
        }

    def lookup(self, term: str) -> dict:
        """在线检索：只查当前生效代际，并剔除已撤拍品。"""
        lots = sorted(set(self.generations[self.live].get(term, ())) - self.tombstones)
        return {"term": term, "live": self.live, "lots": lots}

    def execute(self, receipt: dict) -> dict:
        """执行已签发的切换单：候选代际上线，单据撤拍标记同步到在线。"""
        if self.status == SWITCHED:
            raise SwitchOrderError("ORDER_ALREADY_ACTIVE", "已有生效中的切换单，先回退再执行")
        change_set, candidate, retired = _read_order(receipt)
        if change_set["alias"] != self.alias:
            raise SwitchOrderError("ALIAS_MISMATCH", "切换单别名与在线别名不一致")
        rollback_to = change_set["rollback_to"]
        if rollback_to not in self.generations:
            raise SwitchOrderError("ROLLBACK_UNAVAILABLE", "回退代际不在在线已知代际中")
        if digest(candidate) != change_set["expected_sha"]:
            raise SwitchOrderError("CANDIDATE_MISMATCH", "候选倒排与签发指纹不一致")
        target = change_set["target"]
        self.generations[target] = {term: sorted({*lots}) for term, lots in candidate.items()}
        self.tombstones |= set(retired)
        self.live = target
        self.status = SWITCHED
        self.order = {
            "target": target,
            "rollback_to": rollback_to,
            "fingerprint": change_set["expected_sha"],
            "retired_lots": retired,
        }
        self.history.append({"event": "executed", "target": target, "rollback_to": rollback_to})
        return {
            "alias": self.alias,
            "live": self.live,
            "status": self.status,
            "order": dict(self.order),
            "tombstones": sorted(self.tombstones),
        }

    def apply_withdrawal(self, lot) -> dict:
        """晚到的撤拍事件生效：该拍品立即从在线检索屏蔽。"""
        if not isinstance(lot, str) or not lot.strip():
            raise SwitchOrderError("BULLETIN_MALFORMED", "撤拍事件缺少拍品标识")
        self.tombstones.add(lot)
        self.history.append({"event": "withdrawn", "lot": lot})
        return {"lot": lot, "tombstoned": True, "live": self.live, "status": self.status}

    def correct_announcement(self, bulletin: dict) -> dict:
        """受保护拍品公告更正复核。

        更正后不再可售的按撤拍屏蔽；仍可售的受保护拍品若被候选代际漏检，
        原切换单失效并回退旧代际。
        """
        lot, state, name, scope = _read_bulletin(bulletin)
        if state != "live" or scope not in self.disclosure:
            return {**self.apply_withdrawal(lot), "order_valid": True}
        if lot not in self.protected_lots:
            return {
                "lot": lot,
                "order_valid": True,
                "protected": False,
                "live": self.live,
                "status": self.status,
            }
        if self.status != SWITCHED or self.order is None:
            raise SwitchOrderError("NO_ACTIVE_ORDER", "没有生效中的切换单可供失效")
        terms = index_terms(name, self.synonyms)
        if not terms:
            raise SwitchOrderError("BULLETIN_MALFORMED", "公开拍品公告缺少名称")
        candidate = self.generations[self.order["target"]]
        missing = sorted(term for term in terms if lot not in candidate.get(term, ()))
        if not missing:
            self.history.append({"event": "corrected", "lot": lot, "order_valid": True})
            return {
                "lot": lot,
                "order_valid": True,
                "missing_terms": [],
                "live": self.live,
                "status": self.status,
            }
        self.history.append(
            {"event": "corrected", "lot": lot, "order_valid": False, "missing_terms": missing}
        )
        rollback = self.rollback("PROTECTED_LOT_LOST")
        return {"lot": lot, "order_valid": False, "missing_terms": missing, **rollback}

    def rollback(self, reason: str = "MANUAL_ROLLBACK") -> dict:
        """切换失败后恢复旧版检索；撤拍屏蔽标记保留，已撤拍品不再出现。"""
        if self.status != SWITCHED or self.order is None:
            raise SwitchOrderError("NO_ACTIVE_ORDER", "没有生效中的切换单需要回退")
        target = self.order["rollback_to"]
        self.live = target
        self.status = ROLLED_BACK
        self.order = None
        self.history.append({"event": "rolled_back", "reason": reason, "live": target})
        return {
            "reason": reason,
            "live": self.live,
            "status": self.status,
            "tombstones": sorted(self.tombstones),
        }


def _read_order(receipt) -> tuple:
    if not isinstance(receipt, dict):
        raise SwitchOrderError("RECEIPT_MALFORMED", "切换单应为对象")
    if "completed" not in receipt:
        raise SwitchOrderError("RECEIPT_MALFORMED", "切换单缺少字段 'completed'")
    if not receipt["completed"]:
        raise SwitchOrderError("ORDER_INCOMPLETE", "切换单未完成全部阶段")
    try:
        result = receipt["result"]
        handoff = result["handoff"]
        stages = receipt["stages"]
    except (KeyError, TypeError) as error:
        raise SwitchOrderError("RECEIPT_MALFORMED", f"切换单缺少字段 {error}") from error
    if not isinstance(result, dict) or result.get("decision") != "SWITCH_INDEX_ALIAS":
        raise SwitchOrderError("ORDER_NOT_SIGNED", "切换单未签发，保持当前拍卖索引")
    change_set = handoff.get("change_set") if isinstance(handoff, dict) else None
    if not isinstance(change_set, dict):
        raise SwitchOrderError("RECEIPT_MALFORMED", "签发的切换单缺少 change_set")
    for key in ("alias", "target", "expected_sha", "rollback_to"):
        if not isinstance(change_set.get(key), str) or not change_set[key]:
            raise SwitchOrderError("RECEIPT_MALFORMED", f"change_set 缺少 {key}")
    retired = handoff.get("retired_lots", [])
    if not isinstance(retired, list) or not all(isinstance(lot, str) for lot in retired):
        raise SwitchOrderError("RECEIPT_MALFORMED", "retired_lots 应为字符串数组")
    candidate = None
    for stage in stages if isinstance(stages, list) else ():
        if isinstance(stage, dict) and stage.get("stage") == "compliance_fields":
            data = stage.get("data")
            if isinstance(data, dict) and isinstance(data.get("lot_postings"), dict):
                candidate = data["lot_postings"]
    if candidate is None:
        raise SwitchOrderError("RECEIPT_MALFORMED", "切换单缺少候选代际证据")
    return change_set, candidate, sorted(set(retired))


def _read_bulletin(bulletin) -> tuple:
    if not isinstance(bulletin, dict):
        raise SwitchOrderError("BULLETIN_MALFORMED", "公告应为对象")
    try:
        lot = bulletin["lot"]
        state = bulletin["state"]
        name = bulletin["name"]
        scope = bulletin["scope"]
    except KeyError as error:
        raise SwitchOrderError("BULLETIN_MALFORMED", f"公告缺少字段 {error}") from error
    if not isinstance(lot, str) or not lot.strip():
        raise SwitchOrderError("BULLETIN_MALFORMED", "公告缺少拍品标识")
    if state not in {"live", "withdrawn"}:
        raise SwitchOrderError("BULLETIN_MALFORMED", "公告状态无效")
    if not isinstance(name, str) or not isinstance(scope, str):
        raise SwitchOrderError("BULLETIN_MALFORMED", "公告名称或披露级别无效")
    return lot, state, name, scope
