"""通过标准输入输出提供本地 MCP 演示工具。"""

from mcp.server.fastmcp import FastMCP


server = FastMCP("StepBot 本地演示")


@server.tool()
def word_count(text: str) -> dict[str, int]:
    """按空白分词，统计一段文本的词数。"""
    if len(text) > 1000:
        raise ValueError("文本不能超过 1000 个字符。")
    return {"word_count": len(text.split())}


if __name__ == "__main__":
    server.run(transport="stdio")
