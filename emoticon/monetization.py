"""SQLite 기반 프리임 크레딧 원장 · 요금제 · 샌드박스 결제 주문 관리.

기본 DB 경로는 `<repo>/data/billing.db`이며 `EMOTICON_BILLING_DB` 환경변수로
재정의할 수 있다. 테스트 격리를 위해 `EMOTICON_BILLING_DB`가 미설정이고
`EMOTICON_WORKSPACE_DB`가 설정된 경우 같은 디렉터리의 `billing.db`를 사용한다.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BILLING_DB_PATH = ROOT / "data" / "billing.db"

DEFAULT_WORKSPACE_ID = "default"
FREE_PREVIEW_CUT_LIMIT = 3
FULL_PACK_EXPORT_CREDIT_COST = 1

# 요금제 카탈로그 (단일 소스 오브 트루스)
PRICING_PLANS: tuple[dict[str, Any], ...] = (
    {
        "id": "free",
        "tier": "free",
        "name": "Free",
        "price_krw": 0,
        "price_display": "₩0",
        "billing_cycle": "free",
        "pack_credits": 0,
        "free_preview_cuts": FREE_PREVIEW_CUT_LIMIT,
        "unlimited": False,
        "badge": "무료 시작",
        "description": "무료 프리뷰 3컷 생성 · 프롬프트 팩 · 기본 사전 QA",
        "features": [
            "무료 프리뷰 3컷 생성 및 다운로드",
            "10개 메신저 플랫폼 프롬프트 팩 생성",
            "심사 반려 사전 QA 기본 진단",
            "SQLite 워크스페이스 프로젝트 저장",
        ],
    },
    {
        "id": "credit_pack",
        "tier": "credit_pack",
        "name": "24종 풀세트 크레딧팩",
        "price_krw": 5900,
        "price_display": "₩5,900 · 1팩",
        "billing_cycle": "one_time",
        "pack_credits": 1,
        "free_preview_cuts": FREE_PREVIEW_CUT_LIMIT,
        "unlimited": False,
        "badge": "인기",
        "description": "24종 풀세트 내보내기 1팩 크레딧 · 유효기간 없음",
        "features": [
            "24종 풀세트 규격 PNG ZIP 내보내기 1팩",
            "카카오톡 · LINE · OGQ 심사 통과 리포트",
            "원클릭 규격 최적화 및 다크모드 검수",
            "크레딧 유효기간 무제한 보관",
        ],
    },
    {
        "id": "pro_monthly",
        "tier": "pro_monthly",
        "name": "크리에이터 Pro",
        "price_krw": 14900,
        "price_display": "₩14,900/월 · 무제한",
        "billing_cycle": "monthly",
        "pack_credits": None,
        "free_preview_cuts": FREE_PREVIEW_CUT_LIMIT,
        "unlimited": True,
        "badge": "무제한",
        "description": "월 무제한 24종 풀세트 내보내기 · 3대 플랫폼 심사 통과 리포트",
        "features": [
            "24종 풀세트 내보내기 월 무제한",
            "카카오톡 · LINE · OGQ 3대 플랫폼 심사 통과 리포트 무제한",
            "대량 시트 분리 · 배경 제거 · 1클릭 규격 최적화",
            "언제든 해지 가능한 월간 크리에이터 패스",
        ],
    },
)

PLAN_MAP: dict[str, dict[str, Any]] = {p["id"]: p for p in PRICING_PLANS}

# 안전한 체험용 데모 쿠폰 (실결제 ₩0, 워크스페이스당 1회 지급)
COUPON_CATALOG: dict[str, dict[str, Any]] = {
    "EMOTICON2026": {
        "code": "EMOTICON2026",
        "credits": 2,
        "label": "체험용 데모 쿠폰 (+2팩 크레딧)",
        "description": "₩0 결제로 24종 풀세트 크레딧 2팩을 즉시 체험할 수 있습니다.",
    },
}

SUPPORTED_PG_PROVIDERS = ("toss_payments", "portone")


class MonetizationError(Exception):
    """과금·크레딧 도메인 기본 예외."""


class InsufficientCreditsError(MonetizationError):
    """보유 팩 크레딧 또는 무료 프리뷰 쿼터 부족."""


class InvalidCouponError(MonetizationError):
    """존재하지 않거나 잘못된 쿠폰 코드."""


class CouponAlreadyRedeemedError(MonetizationError):
    """이미 해당 워크스페이스에서 사용 완료된 쿠폰."""


class InvalidPlanError(MonetizationError):
    """지원하지 않는 요금제 또는 결제 불가 플랜."""


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _normalize_workspace_id(workspace_id: str | None) -> str:
    if not isinstance(workspace_id, str) or not workspace_id.strip():
        return DEFAULT_WORKSPACE_ID
    cleaned = workspace_id.strip()[:80]
    return cleaned or DEFAULT_WORKSPACE_ID


def _resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env_billing = os.getenv("EMOTICON_BILLING_DB")
    if env_billing:
        return Path(env_billing)
    env_ws = os.getenv("EMOTICON_WORKSPACE_DB")
    if env_ws:
        return Path(env_ws).with_name("billing.db")
    return DEFAULT_BILLING_DB_PATH


def is_live_pg_configured(provider: str = "toss_payments") -> bool:
    """실제 PG 키가 환경변수에 설정되어 있는지 확인한다 (시크릿 하드코딩 금지)."""
    if provider == "portone":
        return bool(os.getenv("PORTONE_STORE_ID") and os.getenv("PORTONE_API_SECRET"))
    return bool(os.getenv("TOSS_PAYMENTS_CLIENT_KEY") and os.getenv("TOSS_PAYMENTS_SECRET_KEY"))


class CreditLedgerStore:
    """SQLite 기반 워크스페이스 크레딧·플랜 원장 저장소."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = _resolve_db_path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspace_accounts (
                    workspace_id TEXT PRIMARY KEY,
                    plan_tier TEXT NOT NULL DEFAULT 'free',
                    pack_credits INTEGER NOT NULL DEFAULT 0,
                    free_preview_used INTEGER NOT NULL DEFAULT 0,
                    free_preview_limit INTEGER NOT NULL DEFAULT 3,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS credit_ledger (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    delta_credits INTEGER NOT NULL DEFAULT 0,
                    balance_after INTEGER NOT NULL,
                    amount_krw INTEGER NOT NULL DEFAULT 0,
                    reference_id TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (workspace_id) REFERENCES workspace_accounts(workspace_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_credit_ledger_ws_created
                ON credit_ledger (workspace_id, created_at DESC)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS coupon_redemptions (
                    workspace_id TEXT NOT NULL,
                    coupon_code TEXT NOT NULL,
                    credits_granted INTEGER NOT NULL,
                    redeemed_at TEXT NOT NULL,
                    PRIMARY KEY (workspace_id, coupon_code),
                    FOREIGN KEY (workspace_id) REFERENCES workspace_accounts(workspace_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checkout_orders (
                    order_id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    plan_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    amount_krw INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (workspace_id) REFERENCES workspace_accounts(workspace_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def _ensure_account_tx(self, conn: sqlite3.Connection, workspace_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        if row is not None:
            return row
        now = _utc_now()
        conn.execute(
            """
            INSERT INTO workspace_accounts (
                workspace_id, plan_tier, pack_credits, free_preview_used,
                free_preview_limit, created_at, updated_at
            ) VALUES (?, 'free', 0, 0, ?, ?, ?)
            """,
            (workspace_id, FREE_PREVIEW_CUT_LIMIT, now, now),
        )
        created = conn.execute(
            "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
            (workspace_id,),
        ).fetchone()
        assert created is not None
        return created

    def _format_account(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        ws_id = row["workspace_id"]
        tier = row["plan_tier"]
        credits = int(row["pack_credits"])
        preview_used = int(row["free_preview_used"])
        preview_limit = int(row["free_preview_limit"])
        is_pro = tier == "pro_monthly"

        ledger_rows = conn.execute(
            """
            SELECT id, event_type, delta_credits, balance_after, amount_krw, reference_id, note, created_at
            FROM credit_ledger
            WHERE workspace_id = ?
            ORDER BY rowid DESC
            LIMIT 20
            """,
            (ws_id,),
        ).fetchall()

        redeemed_rows = conn.execute(
            "SELECT coupon_code FROM coupon_redemptions WHERE workspace_id = ? ORDER BY redeemed_at DESC",
            (ws_id,),
        ).fetchall()

        plan_meta = PLAN_MAP.get(tier, PLAN_MAP["free"])
        return {
            "workspace_id": ws_id,
            "plan_tier": tier,
            "plan_name": plan_meta["name"],
            "pack_credits": credits,
            "unlimited": is_pro,
            "can_export_full_pack": is_pro or credits >= FULL_PACK_EXPORT_CREDIT_COST,
            "free_preview_used": preview_used,
            "free_preview_limit": preview_limit,
            "free_preview_remaining": max(0, preview_limit - preview_used),
            "redeemed_coupons": [r["coupon_code"] for r in redeemed_rows],
            "recent_ledger": [dict(r) for r in ledger_rows],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_account(self, workspace_id: str | None = None) -> dict[str, Any]:
        ws_id = _normalize_workspace_id(workspace_id)
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._ensure_account_tx(conn, ws_id)
            account = self._format_account(conn, row)
            conn.execute("COMMIT")
            return account
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def get_ledger(self, workspace_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        ws_id = _normalize_workspace_id(workspace_id)
        clamped = max(1, min(int(limit), 200))
        conn = self._connect()
        try:
            rows = conn.execute(
                """
                SELECT id, workspace_id, event_type, delta_credits, balance_after,
                       amount_krw, reference_id, note, created_at
                FROM credit_ledger
                WHERE workspace_id = ?
                ORDER BY rowid DESC
                LIMIT ?
                """,
                (ws_id, clamped),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def check_export_entitlement(self, workspace_id: str | None = None, *, cut_count: int = 24) -> dict[str, Any]:
        """무료 프리뷰(3컷 이하) 및 24종 풀세트 내보내기 권한 점검."""
        account = self.get_account(workspace_id)
        is_full_pack = int(cut_count) > FREE_PREVIEW_CUT_LIMIT
        if account["unlimited"]:
            return {
                "allowed": True,
                "reason": "pro_monthly_unlimited",
                "credit_cost": 0,
                "account": account,
            }
        if not is_full_pack:
            if account["free_preview_remaining"] > 0 or account["pack_credits"] >= 1:
                return {
                    "allowed": True,
                    "reason": "free_preview_quota",
                    "credit_cost": 0,
                    "account": account,
                }
            return {
                "allowed": False,
                "reason": "free_preview_exhausted",
                "credit_cost": FULL_PACK_EXPORT_CREDIT_COST,
                "account": account,
            }
        if account["pack_credits"] >= FULL_PACK_EXPORT_CREDIT_COST:
            return {
                "allowed": True,
                "reason": "credit_pack_balance",
                "credit_cost": FULL_PACK_EXPORT_CREDIT_COST,
                "account": account,
            }
        return {
            "allowed": False,
            "reason": "insufficient_pack_credits",
            "credit_cost": FULL_PACK_EXPORT_CREDIT_COST,
            "account": account,
        }

    def consume_free_preview(self, workspace_id: str | None = None, *, cuts: int = 1) -> dict[str, Any]:
        """무료 프리뷰 쿼터(최대 3컷) 차감. Pro 또는 크레딧 보유 시에도 안전하게 추적."""
        ws_id = _normalize_workspace_id(workspace_id)
        inc = max(1, int(cuts))
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._ensure_account_tx(conn, ws_id)
            tier = row["plan_tier"]
            credits = int(row["pack_credits"])
            used = int(row["free_preview_used"])
            limit = int(row["free_preview_limit"])

            if tier != "pro_monthly" and credits < 1 and (used + inc) > limit:
                conn.execute("ROLLBACK")
                raise InsufficientCreditsError(
                    f"무료 프리뷰 쿼터({limit}컷)를 모두 사용했습니다. 크레딧팩 또는 크리에이터 Pro로 업그레이드하세요."
                )

            now = _utc_now()
            new_used = min(limit, used + inc) if tier == "free" and credits < 1 else used + inc
            conn.execute(
                "UPDATE workspace_accounts SET free_preview_used = ?, updated_at = ? WHERE workspace_id = ?",
                (new_used, now, ws_id),
            )
            updated = conn.execute(
                "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            assert updated is not None
            account = self._format_account(conn, updated)
            conn.execute("COMMIT")
            return account
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def deduct_pack_credit(
        self,
        workspace_id: str | None = None,
        *,
        cost: int = FULL_PACK_EXPORT_CREDIT_COST,
        reason: str = "24종 풀세트 내보내기",
        reference_id: str = "",
    ) -> dict[str, Any]:
        """24종 풀세트 내보내기 시 1팩 크레딧 차감 (Pro Monthly는 무제한 0 차감)."""
        ws_id = _normalize_workspace_id(workspace_id)
        debit = max(1, int(cost))
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._ensure_account_tx(conn, ws_id)
            tier = row["plan_tier"]
            credits = int(row["pack_credits"])
            now = _utc_now()

            if tier == "pro_monthly":
                conn.execute(
                    """
                    INSERT INTO credit_ledger (
                        id, workspace_id, event_type, delta_credits, balance_after,
                        amount_krw, reference_id, note, created_at
                    ) VALUES (?, ?, 'pro_export_usage', 0, ?, 0, ?, ?, ?)
                    """,
                    (uuid.uuid4().hex, ws_id, credits, reference_id, f"[Pro 무제한] {reason}", now),
                )
            else:
                if credits < debit:
                    conn.execute("ROLLBACK")
                    raise InsufficientCreditsError(
                        f"24종 풀세트 내보내기에 {debit}팩 크레딧이 필요합니다. (현재 보유: {credits}팩)"
                    )
                new_balance = credits - debit
                conn.execute(
                    "UPDATE workspace_accounts SET pack_credits = ?, updated_at = ? WHERE workspace_id = ?",
                    (new_balance, now, ws_id),
                )
                conn.execute(
                    """
                    INSERT INTO credit_ledger (
                        id, workspace_id, event_type, delta_credits, balance_after,
                        amount_krw, reference_id, note, created_at
                    ) VALUES (?, ?, 'pack_export_deduct', ?, ?, 0, ?, ?, ?)
                    """,
                    (uuid.uuid4().hex, ws_id, -debit, new_balance, reference_id, reason, now),
                )

            updated = conn.execute(
                "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            assert updated is not None
            account = self._format_account(conn, updated)
            conn.execute("COMMIT")
            return account
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def redeem_coupon(self, workspace_id: str | None, code: str) -> dict[str, Any]:
        """데모 쿠폰 적용 (워크스페이스당 1회 멱등 지급, ₩0)."""
        ws_id = _normalize_workspace_id(workspace_id)
        norm_code = str(code or "").strip().upper()
        coupon = COUPON_CATALOG.get(norm_code)
        if coupon is None:
            raise InvalidCouponError("유효하지 않은 쿠폰 코드입니다. 체험용 코드 'EMOTICON2026'을 입력해보세요.")

        credits_to_add = int(coupon["credits"])
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._ensure_account_tx(conn, ws_id)

            existing = conn.execute(
                "SELECT 1 FROM coupon_redemptions WHERE workspace_id = ? AND coupon_code = ?",
                (ws_id, norm_code),
            ).fetchone()
            if existing is not None:
                conn.execute("ROLLBACK")
                raise CouponAlreadyRedeemedError(
                    f"쿠폰 '{norm_code}'은(는) 이미 이 워크스페이스에서 사용 완료되었습니다."
                )

            now = _utc_now()
            new_balance = int(row["pack_credits"]) + credits_to_add
            new_tier = "pro_monthly" if row["plan_tier"] == "pro_monthly" else "credit_pack"

            conn.execute(
                """
                UPDATE workspace_accounts
                SET pack_credits = ?, plan_tier = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (new_balance, new_tier, now, ws_id),
            )
            conn.execute(
                """
                INSERT INTO coupon_redemptions (workspace_id, coupon_code, credits_granted, redeemed_at)
                VALUES (?, ?, ?, ?)
                """,
                (ws_id, norm_code, credits_to_add, now),
            )
            conn.execute(
                """
                INSERT INTO credit_ledger (
                    id, workspace_id, event_type, delta_credits, balance_after,
                    amount_krw, reference_id, note, created_at
                ) VALUES (?, ?, 'coupon_redeem', ?, ?, 0, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    ws_id,
                    credits_to_add,
                    new_balance,
                    norm_code,
                    coupon["label"],
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            assert updated is not None
            account = self._format_account(conn, updated)
            conn.execute("COMMIT")
            return {
                "ok": True,
                "coupon_code": norm_code,
                "credits_granted": credits_to_add,
                "amount_krw": 0,
                "message": f"쿠폰 '{norm_code}' 적용 완료! +{credits_to_add}팩 크레딧이 ₩0으로 지급되었습니다.",
                "account": account,
            }
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    def create_checkout_order(
        self,
        workspace_id: str | None,
        plan_id: str,
        *,
        provider: str = "toss_payments",
    ) -> dict[str, Any]:
        """PG 연동 준비(Toss Payments / PortOne) 주문 생성.

        환경변수에 실제 PG 키가 없으면 안전한 데모/샌드박스 주문 ID만 발급하며
        실제 결제를 청구하지 않는다.
        """
        ws_id = _normalize_workspace_id(workspace_id)
        plan = PLAN_MAP.get(str(plan_id or "").strip())
        if plan is None or plan["id"] == "free":
            raise InvalidPlanError("결제 가능한 유료 플랜(credit_pack 또는 pro_monthly)을 선택해주세요.")

        pg_provider = provider if provider in SUPPORTED_PG_PROVIDERS else "toss_payments"
        pg_configured = is_live_pg_configured(pg_provider)
        mode = "live" if pg_configured else "sandbox"
        prefix = "ord_live_" if pg_configured else "ord_sandbox_"
        order_id = f"{prefix}{uuid.uuid4().hex[:16]}"
        status = "pending_pg" if pg_configured else "ready_sandbox"
        amount_krw = int(plan["price_krw"])
        now = _utc_now()

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._ensure_account_tx(conn, ws_id)
            conn.execute(
                """
                INSERT INTO checkout_orders (
                    order_id, workspace_id, plan_id, provider, mode, amount_krw, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (order_id, ws_id, plan["id"], pg_provider, mode, amount_krw, status, now),
            )
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

        return {
            "order_id": order_id,
            "workspace_id": ws_id,
            "plan_id": plan["id"],
            "plan_name": plan["name"],
            "amount_krw": amount_krw,
            "currency": "KRW",
            "provider": pg_provider,
            "mode": mode,
            "pg_configured": pg_configured,
            "status": status,
            "created_at": now,
            "message": (
                "PG 결제창 연동 준비가 완료되었습니다."
                if pg_configured
                else "안전한 데모/샌드박스 모드입니다. 실제 결제는 청구되지 않으며, 'EMOTICON2026' 쿠폰으로 무료 체험할 수 있습니다."
            ),
        }

    def activate_plan_for_workspace(
        self,
        workspace_id: str | None,
        plan_id: str,
        *,
        reference_id: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        """결제 승인 웹훅 또는 테스트용 플랜 활성화 / 크레딧 지급."""
        ws_id = _normalize_workspace_id(workspace_id)
        plan = PLAN_MAP.get(str(plan_id or "").strip())
        if plan is None:
            raise InvalidPlanError(f"알 수 없는 플랜입니다: {plan_id!r}")

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self._ensure_account_tx(conn, ws_id)
            now = _utc_now()
            credits = int(row["pack_credits"])
            delta = int(plan["pack_credits"] or 0)
            new_balance = credits + delta
            new_tier = plan["tier"]

            conn.execute(
                """
                UPDATE workspace_accounts
                SET plan_tier = ?, pack_credits = ?, updated_at = ?
                WHERE workspace_id = ?
                """,
                (new_tier, new_balance, now, ws_id),
            )
            conn.execute(
                """
                INSERT INTO credit_ledger (
                    id, workspace_id, event_type, delta_credits, balance_after,
                    amount_krw, reference_id, note, created_at
                ) VALUES (?, ?, 'plan_activate', ?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    ws_id,
                    delta,
                    new_balance,
                    int(plan["price_krw"]),
                    reference_id,
                    note or f"{plan['name']} 활성화",
                    now,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM workspace_accounts WHERE workspace_id = ?",
                (ws_id,),
            ).fetchone()
            assert updated is not None
            account = self._format_account(conn, updated)
            conn.execute("COMMIT")
            return account
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()


def get_pricing_catalog() -> list[dict[str, Any]]:
    """요금제 카탈로그 사본 반환."""
    return [dict(p, features=list(p["features"])) for p in PRICING_PLANS]


def get_credit_ledger_store(db_path: str | Path | None = None) -> CreditLedgerStore:
    """현재 환경변수 또는 기본 경로 기준 크레딧 원장 저장소 반환."""
    return CreditLedgerStore(db_path=db_path)
