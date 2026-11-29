# StepBot 第一阶段开发文档

第一阶段完成了一个可在终端使用的多轮聊天程序。StepBot 通过兼容 Chat Completions 的接口获取模型回复，边生成边显示，并把完成的问答保存到本地 MySQL。普通命令行、终端交互界面和单次问答共用同一套会话逻辑。

## 安装与配置

在项目根目录执行以下命令。项目要求 Python 3.11 或更高版本，并用 uv 管理依赖。

```powershell
uv sync --locked
uv run python main.py --configure
```

向导会在项目根目录创建或更新 `.env`。直接按回车可保留当前值或使用提示的默认值。也可参考 [配置示例](../.env.example) 手动填写。进程中已设置的同名环境变量优先于 `.env`。

| 配置项 | 填写内容 |
| --- | --- |
| `STEPBOT_API_BASE` | 服务商提供的 API 基础地址。保留版本路径，例如 `/v1`。StepBot 会拼接 `/chat/completions`。 |
| `STEPBOT_MODEL` | 服务商提供的模型 ID。 |
| `STEPBOT_API_KEY` | 模型服务的 API 密钥，可通过 Windows 加密凭据库或配置项提供。 |
| `STEPBOT_DB_HOST`、`STEPBOT_DB_PORT` | MySQL 地址和端口，默认 `127.0.0.1:3306`。 |
| `STEPBOT_DB_NAME` | 已创建的数据库名，默认 `stepbot`。 |
| `STEPBOT_DB_USER`、`STEPBOT_DB_PASSWORD` | 有权访问该库的账号和密码。密码可通过 Windows 加密凭据库或配置项提供。 |

请先准备 MySQL 数据库。StepBot 在首次连接后创建所需的表，账号需要在指定库内具备建表、定义外键、查询和插入权限。

### 录入与更新凭据

在 Windows 的 PowerShell 或 IDE 内置终端运行：

```powershell
uv run python main.py --credentials set-model
uv run python main.py --credentials set-db
uv run python main.py --credentials list
```

录入时需要输入两遍，输入内容会隐藏。重新执行对应的录入命令即可更新，`list` 只列出凭据名称。给其他模型配置录入密钥时，在 `set-model` 后加上 `--profile work` 等配置名称。

StepBot 使用 Windows DPAPI 为当前 Windows 用户加密凭据，将密文保存在 Git 已忽略的 `.stepbot-credentials/`。通常需要在原电脑上用同一个 Windows 账户解密。 [Microsoft DPAPI 文档](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

凭据按进程环境变量、加密凭据库、`.env` 的顺序读取。其他系统可以继续使用环境变量或 `.env`。从旧配置迁移时，先录入凭据并验证连接，再从 `.env` 删除对应的明文值。若设置了同名环境变量，验证凭据库前先从当前进程移除该变量。

## 命令行用法

### 连续对话与恢复会话

```powershell
uv run python main.py
```

看到 `你：` 后输入消息。下一轮会带上当前会话的历史。输入 `/new` 会创建一个新的会话 ID，后续消息从新的上下文开始，原会话仍可按 ID 恢复。输入 `/exit` 退出。

```powershell
$sessionId = "替换为启动时显示的会话 ID"
uv run python main.py --resume $sessionId
```

### 单次问答和管道

```powershell
uv run python main.py --once "用一句话解释什么是 Python"
Get-Content -Raw -Encoding UTF8 .\question.txt | uv run python main.py --once -
```

管道示例使用 PowerShell 7。`--once -` 把标准输入中的整段 UTF-8 文本作为一个问题。单次模式在保存完整问答后把回复写到标准输出，然后退出。错误写到标准错误，退出码为非零。

### 终端交互界面

```powershell
uv run python main.py --tui
```

在输入框中按 **Enter** 换行，按 **Ctrl+S** 或点击「发送」提交。可以滚动查看历史，用「新会话」切换到空会话，或按 **Ctrl+Q** 退出。启动时也可同时使用 `--resume`。

### 切换模型配置

```powershell
uv run python main.py --configure --profile work
uv run python main.py --profile work
```

向导为 `work` 创建独立的模型地址和模型 ID。运行第二条命令前，可以运行 `uv run python main.py --credentials set-model --profile work`，或配置 `STEPBOT_PROFILE_WORK_API_KEY`。省略 `--profile` 时使用默认配置。

### 中止正在生成的回复

普通命令行按 **Ctrl+C**，终端界面按 **Esc** 或点击「停止」。中止后可以继续输入。已显示的片段会留在屏幕上，被中止的一轮不会写入 MySQL，也不会进入下一轮上下文。如果完整回复已开始写库，程序会先完成保存。

在 PyCharm 中可以用普通 Run 配置运行 `main.py`，也可以在底部 Terminal 执行上述命令。普通命令行模式下，看到 `你：` 再输入下一条消息。出现 `>>>` 时，当前光标位于 Python 控制台。

## 调用关系与数据保存

![StepBot 第一阶段调用关系。普通命令行、终端交互界面和单次问答共用 Conversation，由 ModelClient 获取回复，再由 SessionStore 将完整问答保存到 MySQL。](images/phase-1-call-flow.png)

| 模块 | 职责 |
| --- | --- |
| [main.py](../main.py) | 命令行启动脚本。 |
| [arguments.py](../stepbot/cli/arguments.py) | 定义命令行参数并检查组合。 |
| [app.py](../stepbot/cli/app.py) | 选择启动模式并初始化会话依赖。 |
| [admin.py](../stepbot/cli/admin.py) | 运行配置向导和凭据管理命令。 |
| [terminal.py](../stepbot/cli/terminal.py) | 处理普通终端输入、流式回复、工具确认和单次问答。 |
| [chat.py](../stepbot/conversation/chat.py) | 管理会话上下文，协调模型回复、中止和保存。 |
| [model.py](../stepbot/model.py) | 加载模型配置、调用模型接口、解析流式回复。 |
| [session.py](../stepbot/session.py) | 在 MySQL 中创建会话、恢复历史和保存轮次。 |
| [config.py](../stepbot/config.py) | 读取环境变量和 `.env`，处理交互式配置。 |
| [tui.py](../stepbot/cli/tui.py) | 用 Textual 提供多行编辑、历史浏览和请求状态。 |

MySQL 使用两张表。字段的中文注释可通过 `SHOW FULL COLUMNS` 查看。

- `stepbot_sessions` 保存会话标识 `id`。
- `stepbot_turns` 保存 `session_id`、`turn_number`、`user_text` 和 `assistant_text`。恢复时按 `turn_number` 顺序读取，轮次从 1 开始。

## 手动验收

| 场景 | 操作与预期 |
| --- | --- |
| 多轮对话与流式输出 | 先说「我的测试名字是青藤七号」，再问「我刚才说的测试名字是什么？」。回复逐段显示，并能答出名字。 |
| 新建与恢复 | 记下会话 ID，输入 `/new` 开启新会话。退出后用原 ID 恢复，再问测试名字，原会话应能继续回答。 |
| 单次问答 | 分别用命令参数和 UTF-8 文件管道传入问题。程序输出回复并退出。 |
| 模型配置 | 用向导写入一套命名配置，再用 `--profile` 启动并完成一轮问答。 |
| 终端界面 | 用 `--tui` 打开界面，输入含换行的消息，并滚动查看对话。 |
| 中止回复 | 请求较长回复，在生成时中止，再发一条消息。恢复该会话后可以看到已完成的问答，刚才中止的一轮应缺席。 |

第二阶段从第一个内置工具开始，让模型能请求计算器并使用计算结果生成回答。 [查看后续计划](../PLAN.md)
