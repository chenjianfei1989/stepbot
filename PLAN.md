# StepBot 开发计划

**当前步骤**　第 57 节已实现容器部署，待实际 Docker 验收。第 54 节仍待连接实际 RabbitMQ 验收。

StepBot 用 Python 自行实现核心逻辑，通过命令行交互。本计划按 Minibot 官方文档中的功能整理，Telegram 渠道及其专属功能排除在范围之外。

每个复选框对应一个可独立验证和提交的功能。验收通过后勾选该项，并更新当前步骤。

七个阶段的 57 篇逐节学习资料见[学习目录](docs/learning/README.md)。

## 第一阶段 · 命令行对话与模型

第一阶段的配置、用法、调用关系与验收方法见[开发文档](docs/phase-1.md)。

- [x] [**01**](docs/learning/phase-1/01-cli-loop.md) 跑通终端对话循环。连续输入两条消息，每条都有占位回复，输入 `/exit` 后正常退出。
- [x] [**02**](docs/learning/phase-1/02-model-request.md) 接入一个模型服务。从项目 .env 或环境变量读取配置，输入一条消息并收到模型回复。缺少凭据、请求超时和服务报错时，终端分别给出提示。
- [x] [**03**](docs/learning/phase-1/03-multi-turn.md) 支持同一会话中的多轮对话。先告诉机器人一个名字，再追问刚才说了什么，机器人能引用上一轮消息回答。
- [x] [**04**](docs/learning/phase-1/04-new-session.md) 支持开启新会话。输入 `/new` 后开启新会话，新的模型请求使用新会话的上下文。
- [x] [**05**](docs/learning/phase-1/05-mysql-session.md) 将本地会话保存到 MySQL。重启后能按会话 ID 恢复并继续对话。
- [x] [**06**](docs/learning/phase-1/06-streaming.md) 支持流式输出。终端逐段显示回复，最终文本完整保存到会话记录。
- [x] [**07**](docs/learning/phase-1/07-single-shot.md) 支持单次问答和标准输入。用命令参数或管道传入问题，输出回复后退出。
- [x] [**08**](docs/learning/phase-1/08-config-wizard.md) 支持从终端创建和更新本地配置。在配置向导中填写模型与 MySQL 选项，重启后加载配置。无效地址或端口会提示错误。
- [x] [**09**](docs/learning/phase-1/09-model-profiles.md) 支持多模型服务。使用 `--profile` 选择已配置的服务和模型，分别完成一轮对话。
- [x] [**10**](docs/learning/phase-1/10-terminal-ui.md) 增加终端交互界面。使用 `--tui` 后能编辑多行输入、浏览已恢复的对话，并查看模型请求状态。
- [x] [**11**](docs/learning/phase-1/11-cancel-turn.md) 支持中止本轮回复。生成期间在普通命令行按 Ctrl+C，或在终端界面按 Esc、点击停止，可以继续发送下一条消息，被中止的本轮对话不保存。

## 第二阶段 · Agent 循环与文件工具

第二阶段的功能、调用关系和验收步骤见[开发文档](docs/phase-2.md)。

