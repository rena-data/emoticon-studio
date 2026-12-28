"""SQLite 영속 프로젝트 워크스페이스 저장소.

기본 DB 경로는 `<repo>/data/workspaces.db`이며, `EMOTICON_WORKSPACE_DB` 환경변수로
재정의할 수 있다. 프로젝트 메타데이터, 캐릭터 DNA JSON, 슬롯 프롬프트/상태,
내보내기 이력, QA 점수 스냅샷을 영속 저장한다.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "workspaces.db"


def _utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _safe_json_loads(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def _safe_json_dumps(value: Any, fallback: Any) -> str:
    try:
        return json.dumps(value if value is not None else fallback, ensure_ascii=False)
    except (TypeError, ValueError):
        return json.dumps(fallback, ensure_ascii=False)


class WorkspaceStore:
    """SQLite 기반 이모티콘 프로젝트 워크스페이스 CRUD 저장소."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        resolved = db_path or os.getenv("EMOTICON_WORKSPACE_DB") or DEFAULT_DB_PATH
        self.db_path = Path(resolved)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspaces (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    style TEXT NOT NULL DEFAULT '',
                    props_json TEXT NOT NULL DEFAULT '[]',
                    character_json TEXT NOT NULL DEFAULT '{}',
                    slots_json TEXT NOT NULL DEFAULT '[]',
                    export_history_json TEXT NOT NULL DEFAULT '[]',
                    qa_snapshots_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_workspaces_updated_at
                ON workspaces (updated_at DESC)
                """
            )

    @staticmethod
    def _row_to_workspace(row: sqlite3.Row) -> dict[str, Any]:
        character = _safe_json_loads(row["character_json"], {})
        slots = _safe_json_loads(row["slots_json"], [])
        props = _safe_json_loads(row["props_json"], [])
        export_history = _safe_json_loads(row["export_history_json"], [])
        qa_snapshots = _safe_json_loads(row["qa_snapshots_json"], [])
        latest_qa = qa_snapshots[-1] if isinstance(qa_snapshots, list) and qa_snapshots else None

        return {
            "id": row["id"],
            "name": row["name"],
            "platform": row["platform"],
            "style": row["style"],
            "props": props if isinstance(props, list) else [],
            "character": character if isinstance(character, dict) else {},
            "slots": slots if isinstance(slots, list) else [],
            "export_history": export_history if isinstance(export_history, list) else [],
            "qa_snapshots": qa_snapshots if isinstance(qa_snapshots, list) else [],
            "latest_qa": latest_qa,
            "notes": row["notes"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _row_to_summary(row: sqlite3.Row) -> dict[str, Any]:
        character = _safe_json_loads(row["character_json"], {})
        slots = _safe_json_loads(row["slots_json"], [])
        export_history = _safe_json_loads(row["export_history_json"], [])
        qa_snapshots = _safe_json_loads(row["qa_snapshots_json"], [])
        latest_qa = qa_snapshots[-1] if isinstance(qa_snapshots, list) and qa_snapshots else None
        char_name = ""
        if isinstance(character, dict):
            char_name = str(character.get("name") or character.get("species_type") or "")

        return {
            "id": row["id"],
            "name": row["name"],
            "platform": row["platform"],
            "style": row["style"],
            "character_name": char_name,
            "slot_count": len(slots) if isinstance(slots, list) else 0,
            "export_count": len(export_history) if isinstance(export_history, list) else 0,
            "latest_qa_score": latest_qa.get("score") if isinstance(latest_qa, dict) else None,
            "latest_qa_grade": latest_qa.get("grade") if isinstance(latest_qa, dict) else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_workspaces(self, limit: int = 50) -> list[dict[str, Any]]:
        clamped = max(1, min(int(limit), 200))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM workspaces ORDER BY updated_at DESC LIMIT ?",
                (clamped,),
            ).fetchall()
        return [self._row_to_summary(r) for r in rows]

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        if not workspace_id or not isinstance(workspace_id, str):
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workspaces WHERE id = ?",
                (workspace_id,),
            ).fetchone()
        return self._row_to_workspace(row) if row else None

    def create_or_update_workspace(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = _utc_now()
        raw_id = payload.get("id")
        workspace_id = str(raw_id).strip() if isinstance(raw_id, str) and raw_id.strip() else uuid.uuid4().hex

        existing = self.get_workspace(workspace_id)
        created_at = existing["created_at"] if existing else now

        character = payload.get("character")
        if not isinstance(character, dict):
            character = existing["character"] if existing else {}

        raw_name = payload.get("name")
        if isinstance(raw_name, str) and raw_name.strip():
            name = raw_name.strip()[:120]
        elif existing and existing.get("name"):
            name = existing["name"]
        else:
            fallback_char = str(character.get("name") or character.get("species_type") or "").strip()
            name = f"{fallback_char} 워크스페이스" if fallback_char else "새 이모티콘 워크스페이스"

        platform = str(payload.get("platform") or (existing["platform"] if existing else "kakao_static")).strip()
        style = str(payload.get("style") if payload.get("style") is not None else (existing["style"] if existing else "")).strip()
        props = payload.get("props") if isinstance(payload.get("props"), list) else (existing["props"] if existing else [])
        slots = payload.get("slots") if isinstance(payload.get("slots"), list) else (existing["slots"] if existing else [])

        # export_history / qa_snapshots: 전체 교체 또는 신규 항목 추가 지원
        export_history = (
            payload["export_history"]
            if isinstance(payload.get("export_history"), list)
            else (list(existing["export_history"]) if existing else [])
        )
        if isinstance(payload.get("export_event"), dict):
            ev = dict(payload["export_event"])
            ev.setdefault("ts", now)
            export_history.append(ev)

        qa_snapshots = (
            payload["qa_snapshots"]
            if isinstance(payload.get("qa_snapshots"), list)
            else (list(existing["qa_snapshots"]) if existing else [])
        )
        if isinstance(payload.get("qa_snapshot"), dict):
            snap = dict(payload["qa_snapshot"])
            snap.setdefault("ts", now)
            qa_snapshots.append(snap)

        notes = str(payload.get("notes") if payload.get("notes") is not None else (existing["notes"] if existing else ""))[:2000]

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO workspaces (
                    id, name, platform, style, props_json, character_json,
                    slots_json, export_history_json, qa_snapshots_json,
                    notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    platform = excluded.platform,
                    style = excluded.style,
                    props_json = excluded.props_json,
                    character_json = excluded.character_json,
                    slots_json = excluded.slots_json,
                    export_history_json = excluded.export_history_json,
                    qa_snapshots_json = excluded.qa_snapshots_json,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    workspace_id,
                    name,
                    platform,
                    style,
                    _safe_json_dumps(props, []),
                    _safe_json_dumps(character, {}),
                    _safe_json_dumps(slots, []),
                    _safe_json_dumps(export_history[-50:], []),
                    _safe_json_dumps(qa_snapshots[-30:], []),
                    notes,
                    created_at,
                    now,
                ),
            )

        saved = self.get_workspace(workspace_id)
        assert saved is not None
        return saved

    def append_qa_snapshot(self, workspace_id: str, snapshot: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_workspace(workspace_id)
        if not existing:
            return None
        return self.create_or_update_workspace({"id": workspace_id, "qa_snapshot": snapshot})

    def append_export_event(self, workspace_id: str, event: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_workspace(workspace_id)
        if not existing:
            return None
        return self.create_or_update_workspace({"id": workspace_id, "export_event": event})

    def delete_workspace(self, workspace_id: str) -> bool:
        if not workspace_id or not isinstance(workspace_id, str):
            return False
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
            return cur.rowcount > 0


def get_workspace_store(db_path: str | Path | None = None) -> WorkspaceStore:
    """현재 환경변수(EMOTICON_WORKSPACE_DB) 또는 기본 경로 기준 저장소 인스턴스 반환."""
    return WorkspaceStore(db_path=db_path)
