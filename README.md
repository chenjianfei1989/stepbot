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

## 目录结构

项目从根目录的 [main.py](main.py) 启动。一轮普通对话从 CLI 进入 `Conversation.answer()`，在这里准备上下文并调用模型或工具，最后由 `SessionStore` 保存完整问答。

### 根目录

| 目录 | 放什么 |
| --- | --- |
| [stepbot/](stepbot/) | StepBot 的 Python 源码。 |
| [tests/](tests/) | 用 `unittest` 运行的自动化测试。 |
| [docs/](docs/) | 阶段开发文档、功能帮助和容器部署手册。`images/` 放调用图，`learning/` 放教程正文和七个阶段的分课讲义，第四阶段的截图随讲义存放。 |
| [extensions/](extensions/) | 可被 StepBot 加载的 Python 扩展示例，例如事件日志、心跳服务和文本统计。 |
| [prompts/](prompts/) | 可切换的提示词包，子目录各自包含 `pack.toml` 和提示词 Markdown。 |
| [skills/](skills/) | 可被 StepBot 加载的本地技能，每个技能有自己的目录和 `SKILL.md`。 |

### `stepbot/` 源码包

| 子目录 | 负责什么 |
| --- | --- |
| [cli/](stepbot/cli/) | 解析启动参数，运行普通命令行、TUI、单次问答和常驻 Worker。 |
| [conversation/](stepbot/conversation/) | 组织对话上下文和提示词，处理每轮回复以及工具调用循环。 |
| [tools/](stepbot/tools/) | 注册工具，处理审批和执行状态，提供文件、计算、网页读取等内置工具。 |
| [processes/](stepbot/processes/) | 启动和管理子进程，供 Shell 和 Python 执行工具使用。 |
| [agents/](stepbot/agents/) | 把问题委派给专用 Agent，支持单个和并行委派。 |
| [knowledge/](stepbot/knowledge/) | 管理长期记忆和关系图谱，下面的 [retrieval/](stepbot/knowledge/retrieval/) 负责建立本地文档索引和检索。 |
| [browser/](stepbot/browser/) | 提供基于 Playwright 的浏览器演示和截图操作。 |
| [skills/](stepbot/skills/) | 发现、读取和安装技能，处理 `/skills` 命令。 |
| [extensions/](stepbot/extensions/) | 加载 Python 扩展，分发事件并管理扩展的后台服务。 |
| [mcp/](stepbot/mcp/) | 连接本地和远程 MCP 服务，把 MCP 工具接入 StepBot，也包含本地演示服务。 |
| [scheduling/](stepbot/scheduling/) | 管理一次性和重复提醒，计算触发时间并保存提醒状态。 |
| [tasks/](stepbot/tasks/) | 管理可持久化的后台问答、Worker 执行和 RabbitMQ 派发。 |
| [logs/](stepbot/logs/) | 记录运行事件和模型请求，供诊断命令使用。 |

直接放在 `stepbot/` 里的 [model.py](stepbot/model.py) 负责调用模型，[session.py](stepbot/session.py) 负责把会话和问答保存到 MySQL。

### 本地生成的目录

| 目录 | 放什么 |
| --- | --- |
| `.venv/`、`__pycache__/` | Python 虚拟环境和解释器生成的字节码缓存。 |
| `.stepbot-credentials/` | Windows 加密凭据。 |
| `.stepbot-logs/` | 运行日志和模型请求日志。 |
| `.stepbot-models/` | 本地音频转写使用的 Whisper 模型。 |
| `.stepbot-runs/` | Python 执行工具使用的运行目录。 |
| `.stepbot-container/` | 容器部署时挂载的本地配置和日志。 |
| `output/playwright/` | 浏览器演示保存的截图。 |
| `.idea/`、`.git/` | JetBrains IDE 项目配置和 Git 仓库元数据。 |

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
