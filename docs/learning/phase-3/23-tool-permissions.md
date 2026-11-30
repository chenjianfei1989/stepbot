# 第 23 节 工具权限与终端审批

看懂一个工具从加入模型请求、到取得终端确认、再到执行的过程。

## 跟做路线

1. **开跑前**　先做第 12 节。先用本节本地示例比较批准与拒绝，再用真实会话验证三种设置。
2. **读源码时**　对同一道题记录注册状态、是否确认、是否执行，然后在 `build_registry()` 与 `ToolRegistry.run()` 逐项对应。
3. **学完后**　能解释三个配置分别在哪一步影响流程，以及同一个计算答案为何可以来自不同路径。

## 本节讲解内容

- `allow`、`deny`、`ask` 如何影响工具注册与执行，旧版的 `true` 和 `false` 如何兼容。
- 计算器的通用预览与文件写入的专用预览分别在哪里生成。
- 前台负责读取用户的决定，后台通过 `ToolApproval` 等待结果。

## 功能是怎么跑起来的

程序启动时读取工具权限。注册表把已启用工具的名字和参数说明交给模型，模型提出调用后，`ToolRegistry.run()` 再检查注册状态和参数。需要审批时，普通命令行显示预览并等用户输入，TUI 使用确认和拒绝按钮。`--once` 遇到需要确认的调用时会返回错误。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `parse_tool_permission()` 和 `configure()` | [config.py](../../../stepbot/config.py) |
| 2 | `build_registry()` 应用配置，`ToolRegistry.run()` 和 `_confirm_tool()` 执行审批 | [setup.py](../../../stepbot/tools/setup.py) · [registry.py](../../../stepbot/tools/registry.py) · [types.py](../../../stepbot/tools/types.py) |
| 3 | `_show_reply()` 把预览交给主线程 | [terminal.py](../../../stepbot/cli/terminal.py) |
| 4 | `ToolApproval` 和 TUI 的按钮事件 | [turn.py](../../../stepbot/conversation/turn.py) · [tui.py](../../../stepbot/cli/tui.py) |

## 核心代码逐段讲解

### 1. 分清启用状态与审批要求

下面是注册表分组逻辑的摘录。一个配置项可以控制多个工具，比如文件管理开关同时决定查询、移动、删除工具是否注册。

```python
for setting_name, group in groups:
    permission = parse_tool_permission(setting_name, settings[setting_name])
    if permission == "deny":
        continue
    tools.extend(group)
    if permission == "ask":
        ask_tools.update(tool.name for tool in group)
```

`deny` 跳过整组注册。`ask` 把工具加入注册表，同时把名称放进待审批的集合。对于写入、移动、删除等具备专用预览的工具，处理函数还要展示路径和改动，所以即使设置为 `allow` 也要确认。注册表会避免再展示一次通用预览。

### 2. 前台取输入，后台等结果

```python
def confirm_tool(proposal: ToolProposal) -> bool:
    approval = ToolApproval(proposal)
    updates.put(approval)
    return approval.wait(control)
```

后台把待确认对象放进队列，然后进入 `wait()`。主线程从队列取出对象，显示预览后调用 `respond(approved)`。`respond()` 先保存决定，再设置事件唤醒后台。普通终端只接受去掉空白且转换为小写后的 `y`。

### 3. 把三种权限对回两个判断点

1. 打开 [setup.py](../../../stepbot/tools/setup.py)，找到 `build_registry()` 里遍历工具组的循环。用 `deny` 时跳过 `add_tools()`。用 `allow` 或 `ask` 时工具都会加入列表，其中 `ask` 还会把工具名记入 `ask_tools`。
2. 打开 [registry.py](../../../stepbot/tools/registry.py)，在 `ToolRegistry.run()` 中找到计算器执行前的 `_confirm_tool()`。把断点放在调用确认的位置和 `tool.handler()`，运行下面的本地示例。拒绝的那次应停在确认位置，批准的那次还会停在执行位置。
3. 回到终端练习，再用 `allow` 对照。计算器会直接走到执行位置。用 `deny` 时先检查启动列表，计算器没有注册，模型收不到它的工具定义。

## Python 语法专题

- `continue` 和 Java 一样，结束当前一次循环，进入下一组。
- `tools.extend(group)` 把组内元素逐个加到列表中，类似 Java 的 `addAll`。`ask_tools.update(...)` 把生成器给出的名称加到集合，重复名称会合并。
- 局部函数 `confirm_tool` 会引用外层的 `updates` 和 `control`。这种捕获外部变量的函数叫闭包，可类比捕获局部变量的 Java Lambda。传给后台后，该函数仍使用同一个队列对象。
- `threading.Event` 类似一次性等待场景里的 `CountDownLatch(1)`。本例每次审批创建一个新事件。

## 最小可运行示例

在项目根目录保存为 `demo_23.py`，运行 `uv run python demo_23.py`。确认函数由代码传入，适合在无交互的情况下练习。

```python
from stepbot.config import CALCULATOR_SETTING, parse_tool_permission
from stepbot.tools import CALCULATOR, ToolRegistry

assert parse_tool_permission(CALCULATOR_SETTING, " TRUE ") == "allow"
registry = ToolRegistry(CALCULATOR, ask_tools=frozenset({"calculator"}))
call = {
    "id": "demo",
    "type": "function",
    "function": {
        "name": "calculator",
        "arguments": '{"operation":"multiply","left":"15","right":"9"}',
    },
}
assert "error" in registry.run(call, approve_tool=lambda proposal: False)
assert registry.run(call, approve_tool=lambda proposal: True) == {"result": "135"}
print("拒绝和批准两条路径均已通过")
```

## StepBot 动手练习与参考答案

### 用同一道题对照三种权限

1. 在项目 `.env` 中将 `STEPBOT_TOOL_CALCULATOR` 设为 `ask`。如果现在看到的是 `你：`，先输入 `/exit` 回到 PowerShell，再从项目目录运行 `python main.py`。
2. 确认启动表格的「执行前确认」一组有「计算器」，在 `你：` 后发送这条请求。

   > 请调用 `calculator` 计算 15 乘以 9。

3. 对照终端中的工具预览。乘法对应 `multiply`，左右操作数以字符串传入。

   ```text
   调用工具 calculator
   参数：{
     "operation": "multiply",
     "left": "15",
     "right": "9"
   }
   确认调用工具 calculator？[y/N]
   ```

4. 输入 `y`，查看「工具 calculator 已执行，结果：135」。再发同样的请求，这次直接按回车，对照「工具 calculator 执行失败：用户已拒绝此操作。」
5. 把 `.env` 中同一个配置项分别改为 `allow` 和 `deny`。每次改完都退出并重启 StepBot，再使用同一道题对照启动状态和工具活动。

**参考答案**

| 设置 | 启动状态 | 请求后的表现 |
| --- | --- | --- |
| `ask` | 计算器列在「执行前确认」组 | 输入 `y` 后执行并返回 `135`，直接回车时拒绝。 |
| `allow` | 计算器列在「已启用」组 | 模型发起调用时，工具直接执行并返回 `135`。 |
| `deny` | 计算器列在「已停用」组 | 模型无法调用计算器，仍可能自己算出 `135`。 |

看终端中是否出现「工具 calculator 已执行」来判断计算器是否运行。最终聊天回复可能在不同权限下都给出 `135`。如果想通过配置向导切换权限，退出聊天后在 PowerShell 运行 `python main.py --configure`。

[上一课](../phase-2/22-runtime-help.md) · [返回学习目录](../README.md) · [下一课](../phase-3/24-credential-vault.md) · 功能提交 `6973883`
