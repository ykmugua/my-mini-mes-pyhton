"""产品查询/追溯：新版表结构。"""

from __future__ import annotations

from sqlalchemy import select

from .. import engine as eg
from . import flow_store, log_repo, report_details_store
from .base import Conn, rows_to_dicts, with_read_conn


def list_workpieces(**kwargs) -> list[dict]:
    """工件查询：当前在制 + 流转快照合并。"""
    rows = flow_store.list_active()
    seen = {row["barcode"] for row in rows}
    for overview in flow_store.list_overview():
        if overview["barcode"] in seen:
            continue
        seen.add(overview["barcode"])
        rows.append({
            "workpiece": overview["barcode"],
            "product": overview.get("componentcode") or "",
            "status": "PASS" if overview.get("last_test_result") == "PASS" else "FAIL" if overview.get("last_test_result") else "PENDING",
            "current_device": overview.get("last_report_device") or "",
            "lock_reason": overview.get("last_report_note") or "",
            "updated_at": overview.get("updated_at") or "",
            "board_status": overview.get("board_status") or "",
            "current_step": overview.get("current_step") or "",
        })
    return rows


def get_workpiece(workpiece: str, conn: Conn | None = None) -> dict | None:
    from . import workpiece_repo
    if conn is None:
        with with_read_conn() as own:
            return workpiece_repo.public_workpiece(own, workpiece)
    return workpiece_repo.public_workpiece(conn, workpiece)


def test_history(workpiece: str, conn: Conn | None = None) -> list[dict]:
    return report_details_store.list_reports(workpiece, conn=conn)


def product_route(component_code: str, conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        rows = rows_to_dicts(active.execute(
            select(eg.process_routes).where(eg.process_routes.c.process_code == component_code)
            .order_by(eg.process_routes.c.sequence_no)
        ).fetchall())
        return list(rows)
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def product_info(component_code: str, conn: Conn | None = None) -> dict | None:
    def _query(active: Conn) -> dict | None:
        row = active.execute(select(eg.components).where(eg.components.c.component_code == component_code)).fetchone()
        return dict(row._mapping) if row is not None else None
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def unlock_history(workpiece: str, conn: Conn | None = None) -> list[dict]:
    return [row for row in log_repo.list_unlock_logs(conn=conn, limit=200) if row.get("workpiece") == workpiece]


def distinct_products(conn: Conn | None = None) -> list[str]:
    def _query(active: Conn) -> list[str]:
        rows = active.execute(select(eg.components.c.component_code).where(eg.components.c.enabled == 1)).fetchall()
        return [str(row[0]) for row in rows if row[0]]
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def test_reports_history(workpiece: str, conn: Conn | None = None) -> list[dict]:
    from . import report_repo
    if conn is not None:
        return report_repo.list_reports(workpiece, conn)
    with with_read_conn() as own:
        return report_repo.list_reports(workpiece, own)
