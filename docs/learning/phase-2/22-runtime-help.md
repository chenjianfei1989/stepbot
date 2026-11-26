# 第 22 节 查询运行设置和读取本地帮助

分清可公开的运行状态与本地凭据，并掌握帮助文档的查找方式。

## 读懂源码

- `get_settings` 从已选字段构建结果，只返回配置名称、模型 ID、已启用工具和公开超时参数等。它没有把整个 `.env` 或进程环境作为结果。
- `read_docs` 省略路径会列出清单，指定文件名会读取帮助。它固定使用项目的 `docs` 目录；与通用文件工具一样通过调用 ID 返回结果，但使用独立的文档范围。
- `search_docs` 对帮助文档匹配关键词，返回文件名、行号和摘要。用 `casefold()` 实现不区分大小写的匹配。

[tools.py](../../../stepbot/tools.py) · [config.py](../../../stepbot/config.py) · [main.py](../../../main.py) · [help.md](../../../docs/help.md)

## 最小练习

```python
raw = {"model": "demo", "timeout": 30, "token": "example-only"}
public_keys = ("model", "timeout")
public = {key: raw[key] for key in public_keys}

assert public == {"model": "demo", "timeout": 30}
```

显式选入要公开的字段，凭据没有进入结果字典。

## 在 StepBot 中验证

启用 `STEPBOT_TOOL_HELP`，先问当前模型和启用工具，再要求从帮助里找到 `--resume`。打开搜索结果所指向的 `phase-1.md`，核对命令和行为。

[返回学习目录](../README.md) · 功能提交 `60b15e7`