- [x] [**12**](docs/learning/phase-2/12-calculator.md) 注册并调用第一个内置工具。模型发起计算请求后，StepBot 校验参数、执行计算器，再把结果交给模型生成回复。配置向导可启用或停用计算器。
- [x] [**13**](docs/learning/phase-2/13-tool-activity.md) 显示工具调用状态。普通命令行和终端界面显示计算器是否启用，并显示实际调用的名称和结果。参数无效时，模型收到错误并继续处理本轮。
- [x] [**14**](docs/learning/phase-2/14-tool-loop.md) 支持一轮对话中的连续工具调用。模型能根据上一次调用的结果继续调用工具。每轮最多执行 5 次，达到上限后请求模型给出最终回复。
- [x] [**15**](docs/learning/phase-2/15-datetime-wait.md) 增加日期时间工具和限时等待工具。能查询本机时间与时区偏移。等待工具拒绝超过配置上限的时长，也可在等待中中止。
- [x] [**16**](docs/learning/phase-2/16-read-file.md) 读取工作区中的文本文件。以 StepBot 启动时的当前工作目录为根目录，支持读取子目录中文本文件的全文或指定行。访问根目录外的路径时返回错误。
- [x] [**17**](docs/learning/phase-2/17-file-search.md) 列出和搜索工作区文件。能按文件名模式递归列出文件，按字面文本匹配返回相对路径和行号，并标记达到扫描上限的结果。
- [x] [**18**](docs/learning/phase-2/18-write-file.md) 写入工作区中的文本文件。普通命令行和终端界面展示目标路径和完整内容，用户确认后写入，拒绝时保留原文件。
- [x] [**19**](docs/learning/phase-2/19-file-management.md) 管理工作区文件。能查看文件大小和修改时间，确认后移动或删除单个文件，并在终端显示移动后的路径。
- [x] [**20**](docs/learning/phase-2/20-patch-file.md) 按补丁编辑工作区文件。按唯一匹配的旧文本定位改动，确认差异预览后应用，定位失败或文件在确认期间变更时报告冲突。
- [x] [**21**](docs/learning/phase-2/21-trim-history.md) 查看和裁剪会话历史。输入 `/history` 查看已保存和当前上下文的轮数，输入 `/trim N` 裁剪本次运行发送给模型的历史，MySQL 仍保留完整问答。
- [x] [**22**](docs/learning/phase-2/22-runtime-help.md) 查询运行设置和本地文档。能查看当前模型、启用的工具和非敏感配置，并能搜索、列出和读取随项目发布的[工具帮助](docs/help.md)及开发文档。

## 第三阶段 · 权限、凭据与执行环境

第三阶段七项功能的用法、调用关系和验证方法见[第三阶段开发文档](docs/phase-3.md)，逐节讲解见[学习目录第 23 至 29 节](docs/learning/README.md)。

- [x] [**23**](docs/learning/phase-3/23-tool-permissions.md) 配置工具权限和终端审批。分别验证许可、禁用和需要确认的工具，用户拒绝时取消调用。
- [x] [**24**](docs/learning/phase-3/24-credential-vault.md) 增加加密凭据库。Windows 终端支持隐藏录入、按名称列出和更新凭据。模型请求只在认证头使用 API 密钥，文件工具跳过凭据和本地配置。
- [x] [**25**](docs/learning/phase-3/25-process-execution.md) 为外部命令和脚本建立受限的进程执行环境。用本地测试验证工作目录、环境变量、执行超时、输出限制和派生进程回收。进程仍以当前系统用户的权限运行。
- [x] [**26**](docs/learning/phase-3/26-shell-tool.md) 支持 Shell 工具。启用后经用户确认运行工作区内的 unittest 或 pytest 测试，并显示退出状态和命令输出。
- [x] [**27**](docs/learning/phase-3/27-python-tool.md) 支持 Python 执行工具。能查看运行环境、执行经确认的测试代码，并在终端找到生成的文件。
- [x] [**28**](docs/learning/phase-3/28-tool-script.md) 支持在受限的 JSON 脚本中组合已授权的计算和只读工具。步骤可以引用前面的结果，只返回选中的输出。子调用沿用原有审批，并与普通工具共用每轮限额。
- [x] [**29**](docs/learning/phase-3/29-tool-safety.md) 增加外部内容和高风险工具调用检查。给外部结果标记来源，命中可疑指令规则时在终端提示，本轮后续高风险操作在审批预览中带上提醒。

## 第四阶段 · 记忆、检索与多媒体

