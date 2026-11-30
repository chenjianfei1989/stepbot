# StepBot 工具使用帮助

在项目 `.env` 中设置所需的工具权限，然后重新启动。也可运行 `uv run python main.py --configure` 修改开关。

启动时的工具表按「已启用」「执行前确认」「已停用」分组。工具较多时在同一组内继续换行，文件查询和需要确认的移动、删除操作分别显示。

| 设置 | 可用工具 |
| --- | --- |
| `STEPBOT_TOOL_CALCULATOR` | `calculator` 执行四则运算。 |
| `STEPBOT_TOOL_DATETIME` | `current_datetime` 获取本机时间和时区偏移。 |
| `STEPBOT_TOOL_WEATHER` | `get_weather` 按城市查询当前天气。 |
| `STEPBOT_TOOL_WEB` | `read_web_page` 读取给定的公开网页并提取文本。 |
| `STEPBOT_TOOL_WAIT` | `wait` 按整数秒等待。单次上限由 `STEPBOT_TOOL_WAIT_MAX_SECONDS` 配置。 |
| `STEPBOT_TOOL_READ_FILE` | `read_text_file` 读取文本全文或指定行。 |
| `STEPBOT_TOOL_SEARCH_FILES` | `list_files` 按文件名模式列出文件，`search_text` 搜索文本并返回行号。 |
| `STEPBOT_TOOL_WRITE_FILE` | `write_text_file` 经确认后创建或覆盖文本文件。 |
| `STEPBOT_TOOL_MANAGE_FILES` | `file_info` 查询文件信息，`move_file` 和 `delete_file` 经确认后执行。 |
| `STEPBOT_TOOL_PATCH_FILE` | `patch_text_file` 预览一处文本差异，确认后应用。 |
| `STEPBOT_TOOL_HELP` | `get_settings` 查询非敏感运行设置，`read_docs` 列出或读取帮助，`search_docs` 搜索帮助。 |
| `STEPBOT_TOOL_SHELL` | `run_shell` 经过确认后运行工作区测试。 |
| `STEPBOT_TOOL_PYTHON` | `python_info` 查看运行环境，`run_python` 经确认后执行 Python 代码。 |
| `STEPBOT_TOOL_SCRIPT` | `run_tool_script` 按顺序组合已启用的计算和只读工具。 |

每个工具开关接受三种权限。原有的 `true` 等同于 `allow`，`false` 等同于 `deny`。

- `allow` 将工具提供给模型。文件修改、运行测试命令和执行 Python 代码始终需要确认。
- `deny` 停用工具，模型看不到该工具，收到的同名调用也会被拒绝。
- `ask` 将工具提供给模型，执行前先显示工具名和参数。文件修改使用具体的改动预览，每次只确认一次。

例如，在项目的 `.env` 设定 `STEPBOT_TOOL_CALCULATOR=ask`，重启后输入「用计算器计算 16 乘以 9」。普通命令行输入 `y` 允许本次调用，直接回车则拒绝。TUI 使用「确认操作」或「拒绝操作」按钮。`--once` 遇到需要确认的操作时，将错误返回给模型。

文件操作使用相对于 StepBot 启动目录的路径。文件工具会跳过或拒绝访问 `.env`、配置向导的临时文件和加密凭据目录。

用 `/history` 查看会话轮数，用 `/trim N` 只保留当前上下文里最近 N 轮。裁剪仅影响本次运行中的模型请求，MySQL 仍保留完整历史。

启动方式、多模型配置和会话恢复见[第一阶段开发文档](phase-1.md)。

## 保存长期偏好

在普通聊天或 TUI 发送 `/remember 我喜欢简短回答`。终端显示「已保存长期记忆」后，可以输入 `/new` 或重启 StepBot，再问「我喜欢怎样的回答？」。StepBot 会把最近保存的偏好连同问题发给配置的模型。

`/remember` 是本地命令，单条偏好最多 500 个字符。所有会话共用当前 MySQL 数据库中的 `stepbot_memories` 表，每轮最多读取最近 20 条。偏好会进入模型请求，适合保存表达和使用习惯等内容。

### 查看发给模型的请求

