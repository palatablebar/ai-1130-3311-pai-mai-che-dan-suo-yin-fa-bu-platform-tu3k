from copy import deepcopy

import pytest

from rebuild_console.documents import read_scenario
from rebuild_console.switchboard import (
    ROLLED_BACK,
    SERVING,
    SWITCHED,
    SwitchOrderError,
    create_board,
)
from rebuild_console.workflow import run

from conftest import value_at


@pytest.fixture
def board():
    return create_board()


@pytest.fixture
def receipt(case):
    return run(case)


@pytest.fixture
def online(client):
    client.post("/api/switchboard/reset")
    return client


def corrected(lot="B-20", name="青瓷 梅瓶", state="live", scope="public"):
    return {"lot": lot, "name": name, "state": state, "scope": scope}


def test_execute_puts_candidate_generation_online(board, receipt):
    outcome = board.execute(receipt)
    assert outcome["status"] == SWITCHED
    assert outcome["live"] == receipt["result"]["new_generation"]
    assert outcome["order"]["rollback_to"] == "lots-g94"
    assert board.lookup("青瓷")["lots"] == ["B-20"]
    assert board.lookup("木雕")["lots"] == ["B-21"]
    # 单据撤拍标记随切换生效：旧词下也查不到已撤拍品
    assert board.lookup("银器")["lots"] == []


def test_late_withdrawal_hides_only_that_lot(board, receipt):
    board.execute(receipt)
    assert board.lookup("青瓷")["lots"] == ["B-20"]
    outcome = board.apply_withdrawal("B-20")
    assert outcome["tombstoned"] is True
    # 在线查不到该拍品的任何词项
    for term in ("青瓷", "细瓶", "长颈瓶"):
        assert board.lookup(term)["lots"] == []
    # 其他可售拍品照常可查
    assert board.lookup("木雕")["lots"] == ["B-21"]
    assert board.lookup("立像")["lots"] == ["B-21"]


def test_corrected_protected_lot_missed_by_candidate_invalidates_order(board, receipt):
    board.execute(receipt)
    outcome = board.correct_announcement(corrected())
    assert outcome["order_valid"] is False
    assert outcome["missing_terms"] == ["梅瓶"]
    assert outcome["reason"] == "PROTECTED_LOT_LOST"
    assert outcome["status"] == ROLLED_BACK
    assert outcome["live"] == "lots-g94"


def test_failed_switch_restores_old_generation_without_reviving_withdrawn(board, receipt):
    board.execute(receipt)
    board.correct_announcement(corrected())
    # 恢复旧版检索：仍可售的拍品回到旧代际可查
    assert board.lookup("青瓷")["lots"] == ["B-20"]
    # 已撤拍品不能再出现，即使旧代际倒排里还有它
    assert board.lookup("银器")["lots"] == []
    assert board.lookup("茶壶")["lots"] == []
    # 候选代际独有的新增拍品随回退下线
    assert board.lookup("木雕")["lots"] == []
    # 回退后晚到的撤拍依然生效
    board.apply_withdrawal("B-20")
    assert board.lookup("青瓷")["lots"] == []


def test_correction_covered_by_candidate_keeps_order_valid(board, receipt):
    board.execute(receipt)
    outcome = board.correct_announcement(corrected(name="青瓷 细瓶"))
    assert outcome["order_valid"] is True
    assert outcome["missing_terms"] == []
    assert outcome["status"] == SWITCHED
    assert board.describe()["live"] == receipt["result"]["new_generation"]


def test_correction_to_withdrawn_tombstones_without_invalidating(board, receipt):
    board.execute(receipt)
    outcome = board.correct_announcement(corrected(state="withdrawn", name=""))
    assert outcome["order_valid"] is True
    assert outcome["tombstoned"] is True
    assert outcome["status"] == SWITCHED
    assert board.lookup("青瓷")["lots"] == []
    assert board.lookup("木雕")["lots"] == ["B-21"]


def test_correction_of_non_protected_lot_cannot_invalidate(board, receipt):
    board.execute(receipt)
    outcome = board.correct_announcement(corrected(lot="B-21", name="木雕 新词"))
    assert outcome["order_valid"] is True
    assert outcome["protected"] is False
    assert outcome["status"] == SWITCHED


def test_unsigned_order_is_refused(board, exception_case):
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(run(exception_case))
    assert problem.value.code == "ORDER_NOT_SIGNED"
    assert board.describe()["status"] == SERVING


def test_incomplete_order_is_refused(board, case):
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(run(case, stop_at="generation_check"))
    assert problem.value.code == "ORDER_INCOMPLETE"


def test_unknown_rollback_generation_is_refused(board, receipt):
    receipt["result"]["handoff"]["change_set"]["rollback_to"] = "lots-g00"
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(receipt)
    assert problem.value.code == "ROLLBACK_UNAVAILABLE"


def test_candidate_must_match_the_signed_fingerprint(board, receipt):
    value_at(receipt, "stages")[2]["data"]["lot_postings"]["梅瓶"] = ["B-20"]
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(receipt)
    assert problem.value.code == "CANDIDATE_MISMATCH"


