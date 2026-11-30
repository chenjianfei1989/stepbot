# StepBot（小步机器人）

StepBot 是一个用 Python 从零实现的命令行 Agent。它通过兼容 Chat Completions 的接口与模型对话，把完整问答保存到你已有的 MySQL。项目自行实现模型调用、工具审批、任务调度和 Agent 委派，适合有 Java 经验、想边运行边读懂 Python Agent 实现的开发者。

## 快速开始

准备 Python 3.11 或更高版本、uv、可用的模型接口，以及一个已建好的 MySQL 数据库。MySQL 账号需要有在指定库内建表和读写数据的权限。下列命令在项目根目录的 PowerShell 中运行。

```powershell
uv sync --locked
uv run python main.py --configure
```

按向导填入模型 API 基础地址、模型 ID 和 MySQL 连接信息。API 基础地址保留服务商给的版本路径，例如 `/v1`，StepBot 会自动拼接 `/chat/completions`。也可以按 [.env.example](.env.example) 手动填写 `.env`。

Windows 上用以下命令把模型密钥和数据库密码录入本地加密凭据库。其他系统可通过环境变量或 `.env` 提供 `STEPBOT_API_KEY` 和 `STEPBOT_DB_PASSWORD`。

```powershell
uv run python main.py --credentials set-model
uv run python main.py --credentials set-db
```

启动对话，看到 `你：` 后输入第一条消息。用 `/new` 新建会话，用 `/exit` 退出。

```powershell
uv run python main.py
```

已有同名环境变量时优先用环境变量。Windows 加密凭据优先于 `.env` 中的对应密钥和密码。完整配置、多模型切换和 PyCharm 启动方式见 [第一阶段开发文档](docs/phase-1.md)。

## 常用运行方式

```powershell
# 终端界面，按 Ctrl+S 发送
uv run python main.py --tui

# 用启动时显示的会话 ID 打开历史
$sessionId = '替换为实际会话 ID'
uv run python main.py --tui --resume $sessionId

# 单次问答，输出回复后退出
uv run python main.py --once '用一句话解释 Python 生成器'

# 常驻处理重复提醒和后台问答，按 Ctrl+C 正常退出
uv run python main.py --worker

# 最近的运行记录，也可跟会话 ID 或实际任务编号
uv run python main.py --diagnose
```

| 在 `你：` 后输入 | 想做什么 |
| --- | --- |
| `/history`、`/trim 3` | 查看历史轮数，或把当前模型上下文裁到最近三轮 |
| `/remember 我喜欢简短回答`、`/memory` | 保存偏好，或查看记忆管理命令 |
| `/docs`、`/graph`、`/skills` | 查看文档索引、关系图谱和本地技能的用法 |
| `/schedule add 5 检查测试报告` | 创建一条 5 秒后完成的提醒 |
| `/tasks submit 用三个例子讲解 Python 生成器` | 把问题交给后台线程，拿到任务编号后继续聊天 |
| `/tasks list`、`/tasks show T1` | 查看任务进度和已保存的结果，把 `T1` 换成实际编号 |

想试一次工具审批，可以在 `.env` 设置 `STEPBOT_TOOL_CALCULATOR=ask`，重启后输入「请用计算器计算 15 乘以 9」。预览出现后输入 `y`，预期结果是 `135`。更多工具和 Agent 委派示例见 [功能与配置帮助](docs/help.md)。

## 日志与回复

本地启动时，日志默认写到项目下的 `.stepbot-logs/`。配置进程环境变量 `STEPBOT_DATA_DIR` 后，StepBot 会从该目录加载 `.env`，并把日志写到其子目录 `.stepbot-logs/`。

| 需要查看 | 位置 |
| --- | --- |
| 模型请求、工具调用和后台任务的状态与耗时 | `runtime.jsonl`，也可用 `--diagnose` 查询 |
| 发给模型的完整请求体 | `model-requests.jsonl`，其中 `body.messages` 包含实际发送的内容 |
| 已保存的完整聊天回复 | 用 `--tui --resume` 打开历史，或查询 MySQL 的 `stepbot_turns.assistant_text` |
| 后台问答的完整结果 | 在对话中用 `/tasks show T编号` 查询 |

`model-requests.jsonl` 可能包含聊天历史、记忆和文档片段，请把它留在本机。

## 从哪里读代码

一轮普通对话从 `main.py` 进入 CLI，由 `Conversation.answer()` 准备上下文并调用模型或工具，最后由 `SessionStore` 保存完整问答。

| 入口或目录 | 负责什么 |
| --- | --- |
| [main.py](main.py) · [stepbot/cli/](stepbot/cli/) | 配置、普通命令行、TUI、单次问答和常驻模式 |
| [stepbot/conversation/](stepbot/conversation/) · [model.py](stepbot/model.py) | 对话上下文、提示词、工具循环和流式模型请求 |
| [stepbot/tools/](stepbot/tools/) · [stepbot/agents/](stepbot/agents/) | 工具注册和审批、专用 Agent 和并行委派 |
| [session.py](stepbot/session.py) · [stepbot/knowledge/](stepbot/knowledge/) | MySQL 会话、记忆、文档索引和关系图谱 |
| [stepbot/scheduling/](stepbot/scheduling/) · [stepbot/tasks/](stepbot/tasks/) | 提醒、持久化后台问答和任务派发 |
| [stepbot/logs/](stepbot/logs/) | 运行诊断与模型请求日志的实现 |

## 测试、部署与学习

```powershell
uv run --locked --extra mcp --extra rabbitmq python -B -m unittest discover -s tests
```

常规测试使用替身模拟模型或外部服务。提供 `STEPBOT_RABBITMQ_TEST_URL` 后，RabbitMQ 集成用例会连接真实 RabbitMQ 和已配置的 MySQL。浏览器和音频转写按需使用 `--extra browser` 和 `--extra audio`，具体准备步骤见 [功能与配置帮助](docs/help.md)。

- 第一次学习，从[《一本书读懂 StepBot》](docs/learning/book.md)开始。读完七章正文，再沿书末的路线读源码。
- [七阶段学习目录](docs/learning/README.md) 收录第 1–57 节讲义，含源码链接、Python 与 Java 对照、可运行示例和练习。
- 阶段开发文档可用来查主要功能、调用关系和验收步骤。
  [阶段 1](docs/phase-1.md) · [阶段 2](docs/phase-2.md) · [阶段 3](docs/phase-3.md) · [阶段 4](docs/phase-4.md) · [阶段 5](docs/phase-5.md) · [阶段 6](docs/phase-6.md) · [阶段 7](docs/phase-7.md)
- [容器部署与会话恢复](docs/container.md) 说明如何用 Compose 启动 StepBot、挂载配置和日志，并复用现有 MySQL。
- [开发计划与验收状态](PLAN.md) 记录进度。第 54 节真实 RabbitMQ 联调和第 57 节 Docker 实际构建与重建仍待验收。
- [开发协作约定](AGENTS.md) 说明项目范围和提交方式。
