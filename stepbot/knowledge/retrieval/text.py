"""切分文档并按中英文关键词匹配片段。"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from heapq import nlargest


CHUNK_CHARACTERS = 600
MAX_MATCHES = 4
_HAN = re.compile(r"([\u3400-\u9fff]+)")
_WORD = re.compile(r"[^\W_]+")
_COMMON_QUERY_TERMS = {
    "a", "an", "and", "are", "does", "for", "in", "is", "of", "on", "please",
    "the", "to", "what", "how", "when", "which", "where",
    "请问", "什么", "怎么", "如何", "多少", "根据", "文档", "资料", "告诉",
}


@dataclass(frozen=True)
class Chunk:
    """记录片段正文和从 1 开始的原文行号。"""

    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True)
class Match:
    """保留一个片段及其来源路径。"""

    source: str
    chunk: Chunk

    @property
    def citation(self) -> str:
        """将文件相对路径和原文行号范围拼成引用。"""
        return f"{self.source}:L{self.chunk.start_line}-L{self.chunk.end_line}"


def split_document(text: str) -> list[Chunk]:
    """按行合并短文本，超长单行分段后仍引用其原始行号。"""
    chunks: list[Chunk] = []
    start_line = 0
    end_line = 0
    parts: list[str] = []
    length = 0
    for line_number, line in enumerate(text.splitlines(), 1):
        for offset in range(0, max(len(line), 1), CHUNK_CHARACTERS):
            part = line[offset : offset + CHUNK_CHARACTERS]
            if parts and length + 1 + len(part) > CHUNK_CHARACTERS:
                combined = "\n".join(parts)
                if combined.strip():
                    chunks.append(Chunk(start_line, end_line, combined))
                parts = []
                length = 0
            if not parts:
                start_line = line_number
            else:
                length += 1
            parts.append(part)
            length += len(part)
            end_line = line_number
    if parts and (combined := "\n".join(parts)).strip():
        chunks.append(Chunk(start_line, end_line, combined))
    return chunks


def _terms(text: str) -> set[str]:
    """英文按单词切分，中文按相邻两字切分。"""
    terms: set[str] = set()
    for index, part in enumerate(_HAN.split(text)):
        if index % 2:
            if len(part) == 1:
                terms.add(part)
            else:
                terms.update(part[position : position + 2] for position in range(len(part) - 1))
        else:
            terms.update(_WORD.findall(part))
    return terms


def rank_matches(query: str, matches: Iterable[Match]) -> list[Match]:
    """用命中的不同关键词数量排序，只保留最相关的少量片段。"""
    normalized_query = unicodedata.normalize("NFKC", query).casefold().strip()
    query_terms = _terms(normalized_query) - _COMMON_QUERY_TERMS
    if not query_terms:
        return []
    single_han = {term for term in query_terms if len(term) == 1 and _HAN.fullmatch(term)}

    def candidates():
        """遍历候选片段，计算查询词及完整查询匹配的得分。"""
        for match in matches:
            normalized = unicodedata.normalize("NFKC", f"{match.source}\n{match.chunk.text}").casefold()
            found = query_terms & _terms(normalized)
            found.update(term for term in single_han if term in normalized)
            if found:
                yield (len(found) + (len(query_terms) if normalized_query in normalized else 0), match)

    return [match for _, match in nlargest(MAX_MATCHES, candidates(), key=lambda item: item[0])]