模型请求会追加到项目目录的 `.stepbot-logs/model-requests.jsonl`。每行是一条 JSON，`timestamp` 是 UTC 时间，`body.messages` 是这一请求发给模型的消息。模型调用工具后，下一条请求还会带上工具结果。日志保留中文，终端输出和 `--once` 的管道输出沿用原来的格式。

发送一条问题后，在 PowerShell 查看最后一条请求：

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/model-requests.jsonl -Tail 1 |
    ConvertFrom-Json | ConvertTo-Json -Depth 20
```

日志只写请求体，认证请求头中的 API Key 不在其中。请求体可能包含你的会话、长期记忆、检索片段和工具结果，请留在本机。日志会持续追加，文件已加入 Git 忽略规则。

## 查询结构化运行日志

完成一次使用计算器的问答，或运行一条后台任务后，在 PowerShell 执行：

```powershell
uv run python main.py --diagnose
uv run python main.py --diagnose T1
```

第一条列出最近 30 条运行记录。第二条按后台任务编号查询，把 `T1` 换成实际编号。也可传入启动时显示的会话 ID，或日志中的 `id`、`trace_id`。用相同的 `trace_id` 可以找到同一轮的模型请求与工具调用。记录含 `parent_id` 时，它指向发起子调用的操作，例如调用专用 Agent 的工具。

诊断结果以 JSON Lines 输出，查询无需连接模型或 MySQL。它只读取 `.stepbot-logs/runtime.jsonl`。这个文件保留时间、状态、耗时、工具名和关联 ID。密钥、连接地址、问题、回复、工具参数和异常正文属于请求或结果内容，均不写入运行日志。上面的 `model-requests.jsonl` 仍用于查看原始请求体。

### 查看和管理长期记忆

在 `你：` 后或 TUI 里输入以下命令。先用列表或搜索找到 ID，再用实际 ID 更新或删除指定记忆。

| 命令 | 作用 |
| --- | --- |
| `/memory`、`/memory list 2` | 按录入顺序从新到旧查看，每页 20 条。 |
| `/memory search 简短` | 按字面关键词搜索，最多显示最近匹配的 20 条。 |
| `/memory update 1 我喜欢带 Java 示例的回答` | 更新 ID 为 `1` 的偏好。 |
| `/memory delete 1` | 立即删除指定偏好，操作前核对 ID。 |

管理命令在本地执行。更新和删除会影响之后读取的长期偏好。此前的聊天记录仍可能提及旧偏好，验证删除效果时可先输入 `/new`，再问 StepBot 记得什么。

## 查询本地文档

先在 StepBot 启动目录内准备 UTF-8 的 `.txt` 或 `.md` 文件，单个文件最多 64 KiB。例如用 `demo-rag.md` 保存「墨鱼灯的电池每 90 天更换」。在 `你：` 后依次输入：

```text
/docs import demo-rag.md
/docs list
/docs ask 墨鱼灯多久换一次电池？
```

导入时会显示文档 ID 和切分后的片段数。问答时用中文双字组合和英文词匹配已导入的文本，取最相关的最多 4 个片段发送给模型，回答末尾会列出检索到的文件和行号。没有命中时会直接提示。

用 `/docs delete 1` 删除索引，把 `1` 换成列表显示的实际 ID。源文件会保留。删完后再用 `/docs ask` 查询同一问题，确认索引里已找不到该片段。修改源文件后可以重新导入更新快照。每个工作区使用独立的 MySQL 索引，普通聊天、TUI 和 `--once "/docs ask 问题"` 都可以使用检索问答。

## 管理关系图谱

在 `你：` 后或 TUI 输入 `/graph` 查看用法。可以用这组测试实体试一次：

```text
/graph add 演示项目 使用 演示服务
/graph add 演示服务 连接 演示数据库
/graph neighbors 演示服务
/graph path 演示项目 演示数据库
```

邻居查询会显示指向和离开指定实体的关系。路径查询沿箭头方向找边数最少的路线，上面的示例应得到两条关系。实体或关系类型含空格时，用英文双引号包起来，例如 `/graph add "演示项目 A" "负责维护" 演示服务`。

输入 `/graph delete 演示服务 连接 演示数据库` 删除指定关系。重复查询原来的路径，若没有其他路线，则会提示「没有找到有向路径」。图谱命令在本地执行，关系保存在 MySQL，同一个工作区里的会话共用图谱。

## 查询当前天气

在 `.env` 设置 `STEPBOT_TOOL_WEATHER=allow`，重启后在 `你：` 后输入「查一下北京市现在的天气」。终端会返回匹配到的城市、数据的当地时间、天气状况、气温、体感温度、湿度和风速。遇到同名城市可以同时给出省份、州或国家，例如「法国巴黎现在的天气」。设置为 `ask` 时，每次查询前都要确认。

天气来自 Open-Meteo 的模型数据，城市定位使用 GeoNames 数据。当前接入的是 Open-Meteo 的非商业公开接口，无需 API Key。查询时向服务发送城市名称，并用匹配地点的经纬度查询天气。 [天气数据与许可](https://open-meteo.com/en/license) · [城市定位接口](https://open-meteo.com/en/docs/geocoding-api) · [服务条款](https://open-meteo.com/en/terms)

## 读取公开网页

在 `.env` 设置 `STEPBOT_TOOL_WEB=allow`，重启后输入「请读取 https://www.iana.org/domains/reserved，解释哪些域名可以用于文档示例，并注明来源」。设置为 `ask` 时，每次工具调用前都需要确认。默认值为 `deny`。

工具支持标准端口上的公开 HTTP(S) 页面，读取 HTML 或纯文本，最多跟随 3 次跳转。单次请求总时限为 12 秒，最多保留 256 KiB 响应体和 12,000 个文本字符。终端会提示正文是否截断。工具只提取响应中的文本，因此依赖 JavaScript 渲染的页面可能读不到完整正文。

网页文字会作为外部内容交给模型，并带有最终网页地址。若检测到可疑指令，终端会显示提醒。

## 操作浏览器测试页

在项目根目录启动。Windows 上可直接使用已安装的 Edge。

```powershell
uv run --extra browser python main.py --browser msedge
```

使用本机 Chrome 时，将 `msedge` 改为 `chrome`。也可运行 `uv run --extra browser playwright install --only-shell chromium` 安装后台运行的 Chromium，然后用 `uv run --extra browser python main.py --browser` 启动。

在 `browser>` 后依次输入下列命令。每行按一次回车。

```text
open
read
click
read
screenshot
exit
```

第一次 `read` 会显示「点击次数：0」，第二次显示「点击次数：1」。再次输入 `open` 会重置页面。Playwright 在后台启动一个独立浏览器，只加载项目自带的测试页。这个模式无需连接模型或 MySQL，输入 `exit` 时会释放浏览器进程。

`screenshot` 会将整个测试页保存为 PNG，并打印文件的绝对路径。图片保存在启动目录下的 `output/playwright/`。每次截图都会创建新文件，可以分别保留点击前后的页面。截图之前需要先执行 `open`。

## 本地音频转文字

在项目根目录执行一次模型下载。默认使用多语言 Whisper Tiny，下载后可在 CPU 上离线转写。 [faster-whisper 文档](https://github.com/SYSTRAN/faster-whisper) · [Hugging Face 下载命令](https://huggingface.co/docs/huggingface_hub/guides/cli)

```powershell
uv run --extra audio hf download Systran/faster-whisper-tiny --local-dir .stepbot-models/whisper-tiny
```

用自己的 WAV 或 MP3 文件替换 `question.wav`。可以录一句「北京是中国的首都吗」来验证。

```powershell
uv run --extra audio python main.py --transcribe ".\question.wav"
```

终端输出识别到的文字。可以检查或修改文字，再粘贴到 StepBot 的 `你：` 后发起对话。想直接发起单次问答时，在 PowerShell 中使用下面的命令。转写在本机运行，后半段会把识别到的文字发给已配置的对话模型，并使用现有 MySQL 会话配置。

```powershell
cmd /d /c 'uv run --extra audio python main.py --transcribe question.wav | uv run --extra audio python main.py --once -'
```

如果本机已有其他 CTranslate2 格式的 Whisper 模型，可以用 `--audio-model "模型目录"` 指定。该目录需要包含 `model.bin`、`config.json` 和 `tokenizer.json`。

## 使用本地 Skills

在启动目录的 `skills/<名称>/SKILL.md` 编写技能步骤。名称用小写英文字母、数字和连字符，Markdown 文件使用 UTF-8，最大 16 KiB。项目自带 `three-point-summary` 作为示例。

从项目根目录启动 `uv run python main.py`，在 `你：` 后逐行输入：

```text
/skills list
/skills use three-point-summary
请总结：团队在 6 月 12 日完成了第一轮测试，发现 2 个问题。下一步安排第二轮回归测试。
```

列表会显示技能名称和当前状态。激活后，示例回答应按「主题」「要点」「下一步」三行组织。也可以在请求日志的 `body.messages` 中查看发给模型的技能说明。

每个会话同时激活一个技能。`/skills off`、`/new` 或重新启动会清除激活状态，编辑文件后可再次输入 `/skills use 名称` 载入新内容。技能正文随问答发送给已配置的模型，工具权限和审批仍由 StepBot 执行。普通命令行和 TUI 都能使用这些命令。

### 安装已发布的技能

用下面的公开 HTTPS 原文链接练习安装。在 `你：` 后输入安装命令，核对最终来源、保存位置和完整正文后，再确认。

```text
/skills install demo-skill https://unpkg.com/orz-markdown@1.6.3/orz-markdown-skills/SKILL.md
/skills confirm
/skills list
/skills use demo-skill
```

预览阶段只下载内容。输入 `/skills cancel` 可丢弃预览。`/skills confirm` 保存刚才预览的那份文件，已有同名目录时会提示冲突。安装后需要单独激活。安装器只下载一个 UTF-8 Markdown 文件，适合所需步骤都写在同一文件里的技能。

## 使用提示词包

提示词包适合放多轮对话都要使用的基础规则。示例包在启动目录的 `prompts/example/`。在项目 `.env` 增加 `STEPBOT_PROMPT_PACK=example`，重新启动 StepBot 后输入「请总结：团队在 6 月 12 日完成测试，发现 2 个问题」。

每个包用 `pack.toml` 指定基础提示和片段顺序。示例配置如下：

```toml
base = "base.md"
fragments = ["format.md", "dates.md"]
```

基础提示先读，随后按列表顺序加载片段。把 `fragments` 省略时，只读取基础提示。文件用 UTF-8，包内 Markdown 正文合计最多 64 KiB。文件修改后需重启。清空 `STEPBOT_PROMPT_PACK` 可停用。

发送问题后，在项目根目录用 PowerShell 查看请求日志里的系统消息：

```powershell
$request = Get-Content -Encoding UTF8 .stepbot-logs/model-requests.jsonl -Tail 1 | ConvertFrom-Json
$request.body.messages[0].content
```

系统消息依次包含外部内容规则、基础提示、配置片段，以及有内容时的长期记忆、检索规则和当前技能。这个示例里能看到基础提示之后先是「结论、依据」的格式要求，再是保留日期和数字的要求。用日志核对实际发出的顺序。

## 调用本地 MCP 演示服务

在项目 `.env` 设置 `STEPBOT_TOOL_MCP_LOCAL=ask`，再从项目根目录启动：

```powershell
uv run --extra mcp python main.py
```

启动时 StepBot 会通过标准输入输出连接项目自带的 MCP 服务，获取工具名称和参数。工具表的「执行前确认」一组应列出「本地 MCP」。在 `你：` 后输入「请用本地 MCP 词数工具统计 Python Java MCP 有几个词」，看到确认提示后输入 `y`。终端应显示 `mcp_local_word_count` 已执行，工具结果为 `{"word_count": 3}`，模型随后根据结果作答。这里以空白分词，适合对照这组有空格的输入。

默认值为 `deny`。设为 `allow` 时可以直接调用，设为 `ask` 时使用现有终端审批。发现工具和实际调用各自打开短连接，结束后关闭服务进程。演示只连接项目自带的本地服务。MCP 结果沿用外部内容标记和每轮工具调用额度。

若想核对模型收到的结果，可查看模型请求日志中本轮最后一条请求的 `body.messages`。其中的 `tool` 消息会包含词数结果。

## 连接远程 MCP 服务

在项目 `.env` 添加以下配置。把示例地址换成服务方提供的最终 HTTPS Streamable HTTP 入口。服务需要静态 Bearer 令牌时填入 `STEPBOT_MCP_REMOTE_TOKEN`，公开服务可留空。

```dotenv
STEPBOT_TOOL_MCP_REMOTE=ask
STEPBOT_MCP_REMOTE_URL=https://mcp.example.org/mcp
STEPBOT_MCP_REMOTE_TOKEN=
```

从项目根目录运行 `uv run --extra mcp python main.py`。启动时会发现服务端工具，远程工具名加上 `mcp_remote_` 前缀。输入一个需要该服务处理的问题，看到工具预览后输入 `y`。可通过模型请求日志查看工具定义和回传结果。令牌由 MCP 客户端放进 `Authorization` 请求头。StepBot 的模型请求日志记录的是另一条链路。

权限默认为 `deny`。连接失败时，终端会提示检查服务地址、网络和凭据。客户端要求直接访问配置的入口，遇到重定向会停止。当前连接方式支持 Streamable HTTP 和静态 Bearer 令牌。服务要求交互式 OAuth 登录时，需要先由服务方提供可用令牌。

没有远程账号时也可以运行集成测试。测试用本地 HTTP 测试服务验证发现、凭据传递和结果回传。

```powershell
uv run --extra mcp python -B -m unittest discover -s tests -p test_remote_mcp.py -v
```

## 加载 Python 扩展

在项目 `.env` 设置 `STEPBOT_PYTHON_EXTENSIONS=text_stats`，从项目根目录运行 `uv run python main.py`。启动时会加载 `extensions/text_stats.py`。工具表的「执行前确认」一组应列出「Python 扩展」。

在 `你：` 后输入「请用 Python 扩展工具统计原文 Python Java 的字符数和词数」。看到 `ext_text_stats_count` 的参数预览后输入 `y`。工具应返回 `{"characters": 11, "words": 2}`。空格计入字符数，词数按空白分隔。输入 `n` 可拒绝本次调用。

自己的扩展放在启动目录的 `extensions/<模块名>.py`，模块名以小写英文字母开头，可包含小写字母、数字和下划线。可以用英文逗号配置多个模块。提供工具的模块实现 `register_tools()`，返回 `Tool` 对象的列表或元组。工具名由 `ext_<模块名>_<工具名>` 组成，处理函数接收参数字典和 `ToolContext`，返回字符串或抛出 `ToolError`。

扩展在 StepBot 进程内运行，模块顶层代码会在加载时执行。配置时只填写自己审阅并信任的本地模块。工具调用沿用终端审批，工具结果按外部内容处理。清空配置并重启可停用扩展。

### 订阅问答和工具事件

把 `.env` 中的配置设为 `STEPBOT_PYTHON_EXTENSIONS=text_stats,event_logger`，重启后再试一次文本统计。到项目根目录用 PowerShell 查看日志：

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/extension-events.jsonl -Tail 3
```

