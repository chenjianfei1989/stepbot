"""把工具状态排成适合终端阅读的两列表格。"""

from unicodedata import east_asian_width


def _width(text: str) -> int:
    """按终端占用的列数计算宽度，常见中文字符占两列。"""
    return sum(2 if east_asian_width(char) in ("W", "F") else 1 for char in text)


def format_status_table(groups: dict[str, list[str]], width: int) -> str:
    """为长名单换行，每个功能名称留在同一行。"""
    state_width = max(_width(state) for state in groups)
    rows = [("状态", "功能")]
    for state, names in groups.items():
        lines: list[str] = []
        current = ""
        for name in names or ["无"]:
            joined = f"{current}、{name}" if current else name
            if current and _width(joined) > width - state_width - 3:
                lines.append(current)
                current = name
            else:
                current = joined
        lines.append(current)
        rows.append((state, lines[0]))
        rows.extend(("", line) for line in lines[1:])

    feature_width = max(_width(features) for _, features in rows)
    header = "─" * (state_width + 1) + "┼" + "─" * (feature_width + 1)
    table = [f"{state}{' ' * (state_width - _width(state))} │ {features}" for state, features in rows]
    table.insert(1, header)
    return "\n".join(table)
