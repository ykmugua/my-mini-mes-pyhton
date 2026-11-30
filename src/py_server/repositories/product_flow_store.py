"""产品流转库：ProductFlow.db（当前在制、总览和统一流转/锁定日志）。

状态枚举：normal / lock / final
时间格式：yyyy/M/D HH:mm:ss.SSS（业务时区）
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from .. import config, db
from ..constants import PRODUCT_OVERVIEW_COLUMNS

from sqlalchemy import text

from .. import config, engine as eg

TERMINAL_BOARD_STATUSES = frozenset({"lock", "final"})


def _eng():
    """执行 eng。"""
    return eg.get_product_flow_engine()


def _raw_connection(conn: Any | None):
    """取得包装连接对应的底层 SQLAlchemy Connection。"""
    return getattr(conn, "raw", conn)


@contextmanager
def _transaction(conn: Any | None = None) -> Iterator[Any]:
    """复用调用方事务；未传入连接时才自行开启 ProductFlow.db 事务。"""
    raw = _raw_connection(conn)
    if raw is not None:
        yield raw
        return
    with _eng().begin() as own_conn:
        yield own_conn


@contextmanager
def _read_connection(conn: Any | None = None) -> Iterator[Any]:
    """复用调用方连接；未传入连接时开启只读连接。"""
    raw = _raw_connection(conn)
    if raw is not None:
        yield raw
        return
    with _eng().connect() as own_conn:
        yield own_conn


def normalize_time(value: str) -> str:
    """统一转成 yyyy/M/D HH:mm:ss.SSS（业务时区）。"""
    if not value:
        return db.utc_now_iso()
    parsed = db.parse_ts(value)
    return db.format_time(parsed) if parsed else str(value)


def _columns(conn, table: str) -> list[str]:
    """执行 columns。"""
    return [row[1] for row in conn.execute(text(f"PRAGMA table_info(\"{table}\")")).fetchall()]


def _event_type(*, device: str, board_status: str, note: str) -> str:
    """根据流转事件内容归类。"""
    device_text = str(device or "")
    status = str(board_status or "")
    note_text = str(note or "")
    if device_text == "手动入站":
        return "INBOUND"
    if device_text == "手动解锁" or "解锁" in note_text:
        return "UNLOCK"
    if device_text in {"托盘解绑", "载具解绑", "工件下线", "产品下线", "测试终态自动解绑", "工件释放", "测试终态自动释放"}:
        return "OFFLINE"
    if status == "lock" or note_text == "test fail":
        return "LOCK"
    if status == "final":
        return "FINAL"
    if note_text == "test pass":
        return "TEST_PASS"
    return "EVENT"


def _ensure_audit_tables(conn) -> None:
    """创建统一流转与锁定日志。"""
    route_ddl = """CREATE TABLE product_route_log (
        id INTEGER PRIMARY KEY,
        barcode TEXT NOT NULL,
        event_type TEXT NOT NULL,
        board_status TEXT NOT NULL,
        step_no TEXT NOT NULL,
        next_step TEXT NOT NULL,
        device TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        changed_at TEXT NOT NULL
    )"""
    lock_ddl = """CREATE TABLE product_lock_log (
        id INTEGER PRIMARY KEY,
        barcode TEXT NOT NULL,
        lock_status TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        device TEXT NOT NULL DEFAULT '',
        changed_at TEXT NOT NULL
    )"""
    route_target = ["id", "barcode", "event_type", "board_status", "step_no",
                    "next_step", "device", "note", "changed_at"]
    lock_target = ["id", "barcode", "lock_status", "reason", "device", "changed_at"]
    for table, ddl, target in (
        ("product_route_log", route_ddl, route_target),
        ("product_lock_log", lock_ddl, lock_target),
    ):
        exists = conn.execute(text(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=:name"
        ), {"name": table}).scalar()
        if not exists:
            conn.execute(text(ddl))
            continue
        columns = _columns(conn, table)
        if columns != target:
            rows = [dict(row._mapping) for row in conn.execute(text(f'SELECT * FROM "{table}"')).fetchall()]
            conn.execute(text(f'DROP TABLE "{table}"'))
            conn.execute(text(ddl))
            for row in rows:
                values = {name: row.get(name) for name in target if name != "id"}
                if row.get("id") is not None:
                    values["id"] = row["id"]
                names = ", ".join(values)
                placeholders = ", ".join(f":{name}" for name in values)
                conn.execute(text(f'INSERT INTO "{table}" ({names}) VALUES ({placeholders})'), values)
        conn.execute(text(
            f'CREATE INDEX IF NOT EXISTS "idx_{table}_barcode" ON "{table}"(barcode)'
        ))


def _append_route_log(conn, *, barcode: str, board_status: str,
                      step_no: str, next_step: str, device: str, note: str,
                      changed_at: str) -> None:
    """追加统一流转事件。"""
    event = _event_type(device=device, board_status=board_status, note=note)
    conn.execute(text("""
        INSERT INTO product_route_log
        (barcode, event_type, board_status, step_no, next_step,
         device, note, changed_at)
        VALUES
        (:barcode, :event_type, :board_status, :step_no, :next_step,
         :device, :note, :changed_at)
    """), {
        "barcode": barcode,
        "event_type": event,
        "board_status": str(board_status or ""),
        "step_no": str(step_no or ""),
        "next_step": str(next_step or ""),
        "device": str(device or ""),
        "note": str(note or ""),
        "changed_at": changed_at,
    })
    if event in {"LOCK", "UNLOCK"}:
        conn.execute(text("""
            INSERT INTO product_lock_log
            (barcode, lock_status, reason, device, changed_at)
            VALUES (:barcode, :lock_status, :reason, :device, :changed_at)
        """), {
            "barcode": barcode,
            "lock_status": "LOCKED" if event == "LOCK" else "UNLOCKED",
            "reason": str(note or ""),
            "device": str(device or ""),
            "changed_at": changed_at,
        })


_OVERVIEW_TABLE_COLUMNS = ("id", *PRODUCT_OVERVIEW_COLUMNS)


def _create_overview_table(conn) -> None:
    """按目标列顺序创建 product_overview 与唯一索引。"""
    conn.execute(text("""
        CREATE TABLE product_overview (
            id INTEGER PRIMARY KEY,
            barcode TEXT NOT NULL,
            componentcode TEXT NOT NULL,
            process_code TEXT NOT NULL DEFAULT '',
            traycode TEXT NOT NULL DEFAULT '/',
            tray_slot TEXT NOT NULL DEFAULT '/',
            board_status TEXT NOT NULL,
            current_step TEXT NOT NULL,
            last_report_device TEXT NOT NULL,
            last_report_note TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL
        )
    """))
    conn.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_product_overview_barcode ON product_overview(barcode)"
    ))


def ensure_overview_table(conn: Any | None = None) -> None:
    """确保 product_overview 存在且列顺序正确；旧结构自动重建并保留数据。"""
    with _transaction(conn) as write_conn:
        exists = write_conn.execute(text(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='product_overview'"
        )).scalar()
        if not exists:
            _create_overview_table(write_conn)
        elif _columns(write_conn, "product_overview") == list(_OVERVIEW_TABLE_COLUMNS):
            write_conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_product_overview_barcode ON product_overview(barcode)"
            ))
        else:
            alias = {"current_device": "last_report_device"}
            rows = [dict(row._mapping) for row in write_conn.execute(text("SELECT * FROM product_overview")).fetchall()]
            normalized = []
            for row in rows:
                item = {alias.get(key, key): value for key, value in row.items()}
                normalized.append(item)
            write_conn.execute(text("DROP TABLE product_overview"))
            _create_overview_table(write_conn)
            for row in normalized:
                values = {
                    "barcode": str(row.get("barcode") or ""),
                    "componentcode": str(row.get("componentcode") or ""),
                    "process_code": str(row.get("process_code") or ""),
                    "traycode": str(row.get("traycode") or ""),
                    "tray_slot": str(row.get("tray_slot") or "/"),
                    "board_status": str(row.get("board_status") or "normal"),
                    "current_step": str(row.get("current_step") or ""),
                    "last_report_device": str(row.get("last_report_device") or ""),
                    "last_report_note": str(row.get("last_report_note") or ""),
                    "updated_at": str(row.get("updated_at") or db.utc_now_iso()),
                }
                if row.get("id") is not None:
                    values["id"] = row["id"]
                columns = ", ".join(values)
                placeholders = ", ".join(f":{key}" for key in values)
                write_conn.execute(
                    text(f"INSERT INTO product_overview ({columns}) VALUES ({placeholders})"),
                    values,
                )
        _ensure_audit_tables(write_conn)


def upsert_flow(
    *,
    barcode: str,
    componentcode: str,
    traycode: str | None = None,
    board_status: str,
    step_no: str,
    next_step: str,
    overview_step_no: str | None = None,
    device: str,
    note: str = "",
    changed_at: str,
    conn: Any | None = None,
) -> None:
    """写一行流转记录，并更新总览表当前状态。"""
    ensure_overview_table(conn=conn)
    ts = normalize_time(changed_at)
    overview_step = str(overview_step_no if overview_step_no is not None else step_no)
    with _transaction(conn) as write_conn:
        _append_route_log(
            write_conn,
            barcode=barcode,
            board_status=board_status,
            step_no=str(step_no),
            next_step=str(next_step or ""),
            device=str(device or ""),
            note=str(note or ""),
            changed_at=ts,
        )
        existing = write_conn.execute(
            text(
                "SELECT id, traycode FROM product_overview "
                "WHERE barcode = :bc"
            ),
            {"bc": barcode},
        ).fetchone()
        effective_traycode = (
            str(existing._mapping["traycode"] or "")
            if existing is not None
            else ""
        )
        if traycode is not None and str(traycode).strip():
            effective_traycode = str(traycode).strip()
        if existing is None:
            write_conn.execute(text("""
                INSERT INTO product_overview
                (barcode, componentcode, traycode, board_status, current_step, last_report_device,
                 last_report_note, updated_at)
                VALUES (:bc, :cc, :tc, :bs, :step, :dev, :note, :ts)
            """), {
                "bc": barcode, "cc": componentcode or "", "tc": effective_traycode,
                "bs": board_status,
                "step": overview_step, "dev": device or "", "note": str(note or ""),
                "ts": ts,
            })
        else:
            if traycode is None:
                write_conn.execute(text("""
                    UPDATE product_overview
                    SET componentcode=:cc, board_status=:bs, current_step=:step,
                        last_report_device=:dev, last_report_note=:note,
                        updated_at=:ts
                    WHERE barcode=:bc
                """), {
                    "bc": barcode, "cc": componentcode or "", "bs": board_status,
                    "step": overview_step, "dev": device or "", "note": str(note or ""),
                    "ts": ts,
                })
            else:
                write_conn.execute(text("""
                    UPDATE product_overview
                    SET componentcode=:cc, traycode=:tc, board_status=:bs, current_step=:step,
                        last_report_device=:dev, last_report_note=:note,
                        updated_at=:ts
                    WHERE barcode=:bc
                """), {
                    "bc": barcode, "cc": componentcode or "",
                    "tc": effective_traycode,
                    "bs": board_status, "step": overview_step, "dev": device or "",
                    "note": str(note or ""), "ts": ts,
                })
        if board_status in TERMINAL_BOARD_STATUSES and effective_traycode:
            write_conn.execute(
                text("""
                    UPDATE product_overview
                    SET traycode = ''
                    WHERE barcode = :bc
                """),
                {"bc": barcode},
            )


def list_overview(
    barcode: str | None = None,
    componentcode: str | None = None,
    traycode: str | None = None,
    tray_slot: str | None = None,
    device: str | None = None,
    board_status: str | None = None,
    current_step: str | None = None,
    process_code: str | None = None,
    conn: Any | None = None,
) -> list[dict]:
    """列出overview。"""
    ensure_overview_table(conn=conn)
    conds = []
    params = {}
    if barcode:
        conds.append("barcode LIKE :bc")
        params["bc"] = f"%{barcode}%"
    if componentcode:
        conds.append("componentcode = :cc")
        params["cc"] = componentcode
    if traycode:
        conds.append("traycode = :tc")
        params["tc"] = traycode
    if tray_slot:
        conds.append("tray_slot = :slot")
        params["slot"] = tray_slot
    if device:
        conds.append("last_report_device = :dev")
        params["dev"] = device
    if board_status:
        conds.append("board_status = :bs")
        params["bs"] = board_status
    if current_step:
        conds.append("current_step = :step")
        params["step"] = str(current_step)
    if process_code:
        conds.append("process_code = :pc")
        params["pc"] = str(process_code)
    sql = "SELECT * FROM product_overview"
    if conds:
        sql += " WHERE " + " AND ".join(conds)
    sql += " ORDER BY id DESC"
    with _read_connection(conn) as read_conn:
        result = read_conn.execute(text(sql), params)
        return [dict(row._mapping) for row in result.fetchall()]


def rename_componentcode(old_value: str, new_value: str, *, conn: Any | None = None) -> int:
    """同步更新当前入线总览中的组件号；不修改测试报告。"""
    ensure_overview_table(conn=conn)
    with _transaction(conn) as write_conn:
        result = write_conn.execute(
            text("UPDATE product_overview SET componentcode = :new WHERE componentcode = :old"),
            {"new": new_value, "old": old_value},
        )
        return int(result.rowcount or 0)


def get_overview_by_barcode(barcode: str, *, conn: Any | None = None) -> dict | None:
    """精确查询单个产品的产品流转总览。"""
    ensure_overview_table(conn=conn)
    with _read_connection(conn) as read_conn:
        row = read_conn.execute(
            text("SELECT * FROM product_overview WHERE barcode = :bc"),
            {"bc": barcode},
        ).fetchone()
        return dict(row._mapping) if row is not None else None


def delete_product(barcode: str) -> dict | None:
    """结束产品当前流转，但保留总览行和全部流转历史。"""
    data = get_overview_by_barcode(barcode)
    if data is None:
        return None
    close_workpiece_flow(
        barcode,
        device="产品下线",
        note="产品下线，保留流转历史",
        changed_at=db.utc_now_iso(),
    )
    return data


def delete_tray(traycode: str) -> list[dict]:
    """结束托盘下产品的当前流转，但保留总览行和全部流转历史。"""
    rows = list_overview(traycode=traycode)
    if not rows:
        return []
    close_tray_flow(
        traycode,
        device="载具解绑",
        note="载具解绑，保留流转历史",
        changed_at=db.utc_now_iso(),
    )
    return rows


def create_inbound(rows: list[dict], *, changed_at: str, conn: Any | None = None) -> None:
    """批量创建手动入站记录；写总览与统一流转日志。"""
    if not rows:
        return
    ensure_overview_table(conn=conn)
    ts = normalize_time(changed_at)
    with _transaction(conn) as write_conn:
        for row in rows:
            barcode = str(row["barcode"])
            _append_route_log(
                write_conn,
                barcode=barcode,
                board_status=str(row["board_status"]),
                step_no=str(row["step_no"]),
                next_step=str(row.get("next_step") or ""),
                device=str(row.get("device") or ""),
                note=str(row.get("note") or ""),
                changed_at=ts,
            )
            params = {
                "barcode": barcode,
                "componentcode": str(row["componentcode"]),
                "process_code": str(row.get("process_code") or ""),
                "traycode": str(row.get("traycode") or ""),
                "tray_slot": str(row.get("tray_slot") or "/"),
                "board_status": str(row["board_status"]),
                "step_no": str(row["step_no"]),
                "device": str(row.get("device") or ""),
                "note": str(row.get("note") or ""),
                "changed_at": ts,
            }
            exists = write_conn.execute(
                text("SELECT 1 FROM product_overview WHERE barcode = :barcode"),
                {"barcode": barcode},
            ).fetchone()
            if exists is None:
                write_conn.execute(text("""
                    INSERT INTO product_overview
                    (barcode, componentcode, process_code, traycode, tray_slot, board_status, current_step,
                     last_report_device, last_report_note, updated_at)
                    VALUES
                    (:barcode, :componentcode, :process_code, :traycode, :tray_slot, :board_status, :step_no,
                     :device, :note, :changed_at)
                """), params)
            else:
                write_conn.execute(text("""
                    UPDATE product_overview
                    SET componentcode=:componentcode,
                        process_code=:process_code,
                        traycode=:traycode,
                        tray_slot=:tray_slot,
                        board_status=:board_status,
                        current_step=:step_no,
                        last_report_device=:device,
                        last_report_note=:note,
                        updated_at=:changed_at
                    WHERE barcode=:barcode
                """), params)


def close_tray_flow(
    traycode: str,
    *,
    device: str,
    note: str,
    changed_at: str,
    conn: Any | None = None,
) -> list[dict]:
    """结束托盘下产品的当前流转：追加历史并保留总览行。"""
    ensure_overview_table(conn=conn)
    ts = normalize_time(changed_at)
    with _transaction(conn) as write_conn:
        rows = write_conn.execute(
            text("SELECT * FROM product_overview WHERE traycode = :tc ORDER BY id"),
            {"tc": traycode},
        ).fetchall()
        affected = [dict(row._mapping) for row in rows]
        for row in affected:
            barcode = str(row.get("barcode") or "")
            if barcode:
                _append_route_log(
                    write_conn,
                    barcode=barcode,
                    board_status=str(row.get("board_status") or "normal"),
                    step_no=str(row.get("current_step") or ""),
                    next_step="",
                    device=device,
                    note=note,
                    changed_at=ts,
                )
        if affected:
            write_conn.execute(
                text("""
                    UPDATE product_overview
                    SET traycode='',
                        last_report_device=:device,
                        last_report_note=:note,
                        updated_at=:ts
                    WHERE traycode=:tc
                """),
                {"tc": traycode, "device": device, "note": note, "ts": ts},
            )
        return affected


def close_workpiece_flow(
    barcode: str,
    *,
    device: str,
    note: str,
    changed_at: str,
    conn: Any | None = None,
) -> dict | None:
    """结束单个工件的当前流转：追加历史并保留总览行。"""
    ensure_overview_table(conn=conn)
    ts = normalize_time(changed_at)
    with _transaction(conn) as write_conn:
        row = write_conn.execute(
            text("SELECT * FROM product_overview WHERE barcode = :bc"),
            {"bc": barcode},
        ).fetchone()
        if row is None:
            return None
        data = dict(row._mapping)
        if barcode:
            _append_route_log(
                write_conn,
                barcode=barcode,
                board_status=str(data.get("board_status") or "normal"),
                step_no=str(data.get("current_step") or ""),
                next_step="",
                device=device,
                note=note,
                changed_at=ts,
            )
        write_conn.execute(
            text("""
                UPDATE product_overview
                SET traycode='',
                    last_report_device=:device,
                    last_report_note=:note,
                    updated_at=:ts
                WHERE barcode=:bc
            """),
            {"bc": barcode, "device": device, "note": note, "ts": ts},
        )
        return data


def _unbind_tray_in_conn(
    conn,
    *,
    traycode: str,
) -> list[dict]:
    """仅解除托盘绑定，不写入产品流转或产品查询字段。"""
    affected: list[dict] = []
    rows = conn.execute(
        text("SELECT * FROM product_overview WHERE traycode = :tc ORDER BY id"),
        {"tc": traycode},
    ).fetchall()
    for raw in rows:
        row = dict(raw._mapping)
        conn.execute(text("""
            UPDATE product_overview
            SET traycode = ''
            WHERE barcode = :barcode
        """), {
            "barcode": row["barcode"],
        })
        affected.append(row)
    return affected


def unbind_tray(*, traycode: str, operator: str, changed_at: str, conn: Any | None = None) -> list[dict]:
    """解除托盘与当前所有产品的绑定，不写入产品流转记录。"""
    ensure_overview_table(conn=conn)
    with _transaction(conn) as write_conn:
        return _unbind_tray_in_conn(
            write_conn,
            traycode=traycode,
        )


def restore_last_report_from_flow(*, barcode: str, changed_at: str, conn: Any | None = None) -> bool:
    """从产品流转明细恢复被托盘操作覆盖的最近设备/说明。"""
    ensure_overview_table(conn=conn)
    with _transaction(conn) as write_conn:
        row = write_conn.execute(text("""
            SELECT device, note, changed_at
            FROM product_route_log
            WHERE barcode = :barcode
              AND device NOT IN ('托盘解绑', '托盘自动解绑')
            ORDER BY changed_at DESC, id DESC
            LIMIT 1
        """), {"barcode": barcode}).fetchone()
        if row is None:
            return False
        write_conn.execute(text("""
            UPDATE product_overview
            SET last_report_device = :device,
                last_report_note = :note,
                updated_at = :changed_at
            WHERE barcode = :barcode
        """), {
            "barcode": barcode,
            "device": str(row[0] or ""),
            "note": str(row[1] or ""),
            "changed_at": str(row[2] or changed_at),
        })
        return True


def purge_tray_events_from_flow_details() -> int:
    """历史流转禁止删除；保留兼容返回值 0。"""
    return 0


def auto_unbind_terminal_trays(*, changed_at: str, conn: Any | None = None) -> list[str]:
    """一次性清理规则上线前仍绑定在 LOCK/END 产品上的托盘。"""
    ensure_overview_table(conn=conn)
    with _transaction(conn) as write_conn:
        rows = write_conn.execute(text("""
            SELECT DISTINCT traycode
            FROM product_overview
            WHERE traycode <> '' AND board_status IN ('lock', 'final')
            ORDER BY traycode
        """)).fetchall()
        barcodes = [str(row[0]) for row in write_conn.execute(text("""
            SELECT DISTINCT barcode
            FROM product_overview
            WHERE traycode <> '' AND board_status IN ('lock', 'final')
        """)).fetchall()]
        traycodes = [str(row[0]) for row in rows]
        for traycode in traycodes:
            _unbind_tray_in_conn(
                write_conn,
                traycode=traycode,
            )
        from . import active_product_repo
        from .base import Conn
        active_product_repo.delete_barcodes(barcodes, conn=Conn(write_conn))
        return traycodes


def list_flow(barcode: str, *, conn: Any | None = None) -> list[dict]:
    """从统一产品流转日志列出历史事件。"""
    if not barcode:
        return []
    ensure_overview_table(conn=conn)
    with _read_connection(conn) as read_conn:
        result = read_conn.execute(text("""
            SELECT id, event_type, board_status, step_no, next_step,
                   device, note, changed_at
            FROM product_route_log
            WHERE barcode = :barcode
            ORDER BY changed_at ASC, id ASC
        """), {"barcode": barcode})
        return [dict(row._mapping) for row in result.fetchall()]


def reset_all() -> None:
    """重置all。"""
    with _eng().begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS product_overview"))
        conn.execute(text("DROP TABLE IF EXISTS product_route_log"))
        conn.execute(text("DROP TABLE IF EXISTS product_lock_log"))
        seq = conn.execute(text(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'"
        )).scalar()
        if seq:
            conn.execute(text("DELETE FROM sqlite_sequence"))
