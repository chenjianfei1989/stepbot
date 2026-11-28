"""从允许读取的网页响应中提取可见文本。"""

from html.parser import HTMLParser


_HIDDEN_TAGS = {"script", "style", "template", "noscript", "svg"}
_BLOCK_TAGS = {"title", "p", "div", "section", "article", "header", "footer", "nav", "li", "tr", "br",
               "h1", "h2", "h3", "h4", "h5", "h6", "pre"}


class _PageTextParser(HTMLParser):
    """收集正文和标题，忽略脚本、样式等内容。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN_TAGS:
            self._hidden.append(tag)
        elif tag in _BLOCK_TAGS and not self._hidden:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._hidden and tag == self._hidden[-1]:
            self._hidden.pop()
        elif tag in _BLOCK_TAGS and not self._hidden:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def extract_text(raw: bytes, media_type: str, charset: str | None) -> str:
    """按声明的字符集解码，并整理 HTML 或纯文本。"""
    try:
        text = raw.decode(charset or "utf-8-sig", errors="replace")
    except (LookupError, UnicodeError):
        text = raw.decode("utf-8-sig", errors="replace")
    if media_type != "text/html":
        return text.strip()
    parser = _PageTextParser()
    parser.feed(text)
    parser.close()
    return "\n".join(line for part in "".join(parser.parts).splitlines() if (line := " ".join(part.split())))
