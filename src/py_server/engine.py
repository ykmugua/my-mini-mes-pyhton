"""存储适配：SQLAlchemy Engine + 表定义（SQLAlchemy Core）。

表结构逐字对应现有 SQLite schema：
- 列名、类型（TEXT/INTEGER）、主键、AUTOINCREMENT、唯一约束、CHECK、索引全部对齐；
- 只使用 SQLAlchemy 通用类型（Text/Integer），换库只需更换 Engine；
- init_schema() 只做 metadata.create_all，不修改已有表。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
)

from sqlalchemy.engine import Engine

from . import config

metadata = MetaData()

program_bindings = Table(
    "program_bindings",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("device_id", Text, nullable=False),
    Column("product", Text, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("download_url", Text, nullable=False),
    Column("sha256", Text, nullable=False),
    Column("last_pull_at", Text),
    Column("reported_version", Text),
    Column("reported_sha256", Text),
    Column("reported_at", Text),
    Column("program_ok", Integer),
    Column("updated_at", Text, nullable=False),
    UniqueConstraint("device_id", "product"),
    sqlite_autoincrement=True,
)

program_pull_logs = Table(
    "program_pull_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("device_id", Text, nullable=False),
    Column("product", Text, nullable=False),
    Column("program_version", Text),
    Column("sha256", Text),
    Column("pulled_at", Text, nullable=False),
    sqlite_autoincrement=True,
)
Index("idx_pull_logs_time", program_pull_logs.c.pulled_at)

program_status_logs = Table(
    "program_status_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("device_id", Text, nullable=False),
    Column("product", Text),
    Column("reported_version", Text),
    Column("reported_sha256", Text),
    Column("sha256_ok", Integer),
    Column("trusted", Integer, nullable=False),
    Column("reason", Text),
    Column("reported_at", Text, nullable=False),
    sqlite_autoincrement=True,
)
Index("idx_status_logs_time", program_status_logs.c.reported_at)

workpieces = Table(
    "workpieces",
    metadata,
    Column("workpiece", Text, primary_key=True, nullable=True),
    Column("product", Text),
    Column("current_device", Text),
    Column("status", Text, nullable=False, server_default="PENDING"),
    Column("lock_reason", Text),
    Column("locked_at", Text),
    Column("lock_device", Text),
    Column("unlock_by", Text),
    Column("unlock_reason", Text),
    Column("unlocked_at", Text),
    Column("manual_release_at", Text),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
)
Index("idx_workpieces_locked", workpieces.c.lock_reason, workpieces.c.locked_at)

# 当前在制产品表：只维护当前产线在制/在托盘上的产品；历史由 ProductFlow.db 保存。
active_products = Table(
    "active_products",
    metadata,
    Column("barcode", Text, primary_key=True, nullable=False),
    Column("componentcode", Text, nullable=False, default="", server_default=""),
    Column("process_code", Text, nullable=False, default="", server_default=""),
    Column("traycode", Text, nullable=False, default="/", server_default="/"),
    Column("tray_slot", Text, nullable=False, default="/", server_default="/"),
    Column("board_status", Text, nullable=False, default="normal", server_default="normal"),
    Column("current_step", Text, nullable=False, default="", server_default=""),
    Column("next_step", Text, nullable=False, default="", server_default=""),
    Column("last_report_device", Text, nullable=False, default="", server_default=""),
    Column("last_report_note", Text, nullable=False, default="", server_default=""),
    Column("created_at", Text, nullable=False),
    Column("updated_at", Text, nullable=False),
)
Index("idx_active_products_traycode", active_products.c.traycode)

unlock_logs = Table(
    "unlock_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("workpiece", Text, nullable=False),
    Column("operator", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("device_id", Text),
    Column("lock_reason", Text),
    Column("unlocked_at", Text, nullable=False),
    sqlite_autoincrement=True,
)
Index("idx_unlock_logs_time", unlock_logs.c.unlocked_at)

variables = Table(
    "variables",
    metadata,
    Column("name", Text, primary_key=True, nullable=True),
    Column("type", Text, nullable=False),
    Column("value", Text),
    Column("last_device", Text),
    Column("updated_at", Text, nullable=False),
    CheckConstraint("type IN ('int', 'float', 'str', 'bool')"),
)

upstream_devices = Table(
    "upstream_devices",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("product", Text, nullable=False, server_default=""),
    Column("device_id", Text, nullable=False),
    Column("upstream_device_id", Text, nullable=False),
    UniqueConstraint("product", "device_id", "upstream_device_id"),
    sqlite_autoincrement=True,
)

# 设备读写变量日志（对应程序页的拉取/上报记录）
variable_logs = Table(
    "variable_logs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("name", Text, nullable=False),
    Column("action", Text, nullable=False),  # READ / WRITE
    Column("device_id", Text, nullable=False),
    Column("value", Text),
    Column("logged_at", Text, nullable=False),
    sqlite_autoincrement=True,
)
Index("idx_variable_logs_time", variable_logs.c.logged_at)
Index("idx_variable_logs_action", variable_logs.c.action)

# -----------------------------------------------------------------------------
# 主数据（app_pages 页面接入）：工序 / 设备 / 程序 / 产品
# -----------------------------------------------------------------------------
steps = Table(
    "steps",
    metadata,
    Column("step_no", Text, primary_key=True, nullable=True),
    Column("step_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
)

devices = Table(
    "devices",
    metadata,
    Column("device_id", Text, primary_key=True, nullable=True),
    Column("device_name", Text, nullable=False),
    Column("device_model", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
)

trays = Table(
    "trays",
    metadata,
    Column("traycode", Text, primary_key=True, nullable=True),
    Column("tray_name", Text, nullable=False),
    Column("tray_model", Text, nullable=False, default="", server_default=""),
    Column("capacity", Integer, nullable=False, default=1, server_default="1"),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
)

needle_beds = Table(
    "needle_beds",
    metadata,
    Column("needle_bed_code", Text, primary_key=True),
    Column("needle_bed_name", Text, nullable=False, default="", server_default=""),
    Column("needle_bed_number", Text, nullable=False, default="", server_default=""),
    Column("needle_bed_model", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
)

programs = Table(
    "programs",
    metadata,
    Column("program_id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("program_name", Text, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("version_description", Text, nullable=False, default="", server_default=""),
    Column("sha256", Text, nullable=False),
    Column("download_url", Text, nullable=False),
    Column("step_no", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    sqlite_autoincrement=True,
)

program_versions = Table(
    "program_versions",
    metadata,
    Column("program_id", Integer, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("version_description", Text, nullable=False, default="", server_default=""),
    Column("sha256", Text, nullable=False, default="", server_default=""),
    Column("download_url", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("program_id", "program_version"),
)

products = Table(
    "products",
    metadata,
    Column("product_model", Text, primary_key=True, nullable=True),
    Column("product_name", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
)

processes = Table(
    "processes",
    metadata,
    Column("process_code", Text, primary_key=True, nullable=True),
    Column("process_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("component_no", Text, nullable=False, default="", server_default=""),
)

process_routes = Table(
    "process_routes",
    metadata,
    Column("process_code", Text, nullable=False),
    Column("step_no", Text, nullable=False),
    Column("success_next_step", Text, nullable=False),
    Column("fail_next_step", Text, nullable=False),
    UniqueConstraint("process_code", "step_no"),
)

process_step_resources = Table(
    "process_step_resources",
    metadata,
    Column("process_code", Text, nullable=False),
    Column("step_no", Text, nullable=False),
    Column("program_name", Text, nullable=False, default="", server_default=""),
    Column("device_models", Text, nullable=False, default="", server_default=""),
    Column("tray_models", Text, nullable=False, default="", server_default=""),
    Column("needle_bed_models", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("process_code", "step_no"),
)


# 统一测试记录主表：一次测试上报一行。
test_records = Table(
    "TestRecord",
    metadata,
    Column("Id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("TestNo", Text, nullable=False, unique=True),
    Column("Barcode", Text, nullable=False),
    Column("ComponentCode", Text, nullable=False),
    Column("Station", Text, nullable=False),
    Column("FixtureCode", Text, nullable=False, default="/", server_default="/"),
    Column("TrayCode", Text, nullable=False, default="/", server_default="/"),
    Column("ProgramName", Text, nullable=False),
    Column("ProgramVersion", Text, nullable=False),
    Column("TestExecuteTime", Text, nullable=False),
    Column("TestLongTime", Text, nullable=False),
    Column("Result", Text, nullable=False),
    Column("IsFinalReport", Text, nullable=False, default="false", server_default="false"),
    Column("FailCount", Integer, nullable=False, default=0, server_default="0"),
    Column("FailTestSteps", Text, nullable=False, default="[]", server_default="[]"),
    Column("CreateTime", Text, nullable=False),
    sqlite_autoincrement=True,
)

# 统一测试记录明细：每个测试步骤一行，通过 RecordId 关联 TestRecord.Id。
test_record_details = Table(
    "TestRecordDetail",
    metadata,
    Column("Id", Integer, primary_key=True, autoincrement=True, nullable=True),
    Column("RecordId", Integer, nullable=False),
    Column("TestItem", Text, nullable=False),
    Column("TestStep", Text, nullable=False),
    Column("StandardValue", Text, nullable=False),
    Column("UpperValue", Text, nullable=False),
    Column("LowerValue", Text, nullable=False),
    Column("MeasureValue", Text, nullable=False),
    Column("TestResult", Text, nullable=False),
    Column("TestBeginTime", Text, nullable=False),
    Column("TestEndTime", Text, nullable=False),
    ForeignKeyConstraint(["RecordId"], ["TestRecord.Id"], ondelete="CASCADE"),
    sqlite_autoincrement=True,
)
Index("idx_test_record_barcode", test_records.c.Barcode)
Index("idx_test_record_station", test_records.c.Station)
Index("idx_test_record_result", test_records.c.Result)
Index("idx_test_record_time", test_records.c.TestExecuteTime)
Index("idx_test_record_detail_record_id", test_record_details.c.RecordId)

# 设备心跳：由设备端周期上报，供看板判断在线/离线
device_heartbeats = Table(
    "device_heartbeats",
    metadata,
    Column("device_id", Text, primary_key=True),
    Column("last_seen_at", Integer, nullable=False),
    Column("created_at", Integer, nullable=False),
    Column("updated_at", Integer, nullable=False),
)

# 三库拆分：流转数据、测试数据分别落到独立 metadata。
product_flow_metadata = MetaData()
report_metadata = MetaData()
for _table in (workpieces, active_products, unlock_logs):
    _table.to_metadata(product_flow_metadata)
    metadata.remove(_table)
for _table in (test_records, test_record_details):
    _table.to_metadata(report_metadata)
    metadata.remove(_table)

_engines: dict[str, Engine] = {}
_details_engines: dict[str, Engine] = {}
_report_engines: dict[str, Engine] = {}
_flow_engines: dict[str, Engine] = {}


def get_details_engine() -> Engine:
    """生产明细独立库（与主库物理分离，按产品分表）。"""
    path = str(config.details_db_path())
    engine = _details_engines.get(path)
    if engine is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}", future=True)

        @event.listens_for(engine, "connect")
        def _details_sqlite_pragmas(dbapi_conn, _):
            """执行 details_sqlite_pragmas。"""
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        _details_engines[path] = engine
    return engine




def _open_engine(path: Path | str, *, foreign_keys: bool = False) -> Engine:
    """创建 SQLite Engine（统一 WAL/busy_timeout 配置）。"""
    path = str(path)
    eng = create_engine(f"sqlite:///{path}", future=True)

    @event.listens_for(eng, "connect")
    def _pragmas(dbapi_conn, _):
        """执行 pragmas。"""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        if foreign_keys:
            cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

    return eng


def get_report_engine(step_no: str | int) -> Engine:
    """获取测试报告库 Engine；所有工序现在共用同一个数据库文件。"""
    return get_details_engine()


def get_product_flow_engine() -> Engine:
    """产品流转库 Engine（ProductFlow.db）。"""
    path = str(config.product_flow_db_path())
    eng = _flow_engines.get(path)
    if eng is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        eng = _open_engine(path)
        _flow_engines[path] = eng
    return eng


def get_engine() -> Engine:
    """按当前数据库路径获取（并缓存）Engine。"""
    path = str(config.db_path())
    engine = _engines.get(path)
    if engine is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}", future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):
            """执行 sqlite_pragmas。"""
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        _engines[path] = engine
    return engine


def reset_for_tests() -> None:
    """测试中切换数据库文件时清空 Engine 缓存。"""
    _engines.clear()
    _details_engines.clear()
    _report_engines.clear()
    _flow_engines.clear()


def init_schema() -> None:
    """创建缺失的表，并为旧库补充新增列。"""
    _drop_legacy_test_tables(get_details_engine())
    metadata.create_all(get_engine())
    product_flow_metadata.create_all(get_product_flow_engine())
    report_metadata.create_all(get_details_engine())
    _drop_test_record_step_no(get_details_engine())
    _ensure_column(
        get_engine(),
        process_step_resources,
        "needle_bed_models",
        "TEXT",
        "",
    )
    _rebuild_products_if_needed(get_engine())
    _rebuild_devices_if_needed(get_engine())
    _rebuild_active_products_if_needed(get_product_flow_engine())
    _migrate_table_group(
        get_engine(),
        get_product_flow_engine(),
        ("workpieces", "active_products", "unlock_logs"),
    )
    from .repositories.product_flow_store import ensure_overview_table
    ensure_overview_table()


def _drop_legacy_test_tables(engine) -> None:
    """删除旧测试报告分表及其数据；测试历史以新 TestRecord 表为准。"""
    from sqlalchemy import text

    with engine.begin() as conn:
        names = [
            row[0]
            for row in conn.exec_driver_sql(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        legacy = [
            name for name in names
            if name == "test_reports"
            or name == "test_results"
            or name == "station_summary"
            or name == "station_fail_detail"
            or name.startswith("report_index_")
            or (
                name.startswith("SN_")
                and len(name.rsplit("_", 1)[-1]) == 16
                and all(ch in "0123456789abcdef" for ch in name.rsplit("_", 1)[-1])
            )
        ]
        for name in legacy:
            conn.execute(text(f'DROP TABLE IF EXISTS "{name}"'))


def _drop_test_record_step_no(engine) -> None:
    """移除 TestRecord.StepNo；历史记录保留，工序不再作为主表字段存储。"""
    with engine.begin() as conn:
        columns = [
            row[1]
            for row in conn.exec_driver_sql('PRAGMA table_info("TestRecord")').fetchall()
        ]
        if "StepNo" in columns:
            conn.exec_driver_sql('ALTER TABLE "TestRecord" DROP COLUMN "StepNo"')


def _migrate_table_group(source_engine, target_engine, table_names: tuple[str, ...]) -> None:
    """把主库中的旧分组表复制到目标库，校验后从主库移除。"""
    from sqlalchemy import text

    with source_engine.connect() as source:
        for table_name in table_names:
            exists = source.exec_driver_sql(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
            ).scalar()
            if not exists:
                continue
            rows = [dict(row._mapping) for row in source.exec_driver_sql(
                f'SELECT * FROM "{table_name}"'
            ).fetchall()]
            if not rows:
                source.exec_driver_sql(f'DROP TABLE "{table_name}"')
                source.commit()
                continue
            columns = list(rows[0].keys())
            insert_sql = text(
                f'INSERT OR IGNORE INTO "{table_name}" ({", ".join(columns)}) '
                f'VALUES ({", ".join(":" + c for c in columns)})'
            )
            with target_engine.begin() as target:
                for row in rows:
                    target.execute(insert_sql, row)
            source.exec_driver_sql(f'DROP TABLE "{table_name}"')
            source.commit()


def _rebuild_products_if_needed(engine) -> None:
    """移除 products 表中的旧程序字段并保留现有产品数据。"""
    target_columns = ["product_model", "product_name", "remark", "enabled"]
    with engine.begin() as conn:
        columns = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(products)").fetchall()]
        if "test_program_name" not in columns and "test_program_path" not in columns:
            return
        rows = conn.exec_driver_sql("SELECT * FROM products").fetchall()
        data = [dict(row._mapping) for row in rows]
        conn.exec_driver_sql("DROP TABLE products")
        conn.exec_driver_sql("""
            CREATE TABLE products (
                product_model TEXT PRIMARY KEY,
                product_name TEXT NOT NULL,
                remark TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1
            )
        """)
        for row in data:
            conn.exec_driver_sql(
                """
                INSERT INTO products (product_model, product_name, remark, enabled)
                VALUES (:product_model, :product_name, :remark, :enabled)
                """,
                {
                    "product_model": row.get("product_model") or "",
                    "product_name": row.get("product_name") or "",
                    "remark": row.get("remark") or "",
                    "enabled": row.get("enabled", 1),
                },
            )


def _rebuild_devices_if_needed(engine) -> None:
    """移除 devices 表中的旧 step_no 列并保留现有设备数据。"""
    target_columns = ["device_id", "device_name", "device_model", "enabled", "remark"]
    with engine.begin() as conn:
        columns = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(devices)").fetchall()]
        if "step_no" not in columns:
            return
        rows = conn.exec_driver_sql("SELECT * FROM devices").fetchall()
        data = [dict(row._mapping) for row in rows]
        conn.exec_driver_sql("DROP TABLE devices")
        conn.exec_driver_sql("""
            CREATE TABLE devices (
                device_id TEXT PRIMARY KEY,
                device_name TEXT NOT NULL,
                device_model TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                remark TEXT NOT NULL DEFAULT ''
            )
        """)
        for row in data:
            conn.exec_driver_sql(
                """
                INSERT INTO devices (device_id, device_name, device_model, enabled, remark)
                VALUES (:device_id, :device_name, :device_model, :enabled, :remark)
                """,
                {
                    "device_id": row.get("device_id") or "",
                    "device_name": row.get("device_name") or "",
                    "device_model": row.get("device_model") or "",
                    "enabled": row.get("enabled", 1),
                    "remark": row.get("remark") or "",
                },
            )


def _rebuild_active_products_if_needed(engine) -> None:
    """按目标列顺序重建 active_products；旧数据原样迁移并补默认值。"""
    target_columns = [
        "barcode", "componentcode", "process_code", "traycode",
        "tray_slot", "board_status", "current_step", "next_step",
        "last_report_device", "last_report_note",
        "created_at", "updated_at",
    ]
    from . import db

    with engine.begin() as conn:
        columns = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info(active_products)").fetchall()]
        if columns == target_columns:
            return
        rows = conn.exec_driver_sql("SELECT * FROM active_products").fetchall()
        data = [dict(row._mapping) for row in rows]
        conn.exec_driver_sql("DROP TABLE IF EXISTS active_products_new")
        conn.exec_driver_sql(f"""
            CREATE TABLE active_products_new (
                barcode TEXT NOT NULL,
                componentcode TEXT NOT NULL DEFAULT '',
                process_code TEXT NOT NULL DEFAULT '',
                traycode TEXT NOT NULL DEFAULT '/',
                tray_slot TEXT NOT NULL DEFAULT '/',
                board_status TEXT NOT NULL DEFAULT 'normal',
                current_step TEXT NOT NULL DEFAULT '',
                next_step TEXT NOT NULL DEFAULT '',
                last_report_device TEXT NOT NULL DEFAULT '',
                last_report_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (barcode)
            )
        """)
        for row in data:
            traycode = str(row.get("traycode") or "")
            if traycode.strip().casefold() in {"", "no traycode"}:
                traycode = "/"
            conn.exec_driver_sql(
                """
                INSERT INTO active_products_new
                (barcode, componentcode, process_code, traycode, tray_slot, board_status,
                 current_step, next_step, last_report_device, last_report_note,
                 created_at, updated_at)
                VALUES (:barcode, :componentcode, :process_code, :traycode, :tray_slot, :board_status,
                        :current_step, :next_step, :last_report_device, :last_report_note,
                        :created_at, :updated_at)
                """,
                {
                    "barcode": row.get("barcode") or "",
                    "componentcode": row.get("componentcode") or "",
                    "process_code": row.get("process_code") or "",
                    "traycode": traycode,
                    "tray_slot": row.get("tray_slot") or "/",
                    "board_status": row.get("board_status") or "normal",
                    "current_step": row.get("current_step") or "",
                    "next_step": row.get("next_step") or "",
                    "last_report_device": row.get("last_report_device") or "",
                    "last_report_note": row.get("last_report_note") or "",
                    "created_at": row.get("created_at") or db.utc_now_iso(),
                    "updated_at": row.get("updated_at") or db.utc_now_iso(),
                },
            )
        conn.exec_driver_sql("DROP TABLE active_products")
        conn.exec_driver_sql("ALTER TABLE active_products_new RENAME TO active_products")
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS idx_active_products_traycode ON active_products(traycode)"
        )


def _ensure_column(engine, table, column_name: str, column_type: str, default: str) -> None:
    """为已有 SQLite 表补充新列，避免 create_all 不迁移旧表导致 500。"""
    with engine.begin() as conn:
        columns = {
            row[1]
            for row in conn.exec_driver_sql(f"PRAGMA table_info({table.name})").fetchall()
        }
        if column_name not in columns:
            conn.exec_driver_sql(
                f"ALTER TABLE {table.name} ADD COLUMN {column_name} {column_type} NOT NULL DEFAULT '{default}'"
            )