这三行应依次是 `turn_started`、`tool_finished` 和 `turn_saved`。工具事件记录名称和 `success`，拒绝审批时为 `false`。问答保存成功后才发出 `turn_saved`。日志记录时间和会话 ID，内容字段仅保留事件元数据。

扩展通过 `register_events()` 返回「事件名到回调」的字典，每个回调接收一个 `ExtensionEvent`。只观察事件的扩展可以省略 `register_tools()`。回调在产生事件的线程上同步执行，适合快速记录。单个回调抛出普通异常时，StepBot 会继续分派事件和处理问答。

### 运行扩展后台服务

在 `.env` 设置 `STEPBOT_PYTHON_EXTENSIONS=heartbeat`，从项目根目录执行 `uv run python main.py`。看到 `你：` 后等待约 3 秒，再输入 `/exit`。回到 PowerShell 查看日志：

```powershell
Get-Content -Encoding UTF8 .stepbot-logs/extension-heartbeat.jsonl -Tail 5
```

本次运行的记录应从 `started` 开始，每隔约 2 秒追加一次 `heartbeat`，退出时留下 `stopped`。服务仅在 StepBot 的普通对话、TUI 或单次问答运行期间工作。单次问答结束较快时，可能只看到开始和停止。

扩展通过 `register_services()` 返回一组无参数工厂，每个工厂创建一个上下文管理器。用 `@contextmanager` 实现时，`yield` 前启动服务，`finally` 里通知线程停止并回收资源。StepBot 按配置顺序启动，并按相反顺序关闭已启动的服务。启动某个服务失败时也会关闭前面已启动的服务。

