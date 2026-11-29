# StepBot 第二阶段开发文档

第二阶段在终端对话上加入工具调用。模型可以提出计算、查询时间或文件操作请求，StepBot 执行工具，再让模型根据结果回答。本阶段对应学习目录第 12–22 节。

## 功能与入口

| 节次 | 功能 | 从哪里试 |
| --- | --- | --- |
| 12–14 | 计算器、工具状态和连续调用 | 启用计算器，观察终端活动以及模型如何使用中间结果 |
| 15 | 日期时间与限时等待 | 启用日期和等待工具，查询时区，或在等待中按 Ctrl+C |
| 16–17 | 文本读取、文件列表和关键词搜索 | 从希望作为工作区的目录启动，用相对路径指定文件 |
| 18–20 | 写入、移动、删除和按补丁编辑 | 在测试文件上核对路径、内容或差异预览，再决定是否确认 |
| 21 | 查看与裁剪会话上下文 | 在对话中输入 `/history` 和 `/trim N` |
| 22 | 查询配置与项目帮助 | 启用帮助工具后，请模型查看已启用的工具或搜索帮助 |

## 配置与操作

先按 [第一阶段开发文档](phase-1.md) 配好模型和 MySQL。选用支持工具调用的模型。在 `.env` 添加本次要试的开关，保存后重新启动。

```dotenv
STEPBOT_TOOL_CALCULATOR=ask
STEPBOT_TOOL_DATETIME=allow
STEPBOT_TOOL_WAIT=allow
STEPBOT_TOOL_WAIT_MAX_SECONDS=10
STEPBOT_TOOL_READ_FILE=allow
STEPBOT_TOOL_SEARCH_FILES=allow
STEPBOT_TOOL_HELP=allow
```

`allow` 启用工具，`ask` 要求用户确认，`deny` 禁用工具。写入、移动、删除和补丁使用各自的开关，涉及文件改动时会显示预览并等待确认。可从 [配置示例](../.env.example) 查找对应设置，完整权限模型见 [第三阶段开发文档](phase-3.md)。

## 调用关系

```text
普通终端或 TUI
  └─ Conversation.answer()
      ├─ 取裁剪位置之后的历史，组装本轮请求
      ├─ generate_reply()
      │   ├─ ModelClient 请求模型，解析文本和工具调用
      │   ├─ ToolRegistry.run() 校验参数、检查权限并执行
      │   ├─ 终端显示工具结果，按调用 ID 回传给模型
      │   └─ 模型给出最终回复，或在额度内继续调用
      └─ SessionStore 保存完整的一轮问答
```

默认每轮工具调用额度为 5 次。工具结果按模型提出的调用 ID 回传，普通调用和后续加入的脚本子调用、委派内工具共用额度。裁剪只改变本进程发送给模型的历史起点，MySQL 仍保留完整问答。

## 源码阅读顺序

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [chat.py](../stepbot/conversation/chat.py) 与 [tool_turn.py](../stepbot/conversation/tool_turn.py) | 管理会话、裁剪历史，协调模型与工具的循环 |
| 2 | [model.py](../stepbot/model.py) | 解析流式事件，收集同一工具调用的参数片段 |
| 3 | [setup.py](../stepbot/tools/setup.py) 与 [registry.py](../stepbot/tools/registry.py) | 从配置装配工具，运行时检查参数与权限 |
| 4 | [builtin.py](../stepbot/tools/builtin.py)、[files.py](../stepbot/tools/files.py)、[file_changes.py](../stepbot/tools/file_changes.py) | 从计算等无副作用工具读起，再看文件预览和变更 |
| 5 | [workspace.py](../stepbot/tools/workspace.py) 与 [help_tools.py](../stepbot/tools/help_tools.py) | 校验文件路径，读取公开配置和项目帮助 |

## 验收

1. 启动 `uv run python main.py`，输入「请用计算器计算 15 乘以 9」。确认后预期显示工具结果 `135`，模型再给出最终回复。另试一次拒绝，观察工具活动中的拒绝提示。
2. 输入「请读 `stepbot/conversation/chat.py` 的第 1 行」，预期看到项目文件的模块说明。再对一份练习文件试写入或补丁，核对预览并拒绝，文件内容应与操作前一致。
3. 完成至少两轮对话后输入 `/trim 1`，再输入 `/history`。当前上下文只保留此前最近一轮，已保存的历史总数照常显示。
4. 可在项目根目录运行下列测试，检查工具错误、外部来源提示及连续调用额度。

```powershell
uv run python -B -m unittest discover -s tests -p 'test_tool_*.py'
```

[逐节讲义](learning/README.md) · [功能与配置帮助](help.md) · [开发计划](../PLAN.md)