def test_alias_mismatch_is_refused(board, receipt):
    receipt["result"]["handoff"]["change_set"]["alias"] = "other-catalog"
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(receipt)
    assert problem.value.code == "ALIAS_MISMATCH"


def test_active_order_blocks_a_second_execute(board, receipt):
    board.execute(receipt)
    with pytest.raises(SwitchOrderError) as problem:
        board.execute(receipt)
    assert problem.value.code == "ORDER_ALREADY_ACTIVE"


def test_rollback_requires_an_active_order(board, receipt):
    with pytest.raises(SwitchOrderError) as problem:
        board.rollback()
    assert problem.value.code == "NO_ACTIVE_ORDER"
    with pytest.raises(SwitchOrderError) as problem:
        board.correct_announcement(corrected())
    assert problem.value.code == "NO_ACTIVE_ORDER"


def test_manual_rollback_restores_previous_generation(board, receipt):
    board.execute(receipt)
    outcome = board.rollback()
    assert outcome["reason"] == "MANUAL_ROLLBACK"
    assert outcome["live"] == "lots-g94"
    assert board.lookup("银器")["lots"] == []
    assert board.lookup("青瓷")["lots"] == ["B-20"]


def test_malformed_documents_are_rejected(board, receipt):
    for bad in ({}, {"completed": True, "result": {"decision": "SWITCH_INDEX_ALIAS"}}):
        with pytest.raises(SwitchOrderError) as problem:
            board.execute(bad)
        assert problem.value.code == "RECEIPT_MALFORMED"
    with pytest.raises(SwitchOrderError) as problem:
        board.correct_announcement({"lot": "B-20"})
    assert problem.value.code == "BULLETIN_MALFORMED"
    with pytest.raises(SwitchOrderError) as problem:
        board.apply_withdrawal("")
    assert problem.value.code == "BULLETIN_MALFORMED"


def test_execution_never_mutates_the_receipt(board, receipt):
    pristine = deepcopy(receipt)
    board.execute(receipt)
    board.apply_withdrawal("B-20")
    board.correct_announcement(corrected())
    assert receipt == pristine


def test_state_snapshot_is_stable_and_independent(board, receipt):
    board.execute(receipt)
    first = board.describe()
    second = board.describe()
    assert first == second
    assert first is not second
    first["tombstones"].append("forged")
    assert board.describe()["tombstones"] == second["tombstones"]


def test_api_serves_the_issued_order_lifecycle(online, case):
    state = online.get("/api/switchboard").json()
    assert state["status"] == SERVING
    assert state["live"] == "lots-g94"
    assert online.get("/api/switchboard/lookup", params={"term": "银器"}).json()["lots"] == ["B-17"]

    receipt = online.post("/api/run", json=case).json()
    executed = online.post("/api/switchboard/execute", json=receipt)
    assert executed.status_code == 200
    assert executed.json()["status"] == SWITCHED

    # 签发后晚到的撤拍事件一生效，在线就查不到该拍品
    late = online.post("/api/switchboard/withdraw", json={"lot": "B-20"})
    assert late.status_code == 200
    assert late.json()["tombstoned"] is True
    assert online.get("/api/switchboard/lookup", params={"term": "青瓷"}).json()["lots"] == []
    # 其他可售拍品照常可查
    assert online.get("/api/switchboard/lookup", params={"term": "木雕"}).json()["lots"] == ["B-21"]


def test_api_correction_invalidates_and_rolls_back(online, case):
    receipt = online.post("/api/run", json=case).json()
    online.post("/api/switchboard/execute", json=receipt)
    reviewed = online.post("/api/switchboard/correct", json=corrected())
    assert reviewed.status_code == 200
    outcome = reviewed.json()
    assert outcome["order_valid"] is False
    assert outcome["status"] == ROLLED_BACK
    # 切换失败后恢复旧版检索，已撤的拍品不能再出现
    assert online.get("/api/switchboard/lookup", params={"term": "青瓷"}).json()["lots"] == ["B-20"]
    assert online.get("/api/switchboard/lookup", params={"term": "银器"}).json()["lots"] == []
    state = online.get("/api/switchboard").json()
    assert state["order"] is None
    assert [entry["event"] for entry in state["history"]] == [
        "executed",
        "corrected",
        "rolled_back",
    ]


def test_api_rejects_unsigned_order_with_conflict(online, exception_case):
    receipt = online.post("/api/run", json=exception_case).json()
    response = online.post("/api/switchboard/execute", json=receipt)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "ORDER_NOT_SIGNED"


def test_api_reports_malformed_documents_as_422(online):
    response = online.post("/api/switchboard/execute", json={"bogus": True})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "RECEIPT_MALFORMED"
    response = online.post("/api/switchboard/correct", json={"lot": "B-20"})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "BULLETIN_MALFORMED"


def test_api_rollback_without_active_order_is_a_conflict(online):
    response = online.post("/api/switchboard/rollback")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "NO_ACTIVE_ORDER"