## 创建一次性定时提醒

在项目目录运行 `uv run python main.py`，然后在普通终端或 TUI 里依次输入：

```text
/schedule add 5 检查测试报告
/schedule list
```

记下创建时输出的数字 ID。等 5 秒后输入 `/schedule show 1`，把 `1` 换成实际 ID。任务状态应为「已完成」，并显示完成时间和执行结果「检查测试报告」。想练习取消，可以再创建一条 30 秒后的提醒，并在到期前用 `/schedule cancel ID` 取消。

`/schedule add` 接受正整数秒数，最多 365 天。提醒由本地后台线程处理，到期时保留结果供查询，输入提示可以继续使用。提醒在同一个 StepBot 进程的各个会话间共享，退出进程后会清除。

### 创建重复计划

在 `你：` 后逐行输入，可以分别创建固定间隔和 cron 提醒。

```text
/schedule every 5 检查测试报告
/schedule cron "* * * * *" 整分钟提醒
/schedule list
```

重复提醒使用 `R` 开头的 ID。用 `/schedule show R1` 查看下次触发时间、累计次数和上次结果，将 `R1` 换成创建时显示的 ID。用 `/schedule cancel R1` 停止该计划。

cron 表达式的五个字段依次是分钟、小时、日、月和星期，按 UTC 计算。比如 `0 1 * * 1-5` 对应工作日北京时间 09:00。终端显示的时间带本机时区偏移。

