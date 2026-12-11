"""程序、工序与组件的共享展示选项。"""

from __future__ import annotations

from typing import Any


def step_by_no(
    steps: list[dict[str, Any]], step_no: int | str | None
) -> dict[str, Any] | None:
    """按工序号查找工序。"""
    for step in steps:
        if str(step["step_no"]) == str(step_no):
            return step
    return None


def step_label(
    steps: list[dict[str, Any]],
    step_no: int | str | None,
) -> str:
    """返回工序显示标签。"""
    step = step_by_no(steps, step_no)
    if step is None:
        return "未配置工序"
    return f"{step['step_no']} - {step['step_name']}"


def enabled_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """过滤启用工序。"""
    return [step for step in steps if bool(step.get("enabled"))]


def program_select_label(
    program: dict[str, Any], steps: list[dict[str, Any]]
) -> str:
    """返回程序选择标签。"""
    step = step_by_no(steps, program.get("step_no"))
    step_name = str(step["step_name"]) if step else "未配置工序"
    return f"{program['program_name']} ({program['program_version']}) - {step_name}"


def program_component_count(
    program_code: int | str, program_components: list[dict[str, Any]]
) -> int:
    """统计程序关联组件数。"""
    return sum(
        1
        for item in program_components
        if str(item.get("program_id", item.get("program_code", ""))) == str(program_code)
    )


def program_type(component_count: int) -> str:
    """按关联组件数返回程序类型。"""
    if component_count == 0:
        return "未关联"
    if component_count == 1:
        return "单型号"
    return "多型号"


def available_program_versions(
    programs: list[dict[str, Any]],
    program_versions: list[dict[str, Any]],
) -> list[str]:
    """返回可选择的程序版本。"""
    versions: list[str] = []
    for item in program_versions:
        version = str(item.get("program_version", "")).strip()
        if version and version not in versions:
            versions.append(version)
    return versions


def program_version_description(
    programs: list[dict[str, Any]],
    program_versions: list[dict[str, Any]],
    program_code: int | str,
    version: str,
) -> str:
    """返回程序版本说明。"""
    for item in program_versions:
        if (
            str(item.get("program_id", item.get("program_code", ""))) == str(program_code)
            and item["program_version"] == version
        ):
            return str(item.get("version_description", ""))
    for program in programs:
        if (
            str(program.get("program_code", "")) == str(program_code)
            and str(program.get("program_version", "")) == version
        ):
            return str(program.get("version_description", ""))
    return ""


def next_program_code(programs: list[dict[str, Any]]) -> int:
    """生成下一个程序号。"""
    return max((int(program["program_code"]) for program in programs), default=0) + 1
