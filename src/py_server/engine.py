"""存储适配：按 docs/MES数据库总设计_外键统一代理键版 (1).xlsx 的正式表定义。

原则：外部接口使用业务编号；服务层翻译为 INTEGER 代理键；历史与当前状态同时保存业务编号/名称快照。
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


def _pk() -> Column:
    return Column("id", Integer, primary_key=True, autoincrement=True)


def _fk(*, ondelete: str = "RESTRICT") -> dict:
    return {"ondelete": ondelete}


users = Table(
    "users", metadata,
    _pk(),
    Column("username", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("display_name", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("role IN ('admin','engineer','operator','guest')"),
    CheckConstraint("enabled IN (0, 1)"),
)


dashboard_devices = Table(
    "dashboard_devices", metadata,
    _pk(),
    Column("device_id", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("step_no", Text),
    Column("step_name", Text),
    Column("enable", Integer, nullable=False, default=1, server_default="1"),
    Column("sort_order", Integer, nullable=False, default=0, server_default="0"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enable IN (0, 1)"),
)


components = Table(
    "components", metadata,
    _pk(),
    Column("component_code", Text, nullable=False, unique=True),
    Column("component_name", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

processes = Table(
    "processes", metadata,
    _pk(),
    Column("process_code", Text, nullable=False, unique=True),
    Column("process_name", Text, nullable=False),
    Column("component_no", Integer),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

steps = Table(
    "steps", metadata,
    _pk(),
    Column("step_no", Text, nullable=False, unique=True),
    Column("step_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

process_routes = Table(
    "process_routes", metadata,
    _pk(),
    Column("process_id", Integer, nullable=False),
    Column("process_code", Text, nullable=False),
    Column("sequence_no", Integer, nullable=False),
    Column("step_id", Integer, nullable=False),
    Column("step_no", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("process_id", "sequence_no"),
    UniqueConstraint("process_id", "step_id"),
    CheckConstraint("sequence_no > 0"),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["step_id"], ["steps.id"], **_fk()),
)

devices = Table(
    "devices", metadata,
    _pk(),
    Column("device_code", Text, nullable=False, unique=True),
    Column("device_name", Text, nullable=False),
    Column("device_model", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

trays = Table(
    "trays", metadata,
    _pk(),
    Column("traycode", Text, nullable=False, unique=True),
    Column("tray_name", Text, nullable=False),
    Column("tray_model", Text),
    Column("capacity", Integer),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("capacity IS NULL OR capacity > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

needle_beds = Table(
    "needle_beds", metadata,
    _pk(),
    Column("needle_bed_code", Text, nullable=False, unique=True),
    Column("needle_bed_name", Text, nullable=False),
    Column("needle_bed_number", Text),
    Column("needle_bed_model", Text),
    Column("unit_count", Integer, nullable=False, default=1, server_default="1"),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("unit_count > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

programs = Table(
    "programs", metadata,
    _pk(),
    Column("program_code", Text, nullable=False, unique=True),
    Column("program_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    CheckConstraint("enabled IN (0, 1)"),
)

program_versions = Table(
    "program_versions", metadata,
    _pk(),
    Column("program_id", Integer, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("manifest_hash", Text),
    Column("version_description", Text),
    Column("download_url", Text),
    Column("sha256", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    UniqueConstraint("program_id", "program_version"),
    CheckConstraint("enabled IN (0, 1)"),
    ForeignKeyConstraint(["program_id"], ["programs.id"], **_fk()),
)

process_step_resources = Table(
    "process_step_resources", metadata,
    _pk(),
    Column("route_step_id", Integer, nullable=False, unique=True),
    Column("program_code", Text, nullable=False, default="", server_default=""),
    Column("program_version", Text, nullable=False, default="", server_default=""),
    Column("program_plan_name", Text, nullable=False, default="", server_default=""),
    Column("device_models_json", Text),
    Column("tray_models_json", Text),
    Column("needle_bed_models_json", Text),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    ForeignKeyConstraint(["route_step_id"], ["process_routes.id"], **_fk()),
)

upstream_devices = Table(
    "upstream_devices", metadata,
    _pk(),
    Column("component_id", Integer),
    Column("component_code", Text),
    Column("device_id", Integer, nullable=False),
    Column("upstream_device_id", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("deleted", Integer, nullable=False, default=0, server_default="0"),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

variables = Table(
    "variables", metadata,
    _pk(),
    Column("key1", Text, nullable=False),
    Column("key2", Text, nullable=False, default="", server_default=""),
    Column("key3", Text, nullable=False, default="", server_default=""),
    Column("value_json", Text, nullable=False),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("key1", "key2", "key3"),
)

device_heartbeats = Table(
    "device_heartbeats", metadata,
    Column("device_id", Integer, primary_key=True),
    Column("last_seen_at", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
)

flow_workpieces = Table(
    "flow_workpieces", metadata,
    _pk(),
    Column("barcode", Text, nullable=False, unique=True),
    Column("component_id", Integer, nullable=False),
    Column("component_code", Text, nullable=False),
    Column("workpiece_status", Text, nullable=False, default="PENDING", server_default="PENDING"),
    Column("is_locked", Integer, nullable=False, default=0, server_default="0"),
    Column("lock_reason", Text),
    Column("locked_at", Text),
    Column("lock_device_id", Integer),
    Column("lock_device_code", Text),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("workpiece_status IN ('PENDING','PASS','FAIL')"),
    CheckConstraint("is_locked IN (0, 1)"),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["lock_device_id"], ["devices.id"], **_fk()),
)

flow_active_components = Table(
    "flow_active_components", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("current_device_id", Integer),
    Column("current_device_code", Text),
    Column("tray_id", Integer),
    Column("traycode", Text),
    Column("tray_slot", Integer),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("(tray_id IS NULL AND traycode IS NULL AND tray_slot IS NULL) OR (tray_id IS NOT NULL AND traycode IS NOT NULL AND tray_slot IS NOT NULL)"),
    CheckConstraint("tray_slot IS NULL OR tray_slot > 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["current_device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["tray_id"], ["trays.id"], **_fk()),
)
Index("uq_active_tray_slot", flow_active_components.c.tray_id, flow_active_components.c.tray_slot,
      unique=True, sqlite_where=(flow_active_components.c.tray_id.isnot(None)) & (flow_active_components.c.tray_slot.isnot(None)))

flow_product_overview = Table(
    "flow_product_overview", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("process_id", Integer, nullable=False),
    Column("process_code", Text, nullable=False),
    Column("flow_status", Text, nullable=False, default="NOT_ENTERED", server_default="NOT_ENTERED"),
    Column("current_step_id", Integer),
    Column("current_step", Text),
    Column("next_step_id", Integer),
    Column("next_step", Text),
    Column("last_test_result", Text),
    Column("last_test_device_id", Integer),
    Column("last_test_device_code", Text),
    Column("last_test_at", Text),
    Column("last_event_type", Text),
    Column("last_event_note", Text),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("flow_status IN ('NOT_ENTERED','IN_PROCESS','COMPLETED','OFFLINE')"),
    CheckConstraint("last_test_result IS NULL OR last_test_result IN ('PASS','FAIL')"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["current_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["next_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["last_test_device_id"], ["devices.id"], **_fk()),
)

test_records = Table(
    "test_records", metadata,
    _pk(),
    Column("test_no", Text, nullable=False, unique=True),
    Column("workpiece_id", Integer, nullable=False),
    Column("barcode", Text, nullable=False),
    Column("component_id", Integer),
    Column("component_code", Text),
    Column("process_id", Integer),
    Column("process_code", Text),
    Column("step_id", Integer),
    Column("step_no", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("needle_bed_id", Integer),
    Column("unit_no", Integer),
    Column("fixture_code", Text),
    Column("program_version_id", Integer),
    Column("program_name", Text),
    Column("program_version", Text),
    Column("test_execute_time", Text),
    Column("test_long_time", Text),
    Column("result", Text, nullable=False),
    Column("is_final_report", Text, nullable=False, default="false", server_default="false"),
    Column("fail_count", Integer),
    Column("fail_test_steps", Text),
    Column("create_time", Text, nullable=False, default="", server_default=""),
    CheckConstraint("result IN ('PASS','FAIL')"),
    CheckConstraint("is_final_report IN ('true','false')"),
    CheckConstraint("unit_no IS NULL OR unit_no > 0"),
    CheckConstraint("fail_count IS NULL OR fail_count >= 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["component_id"], ["components.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["needle_bed_id"], ["needle_beds.id"], **_fk()),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"], **_fk()),
)


flow_product_route_logs = Table(
    "flow_product_route_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("process_id", Integer),
    Column("process_code", Text),
    Column("event_type", Text, nullable=False),
    Column("from_step_id", Integer),
    Column("from_step", Text),
    Column("to_step_id", Integer),
    Column("to_step", Text),
    Column("flow_status_after", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("tray_id", Integer),
    Column("traycode", Text),
    Column("tray_slot", Integer),
    Column("operator", Text),
    Column("test_record_id", Integer),
    Column("note", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("(tray_id IS NULL AND traycode IS NULL AND tray_slot IS NULL) OR (tray_id IS NOT NULL AND traycode IS NOT NULL AND tray_slot IS NOT NULL)"),
    CheckConstraint("tray_slot IS NULL OR tray_slot > 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["process_id"], ["processes.id"], **_fk()),
    ForeignKeyConstraint(["from_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["to_step_id"], ["steps.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["tray_id"], ["trays.id"], **_fk()),
    ForeignKeyConstraint(["test_record_id"], ["test_records.id"], **_fk()),
)

flow_product_lock_logs = Table(
    "flow_product_lock_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("action", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("operator", Text),
    Column("device_id", Integer),
    Column("device_code", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    Column("route_log_id", Integer),
    CheckConstraint("action IN ('LOCK','UNLOCK')"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"], **_fk()),
    ForeignKeyConstraint(["device_id"], ["devices.id"], **_fk()),
    ForeignKeyConstraint(["route_log_id"], ["flow_product_route_logs.id"], **_fk()),
)

test_record_details = Table(
    "test_record_details", metadata,
    _pk(),
    Column("record_id", Integer, nullable=False),
    Column("test_item", Text),
    Column("test_step", Text),
    Column("standard_value", Text),
    Column("upper_value", Text),
    Column("lower_value", Text),
    Column("measure_value", Text),
    Column("test_result", Text, nullable=False),
    Column("test_begin_time", Text),
    Column("test_end_time", Text),
    CheckConstraint("test_result IN ('true','false')"),
    ForeignKeyConstraint(["record_id"], ["test_records.id"], **_fk()),
)

_engines: dict[str, Engine] = {}


def get_engine() -> Engine:
    """唯一 SQLite Engine。"""
    path = str(config.db_path())
    engine = _engines.get(path)
    if engine is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(f"sqlite:///{path}", future=True)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        _engines[path] = engine
    return engine


def reset_for_tests() -> None:
    _engines.clear()


def init_schema() -> None:
    metadata.create_all(get_engine())