重复计划和最近一次结果保存在 MySQL，同一个工作区重启后会继续处理。StepBot 停止期间错过的多次触发，启动时合并为一次，再回到原来的节拍。

## 提交后台问答

在普通终端或 TUI 里输入下列命令。提交后会立即得到一个任务 ID，此时可以继续发送普通聊天消息。

```text
/tasks submit 用一个简单的例子讲解 Python 生成器，并给出一段可运行的代码。
/tasks list
/tasks show T1
```

把 `T1` 换成提交时看到的 ID。`/tasks list` 显示工作区最近 20 条任务。`/tasks show` 显示单条任务的原问题、当前进度，以及完成后的回复或失败原因。进度按实际执行阶段显示，例如「等待领取」「等待模型回复」「正在接收模型回复」。

每条任务使用提交时的模型配置，独立处理提交的文本，最多 8000 个字符。需要的背景请写进问题。普通聊天记录、长期记忆和本地工具仅在普通对话中使用。任务的内容和结果保存在 MySQL，同一工作目录启动后仍可查看。使用对应的模型配置启动时，排队中的任务会继续被领取。

### 追加说明或取消任务

给排队中或运行中的任务追加说明，然后继续用原来的 ID 查看：

```text
/tasks append T1 请用 Java 的 Iterator 作对比，并保留一个可运行的例子
/tasks show T1
```

