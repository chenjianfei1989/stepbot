# StepBot 第三阶段开发文档

第三阶段把工具权限、凭据和进程执行接入终端对话。模型负责提出工具调用，StepBot 负责检查权限、展示预览、取得确认，并把执行结果交回模型。

## 在哪里输入命令

| 看到的提示符 | 可以输入什么 |
| --- | --- |
| `(stepbot) PS D:\2027\stepbot>` | PowerShell 命令，例如 `python main.py --credentials list`、`python main.py --tui`。 |
| `你：` | 发给 StepBot 的问题、工具使用请求，或 `/exit` 等聊天命令。 |
| `确认…？[y/N]` | 普通命令行的本次审批。输入 `y` 批准，直接回车拒绝。TUI 使用确认或拒绝按钮。 |

想运行 PowerShell 命令时，先在 `你：` 后输入 `/exit`，回到 PowerShell 再执行。下面的命令假设当前目录是项目根目录，且已激活 StepBot 的 Python 环境。

## 1. 配置工具权限和终端审批

在项目 `.env` 中配置后重启。也可以在 PowerShell 运行 `python main.py --configure`。

| 权限 | 行为 |
| --- | --- |
| `allow` | 向模型提供工具，普通工具可以直接执行。 |
| `deny` | 停用工具。模型看不到该工具，收到同名调用也会拒绝。 |
| `ask` | 向模型提供工具，每次执行前都要通过终端确认。 |

旧配置 `true` 等同于 `allow`，`false` 等同于 `deny`。写入、补丁、移动、删除文件，以及运行测试命令或 Python 代码，始终需要确认。`--once` 无审批交互，遇到需要确认的操作时会把错误交回模型。

例如设置 `STEPBOT_TOOL_CALCULATOR=ask`。重启后，工具表的「执行前确认」一组应列出「计算器」。在 `你：` 后输入「用计算器计算 15 乘以 9」，看到确认预览后输入 `y`，工具结果应为 `135`。再试一次，直接回车应拒绝本次调用。模型仍可能自行计算出答案，判断工具是否运行请看终端工具活动。

## 2. 使用 Windows 加密凭据库

回到 PowerShell，在项目目录运行：

```powershell
python main.py --credentials set-model
python main.py --credentials set-db
python main.py --credentials list
```

`set-model` 录入模型 API Key，`set-db` 录入 MySQL 密码。输入会隐藏，两次一致才保存。重新运行对应命令即可更新。`list` 只列出凭据名称，默认模型的名称是 `STEPBOT_API_KEY`。给 `work` 模型配置录入密钥时，运行 `python main.py --credentials set-model --profile work`。

凭据读取顺序是**进程环境变量 → 加密凭据库 → `.env`**。只有录入过的项目才会使用凭据库。模型地址、模型名和数据库连接参数仍通过普通配置提供。原有 `.env` 可继续使用，迁移时可以先录入、验证连接，再删除对应的明文值。

密文位于项目的 `.stepbot-credentials/`，由 Windows DPAPI 保护，通常需要原电脑上的原账户解密。文件工具会跳过凭据目录、`.env` 和配置向导的临时文件。

## 3. 在受限环境中启动进程

`execution.run_process()` 是 Shell 测试工具和 Python 执行工具共用的执行入口。可以把它理解成对 Java `ProcessBuilder` 的封装。

- 调用方传入可执行文件的绝对路径和分开的参数。启动目录必须解析到工作区内已存在的目录。
- 子进程使用单独构造的环境。Windows 保留 `SystemRoot`，StepBot 进程中的模型密钥、数据库密码和其他环境变量不会自动传入。
- 默认运行上限为 30 秒，标准输出和标准错误合在一起，最多保留 64 KiB。结果包含退出码和超时、截断标记。
- Windows 使用 Job Object 回收派生进程。对话中止也会传到执行器，以便清理正在运行的进程。

这些约束管理进程的启动和回收。进程仍以当前系统用户的权限运行，审批时应核对实际要执行的命令或代码。

## 4. 通过 Shell 工具运行项目测试

在 `.env` 设置 `STEPBOT_TOOL_SHELL=ask`，重启后在 `你：` 后输入：

> 请用 Shell 工具运行 `python -m unittest discover -s tests`，告诉我退出码。

终端会预览测试命令、工作目录和 Python 解释器。确认后，`run_shell` 用启动 StepBot 的解释器执行，并显示退出码和输出。当前支持 `python -m unittest discover -s tests` 与 `python -m pytest`，后者需要当前环境已安装 pytest。

## 5. 查看 Python 环境并执行代码

在 `.env` 设置 `STEPBOT_TOOL_PYTHON=ask`，重启后可以输入「查看 Python 运行环境」。`python_info` 会显示版本、平台和执行限制。运行代码时，可以试这条请求：

> 请用 Python 创建 `hello.txt`，写入 `Hello, StepBot!`，并打印文件名。

`run_python` 会先展示完整代码和输出目录。批准后，代码在 `.stepbot-runs/` 下的独立目录运行。以相对路径写入的文件会留在该目录，终端会显示路径和目录内容。代码上限为 8 KiB，进程仍使用 30 秒和 64 KiB 的默认限制。拒绝审批时不会创建本次运行目录。

