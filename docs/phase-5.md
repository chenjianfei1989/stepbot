# StepBot 第五阶段开发文档

第五阶段让 StepBot 从工作区加载技能和提示词，通过 MCP 接入外部工具，并允许本地 Python 扩展注册工具、事件回调与后台服务。本阶段对应学习目录第 39–46 节。

## 功能与配置

| 节次 | 功能 | 配置或命令 |
| --- | --- | --- |
| 39–40 | 加载与安装 Skills | `/skills list`、`/skills use`、`/skills off`。安装先预览，再用 `/skills confirm` 保存 |
| 41 | 提示词包 | `STEPBOT_PROMPT_PACK=example`，按 `pack.toml` 指定的顺序加载片段 |
| 42 | 本地 MCP | `STEPBOT_TOOL_MCP_LOCAL=ask`，通过标准输入输出连接内置演示服务 |
| 43 | 远程 MCP | `STEPBOT_TOOL_MCP_REMOTE=ask`，配置 HTTPS Streamable HTTP 入口及可选令牌 |
| 44 | Python 扩展工具 | `STEPBOT_PYTHON_EXTENSIONS=text_stats`，从工作区 `extensions/` 加载工具 |
| 45–46 | 扩展事件与后台服务 | `event_logger` 记录问答和工具事件，`heartbeat` 记录服务已启动、心跳和停止 |

## 调用关系

```text
StepBot 启动
  ├─ load_prompt_pack()     → 加载基础提示和有序片段
  ├─ ToolRegistry.from_env()
  │   ├─ local / remote MCP → 发现工具，装配到同一注册表
  │   └─ load_extensions()  → 工具、事件订阅、后台服务工厂
  └─ run_services()         → 启动扩展服务，退出时逆序回收

当前会话 /skills use
  └─ LocalSkills.activate() → 系统消息加入技能正文

模型请求工具
  └─ ToolRegistry.run() → 权限确认 → MCP 或 Python 扩展 → 工具结果
      └─ 发布 tool_finished，完整问答保存后发布 turn_saved
```

提示词包会随启动加载，技能则在当前会话里显式激活。同一会话同时激活一个技能，用 `/skills off` 或 `/new` 清除。技能只增加模型收到的说明，工具执行仍由注册表检查权限。Python 模块在 StepBot 进程内加载，配置时请选择自己已审阅的模块。

## 三组演示

### 技能和提示词

运行 `uv run python main.py`，输入 `/skills list`、`/skills use three-point-summary`，再发一段会议纪要要求总结。示例技能会要求按「主题」「要点」「下一步」组织。想练习公开技能的安装与确认，可跟做 [第 40 节](learning/phase-5/40-install-published-skills.md)。

设置 `STEPBOT_PROMPT_PACK=example` 后重启，发送普通问题。检查 `model-requests.jsonl` 的系统消息，可核对 `base.md` 和片段的拼接顺序。

### 本地和远程 MCP

启用本地 MCP 后运行 `uv run --extra mcp python main.py`。问「请用本地 MCP 工具统计 Python Java MCP 有几个词」，确认后预期得到 `word_count: 3`。远程接入使用服务方给出的最终 HTTPS 地址。可先跑本地模拟服务的测试，完成工具发现、令牌传递和结果回传的验证。配置项见 [功能与配置帮助](help.md)。

### 扩展生命周期

设置 `STEPBOT_PYTHON_EXTENSIONS=text_stats,event_logger,heartbeat` 后重启。请扩展统计 `Python Java` 的字符数和词数，确认 `ext_text_stats_count` 的调用。预期得到 11 个字符和 2 个词。等待至少一次心跳后用 `/exit` 退出，再从 PowerShell 检查日志。

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/extension-events.jsonl -Tail 3
Get-Content -Encoding UTF8 .stepbot-logs/extension-heartbeat.jsonl -Tail 5
```

事件日志应包括 `turn_started`、`tool_finished` 和 `turn_saved`。心跳日志应有 `started`、`heartbeat` 与 `stopped`。设置过 `STEPBOT_DATA_DIR` 时，请到该目录的 `.stepbot-logs/` 查看。

## 源码阅读与验收

| 位置 | 关注点 |
| --- | --- |
| [skills/commands.py](../stepbot/skills/commands.py)、[skills/install.py](../stepbot/skills/install.py) | 安装预览、确认与本地操作 |
| [prompts.py](../stepbot/conversation/prompts.py) | 基础提示、片段、记忆和技能如何进入系统消息 |
| [local.py](../stepbot/mcp/local.py)、[remote.py](../stepbot/mcp/remote.py) | 本地与远程 MCP 的连接和调用方式 |
| [loader.py](../stepbot/extensions/loader.py)、[events.py](../stepbot/extensions/events.py)、[services.py](../stepbot/extensions/services.py) | 注册扩展入口、发布事件、回收后台服务 |

```powershell
uv run --extra mcp python -B -m unittest discover -s tests -p 'test_*mcp.py'
uv run python -B -m unittest discover -s tests -p 'test_extension*.py'
```

[逐节讲义](learning/README.md) · [功能与配置帮助](help.md) · [开发计划](../PLAN.md)
