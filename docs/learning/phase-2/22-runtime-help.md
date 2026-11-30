# 第 22 节 查询运行设置和读取本地帮助

分清可公开的运行状态与本地凭据，并掌握帮助文档的查找方式。

## 跟做路线

1. **开跑前**　先会辨认工具活动。真实问答开启帮助工具，并使用已配置的模型和 MySQL。
2. **读源码时**　从工具返回的路径打开帮助，再看帮助工具的数据来源和公开字段。
3. **学完后**　能用帮助原文核实 `--resume`，并区分公开设置与凭据值。

## 本节讲解内容

- `get_settings` 从已选字段构建结果，只返回配置名称、模型 ID、已启用工具和公开超时参数等。它没有把整个 `.env` 或进程环境作为结果。
- `read_docs` 省略路径会列出清单，指定文件名会读取帮助。它固定使用项目的 `docs` 目录；与通用文件工具一样通过调用 ID 返回结果，但使用独立的文档范围。
- `search_docs` 对帮助文档匹配关键词，返回文件名、行号和摘要。用 `casefold()` 实现不区分大小写的匹配。

## 功能是怎么跑起来的

`get_settings` 从实际配置里挑选公开字段。`read_docs` 和 `search_docs` 则以项目的 `docs` 目录为入口，读取或查找帮助后，像其他工具一样把结果交给模型。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `build_registry()` 组装公开设置，`_get_settings()` 和 `_help_documents()` 提供查询 | [setup.py](../../../stepbot/tools/setup.py) · [help_tools.py](../../../stepbot/tools/help_tools.py) |
| 2 | model_config_names() 与 read_settings() | [config.py](../../../stepbot/config.py) |
| 3 | main() 的 profile 参数如何传入工具 | [app.py](../../../stepbot/cli/app.py) |
| 4 | 自带工具帮助文档 | [help.md](../../../docs/help.md) |

## 核心代码逐段讲解

### 1. 按允许公开的字段构造运行设置

当前源码见 [setup.py](../../../stepbot/tools/setup.py) 和 [registry.py](../../../stepbot/tools/registry.py)。

```python
public_settings.update({
    "profile": profile,
    "model": read_settings({model_setting: ""})[model_setting].strip(),
    **registry.tool_settings(),
    "model_request_timeout_seconds": REQUEST_TIMEOUT,
})
```

字段由程序明确列出，包括当前 profile、模型、工具和请求超时。密钥和数据库密码不会出现在这个结果中。

### 2. 发现可查询的帮助文件

当前源码 [help_tools.py](../../../stepbot/tools/help_tools.py)

```python
def _help_documents() -> dict[str, Path]:
    """列出 StepBot 自带 docs 根目录中的 Markdown 帮助文件。"""
    if not _is_direct_path(DOCS_ROOT):
        raise ToolError("无法访问 StepBot 自带的帮助文档。")
    return {
        path.name: path
        for path in sorted(DOCS_ROOT.glob("*.md"))
        if _is_direct_path(path) and path.is_file()
    }
```

帮助只列出项目 docs 根目录下的 Markdown 文件，且会跳过链接路径。学习资料在子目录中，可以直接在 IDEA 的文件树里打开。

## Python 语法专题

### 字典推导式与可见字段

从较大的配置中构造只包含指定键的新字典，可以用 Java 的 `stream().filter(...).collect(...)` 作类比。主动列出公开字段，后续新增私密配置时不会顺带暴露它。

### `casefold()` 与不区分大小写

帮助搜索先用 `casefold()` 处理关键词和行文本。它面向 Unicode 的不区分大小写匹配，比只比较两边的大小写形式更通用。

## 最小可运行示例

将下方独立示例保存为 `demo_22.py`。在项目根目录用 `uv run python demo_22.py` 运行。

```python
raw = {"model": "demo", "timeout": 30, "token": "example-only"}
public_keys = ("model", "timeout")
public = {key: raw[key] for key in public_keys}

assert public == {"model": "demo", "timeout": 30}
```

显式选入要公开的字段，凭据没有进入结果字典。

## StepBot 动手练习与参考答案

启用 `STEPBOT_TOOL_HELP`，先问当前模型和启用工具，再要求从帮助里找到 `--resume`。打开搜索结果所指向的 `phase-1.md`，核对命令和行为。

**参考答案**

- 启用后询问当前模型，结果应能对应启动时的 `--profile`。所选工具与启用的开关一致。
- 搜索 `--resume` 会命中 `phase-1.md` 中的恢复会话说明。用 `read_docs` 读取该文件，可核对实际命令写法。

[上一课](../phase-2/21-trim-history.md) · [返回学习目录](../README.md) · [下一课](../phase-3/23-tool-permissions.md) · 功能提交 `60b15e7`
