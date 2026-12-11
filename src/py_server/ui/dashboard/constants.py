"""测试数据看板常量。"""

from __future__ import annotations




DEFAULT_COLS = 6


status_refresh_interval = "1s"


step_refresh_interval = "5s"


DASHBOARD_VIEW_TABS = "dashboard_view_tabs"


DASHBOARD_CARD_VIEWS = ("监控", "统计", "失败详情", "设备控制")


DASHBOARD_CARD_DEFAULT_VIEW = DASHBOARD_CARD_VIEWS[0]


DASHBOARD_CARD_HEIGHT = 340


DASHBOARD_BARCODE_ROWS = 4


STATUS_LABELS = {
    "空闲": "空闲",
    "测试中": "测试中",
    "通过": "通过",
    "失败": "失败",
    "禁用": "禁用",
    "离线": "离线",
}


STATUS_COLORS = {
    "空闲": "#888888",
    "测试中": "#4287f5",
    "通过": "#28a745",
    "失败": "#dc3545",
    "禁用": "#333333",
    "离线": "#6c757d",
}


STATUS_NO_CHART = {"禁用"}


METRIC_ITEMS = ["测试总数", "一次通过", "复测通过", "失败"]


FIELD_MAP = {
    "测试总数": "total",
    "一次通过": "first_pass",
    "复测通过": "retest_pass",
    "失败": "fail",
}


MON_DEL_CLICK = "mon_device_delete_click"


MON_DEL_PENDING = "mon_device_delete_pending"
