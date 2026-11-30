# 第 34 节 读取公开网页并回答问题

## 跟做路线

1. **开跑前**　先会看工具活动。真实读取需要网络和启用网页工具，也可先跑文末的本地测试。
2. **读源码时**　跟踪测试页面从响应到提取文本，再到标记来源的工具消息。
3. **学完后**　能用读取记录核实实际取到了网页，并从拒绝提示判断本次未读取。

## 本节讲解内容

- 开启 `read_web_page`，查看工具活动并用页面内容回答。
- 理解响应正文、最终网址和截断标志如何传给模型。

## 功能是怎么跑起来的

启用网页工具后，模型可以为用户给出的地址发起读取。工具校验公开 HTTP(S) 地址，最多跟随 3 次跳转，每一跳都重新校验。单次总时限为 12 秒，最多保留 256 KiB 响应体和 12,000 个正文字符。HTML 会提取文本，页面中的 JavaScript 不会运行。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [setup.py](../../../stepbot/tools/setup.py) | 根据 `STEPBOT_TOOL_WEB` 决定注册与审批要求。 |
| [web_reader.py](../../../stepbot/tools/web_reader.py) | `_fetch_page()` 校验地址、处理跳转、读取响应。 |
| [web_text.py](../../../stepbot/tools/web_text.py) | `extract_text()` 解码并提取文本。 |
| [activity.py](../../../stepbot/tools/activity.py) | 显示正文字符数和截断提示。 |
| [tool_turn.py](../../../stepbot/conversation/tool_turn.py) | `_append_tool_result()` 给结果添加外部来源标记。 |

## 核心代码逐段讲解

```python
return {
    "url": target.url, "text": text[:MAX_TEXT_CHARACTERS],
    "truncated": len(raw) > MAX_BODY_BYTES or len(text) > MAX_TEXT_CHARACTERS,
}
```

`target.url` 指向最终响应的页面。`truncated` 同时检查字节和字符两道上限。UTF-8 中文常用多个字节，所以两者的计数可能不同。终端只显示工具摘要，正文作为工具结果交给模型。

## Python 语法专题

- `text[:MAX_TEXT_CHARACTERS]` 表示从开头切到指定位置，字符串更短时直接得到全部内容。
- `try ... finally` 确保读取结束、跳转或出错时都释放连接，和 Java 的 `finally` 类似。
- `dict[str, object]` 给字典标注类型，实际值可以是字符串或布尔值。交给模型前再用 `json.dumps()` 序列化。

## 最小可运行示例

在项目 `.env` 设置 `STEPBOT_TOOL_WEB=allow` 并重启 StepBot。在 `你：` 后输入「请读取 https://www.iana.org/domains/reserved，告诉我哪些域名可以用于文档示例，并注明来源」。

工具执行时应出现 `read_web_page 已读取网页`，随后才是模型回答。如果只有回答，先看启动状态和模型是否发起了工具调用。

## StepBot 动手练习与参考答案

把权限改为 `ask` 并重启，再发同一个问题。在确认提示输入 `n`，工具应返回用户拒绝的提示。这样可以从终端验证权限路径。网页读取测试可运行 `uv run python -B -m unittest discover -s tests -p test_web_reader.py`。

[上一课](../phase-4/33-knowledge-graph.md) · [返回学习目录](../README.md) · [下一课](../phase-4/35-browser-operations.md) · 功能提交 `5b81038`
