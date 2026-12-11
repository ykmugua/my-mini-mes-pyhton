"""监控统计页聚合：最终测试报告按工件条码去重，时间以 create_time 为准。"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Iterable

from sqlalchemy import func, select

from .. import config, db, engine
from ..constants import RESULT_PASS
from .base import Conn, rows_to_dicts, with_read_conn


TARGET_YIELD = 98.0


def _final_records(conn: Conn) -> list[dict]:
    rows = rows_to_dicts(
        conn.execute(
            select(engine.test_records).where(
                func.lower(engine.test_records.c.is_final_report) == "true"
            )
        ).fetchall()
    )
    result = []
    for row in rows:
        ts = db.parse_ts(row.get("create_time"))
        barcode = str(row.get("barcode") or "").strip()
        if ts is None or not barcode:
            continue
        result.append({**row, "barcode": barcode, "ts": ts})
    return result


def _filter_records(
    records: Iterable[dict],
    *,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
) -> list[dict]:
    filters = {
        "process_code": process_code,
        "component_code": component_code,
        "step_no": step_no,
        "device_code": device_code,
    }
    active = {key: value for key, value in filters.items() if value}
    return [
        row for row in records
        if all(str(row.get(key) or "") == value for key, value in active.items())
    ]


def _latest_per_barcode(records: Iterable[dict]) -> list[dict]:
    latest: dict[str, dict] = {}
    for row in records:
        current = latest.get(row["barcode"])
        if current is None or row["ts"] >= current["ts"]:
            latest[row["barcode"]] = row
    return list(latest.values())


def _metrics(records: Iterable[dict]) -> dict:
    rows = list(records)
    production = len(rows)
    pass_count = sum(1 for row in rows if str(row.get("result") or "") == RESULT_PASS)
    return {
        "production": production,
        "pass_count": pass_count,
        "fail_count": production - pass_count,
        "yield_rate": round(pass_count / production * 100, 2) if production else 0.0,
    }


def _fail_steps(row: dict) -> list[str]:
    """把 fail_test_steps JSON 转成失败步骤列表。"""
    value = row.get("fail_test_steps")
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return [text]
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    return [str(parsed)] if str(parsed).strip() else []


def _group_metrics(records: Iterable[dict], key_fn) -> dict:
    groups: dict = {}
    for row in records:
        key = key_fn(row)
        if key not in (None, ""):
            groups.setdefault(key, []).append(row)
    return {key: _metrics(rows) for key, rows in groups.items()}


def _day_start(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=config.timezone())


def _month_start(day: date) -> datetime:
    return _day_start(day.replace(day=1))


def _series(records: Iterable[dict], label_fn) -> list[dict]:
    buckets: dict[str, list[dict]] = {}
    for row in records:
        buckets.setdefault(label_fn(row["ts"]), []).append(row)
    return [
        {"label": label, **_metrics(rows)}
        for label, rows in sorted(buckets.items(), key=lambda item: item[0])
    ]


def _device_names(conn: Conn) -> dict[str, str]:
    return {
        str(row.get("device_code") or ""): str(
            row.get("device_name") or row.get("device_code") or ""
        )
        for row in rows_to_dicts(conn.execute(select(engine.devices)).fetchall())
    }


def statistics_options(conn: Conn | None = None) -> dict:
    """返回统计页筛选选项，选项来自主数据与最终报告快照。"""
    if conn is None:
        with with_read_conn() as own:
            return statistics_options(own)
    records = _final_records(conn)
    processes = {str(row.get("process_code") or "") for row in records}
    components = {str(row.get("component_code") or "") for row in records}
    steps = {str(row.get("step_no") or "") for row in records}
    devices = {str(row.get("device_code") or "") for row in records}
    processes.update(
        str(row.get("process_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.processes)).fetchall())
    )
    components.update(
        str(row.get("component_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.components)).fetchall())
    )
    steps.update(
        str(row.get("step_no") or "")
        for row in rows_to_dicts(conn.execute(select(engine.steps)).fetchall())
    )
    devices.update(
        str(row.get("device_code") or "")
        for row in rows_to_dicts(conn.execute(select(engine.devices)).fetchall())
    )
    step_names = {
        str(row.get("step_no") or ""): str(row.get("step_name") or "")
        for row in rows_to_dicts(conn.execute(select(engine.steps)).fetchall())
    }
    device_names = _device_names(conn)
    years = sorted({row["ts"].year for row in records}, reverse=True)
    return {
        "process_codes": sorted(value for value in processes if value),
        "component_codes": sorted(value for value in components if value),
        "steps": [
            {"step_no": value, "step_name": step_names.get(value, "")}
            for value in sorted(value for value in steps if value)
        ],
        "devices": [
            {"device_code": value, "device_name": device_names.get(value, value)}
            for value in sorted(value for value in devices if value)
        ],
        "years": years,
    }


def statistics_snapshot(
    *,
    monthly_start_year: int,
    monthly_end_year: int,
    daily_start_date: date,
    daily_end_date: date,
    hourly_date: date,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    conn: Conn | None = None,
) -> dict:
    """返回固定 KPI、三个独立时间范围的图表和日期区间设备明细。"""
    if monthly_end_year < monthly_start_year:
        raise ValueError("结束年份不能早于开始年份")
    if daily_end_date < daily_start_date:
        raise ValueError("结束日期不能早于开始日期")
    if conn is None:
        with with_read_conn() as own:
            return statistics_snapshot(
                monthly_start_year=monthly_start_year,
                monthly_end_year=monthly_end_year,
                daily_start_date=daily_start_date,
                daily_end_date=daily_end_date,
                hourly_date=hourly_date,
                process_code=process_code,
                component_code=component_code,
                step_no=step_no,
                device_code=device_code,
                conn=own,
            )

    records = _filter_records(
        _final_records(conn),
        process_code=process_code,
        component_code=component_code,
        step_no=step_no,
        device_code=device_code,
    )
    canonical = _latest_per_barcode(records)
    now = datetime.now(config.timezone())
    today = now.date()
    month_start = _month_start(today)
    tomorrow_start = _day_start(today + timedelta(days=1))
    kpis = {
        "cumulative": _metrics(canonical),
        "month": _metrics(row for row in canonical if month_start <= row["ts"] < tomorrow_start),
        "today": _metrics(row for row in canonical if _day_start(today) <= row["ts"] < tomorrow_start),
    }

    monthly_start = _day_start(date(monthly_start_year, 1, 1))
    monthly_end = _day_start(date(monthly_end_year + 1, 1, 1))
    daily_start = _day_start(daily_start_date)
    daily_end = _day_start(daily_end_date + timedelta(days=1))
    hourly_start = _day_start(hourly_date)
    hourly_end = hourly_start + timedelta(days=1)
    monthly_records = [row for row in canonical if monthly_start <= row["ts"] < monthly_end]
    daily_records = [row for row in canonical if daily_start <= row["ts"] < daily_end]
    hourly_records = [row for row in canonical if hourly_start <= row["ts"] < hourly_end]

    device_names = _device_names(conn)
    detail_rows = []
    for code in sorted({str(row.get("device_code") or "") for row in records if row.get("device_code")}):
        device_all = _latest_per_barcode(row for row in records if row.get("device_code") == code)
        device_range = [row for row in device_all if daily_start <= row["ts"] < daily_end]
        device_today = [row for row in device_range if _day_start(today) <= row["ts"] < tomorrow_start]
        device_month = [row for row in device_range if month_start <= row["ts"] < tomorrow_start]
        detail_rows.append(
            {
                "device_code": code,
                "device_name": device_names.get(code, code),
                "range": _metrics(device_range),
                "today": _metrics(device_today),
                "month": _metrics(device_month),
                "cumulative": _metrics(device_all),
                "daily": _series(device_range, lambda ts: ts.strftime("%m-%d")),
            }
        )

    product_rows = []
    for code in sorted(
        {str(row.get("component_code") or "") for row in records if row.get("component_code")}
    ):
        product_all = _latest_per_barcode(
            row for row in records if row.get("component_code") == code
        )
        product_range = [row for row in product_all if daily_start <= row["ts"] < daily_end]
        product_rows.append(
            {
                "component_code": code,
                "range": _metrics(product_range),
                "today": _metrics(
                    row for row in product_range if _day_start(today) <= row["ts"] < tomorrow_start
                ),
                "month": _metrics(
                    row for row in product_range if month_start <= row["ts"] < tomorrow_start
                ),
                "cumulative": _metrics(product_all),
                "daily": _series(product_range, lambda ts: ts.strftime("%m-%d")),
                "devices": [
                    {"device_code": device_code, **metrics}
                    for device_code, metrics in _group_metrics(
                        product_range, lambda row: str(row.get("device_code") or "")
                    ).items()
                ],
            }
        )

    failure_counts: dict[str, int] = {}
    failure_records = []
    for row in daily_records:
        if str(row.get("result") or "") != RESULT_PASS:
            steps = _fail_steps(row) or ["未记录失败步骤"]
            for step in steps:
                failure_counts[step] = failure_counts.get(step, 0) + 1
            failure_records.append(
                {
                    "time": row["ts"].strftime("%Y/%m/%d %H:%M:%S"),
                    "device_code": str(row.get("device_code") or ""),
                    "device_name": device_names.get(str(row.get("device_code") or ""), ""),
                    "component_code": str(row.get("component_code") or ""),
                    "barcode": str(row.get("barcode") or ""),
                    "test_item": "、".join(steps),
                    "test_record_id": int(row.get("id") or 0),
                }
            )

    production_rows = []
    for key, metrics in _group_metrics(
        daily_records,
        lambda row: (str(row.get("device_code") or ""), str(row.get("component_code") or "")),
    ).items():
        device_code, component_code = key
        production_rows.append(
            {
                "device_code": device_code,
                "device_name": device_names.get(device_code, device_code),
                "component_code": component_code,
                **metrics,
            }
        )
    production_rows.sort(key=lambda row: (-int(row["production"]), row["device_code"], row["component_code"]))
    failure_by_device = [
        {"device_code": code, **metrics}
        for code, metrics in _group_metrics(
            (row for row in daily_records if str(row.get("result") or "") != RESULT_PASS),
            lambda row: str(row.get("device_code") or ""),
        ).items()
    ]
    failure_by_device.sort(key=lambda row: (-int(row["fail_count"]), row["device_code"]))

    return {
        "line_name": "当前产线",
        "filters": {
            "process_code": process_code or "",
            "component_code": component_code or "",
            "step_no": step_no or "",
            "device_code": device_code or "",
        },
        "windows": {
            "monthly": {"start_year": monthly_start_year, "end_year": monthly_end_year},
            "daily": {"start": daily_start_date.isoformat(), "end": daily_end_date.isoformat()},
            "hourly": {"date": hourly_date.isoformat()},
        },
        "target_yield": TARGET_YIELD,
        "kpis": kpis,
        "range_metrics": _metrics(daily_records),
        "monthly": _series(monthly_records, lambda ts: ts.strftime("%Y-%m")),
        "daily": _series(daily_records, lambda ts: ts.strftime("%m-%d")),
        "hourly": _series(hourly_records, lambda ts: ts.strftime("%H:00")),
        "devices": detail_rows,
        "products": product_rows,
        "failures": [
            {"reason": reason, "count": count}
            for reason, count in sorted(failure_counts.items(), key=lambda item: (-item[1], item[0]))
        ],
        "failure_records": failure_records,
        "failure_by_device": failure_by_device,
        "production_rows": production_rows,
    }