## 6. 用 JSON 脚本组合工具

在 `.env` 设置 `STEPBOT_TOOL_SCRIPT=ask`，并确认计算器已启用。重启后输入「请用组合工具脚本先算 16 乘以 9，再加 5，只返回最终结果」。

模型提交的脚本由 `steps` 和 `outputs` 组成。下面用 `{"from": "product"}` 取第一步的结果，再把它交给第二步。

```json
{
  "steps": [
    {"id": "product", "tool": "calculator", "arguments": {"operation": "multiply", "left": "16", "right": "9"}},
    {"id": "total", "tool": "calculator", "arguments": {"operation": "add", "left": {"from": "product"}, "right": "5"}}
  ],
  "outputs": ["total"]
}
```

脚本只返回选中的 `total`，值为 `149`。可组合的工具是 `calculator`、`current_datetime`、`read_text_file`、`file_info` 和 `python_info`。每一步沿用对应工具的启用状态和审批。如果计算器设为 `ask`，确认整个脚本后，两次计算仍分别需要确认。

脚本入口和子步骤共用一轮 5 次的工具调用限额。最多声明 4 个子步骤。脚本在执行前预留所需额度，额度不足时直接返回错误。

## 7. 标记外部内容与高风险操作

文件、帮助文档和命令输出等结果以工具消息发送给模型，附带 `external_content` 来源标记。StepBot 同时加入一条系统说明，提醒模型把这些文字当作待分析的数据。

若文本命中要求忽略指令、披露凭据或执行命令等规则，终端会显示「外部内容含可疑指令」。本轮后续高风险操作的确认预览也会带上提醒，便于按原始请求核对。规则可能漏报或误报，高风险操作始终要由用户逐次批准。

## 调用关系与源码阅读顺序

![第三阶段调用关系。终端把消息交给 Conversation，Conversation 与模型交换请求和结果，并通过 ToolRegistry 检查权限。高风险工具取得终端确认后执行。工具结果在发回模型前标记外部来源。](images/phase-3-call-flow.png)

| 阅读顺序 | 核心位置 | 值得关注的代码 |
| --- | --- | --- |
| 1 | [terminal.py](../stepbot/cli/terminal.py)、[tui.py](../stepbot/cli/tui.py)、[admin.py](../stepbot/cli/admin.py) | `_show_reply()` 和 `_ask_model()` 把后台确认请求交给前台。凭据管理从 `_manage_credentials()` 进入。 |
| 2 | [chat.py](../stepbot/conversation/chat.py)、[tool_turn.py](../stepbot/conversation/tool_turn.py) | `Conversation.answer()` 准备和保存问答，`generate_reply()` 执行工具循环。循环里的 `reserve_calls()` 用 `nonlocal` 更新同一轮的调用计数。 |
| 3 | [config.py](../stepbot/config.py)、[credentials.py](../stepbot/credentials.py) | `read_settings()` 处理读取顺序，凭据模块调用 DPAPI 加解密。 |
| 4 | [registry.py](../stepbot/tools/registry.py) · [types.py](../stepbot/tools/types.py) | `ToolRegistry.run()` 校验工具和参数。需要具体预览的工具通过 `ToolProposal` 和确认回调拿到用户决定。 |
| 5 | [execution.py](../stepbot/processes/execution.py)、[_windows_job.py](../stepbot/processes/_windows_job.py) | `run_process()` 启动进程、分块读输出，并在退出、超时或中止时清理。 |
| 6 | [tool_script.py](../stepbot/tool_script.py) | `run_tool_script()` 先校验所有步骤，把 `from` 替换成实际结果，并按 `outputs` 返回。 |
| 7 | [tool_safety.py](../stepbot/tool_safety.py) | `find_suspicious_instructions()` 生成规则提示，`terminal_text()` 转义终端控制字符。 |

## 验证

自动化测试使用临时目录和模拟模型。直接在 PowerShell 运行：

```powershell
python -B -m unittest discover -s tests -v
```

| 场景 | 检查点 |
| --- | --- |
| 审批 | 计算器分别设置为 `allow`、`deny`、`ask`。看启动状态、工具活动和拒绝结果。 |
| 凭据 | 运行 `--credentials list`。录入后只应显示凭据名称，可以重启并验证相应连接。 |
| 执行限制与 Shell | [进程测试](../tests/test_execution.py) 验证工作目录、环境、超时和回收，[Shell 测试](../tests/test_shell_tool.py) 验证批准后执行、拒绝时不启动。 |
| Python 执行 | [Python 工具测试](../tests/test_python_tool.py) 验证拒绝时不创建目录，连续批准两次会产生两份独立的输出文件。 |
| 脚本组合 | [组合工具测试](../tests/test_tool_script.py) 验证只返回 `149`、子工具权限和一轮调用限额。 |
| 可疑内容 | [工具安全测试](../tests/test_tool_safety.py) 使用临时文件和模拟模型，验证来源标记、预览提醒和拒绝后无写入。 |

下一阶段从「保存与读取长期记忆」开始。 [开发计划](../PLAN.md)