阶段调用关系与验收步骤见[开发文档](docs/phase-4.md)，逐节讲解见[学习目录第 30 至 38 节](docs/learning/README.md#第四阶段--记忆检索与多媒体)。

- [x] [**30**](docs/learning/phase-4/30-long-term-memory.md) 保存与读取长期记忆。使用 `/remember` 将偏好写入 MySQL，重启或新建会话后仍能把该偏好用于模型回复。
- [x] [**31**](docs/learning/phase-4/31-manage-memory.md) 查看、搜索、更新和删除长期记忆。通过 `/memory` 分页查看、按关键词搜索，并按 ID 更新或删除。已验证删除后新会话不会读取该条偏好。
- [x] [**32**](docs/learning/phase-4/32-local-document-retrieval.md) 支持本地文档检索（RAG）。导入工作区文本，按中英文关键词检索相关片段并标明文件和行号。删除索引后验证检索结果。
- [x] [**33**](docs/learning/phase-4/33-knowledge-graph.md) 支持关系图谱。用 `/graph` 添加和删除带类型的关系，查询相邻关系和两实体之间的最短有向路径。
- [x] [**34**](docs/learning/phase-4/34-read-public-web.md) 支持 HTTP 资料读取。读取公开 HTML 或纯文本，返回最终网页地址，并限制跳转次数、读取耗时和正文大小。
- [x] [**35**](docs/learning/phase-4/35-browser-operations.md) 支持浏览器操作。通过 `--browser` 打开项目测试页、点击计数按钮并读取页面变化。
- [x] [**36**](docs/learning/phase-4/36-browser-screenshot.md) 支持浏览器截图。通过 `screenshot` 保存当前测试页的 PNG，并在终端打印绝对路径。
- [x] [**37**](docs/learning/phase-4/37-local-audio-transcription.md) 支持本地音频转文字。通过 `--transcribe` 在本机转写音频，可查看文本或交给 `--once -` 发起问答。
- [x] [**38**](docs/learning/phase-4/38-city-weather.md) 按城市查询当前天气。配置工具权限后能查询城市、当地数据时间、温度、湿度和风速，并显示数据来源。

## 第五阶段 · Skills、MCP 与 Python 扩展

第五阶段的功能、调用关系和验收步骤见[开发文档](docs/phase-5.md)。

- [x] [**39**](docs/learning/phase-5/39-local-skills.md) 加载本地 Skills。通过 `/skills list`、`/skills use` 和 `/skills off` 管理工作区 Markdown 技能，激活后将说明加入当前会话的模型请求。
- [x] [**40**](docs/learning/phase-5/40-install-published-skills.md) 安装已发布的 Skills。在终端预览公开 HTTPS Markdown 原文，确认后保存，再通过本地技能命令列出和激活。
- [x] [**41**](docs/learning/phase-5/41-prompt-packs.md) 支持提示词包。用 `STEPBOT_PROMPT_PACK` 选择本地包，按 `pack.toml` 组合基础提示与片段，可通过请求日志核对顺序。
- [x] [**42**](docs/learning/phase-5/42-local-mcp.md) 接入本地 MCP 服务。通过标准输入输出发现本地演示工具，沿用工具审批，并把结果回传给模型。
- [x] [**43**](docs/learning/phase-5/43-remote-mcp.md) 接入远程 MCP 服务。通过配置的 HTTPS Streamable HTTP 入口发现工具，用可选 Bearer 令牌认证，并验证结果回传和连接失败提示。
- [x] [**44**](docs/learning/phase-5/44-python-extensions.md) 加载 Python 扩展。通过配置加载工作区模块，注册其工具，并经终端审批后调用。
- [x] [**45**](docs/learning/phase-5/45-extension-events.md) 支持事件订阅。扩展可通过 `register_events()` 监听问答开始、工具处理结果和问答保存，示例将事件写入独立日志。
- [x] [**46**](docs/learning/phase-5/46-extension-background-services.md) 支持扩展后台服务。通过 `register_services()` 注册服务，随对话入口启动，退出时逆序停止并释放资源。

## 第六阶段 · 定时任务、后台任务与多 Agent

第六阶段的功能、调用关系和验收步骤见[开发文档](docs/phase-6.md)。

- [x] [**47**](docs/learning/phase-6/47-one-time-reminders.md) 支持一次性定时任务。通过 `/schedule` 创建、查看和取消本地提醒，到期后可查看完成时间和提醒内容。记录保留在当前进程中。
- [x] [**48**](docs/learning/phase-6/48-recurring-reminders.md) 支持重复调度。创建固定间隔和五字段 UTC cron 计划，在 MySQL 保存，重启后恢复触发并可查询最近结果。
- [x] [**49**](docs/learning/phase-6/49-background-task-queue.md) 支持持久化后台任务队列。用 `/tasks submit` 将独立问答写入 MySQL，后台线程生成回复时可以继续对话。用 `/tasks list` 和 `/tasks show` 查询状态、进度和结果。
- [x] [**50**](docs/learning/phase-6/50-background-task-controls.md) 支持后台任务控制。用 `/tasks append` 追加说明并重新排队，用 `/tasks cancel` 取消排队或运行中的任务。旧请求的回复无法覆盖更新后的任务状态。
- [x] [**51**](docs/learning/phase-6/51-task-recovery.md) 支持任务中断后的恢复。后台线程定期延长 MySQL 中的任务租约。重启后可重新领取租约已过期的任务，保留原 ID、补充说明和已完成任务的结果。
- [x] [**52**](docs/learning/phase-6/52-specialist-delegation.md) 支持专用 Agent 和任务委派。从 `agents.toml` 为专用 Agent 选择模型配置、提示词包和工具。主 Agent 通过 `delegate_task` 交付一项子任务，再根据返回结果回答用户。
- [x] [**53**](docs/learning/phase-6/53-parallel-delegation.md) 支持多 Agent 并行协作。用 `delegate_tasks` 同时委派两项子任务，分别显示状态及结果，单项失败时仍将另一项结果交回主 Agent。
- [ ] [**54**](docs/learning/phase-6/54-rabbitmq-dispatch.md) 支持替换后台队列。已实现 MySQL 与 RabbitMQ 派发切换，并验证消息确认、重复票据和派发重试。待用实际 RabbitMQ 和 MySQL 运行同一条测试任务，见[集成测试命令](docs/help.md#切换为-rabbitmq-派发)。

## 第七阶段 · 本地运行与维护

第七阶段的功能、调用关系和验收步骤见[开发文档](docs/phase-7.md)。

- [x] [**55**](docs/learning/phase-7/55-structured-runtime-logs.md) 输出结构化运行日志。用 `--diagnose` 按事件、追踪、会话或任务 ID 查询模型请求、工具调用和后台任务。日志仅保留状态、耗时和关联字段等元数据。
- [x] [**56**](docs/learning/phase-7/56-local-worker-lifecycle.md) 支持本地常驻运行与正常退出。用 `--worker` 处理 MySQL 中的重复提醒和后台任务。退出时停止领取、等待当前任务保存结果，并关闭扩展服务。
- [ ] [**57**](docs/learning/phase-7/57-container-self-hosting.md) 支持容器化自托管。已加入镜像和 Compose 配置，复用 MySQL 并挂载配置与日志目录。待在 Docker 上验收终端对话和镜像重建，见[容器部署](docs/container.md)。

## 参考项目

- [Minibot 官方功能概览](https://sonic182.github.io/minibot/)
- [Minibot 命令行参考](https://sonic182.github.io/minibot/cli.html)
- [Minibot 官方工具清单](https://sonic182.github.io/minibot/tools.html)
- [Minibot 权限与沙箱](https://sonic182.github.io/minibot/security.html)
- [Mini NanoBot 项目说明](https://github.com/mu-xi-mu-xi/mini_nanobot)
