"""事务边界与连接适配。

铁律：事务由 application 用例开启；repo 函数接受外部 conn，不自行开事务。
仅单表简单 CRUD 的便捷函数可内部 self-open（内部调用 with_conn）。
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from .. import engine


@dataclass
class Row:
    """轻量 dict-like 行，兼容 `row["col"]` 与 `dict(row)` 两种用法。"""

    _data: dict[str, Any]

    def __getitem__(self, key) -> Any:
        """执行 getitem__。"""
        if isinstance(key, int):
            return list(self._data.values())[key]
        return self._data[key]

    def get(self, key: str, default: Any = None) -> Any:
        """执行 get。"""
        return self._data.get(key, default)

    def keys(self):
        """执行 keys。"""
        return self._data.keys()

    def __iter__(self):
        """执行 iter__。"""
        return iter(self._data)

    def __contains__(self, key: str) -> bool:
        """执行 contains__。"""
        return key in self._data

    def as_dict(self) -> dict[str, Any]:
        """执行 as_dict。"""
        return dict(self._data)

    def __repr__(self) -> str:
        """执行 repr__。"""
        return f"Row({self._data!r})"


class Result:
    """Result 类。"""
    def __init__(self, result: Any):
        """执行 init__。"""
        self._result = result
        self.rowcount = result.rowcount
        self.lastrowid: int | None = None

    def fetchone(self) -> Row | None:
        """执行 fetchone。"""
        row = self._result.fetchone()
        return Row(dict(row._mapping)) if row is not None else None

    def fetchall(self) -> list[Row]:
        """执行 fetchall。"""
        return [Row(dict(row._mapping)) for row in self._result.fetchall()]


class Conn:
    """SQLAlchemy Connection 的薄适配层。

    - `execute(stmt, params)` 接受 SQLAlchemy Core 语句（推荐）。
    - `fetchone/fetchall` 返回 dict-like Row，兼容 `row["col"]` / `dict(row)`。
    - `lastrowid`：本次 INSERT 的自增主键（通过 inserted_primary_key 读取）。
    """

    def __init__(self, conn: Connection):
        """执行 init__。"""
        self._conn = conn
        self.lastrowid: int | None = None
        self._last_result = None

    @property
    def raw(self) -> Connection:
        """返回底层 SQLAlchemy 连接，仅供同事务仓储组合使用。"""
        return self._conn

    def execute(self, statement: Any, params: Any = None):
        # 兼容测试夹具中临时构造数据的原生 SQL 字符串（生产代码只用 SQLAlchemy Core）。
        """执行 execute。"""
        if isinstance(statement, str):
            statement = text(statement)
            if params is not None and not isinstance(params, dict):
                # SQLAlchemy 2.x text() 需要具名参数；把 `?` 占位符转成 :p0/:p1 ...
                names = {}
                sql = statement.text
                for i, value in enumerate(params):
                    name = f"p{i}"
                    names[name] = value
                    sql = sql.replace("?", f":{name}", 1)
                statement = text(sql)
                params = names
        result = (
            self._conn.execute(statement, params)
            if params is not None
            else self._conn.execute(statement)
        )
        self._last_result = result
        if result.is_insert:
            try:
                pk = result.inserted_primary_key
                self.lastrowid = int(pk[0]) if pk and pk[0] is not None else None
            except (AttributeError, NotImplementedError, Exception):
                # executemany 不支持 inserted_primary_key；不影响调用方。
                self.lastrowid = None
        return Result(result)

    def commit(self) -> None:
        """执行 commit。"""
        pass

    def rollback(self) -> None:
        """执行 rollback。"""
        pass

    @property
    def inserted_primary_key(self) -> tuple | None:
        """读取最近一次 INSERT 的主键，兼容 SQLAlchemy Core 结果。"""
        if self._last_result is None:
            return None
        try:
            return self._last_result.inserted_primary_key
        except (AttributeError, NotImplementedError, Exception):
            return None


@contextmanager
def with_conn() -> Iterator[Conn]:
    """开启事务：正常退出提交，异常回滚。"""
    with engine.get_engine().connect() as raw:
        with raw.begin():
            yield Conn(raw)


@contextmanager
def with_read_conn() -> Iterator[Conn]:
    """只读连接，不显式开启事务。"""
    with engine.get_engine().connect() as raw:
        yield Conn(raw)


def rows_to_dicts(rows: list[Row]) -> list[dict]:
    """执行 rows_to_dicts。"""
    return [dict(row) for row in rows]

def dialect_insert(table):
    """返回支持 ON CONFLICT 的 Insert 构造器，按当前 Engine 方言选择。

    这样 upsert 语句仍是 SQLAlchemy Core 构造，不做方言特有字符串拼接，
    切换 PostgreSQL 时只需更换 Engine，repo 代码不变。
    """
    from sqlalchemy.dialects import postgresql, sqlite
    name = engine.get_engine().dialect.name
    if name == "postgresql":
        return postgresql.insert(table)
    return sqlite.insert(table)


def resolve_device_id(conn: Conn, device_code: str, *, create: bool = True) -> tuple[int, bool]:
    """把外部设备编号解析为 devices.id，必要时自动建档。"""
    code = str(device_code or "").strip()
    if not code:
        raise ValueError("设备编号不能为空")
    row = conn.execute(
        select(engine.devices.c.id).where(engine.devices.c.device_code == code)
    ).fetchone()
    if row is not None:
        return int(row["id"]), False
    if not create:
        raise KeyError(code)
    conn.execute(engine.devices.insert().values(
        device_code=code,
        device_name=code,
        device_model="",
        enabled=1,
        remark="",
    ))
    row = conn.execute(
        select(engine.devices.c.id).where(engine.devices.c.device_code == code)
    ).fetchone()
    if row is None:
        raise RuntimeError("设备建档失败")
    return int(row["id"]), True


def resolve_device_code(conn: Conn, device_id: int | str) -> str:
    """把内部设备 ID 转回外部设备编号；找不到时返回原值字符串。"""
    try:
        internal_id = int(device_id)
    except (TypeError, ValueError):
        return str(device_id or "")
    row = conn.execute(
        select(engine.devices.c.device_code).where(engine.devices.c.id == internal_id)
    ).fetchone()
    return str(row["device_code"]) if row is not None else str(internal_id)
