# 第 41 节 组合基础提示词和有序片段

## 跟做路线

1. **开跑前**　先看第 03 节的消息列表。先跑提示词测试，真实演示使用示例提示词包。
2. **读源码时**　对照配置文件片段顺序和首条 `system` 消息，交换片段后再比较。
3. **学完后**　能标出基础提示保持的位置和两个片段互换的位置。

## 本节讲解内容

- 用 `pack.toml` 配置基础提示和片段顺序。
- 在请求日志里核对系统消息的实际内容。

## 功能是怎么跑起来的

启动时通过 `STEPBOT_PROMPT_PACK` 选择 `prompts/<包名>/`。文件读入后按 `base`、`fragments` 的顺序保存。每轮对话把外部内容规则、提示词包、长期偏好、检索规则和当前技能依次组合为系统消息。需要时才附上本轮上下文。重新编辑包后需重启。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [app.py](../../../stepbot/cli/app.py) | 启动时加载配置并交给会话。 |
| [pack.toml](../../../prompts/example/pack.toml) | 指定基础文件和有序片段。 |
| [prompts.py](../../../stepbot/conversation/prompts.py) | `load_prompt_pack()` 读取文件，`build_system_message()` 拼出系统消息。 |
| [test_prompts.py](../../../tests/test_prompts.py) | 检查最终 HTTP 请求体里的顺序。 |

## 核心代码逐段讲解

```python
sections = [EXTERNAL_CONTENT_GUIDANCE, *prompt_sections]
# 有长期记忆、检索规则或技能时，继续向 sections 追加对应内容。
return {"role": "system", "content": "\n\n".join(sections)}
```

配置顺序由有序列表决定，基础提示先于片段。组装时用空行隔开各段。检索命中的正文保留在用户消息中的 `document_excerpts`，系统消息只放检索规则。

## Python 语法专题

- `(base, *fragments)` 把基础文件放在开头，再展开列表。可类比先向 Java `ArrayList` 添加第一项，再调用 `addAll()`。
- `tomllib.loads()` 读出字典。用 `isinstance()` 检查 TOML 字段类型，可及早发现把数组写成字符串的错误。
- `"\n\n".join(sections)` 用两个换行连接多段，可对照 Java 的 `String.join()`。

## 最小可运行示例

在 `.env` 设置 `STEPBOT_PROMPT_PACK=example` 并重启。输入「请总结：团队在 6 月 12 日完成测试，发现 2 个问题」。回复预期按「结论」「依据」组织。在另一 PowerShell 窗口或退出后查看：

```powershell
$request = Get-Content -Encoding UTF8 .stepbot-logs/model-requests.jsonl -Tail 1 | ConvertFrom-Json
$request.body.messages[0].content
```

系统消息里的示例三段应依次来自 `base.md`、`format.md` 和 `dates.md`。

## StepBot 动手练习与参考答案

交换 `pack.toml` 中两个片段的顺序，重启再问。日志里基础提示的位置相同，两个片段会交换。清空 `STEPBOT_PROMPT_PACK` 并重启可以停用提示词包。

[上一课](../phase-5/40-install-published-skills.md) · [返回学习目录](../README.md) · [下一课](../phase-5/42-local-mcp.md) · 功能提交 `d6cb632`
