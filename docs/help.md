# StepBot 工具使用帮助

在项目 `.env` 中将所需设置改为 `true`，然后重新启动。也可运行 `uv run python main.py --configure` 修改开关。

| 设置 | 可用工具 |
| --- | --- |
| `STEPBOT_TOOL_CALCULATOR` | `calculator` 执行四则运算。 |
| `STEPBOT_TOOL_DATETIME` | `current_datetime` 获取本机时间和时区偏移。 |
| `STEPBOT_TOOL_WAIT` | `wait` 按整数秒等待。单次上限由 `STEPBOT_TOOL_WAIT_MAX_SECONDS` 配置。 |
| `STEPBOT_TOOL_READ_FILE` | `read_text_file` 读取文本全文或指定行。 |
| `STEPBOT_TOOL_SEARCH_FILES` | `list_files` 按文件名模式列出文件，`search_text` 搜索文本并返回行号。 |
| `STEPBOT_TOOL_WRITE_FILE` | `write_text_file` 经确认后创建或覆盖文本文件。 |
| `STEPBOT_TOOL_MANAGE_FILES` | `file_info` 查询文件信息，`move_file` 和 `delete_file` 经确认后执行。 |
| `STEPBOT_TOOL_PATCH_FILE` | `patch_text_file` 预览一处文本差异，确认后应用。 |
| `STEPBOT_TOOL_HELP` | `get_settings` 查询非敏感运行设置，`read_docs` 列出或读取帮助，`search_docs` 搜索帮助。 |

每个工具开关接受三种权限。原有的 `true` 等同于 `allow`，`false` 等同于 `deny`。

- `allow` 将工具提供给模型。写入、移动、删除和补丁操作仍须确认改动预览。
- `deny` 停用工具，模型看不到该工具，收到的同名调用也会被拒绝。
- `ask` 将工具提供给模型，执行前先显示工具名和参数。文件修改使用具体的改动预览，每次只确认一次。

例如，在项目的 `.env` 设定 `STEPBOT_TOOL_CALCULATOR=ask`，重启后输入「用计算器计算 16 乘以 9」。普通命令行输入 `y` 允许本次调用，直接回车则拒绝。TUI 使用「确认操作」或「拒绝操作」按钮。`--once` 遇到需要确认的操作时，将错误返回给模型。

文件操作使用相对于 StepBot 启动目录的路径。文件工具会跳过或拒绝访问 `.env`、配置向导的临时文件和加密凭据目录。

用 `/history` 查看会话轮数，用 `/trim N` 只保留当前上下文里最近 N 轮。裁剪仅影响本次运行中的模型请求，MySQL 仍保留完整历史。

启动方式、多模型配置和会话恢复见[第一阶段开发文档](phase-1.md)。
