"""开放变量旧存储迁移：整份 JSON / 旧 variables 表 -> key1/key2/key3 表。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from .. import db, engine as eg
from .base import Conn, with_conn


def _flatten(prefix: list[str], value: Any, rows: list[tuple[str, str, str, str]]) -> None:
    """把三层 JSON 展平成 key1/key2/key3/value_json。"""
    if len(prefix) >= 3:
        keys = (prefix + ["", "", ""])[:3]
        rows.append((keys[0], keys[1], keys[2], json.dumps(value, ensure_ascii=False)))
        return
    if isinstance(value, dict):
        for key, child in value.items():
            _flatten(prefix + [str(key)], child, rows)
        return
    keys = (prefix + ["", "", ""])[:3]
    rows.append((keys[0], keys[1], keys[2], json.dumps(value, ensure_ascii=False)))


def migrate_legacy_storage(*, conn: Conn | None = None) -> int:
    """把旧整份 JSON 或旧变量表迁移到新版 variables 表。"""
    def _run(active: Conn) -> int:
        has_legacy_store = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='app_data_store'")
        ).fetchone() is not None
        has_variables = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='variables'")
        ).fetchone() is not None
        if not has_variables:
            return 0
        cols = {str(row[1]) for row in active.execute(text("PRAGMA table_info(variables)")).fetchall()}
        if "key1" not in cols:
            active.execute(text("ALTER TABLE variables RENAME TO variables_legacy"))
            active.execute(text("""
                CREATE TABLE variables (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key1 TEXT NOT NULL,
                    key2 TEXT NOT NULL DEFAULT '',
                    key3 TEXT NOT NULL DEFAULT '',
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT '',
                    deleted INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(key1, key2, key3)
                )
            """))
            legacy_rows = active.execute(text("SELECT name, value, updated_at FROM variables_legacy")).fetchall()
            for row in legacy_rows:
                parts = str(row[0] or "").split(".")
                keys = (parts + ["", "", ""])[:3]
                active.execute(text("""
                    INSERT OR REPLACE INTO variables
                        (key1, key2, key3, value_json, updated_at, deleted)
                    VALUES (:k1, :k2, :k3, :value, :updated, 0)
                """), {
                    "k1": keys[0], "k2": keys[1], "k3": keys[2],
                    "value": row[1] or "null", "updated": row[2] or "",
                })
            active.execute(text("DROP TABLE variables_legacy"))
        if has_legacy_store:
            legacy = active.execute(text("SELECT data_json FROM app_data_store WHERE id=1")).fetchone()
            if legacy is not None:
                try:
                    document = json.loads(legacy[0])
                except (TypeError, ValueError):
                    document = {}
                rows: list[tuple[str, str, str, str]] = []
                for key, value in document.items() if isinstance(document, dict) else []:
                    _flatten([str(key)], value, rows)
                now = db.utc_now_iso()
                for key1, key2, key3, value_json in rows:
                    active.execute(text("""
                        INSERT OR REPLACE INTO variables
                            (key1, key2, key3, value_json, updated_at, deleted)
                        VALUES (:k1, :k2, :k3, :value, :updated, 0)
                    """), {
                        "k1": key1, "k2": key2, "k3": key3,
                        "value": value_json, "updated": now,
                    })
            active.execute(text("DROP TABLE app_data_store"))
        if active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='variable_logs'")
        ).fetchone() is not None:
            active.execute(text("DROP TABLE variable_logs"))
        return 0
    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
