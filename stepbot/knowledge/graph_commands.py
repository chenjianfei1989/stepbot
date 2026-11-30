"""处理关系图谱的本地终端命令。"""

from shlex import split

from .graph import Edge, GraphStore
from ..session import SessionError
from ..tool_safety import terminal_text


GRAPH_USAGE = (
    "用法：/graph add 起点 关系类型 终点、/graph delete 起点 关系类型 终点、"
    "/graph neighbors 实体、/graph path 起点 终点"
)


def parse_graph_command(command: str) -> str | None:
    """识别 /graph 命令并保留待解析的参数。"""
    words = command.split(maxsplit=1)
    if not words or words[0] != "/graph":
        return None
    return words[1] if len(words) == 2 else ""


def _format_edge(edge: Edge) -> str:
    """将一条有向关系格式化为终端显示的文字。"""
    return terminal_text(f"{edge.source} ─[{edge.relation}]→ {edge.target}")


def manage_graph(store: GraphStore, arguments: str) -> str:
    """执行图谱命令，展示实际方向和关系类型。"""
    try:
        words = split(arguments)
    except ValueError:
        raise SessionError("引号没有闭合。实体或关系类型包含空格时，请用双引号包起来。") from None
    if not words:
        return GRAPH_USAGE
    action, *fields = words
    if action in ("add", "delete"):
        if len(fields) != 3:
            raise SessionError(f"用法：/graph {action} 起点 关系类型 终点")
        edge = Edge(*fields)
        if action == "add":
            return f"已保存关系：{_format_edge(store.add(edge))}"
        if store.delete(edge):
            return f"已删除关系：{_format_edge(edge)}"
        return f"找不到关系：{_format_edge(edge)}"
    if action == "neighbors":
        if len(fields) != 1:
            raise SessionError("用法：/graph neighbors 实体")
        neighbors = store.neighbors(fields[0])
        if not neighbors:
            return "没有相邻关系。"
        return "相邻关系\n" + "\n".join(_format_edge(edge) for edge in neighbors)
    if action == "path":
        if len(fields) != 2:
            raise SessionError("用法：/graph path 起点 终点")
        path = store.shortest_path(*fields)
        if path is None:
            return "没有找到有向路径。"
        if not path:
            return f"起点和终点相同：{terminal_text(fields[0].strip())}，0 条关系。"
        return f"最短路径 · {len(path)} 条关系\n" + "\n".join(_format_edge(edge) for edge in path)
    raise SessionError(GRAPH_USAGE)