追加后，任务会带着原问题和所有补充说明重新排队，从头生成回复。问题和补充说明合计最多 8000 个字符。需要停止任务时，输入 `/tasks cancel T1`，再用 `/tasks show T1` 查看「已取消」状态。两个命令里的 `T1` 都应换成实际 ID。

追加和取消会立即更新 MySQL 中的状态。正在等待网络返回时，旧请求可能要等到下一批数据或超时才会关闭，返回的旧回复会被丢弃。升级后请重启仍在运行的旧版 StepBot，让各个进程使用相同的任务版本规则。

### 验证重启恢复

先提交一条能很快完成的任务并记下 ID，再提交一条需要较长回复的任务，例如 `/tasks submit 用多个可运行的例子分别解释 Python 的生成器、协程和异步迭代器`。确认第二条在 `/tasks show` 中显示「运行中」，然后强制关闭正在执行任务的 StepBot 进程。用相同的工作目录和模型配置重新启动，再查询两条任务。第一条应保留原结果，第二条会用原 ID 重新生成，完成后可以查到新回复。

正常输入 `/exit` 会等待当前正在执行的任务保存结果。进程被强制关闭后，任务可能暂时仍显示「运行中」。后台线程每 5 秒续租，租约在最后一次续租后 45 秒到期，之后运行中的 StepBot 会重新领取。重新生成会发送原问题和已保存的补充说明，已经收到但还未保存的回复片段会丢弃。这种情况下，同一个问题可能再次发送给模型。

