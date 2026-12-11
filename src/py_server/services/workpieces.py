"""工件与产品流转查询。"""

from __future__ import annotations

from ..repositories import product_query_repo


def query_workpieces(**kwargs) -> list[dict]:
    """查询workpieces。"""
    return product_query_repo.list_workpieces(**kwargs)


def workpiece_detail(workpiece: str) -> dict | None:
    """执行 workpiece_detail。"""
    return product_query_repo.get_workpiece(workpiece)


def workpiece_test_history(workpiece: str) -> list[dict]:
    """测试履历：优先 V1.3 整单（主子表），无则回退旧 test_results 单条。"""
    reports = product_query_repo.test_reports_history(workpiece)
    if reports:
        return reports
    return product_query_repo.test_history(workpiece)


def workpiece_unlock_history(workpiece: str) -> list[dict]:
    """执行 workpiece_unlock_history。"""
    return product_query_repo.unlock_history(workpiece)


def product_route_detail(component_code: str) -> dict:
    """执行 product_route_detail。"""
    return {
        "info": product_query_repo.product_info(component_code),
        "route": product_query_repo.product_route(component_code),
    }


def distinct_products() -> list[str]:
    """执行 distinct_products。"""
    return product_query_repo.distinct_products()
