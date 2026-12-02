"""存储适配：SQLAlchemy Engine + SQLAlchemy Core 表定义。

目标设计来自 docs/MES数据库总设计_针床简化版_字段说明完善.xlsx：
单个 SQLite 数据库，逻辑上分为 MES 主数据、Flow 流转、Test 测试三个模块。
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
    return Column("id", Integer, primary_key=True, autoincrement=True, nullable=True)


products = Table(
    "products", metadata,
    _pk(),
    Column("product_model", Text, nullable=False, unique=True),
    Column("product_name", Text, nullable=False),
    Column("default_process_code", Text),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
)

processes = Table(
    "processes", metadata,
    _pk(),
    Column("process_code", Text, nullable=False, unique=True),
    Column("process_name", Text, nullable=False),
    Column("component_no", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
)

steps = Table(
    "steps", metadata,
    _pk(),
    Column("step_no", Text, nullable=False, unique=True),
    Column("step_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
)

process_routes = Table(
    "process_routes", metadata,
    _pk(),
    Column("process_code", Text, nullable=False),
    Column("sequence_no", Integer, nullable=False),
    Column("step_no", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("process_code", "sequence_no"),
    UniqueConstraint("process_code", "step_no"),
    CheckConstraint("sequence_no > 0"),
    ForeignKeyConstraint(["process_code"], ["processes.process_code"]),
    ForeignKeyConstraint(["step_no"], ["steps.step_no"]),
)

process_step_resources = Table(
    "process_step_resources", metadata,
    _pk(),
    Column("route_step_id", Integer, nullable=False, unique=True),
    Column("program_id", Text),
    Column("device_models_json", Text),
    Column("tray_models_json", Text),
    Column("needle_bed_models_json", Text),
    Column("remark", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["route_step_id"], ["process_routes.id"]),
    ForeignKeyConstraint(["program_id"], ["programs.program_id"]),
)

stations = Table(
    "stations", metadata,
    _pk(),
    Column("station_code", Text, nullable=False, unique=True),
    Column("station_name", Text, nullable=False),
    Column("station_type", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
)

devices = Table(
    "devices", metadata,
    _pk(),
    Column("device_id", Text, nullable=False, unique=True),
    Column("device_name", Text, nullable=False),
    Column("device_model", Text),
    Column("station_id", Integer),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
    ForeignKeyConstraint(["station_id"], ["stations.id"]),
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
    CheckConstraint("unit_count > 0"),
    CheckConstraint("enabled IN (0, 1)"),
)

programs = Table(
    "programs", metadata,
    _pk(),
    Column("program_id", Text, nullable=False, unique=True),
    Column("program_name", Text, nullable=False),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("remark", Text, nullable=False, default="", server_default=""),
    CheckConstraint("enabled IN (0, 1)"),
)

program_versions = Table(
    "program_versions", metadata,
    _pk(),
    Column("program_id", Text, nullable=False),
    Column("program_version", Text, nullable=False),
    Column("version_description", Text),
    Column("sha256", Text),
    Column("download_url", Text),
    Column("enabled", Integer, nullable=False, default=1, server_default="1"),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("program_id", "program_version"),
    CheckConstraint("enabled IN (0, 1)"),
    ForeignKeyConstraint(["program_id"], ["programs.program_id"]),
)

program_bindings = Table(
    "program_bindings", metadata,
    _pk(),
    Column("device_id", Text, nullable=False),
    Column("product_model", Text, nullable=False),
    Column("program_version_id", Integer, nullable=False),
    Column("reported_version", Text),
    Column("reported_sha256", Text),
    Column("program_ok", Integer),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    UniqueConstraint("device_id", "product_model"),
    CheckConstraint("program_ok IS NULL OR program_ok IN (0, 1)"),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"]),
)

program_pull_logs = Table(
    "program_pull_logs", metadata,
    _pk(),
    Column("device_id", Text, nullable=False),
    Column("product_model", Text, nullable=False),
    Column("program_version_id", Integer, nullable=False),
    Column("sha256", Text),
    Column("pulled_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"]),
)

program_status_logs = Table(
    "program_status_logs", metadata,
    _pk(),
    Column("device_id", Text, nullable=False),
    Column("product_model", Text, nullable=False),
    Column("reported_version", Text),
    Column("reported_sha256", Text),
    Column("sha256_ok", Integer),
    Column("trusted", Integer),
    Column("reason", Text),
    Column("reported_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("sha256_ok IS NULL OR sha256_ok IN (0, 1)"),
    CheckConstraint("trusted IS NULL OR trusted IN (0, 1)"),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
)

upstream_devices = Table(
    "upstream_devices", metadata,
    _pk(),
    Column("product_model", Text),
    Column("device_id", Text, nullable=False),
    Column("upstream_device_id", Text, nullable=False),
    Column("remark", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
)

variables = Table(
    "variables", metadata,
    _pk(),
    Column("name", Text, nullable=False, unique=True),
    Column("type", Text, nullable=False),
    Column("value", Text),
    Column("last_device_id", Text),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
)

variable_logs = Table(
    "variable_logs", metadata,
    _pk(),
    Column("variable_id", Integer, nullable=False),
    Column("value", Text),
    Column("device_id", Text),
    Column("action", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["variable_id"], ["variables.id"]),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
)

device_heartbeats = Table(
    "device_heartbeats", metadata,
    Column("device_id", Text, primary_key=True),
    Column("last_seen_at", Text, nullable=False),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
)

flow_workpieces = Table(
    "flow_workpieces", metadata,
    _pk(),
    Column("barcode", Text, nullable=False, unique=True),
    Column("product_model", Text, nullable=False),
    Column("workpiece_status", Text, nullable=False, default="PENDING", server_default="PENDING"),
    Column("is_locked", Integer, nullable=False, default=0, server_default="0"),
    Column("lock_reason", Text),
    Column("locked_at", Text),
    Column("lock_device_id", Text),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("workpiece_status IN ('PENDING','PASS','FAIL')"),
    CheckConstraint("is_locked IN (0, 1)"),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
    ForeignKeyConstraint(["lock_device_id"], ["devices.device_id"]),
)

flow_active_products = Table(
    "flow_active_products", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("current_device_id", Text),
    Column("tray_code", Text),
    Column("tray_slot", Integer),
    Column("created_at", Text, nullable=False, default="", server_default=""),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("(tray_code IS NULL AND tray_slot IS NULL) OR (tray_code IS NOT NULL AND tray_slot IS NOT NULL)"),
    CheckConstraint("tray_slot IS NULL OR tray_slot > 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"]),
    ForeignKeyConstraint(["current_device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["tray_code"], ["trays.traycode"]),
)
Index("uq_active_tray_slot", flow_active_products.c.tray_code, flow_active_products.c.tray_slot,
      unique=True, sqlite_where=(flow_active_products.c.tray_code.isnot(None)) & (flow_active_products.c.tray_slot.isnot(None)))

flow_product_overview = Table(
    "flow_product_overview", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False, unique=True),
    Column("process_code", Text, nullable=False),
    Column("flow_status", Text, nullable=False, default="NOT_ENTERED", server_default="NOT_ENTERED"),
    Column("current_step", Text),
    Column("next_step", Text),
    Column("last_test_result", Text),
    Column("last_test_device_id", Text),
    Column("last_test_at", Text),
    Column("last_event_type", Text),
    Column("last_event_note", Text),
    Column("updated_at", Text, nullable=False, default="", server_default=""),
    CheckConstraint("flow_status IN ('NOT_ENTERED','IN_PROCESS','COMPLETED','OFFLINE')"),
    CheckConstraint("last_test_result IS NULL OR last_test_result IN ('PASS','FAIL')"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"]),
    ForeignKeyConstraint(["process_code"], ["processes.process_code"]),
    ForeignKeyConstraint(["current_step"], ["steps.step_no"]),
    ForeignKeyConstraint(["next_step"], ["steps.step_no"]),
    ForeignKeyConstraint(["last_test_device_id"], ["devices.device_id"]),
)

flow_product_route_logs = Table(
    "flow_product_route_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("process_code", Text),
    Column("event_type", Text, nullable=False),
    Column("from_step", Text),
    Column("to_step", Text),
    Column("flow_status_after", Text),
    Column("device_id", Text),
    Column("operator", Text),
    Column("test_record_id", Integer),
    Column("note", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"]),
    ForeignKeyConstraint(["process_code"], ["processes.process_code"]),
    ForeignKeyConstraint(["from_step"], ["steps.step_no"]),
    ForeignKeyConstraint(["to_step"], ["steps.step_no"]),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["test_record_id"], ["test_records.id"]),
)

flow_product_lock_logs = Table(
    "flow_product_lock_logs", metadata,
    _pk(),
    Column("workpiece_id", Integer, nullable=False),
    Column("action", Text, nullable=False),
    Column("reason", Text),
    Column("operator", Text),
    Column("device_id", Text),
    Column("occurred_at", Text, nullable=False, default="", server_default=""),
    Column("route_log_id", Integer),
    CheckConstraint("action IN ('LOCK','UNLOCK')"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"]),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["route_log_id"], ["flow_product_route_logs.id"]),
)

test_records = Table(
    "test_records", metadata,
    _pk(),
    Column("test_no", Text, nullable=False, unique=True),
    Column("workpiece_id", Integer, nullable=False),
    Column("barcode", Text, nullable=False),
    Column("product_model", Text),
    Column("component_code", Text),
    Column("process_code", Text),
    Column("step_no", Text),
    Column("station_id", Integer),
    Column("station_code", Text),
    Column("device_id", Text),
    Column("needle_bed_id", Integer),
    Column("unit_no", Integer),
    Column("fixture_code", Text),
    Column("tray_code", Text),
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
    CheckConstraint("unit_no IS NULL OR unit_no > 0"),
    ForeignKeyConstraint(["workpiece_id"], ["flow_workpieces.id"]),
    ForeignKeyConstraint(["product_model"], ["products.product_model"]),
    ForeignKeyConstraint(["process_code"], ["processes.process_code"]),
    ForeignKeyConstraint(["step_no"], ["steps.step_no"]),
    ForeignKeyConstraint(["station_id"], ["stations.id"]),
    ForeignKeyConstraint(["device_id"], ["devices.device_id"]),
    ForeignKeyConstraint(["needle_bed_id"], ["needle_beds.id"]),
    ForeignKeyConstraint(["tray_code"], ["trays.traycode"]),
    ForeignKeyConstraint(["program_version_id"], ["program_versions.id"]),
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
    ForeignKeyConstraint(["record_id"], ["test_records.id"]),
)


ALL_TABLES = list(metadata.tables.values())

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
    """测试中切换数据库文件时清空 Engine 缓存。"""
    _engines.clear()


def init_schema() -> None:
    """创建统一库中的 25 张表。"""
    metadata.create_all(get_engine())
