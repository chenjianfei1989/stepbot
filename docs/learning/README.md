# StepBot 七阶段学习资料

这套教程面向熟悉 Java、刚开始用 Python 读源码的开发者。

**第一次学习，从[《一本书读懂 StepBot》](book.md)开始。** 七章正文用同一个例子解释命令行、模型、工具、后台任务和部署，可以连续读完。读完后，从书末的源码导读回到这里，用下面的 57 节讲义逐步验证。

## 读完正文后开始跟做

1. 在项目目录打开 PowerShell。运行 `python --version` 确认 Python 版本为 3.11 或更高。第 01 节只用 Python；第 02、03 节用 uv 准备项目依赖。安装和配置见[第一阶段运行手册](../phase-1.md)。
2. 从每节的「跟做路线」确认要准备什么。先运行最小示例，比对预期输出，再用编辑器查找给出的函数名。一次只跟一条输入或一个任务编号。
3. 完成「学完后」的检查再进入下一课。真实问答准备模型和 MySQL；MCP、浏览器、音频、RabbitMQ 与 Docker 的额外条件见对应课程。需要测试账号或环境时，也可以先完成课内有替身的练习。

- [项目目录结构](../../README.md#目录结构)
- [第一阶段安装与运行手册](../phase-1.md)
- [第三阶段开发文档和调用关系图](../phase-3.md)
- [工具开关与用法](../help.md)
- [项目开发计划](../../PLAN.md)

## 第一阶段 · 命令行对话与模型

**先做 01 → 02 → 03。** 先让终端回显一句话，再用固定响应观察真实的模型请求体，最后比较两轮请求的消息列表。这三节可以在没有模型账号和 MySQL 的情况下完成。随后按需要继续读会话恢复（04–05）、流式与单次问答（06–07）、配置（08–09）、界面和取消（10–11）。学完能在源码里指出问题如何进入模型、回复如何回到屏幕、问答何时保存。

1. [跑通终端对话循环](phase-1/01-cli-loop.md)
2. [接入一个模型服务](phase-1/02-model-request.md)
3. [支持同一会话中的多轮对话](phase-1/03-multi-turn.md)
4. [开启新会话](phase-1/04-new-session.md)
5. [在 MySQL 保存与恢复会话](phase-1/05-mysql-session.md)
6. [逐段接收并显示模型回复](phase-1/06-streaming.md)
7. [单次问答与标准输入](phase-1/07-single-shot.md)
8. [读取配置与交互式配置向导](phase-1/08-config-wizard.md)
9. [按名称选择模型服务](phase-1/09-model-profiles.md)
10. [使用 Textual 构建终端界面](phase-1/10-terminal-ui.md)
11. [中止正在生成的回复](phase-1/11-cancel-turn.md)

## 第二阶段 · Agent 循环与文件工具

**先做 12 → 13 → 14。** 用计算器走通「注册 → 调用 → 结果回传」，观察一轮里为什么可能有多次模型请求。再读时间工具（15）、只读文件（16–17）和会改文件的工具（18–20）。最后用 21–22 核对模型上下文及帮助入口。跟做文件练习时，在工作区里使用可以清理的临时文件。

[第二阶段开发文档](../phase-2.md)

12. [注册并调用内置计算器](phase-2/12-calculator.md)
13. [显示工具开关和调用结果](phase-2/13-tool-activity.md)
14. [同一轮中的连续工具调用](phase-2/14-tool-loop.md)
15. [日期时间与可中止的限时等待](phase-2/15-datetime-wait.md)
16. [读取工作区文本与指定行](phase-2/16-read-file.md)
17. [列出文件与搜索文本](phase-2/17-file-search.md)
18. [预览并确认文本写入](phase-2/18-write-file.md)
19. [查询、移动与删除工作区文件](phase-2/19-file-management.md)
20. [预览并应用文本补丁](phase-2/20-patch-file.md)
21. [查看历史并裁剪模型上下文](phase-2/21-trim-history.md)
22. [查询运行设置和读取本地帮助](phase-2/22-runtime-help.md)

## 第三阶段 · 权限、凭据与执行环境

**先做 23，再做 25 → 26 → 27。** 先用同一道乘法题看批准、拒绝和关闭，再跟踪一次本地测试进程的参数、超时和退出。Windows 凭据读写见 24，工具组合和外部内容来源见 28–29。本阶段可以从课内的临时目录和测试回调起步。学完能指出程序在哪里检查权限、在哪里启动进程。

23. [工具权限与终端审批](phase-3/23-tool-permissions.md)
24. [Windows 加密凭据库](phase-3/24-credential-vault.md)
25. [受限的本地进程执行环境](phase-3/25-process-execution.md)
26. [审批后运行 Shell 测试命令](phase-3/26-shell-tool.md)
27. [查看 Python 环境并审批执行代码](phase-3/27-python-tool.md)
28. [用 JSON 脚本组合已授权工具](phase-3/28-tool-script.md)
29. [标记外部内容并确认高风险操作](phase-3/29-tool-safety.md)

## 第四阶段 · 记忆、检索与多媒体

**先做 30 → 31 → 32。** 先存一条偏好，再用一行文档追踪索引、命中片段和引用。图谱（33）用有向边回答可达性问题。网页和天气可先用本地测试（34、38），浏览器练习使用仓库自带页面（35–36），音频转写需要额外依赖和模型文件（37）。学完能说出一条信息来自哪里、什么时候进入对话。

[第四阶段开发文档](../phase-4.md)

30. [保存与读取长期记忆](phase-4/30-long-term-memory.md)
31. [查看、搜索、更新和删除长期记忆](phase-4/31-manage-memory.md)
32. [检索本地文档并引用来源](phase-4/32-local-document-retrieval.md)
33. [用关系图谱查找有向路径](phase-4/33-knowledge-graph.md)
34. [读取公开网页并回答问题](phase-4/34-read-public-web.md)
35. [用终端操作浏览器测试页](phase-4/35-browser-operations.md)
36. [截取当前浏览器页面](phase-4/36-browser-screenshot.md)
37. [在本机把音频转成文字](phase-4/37-local-audio-transcription.md)
38. [按城市查询当前天气](phase-4/38-city-weather.md)

按功能完成时间倒序复习第四阶段时，从第 37 节音频转写开始，依次读 **37 → 36 → 35 → 34 → 33 → 32 → 31 → 30 → 38**。天气功能完成得更早，在开发计划中列在本阶段最后。

## 第五阶段 · Skills、MCP 与 Python 扩展

**先做 39 → 41 → 42。** 看片段或技能怎样进入系统消息，再用本地 MCP 词数测试学习工具发现、审批和调用。公开技能安装（40）和远程 MCP（43）可先看本地测试。最后跟一个内置 Python 扩展从加载走到事件和线程退出（44–46）。学完能在源码中找到提示词、工具和后台服务各自的注册入口。

[第五阶段开发文档](../phase-5.md)

39. [加载和激活本地 Skills](phase-5/39-local-skills.md)
40. [预览并安装已发布的 Skills](phase-5/40-install-published-skills.md)
41. [组合基础提示词和有序片段](phase-5/41-prompt-packs.md)
42. [通过标准输入输出调用本地 MCP](phase-5/42-local-mcp.md)
43. [连接远程 MCP 服务并验证凭据传递](phase-5/43-remote-mcp.md)
44. [加载 Python 扩展并注册工具](phase-5/44-python-extensions.md)
45. [订阅问答和工具事件](phase-5/45-extension-events.md)
46. [随 StepBot 启停扩展后台服务](phase-5/46-extension-background-services.md)

倒序复习第五阶段时，从第 46 节后台服务开始，逐节回到第 39 节本地 Skills。

## 第六阶段 · 定时任务、后台任务与多 Agent

**先做 47 → 49 → 50 → 51。** 先在内存里验证一次提醒，再追踪持久任务的提交、领取、修改、恢复。重复提醒见 48，固定计算任务的单次和并行委派见 52–53，RabbitMQ 模拟票据与实际联调见 54。读完应能用同一个任务编号说明状态如何变化，并用版本号判断谁能写回。

[第六阶段开发文档](../phase-6.md)

47. [创建一次性定时提醒](phase-6/47-one-time-reminders.md)
48. [在 MySQL 保存重复提醒](phase-6/48-recurring-reminders.md)
49. [持久化后台问答队列](phase-6/49-background-task-queue.md)
50. [追加后台任务说明和取消任务](phase-6/50-background-task-controls.md)
51. [用租约恢复中断的后台任务](phase-6/51-task-recovery.md)
52. [把任务委派给专用 Agent](phase-6/52-specialist-delegation.md)
53. [并行委派两项子任务](phase-6/53-parallel-delegation.md)
54. [将后台任务派发切换到 RabbitMQ](phase-6/54-rabbitmq-dispatch.md)

倒序复习时，从第 54 节派发切换开始，逐节回到第 47 节一次性提醒。第 54 节的模拟练习可以本地运行，实际 RabbitMQ 联调状态见 [开发计划](../../PLAN.md)。

## 第七阶段 · 本地运行与维护

**按 55 → 56 → 57 跟做。** 先用一组日志关联请求和工具，再观察 worker 如何退出，最后区分镜像代码、挂载目录和数据库会话。在没有 Docker 的环境，可以先跑配置跨进程读写示例。实际部署用同一个会话 ID 验证容器重建后能恢复原问答。

[第七阶段开发文档](../phase-7.md)

55. [用结构化日志定位一次运行](phase-7/55-structured-runtime-logs.md)
56. [本地常驻运行与正常退出](phase-7/56-local-worker-lifecycle.md)
57. [用 Docker 部署并恢复会话](phase-7/57-container-self-hosting.md)

倒序复习时，可以先试第 57 节的跨进程配置练习，然后读第 56 节退出流程，最后用第 55 节的诊断命令核对运行记录。
