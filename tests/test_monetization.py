"""수익화 MVP #2 통합·단위 테스트.

1. SQLite 크레딧·플랜 원장 (emoticon/monetization.py)
2. 결제·쿠폰·크레딧 차감 API (/api/billing/plans, /checkout, /redeem, /consume)
3. 카카오톡·LINE·네이버 OGQ 3대 플랫폼 심사 통과 리포트 (/api/qa/approval-report)
4. 프론트엔드 수익화 UI 마커 (크레딧 필, 업그레이드 모달, 심사 통과 리포트 카드)
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from conftest import SAMPLE_CHARACTER

from emoticon.monetization import (
    FREE_PREVIEW_CUT_LIMIT,
    CouponAlreadyRedeemedError,
    CreditLedgerStore,
    InsufficientCreditsError,
    InvalidCouponError,
    InvalidPlanError,
    get_credit_ledger_store,
    get_pricing_catalog,
    is_live_pg_configured,
)
from emoticon.qa_reviewer import generate_approval_readiness_report

ROOT = Path(__file__).resolve().parent.parent


def _balanced_24_slots() -> list[dict]:
    """카카오톡·LINE·OGQ 심사에 적합한 24종 균형 슬롯 샘플."""
    samples = [
        ("환하게 웃기", "좋아!"),
        ("하트 날리기", "사랑해"),
        ("박수치며 축하", "축하해"),
        ("엄지 척", "최고!"),
        ("파이팅 포즈", "파이팅"),
        ("설레는 표정", "설레요"),
        ("눈물 뚝뚝", "슬퍼요"),
        ("볼 부풀려 삐짐", "흥!"),
        ("하품하며 졸림", "졸려"),
        ("지쳐서 엎드림", "피곤해"),
        ("화나서 씩씩", "화나!"),
        ("걱정스런 눈빛", "걱정돼"),
        ("눈 동그래져 놀람", "헐!"),
        ("부끄러워 얼굴 붉힘", "부끄"),
        ("배 잡고 폭소", "ㅋㅋㅋ"),
        ("고개 갸웃 궁금", "오잉?"),
        ("충격받아 굳음", "대박"),
        ("당황하며 땀 삐질", "당황"),
        ("손 흔들며 인사", "안녕!"),
        ("두 손 모아 감사", "고마워"),
        ("고개 숙여 사과", "미안해"),
        ("이불 덮고 인사", "잘자요"),
        ("커피 들고 응원", "수고해"),
        ("손가락 OK 사인", "오케이"),
    ]
    return [
        {"id": idx, "expression": expr, "message": msg}
        for idx, (expr, msg) in enumerate(samples, start=1)
    ]


# =============================================================================
# 1. SQLite Credit & Plan Ledger
# =============================================================================


def test_pricing_catalog_has_three_tiers():
    plans = get_pricing_catalog()
    assert len(plans) == 3
    by_id = {p["id"]: p for p in plans}
    assert by_id["free"]["price_krw"] == 0
    assert by_id["credit_pack"]["price_krw"] == 5900
    assert by_id["credit_pack"]["pack_credits"] == 1
    assert by_id["pro_monthly"]["price_krw"] == 14900
    assert by_id["pro_monthly"]["unlimited"] is True


def test_ledger_store_wal_mode_and_env_override(tmp_path, monkeypatch):
    db_file = tmp_path / "custom_billing.db"
    monkeypatch.setenv("EMOTICON_BILLING_DB", str(db_file))
    store = get_credit_ledger_store()
    assert store.db_path == db_file

    account = store.get_account("ws_alpha")
    assert account["workspace_id"] == "ws_alpha"
    assert account["plan_tier"] == "free"
    assert account["pack_credits"] == 0
    assert account["free_preview_limit"] == FREE_PREVIEW_CUT_LIMIT
    assert account["free_preview_remaining"] == 3
    assert account["can_export_full_pack"] is False

    # WAL 모드 검증
    with sqlite3.connect(str(db_file)) as conn:
        mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
    assert mode.lower() == "wal"


def test_ledger_store_falls_back_to_workspace_db_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("EMOTICON_BILLING_DB", raising=False)
    monkeypatch.setenv("EMOTICON_WORKSPACE_DB", str(tmp_path / "workspaces.db"))
    store = get_credit_ledger_store()
    assert store.db_path == tmp_path / "billing.db"


def test_free_preview_quota_enforced_after_three_cuts(tmp_path):
    store = CreditLedgerStore(db_path=tmp_path / "billing.db")
    ws = "ws_preview"

    ent_preview = store.check_export_entitlement(ws, cut_count=3)
    assert ent_preview["allowed"] is True
    assert ent_preview["reason"] == "free_preview_quota"

    ent_full = store.check_export_entitlement(ws, cut_count=24)
    assert ent_full["allowed"] is False
    assert ent_full["reason"] == "insufficient_pack_credits"

    acc = store.consume_free_preview(ws, cuts=2)
    assert acc["free_preview_used"] == 2
    assert acc["free_preview_remaining"] == 1

    acc = store.consume_free_preview(ws, cuts=1)
    assert acc["free_preview_used"] == 3
    assert acc["free_preview_remaining"] == 0

    with pytest.raises(InsufficientCreditsError):
        store.consume_free_preview(ws, cuts=1)


def test_deduct_pack_credit_guard_and_persistence(tmp_path):
    db_file = tmp_path / "billing.db"
    store = CreditLedgerStore(db_path=db_file)
    ws = "ws_deduct"

    # 잔액 0 상태에서 차감 차단
    with pytest.raises(InsufficientCreditsError):
        store.deduct_pack_credit(ws, reason="24종 내보내기")

    # 쿠폰으로 +2 지급 후 1 차감
    store.redeem_coupon(ws, "EMOTICON2026")
    after_one = store.deduct_pack_credit(ws, reason="카카오 24종 ZIP", reference_id="job_1")
    assert after_one["pack_credits"] == 1
    assert after_one["can_export_full_pack"] is True

    # 재인스턴스화 후 영속성 확인
    reloaded = CreditLedgerStore(db_path=db_file)
    assert reloaded.get_account(ws)["pack_credits"] == 1
    ledger = reloaded.get_ledger(ws)
    assert len(ledger) == 2
    assert ledger[0]["event_type"] == "pack_export_deduct"
    assert ledger[0]["delta_credits"] == -1
    assert ledger[0]["balance_after"] == 1


def test_pro_monthly_allows_unlimited_exports_without_deducting_credits(tmp_path):
    store = CreditLedgerStore(db_path=tmp_path / "billing.db")
    ws = "ws_pro"
    acc = store.activate_plan_for_workspace(ws, "pro_monthly", reference_id="sub_001")
    assert acc["plan_tier"] == "pro_monthly"
    assert acc["unlimited"] is True
    assert acc["can_export_full_pack"] is True

    ent = store.check_export_entitlement(ws, cut_count=24)
    assert ent["allowed"] is True
    assert ent["credit_cost"] == 0

    after = store.deduct_pack_credit(ws, reason="24종 무제한 내보내기")
    assert after["pack_credits"] == 0
    assert after["recent_ledger"][0]["event_type"] == "pro_export_usage"
    assert after["recent_ledger"][0]["delta_credits"] == 0


def test_coupon_redemption_idempotent_per_workspace_and_case_insensitive(tmp_path):
    store = CreditLedgerStore(db_path=tmp_path / "billing.db")

    res = store.redeem_coupon("ws_a", "  emoticon2026 ")
    assert res["ok"] is True
    assert res["coupon_code"] == "EMOTICON2026"
    assert res["credits_granted"] == 2
    assert res["amount_krw"] == 0
    assert res["account"]["pack_credits"] == 2
    assert res["account"]["plan_tier"] == "credit_pack"
    assert "EMOTICON2026" in res["account"]["redeemed_coupons"]

    # 동일 워크스페이스 재사용 차단
    with pytest.raises(CouponAlreadyRedeemedError):
        store.redeem_coupon("ws_a", "EMOTICON2026")

    # 다른 워크스페이스는 독립적으로 1회 사용 가능
    res_b = store.redeem_coupon("ws_b", "EMOTICON2026")
    assert res_b["account"]["pack_credits"] == 2


def test_invalid_coupon_raises_error(tmp_path):
    store = CreditLedgerStore(db_path=tmp_path / "billing.db")
    with pytest.raises(InvalidCouponError):
        store.redeem_coupon("ws_a", "FREE9999")
    with pytest.raises(InvalidCouponError):
        store.redeem_coupon("ws_a", "")


def test_checkout_order_runs_in_sandbox_mode_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("TOSS_PAYMENTS_CLIENT_KEY", raising=False)
    monkeypatch.delenv("TOSS_PAYMENTS_SECRET_KEY", raising=False)
    monkeypatch.delenv("PORTONE_STORE_ID", raising=False)
    monkeypatch.delenv("PORTONE_API_SECRET", raising=False)

    assert is_live_pg_configured("toss_payments") is False
    assert is_live_pg_configured("portone") is False

    store = CreditLedgerStore(db_path=tmp_path / "billing.db")
    order = store.create_checkout_order("ws_pay", "credit_pack", provider="toss_payments")
    assert order["order_id"].startswith("ord_sandbox_")
    assert order["mode"] == "sandbox"
    assert order["pg_configured"] is False
    assert order["amount_krw"] == 5900
    assert order["status"] == "ready_sandbox"

    order_portone = store.create_checkout_order("ws_pay", "pro_monthly", provider="portone")
    assert order_portone["provider"] == "portone"
    assert order_portone["amount_krw"] == 14900
    assert order_portone["mode"] == "sandbox"


def test_checkout_order_detects_live_pg_env_vars_and_rejects_free(tmp_path, monkeypatch):
    monkeypatch.setenv("TOSS_PAYMENTS_CLIENT_KEY", "test_ck_placeholder")
    monkeypatch.setenv("TOSS_PAYMENTS_SECRET_KEY", "test_sk_placeholder")
    assert is_live_pg_configured("toss_payments") is True

    store = CreditLedgerStore(db_path=tmp_path / "billing.db")
    order = store.create_checkout_order("ws_live", "pro_monthly", provider="toss_payments")
    assert order["order_id"].startswith("ord_live_")
    assert order["mode"] == "live"
    assert order["pg_configured"] is True

    with pytest.raises(InvalidPlanError):
        store.create_checkout_order("ws_live", "free")
    with pytest.raises(InvalidPlanError):
        store.create_checkout_order("ws_live", "nonexistent_plan")


# =============================================================================
# 2. Billing API Endpoints
# =============================================================================


def test_api_billing_plans_returns_catalog_and_workspace_balance(client):
    res = client.get("/api/billing/plans", params={"workspace_id": "ws_api_1"})
    assert res.status_code == 200
    body = res.json()
    assert len(body["plans"]) == 3
    assert body["pg_mode"] == "sandbox"
    assert body["demo_coupon_hint"] == "EMOTICON2026"
    assert body["account"]["workspace_id"] == "ws_api_1"
    assert body["account"]["pack_credits"] == 0
    assert body["account"]["free_preview_remaining"] == 3


def test_api_billing_checkout_sandbox_and_validation(client):
    res_ok = client.post(
        "/api/billing/checkout",
        json={"workspace_id": "ws_chk", "plan_id": "credit_pack", "provider": "toss_payments"},
    )
    assert res_ok.status_code == 200
    data = res_ok.json()
    assert data["order_id"].startswith("ord_sandbox_")
    assert data["amount_krw"] == 5900
    assert data["mode"] == "sandbox"

    res_pro = client.post(
        "/api/billing/checkout",
        json={"workspace_id": "ws_chk", "plan_id": "pro_monthly", "provider": "portone"},
    )
    assert res_pro.status_code == 200
    assert res_pro.json()["amount_krw"] == 14900

    res_free = client.post(
        "/api/billing/checkout",
        json={"workspace_id": "ws_chk", "plan_id": "free"},
    )
    assert res_free.status_code == 400


def test_api_billing_redeem_and_duplicate_conflict(client):
    res_empty = client.post("/api/billing/redeem", json={"workspace_id": "ws_cup", "code": ""})
    assert res_empty.status_code == 400

    res_bad = client.post("/api/billing/redeem", json={"workspace_id": "ws_cup", "code": "WRONG"})
    assert res_bad.status_code == 400

    res_ok = client.post("/api/billing/redeem", json={"workspace_id": "ws_cup", "code": "EMOTICON2026"})
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["ok"] is True
    assert body["credits_granted"] == 2
    assert body["account"]["pack_credits"] == 2

    res_dup = client.post("/api/billing/redeem", json={"workspace_id": "ws_cup", "code": "emoticon2026"})
    assert res_dup.status_code == 409


def test_api_billing_consume_guard_and_deduction_flow(client):
    ws = "ws_flow"
    # 크레딧 없음 -> 402 Payment Required
    res_blocked = client.post("/api/billing/consume", json={"workspace_id": ws, "reason": "24종 ZIP"})
    assert res_blocked.status_code == 402

    # 쿠폰으로 +2 지급
    assert client.post("/api/billing/redeem", json={"workspace_id": ws, "code": "EMOTICON2026"}).status_code == 200

    # 1팩 차감 성공 -> 잔액 1
    res_deduct = client.post("/api/billing/consume", json={"workspace_id": ws, "reason": "24종 ZIP"})
    assert res_deduct.status_code == 200
    assert res_deduct.json()["account"]["pack_credits"] == 1


# =============================================================================
# 3. KakaoTalk · LINE · OGQ Approval Readiness Report
# =============================================================================


def test_approval_readiness_report_balanced_pack_scores_high():
    report = generate_approval_readiness_report(
        _balanced_24_slots(),
        primary_platform="line_sticker",
        character=SAMPLE_CHARACTER,
    )
    assert report["report_type"] == "multi_platform_approval_readiness"
    assert report["primary_platform"] == "line_sticker"
    assert report["character_name"] == "몽이"
    assert report["slot_count"] == 24
    assert 80 <= report["overall_score"] <= 100
    assert report["overall_grade"] in ("S", "A")
    assert report["readiness_status"] == "pass"

    plat_map = {p["key"]: p for p in report["platforms"]}
    assert set(plat_map.keys()) == {"kakao_static", "line_sticker", "naver_ogq"}
    assert plat_map["line_sticker"]["score"] >= 90
    assert plat_map["naver_ogq"]["score"] >= 90
    assert plat_map["line_sticker"]["status"] == "pass"
    assert len(plat_map["kakao_static"]["checks"]) == 5
    assert "카카오톡" in report["printable_summary"]
    assert "LINE" in report["printable_summary"]
    assert "네이버 OGQ" in report["printable_summary"]


def test_approval_readiness_report_flags_weak_and_duplicate_pack():
    weak_slots = [
        {"id": 1, "expression": "기쁨", "message": "너무너무너무긴문구입니다정말로요"},
        {"id": 2, "expression": "기쁨", "message": "화이팅"},
        {"id": 3, "expression": "기쁨", "message": "파이팅"},
        {"id": 4, "expression": "", "message": "감사합니다"},
    ]
    report = generate_approval_readiness_report(weak_slots, primary_platform="kakao_static")
    assert report["overall_score"] < 65
    assert report["readiness_status"] == "fail"
    priorities = [item["priority"] for item in report["fix_checklist"]]
    assert "high" in priorities
    titles = " ".join(item["title"] for item in report["fix_checklist"])
    assert "중복" in titles or "과다" in titles or "부족" in titles


def test_approval_readiness_report_handles_empty_slots():
    report = generate_approval_readiness_report([], primary_platform="kakao_static")
    assert report["overall_score"] == 0
    assert report["overall_grade"] == "C"
    assert report["readiness_status"] == "fail"
    assert all(p["status"] == "fail" for p in report["platforms"])
    assert len(report["fix_checklist"]) >= 1


def test_approval_readiness_report_detects_image_spec_violations():
    slots = _balanced_24_slots()
    bad_images = [
        {"width": 500, "height": 500, "size_bytes": 2 * 1024 * 1024, "has_alpha": False, "dpi": 36},
        {"width": 500, "height": 500, "size_bytes": 2 * 1024 * 1024, "has_alpha": False, "dpi": 36},
    ]
    clean_rep = generate_approval_readiness_report(slots, primary_platform="naver_ogq")
    bad_rep = generate_approval_readiness_report(slots, primary_platform="naver_ogq", image_specs=bad_images)
    assert bad_rep["overall_score"] < clean_rep["overall_score"]
    titles = " ".join(item["title"] for item in bad_rep["fix_checklist"])
    assert "규격" in titles or "투명" in titles or "용량" in titles


def test_api_qa_approval_report_endpoint_and_workspace_snapshot(client):
    ws = client.post(
        "/api/workspaces",
        json={"name": "심사 리포트 테스트", "platform": "line_sticker", "character": SAMPLE_CHARACTER},
    ).json()

    res = client.post(
        "/api/qa/approval-report",
        json={
            "primary_platform": "line_sticker",
            "prompts": _balanced_24_slots(),
            "character": SAMPLE_CHARACTER,
            "workspace_id": ws["id"],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["overall_score"] >= 80
    assert len(body["platforms"]) == 3
    assert isinstance(body["fix_checklist"], list)
    assert isinstance(body["printable_summary"], str) and len(body["printable_summary"]) > 40

    # 워크스페이스에 QA 스냅샷 자동 기록 확인
    ws_after = client.get(f"/api/workspaces/{ws['id']}").json()
    assert len(ws_after["qa_snapshots"]) == 1
    assert ws_after["latest_qa"]["score"] == body["overall_score"]


def test_api_qa_approval_report_rejects_invalid_payload(client):
    res = client.post("/api/qa/approval-report", json={"primary_platform": "kakao_static"})
    assert res.status_code == 400


# =============================================================================
# 4. Frontend Monetization UI Markers
# =============================================================================


def test_frontend_contains_monetization_and_approval_report_ui():
    html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "frontend" / "js" / "app.js").read_text(encoding="utf-8")

    # 헤더 크레딧 잔액 필 & 업그레이드 모달
    for marker in (
        'id="creditBalancePill"',
        'id="billingModal"',
        'data-checkout-plan="credit_pack"',
        'data-checkout-plan="pro_monthly"',
        "₩5,900",
        "₩14,900",
        'id="couponCodeInput"',
        "EMOTICON2026",
        'id="approvalReportCard"',
        'id="runApprovalCardBtn"',
        'id="approvalDownloadJsonBtn"',
        'id="approvalPrintBtn"',
    ):
        assert marker in html, f"index.html 누락 마커: {marker}"

    for api_path in (
        "/api/billing/plans",
        "/api/billing/checkout",
        "/api/billing/redeem",
        "/api/qa/approval-report",
    ):
        assert api_path in js, f"app.js 누락 API 연동: {api_path}"
