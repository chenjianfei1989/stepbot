"""用 MySQL 保存工作区文档索引，并按批检索片段。"""

import json
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from mysql.connector.abstracts import MySQLCursorAbstract

from ...session import SessionError
from .text import Chunk, Match, rank_matches, split_document


DOCUMENT_PAGE_SIZE = 20
MAX_QUERY_LENGTH = 500


class DocumentIndex:
    """每个工作区拥有独立的文档索引，源文件保留在原位置。"""

    def __init__(
        self, open_cursor: Callable[[], AbstractContextManager[MySQLCursorAbstract]], workspace: Path
    ) -> None:
        """绑定当前工作区和数据库游标工厂，并初始化文档索引表。"""
        self._cursor = open_cursor
        self._workspace_key = sha256(os.path.normcase(str(workspace.resolve())).encode("utf-8")).digest()
        with self._cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS stepbot_documents (
                    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY COMMENT '文档索引 ID',
                    workspace_key BINARY(32) NOT NULL COMMENT '工作区路径摘要，用于隔离不同目录',
                    path_key BINARY(32) NOT NULL COMMENT '文档相对路径摘要，用于查找重复导入',
                    source_path TEXT NOT NULL COMMENT '用于引用的工作区相对路径',
                    chunks JSON NOT NULL COMMENT '文档片段及起止行号',
                    UNIQUE KEY uq_stepbot_document (workspace_key, path_key),
                    KEY idx_stepbot_document_batch (workspace_key, id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='StepBot 本地文档索引'
                """
            )

    def import_document(self, source_path: str, text: str) -> tuple[int, int]:
        """把同一文档的片段放在一行中，重新导入时整行替换。"""
        chunks = split_document(text)
        if not chunks:
            raise SessionError("文档没有可索引的文本。")
        path_key = sha256(os.path.normcase(source_path).encode("utf-8")).digest()
        encoded = json.dumps([asdict(chunk) for chunk in chunks], ensure_ascii=False)
        with self._cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO stepbot_documents (workspace_key, path_key, source_path, chunks)
                VALUES (%s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE source_path = %s, chunks = %s
                """,
                (self._workspace_key, path_key, source_path, encoded, source_path, encoded),
            )
            cursor.execute(
                "SELECT id FROM stepbot_documents WHERE workspace_key = %s AND path_key = %s",
                (self._workspace_key, path_key),
            )
            row = cursor.fetchone()
        if row is None:
            raise SessionError("文档索引已被其他操作删除，请重试。")
        return row[0], len(chunks)

    def list_documents(self, page: int) -> list[tuple[int, str]]:
        """按导入顺序倒序分页，多取一行以判断是否还有下一页。"""
        with self._cursor() as cursor:
            cursor.execute(
                "SELECT id, source_path FROM stepbot_documents WHERE workspace_key = %s "
                "ORDER BY id DESC LIMIT %s OFFSET %s",
                (self._workspace_key, DOCUMENT_PAGE_SIZE + 1, (page - 1) * DOCUMENT_PAGE_SIZE),
            )
            return [(document_id, source) for document_id, source in cursor]

    def delete_document(self, document_id: int) -> bool:
        """删除当前工作区内指定文档的全部索引片段。"""
        with self._cursor() as cursor:
            cursor.execute(
                "DELETE FROM stepbot_documents WHERE workspace_key = %s AND id = %s",
                (self._workspace_key, document_id),
            )
            return cursor.rowcount == 1

    def search(
        self, query: str, *, check_cancelled: Callable[[], None] | None = None
    ) -> list[Match]:
        """读取本工作区最相关的片段。"""
        if not query.strip() or len(query) > MAX_QUERY_LENGTH:
            raise SessionError(f"用法：/docs ask 问题，最多 {MAX_QUERY_LENGTH} 个字符。")
        return rank_matches(query, self._indexed_chunks(check_cancelled))

    def _indexed_chunks(self, check_cancelled: Callable[[], None] | None) -> Iterator[Match]:
        """分批读取，避免把整个索引同时放入内存。"""
        last_id = 0
        while True:
            if check_cancelled is not None:
                check_cancelled()
            with self._cursor() as cursor:
                cursor.execute(
                    "SELECT id, source_path, chunks FROM stepbot_documents "
                    "WHERE workspace_key = %s AND id > %s ORDER BY id LIMIT %s",
                    (self._workspace_key, last_id, DOCUMENT_PAGE_SIZE),
                )
                rows = list(cursor)
            if not rows:
                return
            for document_id, source, encoded in rows:
                if check_cancelled is not None:
                    check_cancelled()
                for chunk in json.loads(encoded):
                    yield Match(source, Chunk(**chunk))
                last_id = document_id
            if len(rows) < DOCUMENT_PAGE_SIZE:
                return
