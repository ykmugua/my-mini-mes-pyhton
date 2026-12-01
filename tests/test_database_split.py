"""三库拆分与流转锁解锁的回归测试。"""

from __future__ import annotations

from sqlalchemy import text

from py_server import services
from py_server.repositories import product_flow_store
from py_server.repositories.base import (
    with_conn,
    with_product_flow_conn,
    with_report_conn,
)


def _tables(conn) -> set[str]:
    """读取当前 SQLite 文件中的用户表名。"""
    rows = conn.execute(text(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )).fetchall()
    return {str(row[0]) for row in rows}


def test_split_databases_keep_their_own_tables(isolated):
    """配置、流转和测试报告表必须落在各自数据库。"""
    with with_conn() as conn:
        mes_tables = _tables(conn)
    with with_product_flow_conn() as conn:
        flow_tables = _tables(conn)
    with with_report_conn() as conn:
        report_tables = _tables(conn)

    assert {"steps", "devices", "processes", "process_routes"}.issubset(mes_tables)
    assert not {"workpieces", "active_products", "unlock_logs", "test_results", "test_reports"} & mes_tables
    assert {"workpieces", "active_products", "unlock_logs"}.issubset(flow_tables)
    assert not any(name.startswith("F_") for name in flow_tables)
    assert "product_audit_meta" not in flow_tables
    with with_product_flow_conn() as conn:
        route_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(product_route_log)")
        ).fetchall()}
        lock_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(product_lock_log)")
        ).fetchall()}
    assert "flow_table" not in route_columns
    assert "flow_table" not in lock_columns
    assert report_tables == {"TestRecord", "TestRecordDetail"}
    with with_report_conn() as conn:
        record_columns = {row[1] for row in conn.execute(
            text("PRAGMA table_info(TestRecord)")
        ).fetchall()}
    assert "StepNo" not in record_columns


def test_flow_only_lock_is_listed_and_can_be_unlocked(client, isolated):
    """只有 ProductFlow 状态为 lock 时也应进入解锁列表并可留痕解锁。"""
    product_flow_store.upsert_flow(
        barcode="FLOW-LOCK-001",
        componentcode="P1",
        traycode="/",
        board_status="lock",
        step_no="",
        next_step="LOCK",
        device="D1",
        note="test fail",
        changed_at="2026/11/30 15:00:00.000",
    )

    locked = services.list_locked_workpieces()
    assert any(row["barcode"] == "FLOW-LOCK-001" for row in locked)

    result = services.unlock_workpiece(
        "FLOW-LOCK-001",
        "测试员",
        "返修确认",
        True,
        target_step=None,
    )
    assert result["locked"] is False
    overview = product_flow_store.get_overview_by_barcode("FLOW-LOCK-001")
    assert overview and overview["board_status"] == "normal"
    assert services.list_unlock_logs(1)[0]["workpiece"] == "FLOW-LOCK-001"
