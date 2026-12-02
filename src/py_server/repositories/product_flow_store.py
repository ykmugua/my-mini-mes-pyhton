"""Flow 模块兼容入口：委托 flow_store 实现新版表访问。"""

from __future__ import annotations

from . import flow_store


def get_or_create_workpiece(*args, **kwargs):
    return flow_store.get_or_create_workpiece(*args, **kwargs)


def get_workpiece(*args, **kwargs):
    return flow_store.get_workpiece(*args, **kwargs)


def set_workpiece_status(*args, **kwargs):
    return flow_store.set_workpiece_status(*args, **kwargs)


def list_locked(*args, **kwargs):
    return flow_store.list_locked(*args, **kwargs)


def list_overview(*args, **kwargs):
    return flow_store.list_overview(*args, **kwargs)


def get_overview_by_barcode(*args, **kwargs):
    return flow_store.get_overview_by_barcode(*args, **kwargs)


def get_active(*args, **kwargs):
    return flow_store.get_active(*args, **kwargs)


def list_active(*args, **kwargs):
    return flow_store.list_active(*args, **kwargs)


def delete_active_barcodes(*args, **kwargs):
    return flow_store.delete_active_barcodes(*args, **kwargs)


def append_route_log(*args, **kwargs):
    return flow_store.append_route_log(*args, **kwargs)


def list_flow(*args, **kwargs):
    return flow_store.list_flow(*args, **kwargs)


def append_lock_log(*args, **kwargs):
    return flow_store.append_lock_log(*args, **kwargs)


def reset_all(*args, **kwargs):
    return flow_store.reset_all(*args, **kwargs)
