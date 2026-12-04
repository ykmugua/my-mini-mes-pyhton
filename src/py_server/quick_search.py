"""安全的快速搜索表达式解析：支持模糊搜索与简单布尔表达式。"""

from __future__ import annotations


def _split_expr(text: str, sep: str) -> list[str]:
    """按分隔符切分表达式，忽略括号内的分隔符。"""
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "(":
            depth += 1
            current.append(text[i])
            i += 1
            continue
        if text[i] == ")":
            depth -= 1
            current.append(text[i])
            i += 1
            continue
        if depth == 0 and text.startswith(sep, i):
            parts.append("".join(current).strip())
            current = []
            i += len(sep)
            continue
        current.append(text[i])
        i += 1
    parts.append("".join(current).strip())
    return parts


def _eval_condition(condition: str, row: dict, fields: tuple[str, ...]) -> bool:
    """执行单个 field=value / field==value 或 field!=value 条件。"""
    for op in ("!=", "==", "="):
        if op in condition:
            field, value = condition.split(op, 1)
            field = field.strip()
            value = value.strip().strip("\"'")
            if field not in fields:
                raise ValueError(f"不支持的搜索字段：{field}")
            actual = str(row.get(field) or "")
            return actual != value if op == "!=" else actual == value
    raise ValueError(f"搜索表达式不合法：{condition}")


def _eval_expr(text: str, row: dict, fields: tuple[str, ...]) -> bool:
    """安全解析布尔表达式；不使用 eval。"""
    expr = str(text or "").strip()
    while expr.startswith("(") and expr.endswith(")"):
        inner = expr[1:-1].strip()
        depth = 0
        balanced = True
        for ch in inner:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth < 0:
                    balanced = False
                    break
        if balanced and depth == 0:
            expr = inner
        else:
            break
    or_parts = _split_expr(expr, "||")
    if len(or_parts) > 1:
        return any(_eval_expr(part, row, fields) for part in or_parts)
    and_parts = _split_expr(expr, "&&")
    if len(and_parts) > 1:
        return all(_eval_expr(part, row, fields) for part in and_parts)
    return _eval_condition(expr, row, fields)


def matches(text: str | None, row: dict, fields: tuple[str, ...]) -> bool:
    """表达式按逻辑匹配；普通输入按跨字段模糊匹配。"""
    query = "".join(str(text or "").split())
    if not query:
        return True
    if "=" in query or "&&" in query or "||" in query:
        return _eval_expr(query, row, fields)
    lowered = query.casefold()
    return any(lowered in str(row.get(field) or "").casefold() for field in fields)


def filter_rows(rows: list[dict], text: str | None, fields: tuple[str, ...]) -> list[dict]:
    """按快速搜索条件过滤行。"""
    return [row for row in rows if matches(text, row, fields)]
