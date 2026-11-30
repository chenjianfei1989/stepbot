"""保存工作区关系图谱，查询相邻关系和有向路径。"""

import os
from collections import defaultdict, deque
from collections.abc import Callable, Iterable
from contextlib import AbstractContextManager
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple

from mysql.connector.abstracts import MySQLCursorAbstract

from ..session import SessionError


MAX_ENTITY_LENGTH = 120
MAX_RELATION_LENGTH = 80


class Edge(NamedTuple):
    """一条从起点指向终点的带类型关系。"""

    source: str
    relation: str
    target: str


def _validate_name(value: str, limit: int, label: str) -> str:
    """清理关系字段的首尾空白，并校验名称是否在长度范围内。"""
    value = value.strip()
    if not value or len(value) > limit or not value.isprintable():
        raise SessionError(f"{label}须为 1 到 {limit} 个可打印字符。")
    return value


def _validate_edge(edge: Edge) -> Edge:
    """校验一条边的起点、关系类型和终点。"""
    return Edge(
        _validate_name(edge.source, MAX_ENTITY_LENGTH, "起点"),
        _validate_name(edge.relation, MAX_RELATION_LENGTH, "关系类型"),
        _validate_name(edge.target, MAX_ENTITY_LENGTH, "终点"),
    )


def find_shortest_path(edges: Iterable[Edge], source: str, target: str) -> list[Edge] | None:
    """用广度优先搜索返回边数最少的有向路径。"""
    outgoing: dict[str, list[Edge]] = defaultdict(list)
    entities: set[str] = set()
    for edge in edges:
        outgoing[edge.source].append(edge)
        entities.update((edge.source, edge.target))
    if source not in entities or target not in entities:
        return None

    pending = deque([source])
    previous: dict[str, Edge | None] = {source: None}
    while pending:
        current = pending.popleft()
        if current == target:
            path = []
            while (edge := previous[current]) is not None:
                path.append(edge)
                current = edge.source
            return list(reversed(path))
        for edge in outgoing.get(current, []):
            if edge.target not in previous:
                previous[edge.target] = edge
                pending.append(edge.target)
    return None


class GraphStore:
    """用 MySQL 存储工作区独立的关系图谱。"""

    def __init__(
        self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]], workspace: Path
    ) -> None:
        """绑定工作区和数据库游标工厂，并初始化图谱表。"""
        self._cursor = open_cursor
        self._workspace_key = sha256(os.path.normcase(str(workspace.resolve())).encode("utf-8")).digest()
        with self._cursor() as cursor:
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS stepbot_graph_edges (
                    workspace_key BINARY(32) NOT NULL COMMENT '工作区路径摘要',
                    source_entity VARCHAR({MAX_ENTITY_LENGTH}) NOT NULL COMMENT '关系起点实体',
                    relation_type VARCHAR({MAX_RELATION_LENGTH}) NOT NULL COMMENT '关系类型',
                    target_entity VARCHAR({MAX_ENTITY_LENGTH}) NOT NULL COMMENT '关系终点实体',
                    PRIMARY KEY (workspace_key, source_entity, relation_type, target_entity),
                    KEY idx_stepbot_graph_target (workspace_key, target_entity)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin COMMENT='StepBot 工作区关系图谱'
                """
            )

    def add(self, edge: Edge) -> Edge:
        """保存一条关系，重复提交时保留同一条记录。"""
        edge = _validate_edge(edge)
        with self._cursor() as cursor:
            cursor.execute(
                "INSERT INTO stepbot_graph_edges (workspace_key, source_entity, relation_type, target_entity) "
                "VALUES (%s, %s, %s, %s) ON DUPLICATE KEY UPDATE relation_type = %s",
                (self._workspace_key, *edge, edge.relation),
            )
        return edge

    def delete(self, edge: Edge) -> bool:
        """删除三项完全匹配的关系。"""
        edge = _validate_edge(edge)
        with self._cursor() as cursor:
            cursor.execute(
                "DELETE FROM stepbot_graph_edges WHERE workspace_key = %s AND source_entity = %s "
                "AND relation_type = %s AND target_entity = %s",
                (self._workspace_key, *edge),
            )
            return cursor.rowcount == 1

    def neighbors(self, entity: str) -> list[Edge]:
        """同时查询指向该实体和从该实体出发的关系。"""
        entity = _validate_name(entity, MAX_ENTITY_LENGTH, "实体")
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT source_entity, relation_type, target_entity FROM stepbot_graph_edges "
                "WHERE workspace_key = %s AND (source_entity = %s OR target_entity = %s) "
                "ORDER BY source_entity, relation_type, target_entity",
                (self._workspace_key, entity, entity),
            )
            return [Edge(*row) for row in cursor]

    def shortest_path(self, source: str, target: str) -> list[Edge] | None:
        """读取当前工作区的关系并计算最短路径。"""
        source = _validate_name(source, MAX_ENTITY_LENGTH, "起点")
        target = _validate_name(target, MAX_ENTITY_LENGTH, "终点")
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT source_entity, relation_type, target_entity FROM stepbot_graph_edges "
                "WHERE workspace_key = %s ORDER BY source_entity, relation_type, target_entity",
                (self._workspace_key,),
            )
            return find_shortest_path((Edge(*row) for row in cursor), source, target)
