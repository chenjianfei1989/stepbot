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

文件操作使用相对于 StepBot 启动目录的路径。普通命令行用 `y` 确认写入、移动、删除或补丁操作，TUI 用「确认操作」按钮。

用 `/history` 查看会话轮数，用 `/trim N` 只保留当前上下文里最近 N 轮。裁剪仅影响本次运行中的模型请求，MySQL 仍保留完整历史。

启动方式、多模型配置和会话恢复见[第一阶段开发文档](phase-1.md)。