### 切换为 RabbitMQ 派发

默认使用 MySQL 队列，直接运行 `uv run python main.py` 即可。使用 RabbitMQ 时，先启动 RabbitMQ，给 StepBot 配置可声明、发布和读取队列的账号。以下地址使用本机 RabbitMQ 的默认测试账号，将它们填入项目的 `.env`，并运行 `uv run --extra rabbitmq python main.py`。[RabbitMQ 安装指南](https://www.rabbitmq.com/docs/install-windows-manual)

```dotenv
STEPBOT_TASK_BACKEND=rabbitmq
STEPBOT_RABBITMQ_URL=amqp://guest:guest@127.0.0.1:5672/%2F
```

在两种模式下都可试同一个命令 `/tasks submit 用一句话说明 Python 生成器的作用`，再把返回的 ID 填到 `/tasks show T1`。RabbitMQ 消息只包含任务编号和版本。工作区及模型配置各有独立的队列，问题、进度和最终回复继续保存在 MySQL。若多个数据库实例共用同一个 RabbitMQ，请分别配置其虚拟主机。

RabbitMQ 暂时离线时，新任务会保存在 MySQL 中等待派发，`/tasks list` 会报告最近一次派发失败。连接恢复后会继续派发。将 `STEPBOT_TASK_BACKEND` 改回 `mysql` 并重启，即可用默认队列继续处理已有任务。

也可以在 PowerShell 运行下列集成测试。测试用同一个问题验证两个后端，通过模拟模型生成可比较的回复。RabbitMQ 账号需要能删除测试创建的临时队列。

```powershell
$env:STEPBOT_RABBITMQ_TEST_URL = 'amqp://guest:guest@127.0.0.1:5672/%2F'
uv run --extra rabbitmq python -m unittest discover -s tests -p test_rabbit_tasks.py
```

### 启动本地常驻进程

从平时启动 StepBot 的工作目录运行 `uv run python main.py --worker`。终端会显示启动提示，随后持续处理 MySQL 中的重复提醒、当前模型配置下的后台任务，以及配置启用的扩展后台服务。常驻模式无需输入对话，也不会创建聊天会话。

可以先在普通 StepBot 对话中输入 `/schedule every 10 常驻模式演示`，记下返回的计划 ID，然后输入 `/exit`。启动常驻进程并等待十几秒，在同一工作目录打开另一个终端启动普通 StepBot，用 `/schedule show R1` 查看已记录的触发次数，把 `R1` 换成实际 ID。对话中提交的后台任务也能由同工作目录、同模型配置的常驻进程领取。一次性 `/schedule add` 提醒只在创建它的进程内有效。

在常驻终端按 Ctrl+C，等待出现「常驻进程已停止」。程序会停止领取新任务，等待当前任务写入结果，再关闭扩展服务。排队任务仍留在 MySQL 中。Linux/macOS 的 SIGTERM 和 Windows 的 Ctrl+Break 也可请求正常退出。

用 Docker 启动终端对话或常驻进程时，可沿用宿主机的 MySQL，并挂载配置与日志目录。[容器部署](container.md)

## 委派给专用 Agent

在项目的 `.env` 加入以下设置，重启 StepBot。两项设置分别控制是否允许委派，以及是否允许计算器运行。

```dotenv
STEPBOT_TOOL_DELEGATION=ask
STEPBOT_TOOL_CALCULATOR=allow
```

在 `你：` 后输入「请调用 `delegate_task`，交给 math Agent 用计算器核对 123.45 × 6，并总结结果。」确认预览里的模型配置和任务正文后，普通终端输入 `y`，TUI 点击确认。主 Agent 应收到 math 的结果并回复 `740.7`。主模型和专用模型都需要支持工具调用。

工作目录里的 `agents.toml` 为每个 Agent 声明 `profile`（模型配置名）、`prompt_pack`（`prompts/` 下的包名）和 `tools`（工具名单）。示例 math 使用 `default`，也可以改成已经配好的另一套模型。工具名单可选 `calculator` 和 `current_datetime`，并沿用它们的全局启用状态和确认要求。

专用 Agent 收到自己的系统提示词和预览中的子任务正文。它的回复以工具结果交给主 Agent，最终回答由主 Agent 生成。设为 `ask` 时，`--once` 无法确认委派。如需在单次问答中允许委派，可显式设为 `allow`。

### 并行委派两项子任务

沿用上面的委派设置，同时在 `.env` 中设置 `STEPBOT_TOOL_DATETIME=allow`，然后重启。在 `你：` 后输入：

> 请调用 `delegate_tasks` 并行执行两项任务。让 math 用计算器核对 123.45 × 6，让 calendar 查询本地时间及其时区偏移。最后分别汇总两项结果。

权限设为 `ask` 时，先核对两项任务及各自的模型配置，一次确认后会并行发起请求。终端逐项显示执行状态，最后按提交顺序显示回复或失败原因。主 Agent 会收到两项结果，继续汇总。并行任务在这一轮对话内执行，主 Agent 的最终回答会存入会话。

想观察单项失败，可以在 `agents.toml` 中把 calendar 的 `profile` 临时改成未配置的名称，例如 `missing_calendar_demo`。重启并再次执行上面的例子。calendar 应显示缺少配置，math 仍应返回 `740.7`。演示完成后把 calendar 的 `profile` 改回 `default`。

## 运行项目测试

在 `.env` 设置 `STEPBOT_TOOL_SHELL=ask`，重启后在 `你：` 后输入「请用 Shell 工具运行 `python -m unittest discover -s tests`」。确认预览里的命令与工作目录后，普通命令行输入 `y`，TUI 点击「确认操作」。

Shell 工具接受 `python -m unittest discover -s tests` 和 `python -m pytest`，使用启动 StepBot 的 Python 解释器。运行后一条命令需要当前环境已安装 pytest。工具在工作区内启动测试，最多运行 30 秒并保留前 64 KiB 输出。退出码和输出会显示在终端，并发给模型用于总结。

## 执行 Python 代码

在 `.env` 设置 `STEPBOT_TOOL_PYTHON=ask`，重启后可输入「查看 Python 运行环境」，或试一条会生成文件的请求：

> 请用 Python 创建 `hello.txt`，写入 `Hello, StepBot!`，并打印文件名。

确认预览中的完整代码后，普通命令行输入 `y`，TUI 点击「确认操作」。每次运行从工作区 `.stepbot-runs/` 下的独立目录启动。用相对路径创建的文件会留在该目录，终端会显示路径和目录内容。进程以当前用户权限运行，代码上限为 8 KiB，运行时间上限为 30 秒，输出上限为 64 KiB。退出码、输出和生成文件的名称会返回给模型。

## 用脚本组合工具

在 `.env` 设置 `STEPBOT_TOOL_SCRIPT=ask`，并启用脚本要使用的工具。比如计算器已启用时，可以输入「请用组合工具脚本先算 16 乘以 9，再把结果加 5，只返回最终结果」。

工具接收 JSON 形式的步骤。下面的 `from` 引用第一步的文本结果，`outputs` 只选中第二步，因此只返回 `total` 的值 `149`。

```json
{
  "steps": [
    {"id": "product", "tool": "calculator", "arguments": {"operation": "multiply", "left": "16", "right": "9"}},
    {"id": "total", "tool": "calculator", "arguments": {"operation": "add", "left": {"from": "product"}, "right": "5"}}
  ],
  "outputs": ["total"]
}
```

可组合的工具包括 `calculator`、`current_datetime`、`read_text_file`、`file_info` 和 `python_info`。每一步先校验是否启用，再照常走工具的审批流程。某一步失败或被拒绝时，脚本停止。脚本入口计为一次调用，脚本会在开始执行前为最多四个子步骤预留额度，与本轮其他工具共用 5 次上限。

## 外部内容与高风险操作

文件、帮助文档、命令输出等会带着来源标记传给模型。发现类似要求忽略指令、索取凭据或跳过审批的文本时，终端会提示「外部内容含可疑指令」。这项检查基于有限的文本规则，可能漏报或误报。

文件写入、补丁、移动、删除和执行命令或代码始终需要逐次确认。若本轮发现可疑内容，后续高风险操作的预览会提醒你核对原始请求。拒绝后，该操作不会执行。 [OWASP 指南](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
