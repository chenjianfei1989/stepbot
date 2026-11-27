# StepBot 前三阶段学习资料

这一组资料适合熟悉 Java、正在上手 Python 的开发者。第一阶段用命令行把模型、会话和 MySQL 串起来，第二阶段加入工具调用与文件操作，第三阶段加入权限、凭据、进程执行和外部内容检查。每节都可以独立阅读，也可以按下面的顺序跟做。

建议先看源码，再在临时脚本里运行小例子，最后用 StepBot 做一次验证。示例命令从项目根目录运行。需要实际模型和数据库的练习先完成项目配置；文件操作使用临时测试文件。课程以当前代码解释实现，文末的提交号可用来回看功能第一次落地时的写法。

- [第一阶段安装与运行手册](../phase-1.md)
- [第三阶段开发文档和调用关系图](../phase-3.md)
- [工具开关与用法](../help.md)
- [项目开发计划](../../PLAN.md)

## 第一阶段 · 命令行对话与模型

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

23. [工具权限与终端审批](phase-3/23-tool-permissions.md)
24. [Windows 加密凭据库](phase-3/24-credential-vault.md)
25. [受限的本地进程执行环境](phase-3/25-process-execution.md)
26. [审批后运行 Shell 测试命令](phase-3/26-shell-tool.md)
27. [查看 Python 环境并审批执行代码](phase-3/27-python-tool.md)
28. [用 JSON 脚本组合已授权工具](phase-3/28-tool-script.md)
29. [标记外部内容并确认高风险操作](phase-3/29-tool-safety.md)
