# 第 52 节 把任务委派给专用 Agent

主 Agent 可以把一项独立任务交给专用 Agent。专用 Agent 使用自己的提示词、模型配置和工具名单，完成后把结果还给主 Agent。

## 跟做路线

1. **开跑前**　先做第 23 节和第 14 节。优先用课文的模型替身，观察内置计算代理。
2. **读源码时**　比较主模型与专用模型的消息和工具集合，再看计算结果怎样回到主会话。
3. **学完后**　能说明专用代理可用工具的范围，以及主会话如何拿到它的结果。

## 本节讲解内容

- 读懂 `agents.toml` 的四个配置项，以及它们在哪里被读取。
- 顺着 `delegate_task` 追踪主模型、专用模型和工具执行之间的边界。
- 理解数据类、类型标注中的前向引用，以及 Python 怎样创建独立消息列表。

## 功能是怎么跑起来的

启动时，允许委派的工具注册表读取工作目录下的 `agents.toml`。配置把 Agent 名称映射到说明、模型配置名、提示词包和工具名单。主模型会看到 `delegate_task` 的定义，提出调用后经过与其他工具相同的权限检查。使用 `ask` 时，终端会先展示即将发送的子任务和选用的模型配置。

例如 `math` 的 `profile = "default"` 选择默认模型配置，`prompt_pack = "math-specialist"` 加载本节的算术提示词，`tools = ["calculator"]` 选择计算器。专用工具只支持 `calculator` 和 `current_datetime`，仍受相应全局开关和审批约束。委派正文可以带上该任务需要的上下文。专用 Agent 的回复以工具消息交回主模型，最终由主模型汇总。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [agents.toml](../../../agents.toml) 和 [算术提示词](../../../prompts/math-specialist/base.md) | 对照模型配置、角色要求和工具名单 |
| 2 | [setup.py](../../../stepbot/tools/setup.py) 和 [delegation.py](../../../stepbot/agents/delegation.py) 的 `build_delegation_tools()` | 注册工具、核验委派参数及确认请求 |
| 3 | [delegation.py](../../../stepbot/agents/delegation.py) 的 `Specialist.answer()`、[registry.py](../../../stepbot/tools/registry.py) 的 `subset()` | 构造独立消息，保留选中工具原本的权限 |
| 4 | [tool_turn.py](../../../stepbot/conversation/tool_turn.py) 的 `generate_reply()` | 把委派结果交给主模型继续回答 |

## 核心代码逐段讲解

`Specialist.answer()` 每次委派都从一份新消息列表开始。

```python
model = ModelClient.from_env(self.profile)
system = build_system_message(self.prompt_sections, preferences=[], using_documents=False, skill=None)
messages: list[ModelMessage] = [{"role": "user", "content": task}]
if system is not None:
    messages.insert(0, system)
definitions = self.tools.definitions()
```

`insert(0, system)` 把角色说明插到最前面。工具名单通过 `subset()` 从主注册表已启用的工具里选出。例如全局禁用计算器，即使 `math` 的 TOML 写了 `calculator`，这次子请求也不会得到计算器定义。若全局配置为 `ask`，委派审批通过后，调用计算器仍会另行确认。

## Python 语法专题

- `tomllib.loads(...)` 返回嵌套字典，`[agents.math]` 可以沿 `config["agents"]["math"]` 找到。
- `description, profile, pack = (entry.get(key) for key in keys)` 用解包读取生成器的三个结果。看见变量顺序时，要跟右侧键名顺序对照。
- `dict.fromkeys(names)` 按首次出现的顺序去重，再由 `tuple(...)` 取键形成不可变序列。Java 常见对应实现是 `LinkedHashSet`。
- `tools: "ToolRegistry"` 的引号把类型名延迟为字符串，配合 `TYPE_CHECKING` 可以避免运行时互相导入模块。类型标注只帮助读代码和静态检查，工具权限仍由程序检查。

## 最小可运行示例

保存为项目根目录的 `demo_52.py`，运行 `uv run python demo_52.py`。它使用真实的配置加载、权限和计算器，模型应答使用测试替身。

```python
import json
from pathlib import Path
from unittest.mock import patch

from stepbot.agents.delegation import build_delegation_tools
from stepbot.model import ModelClient
from stepbot.tools import CALCULATOR, ToolRegistry

class MathModel:
    def stream_reply(self, messages, **options):
        if messages[-1]["role"] == "tool":
            yield json.loads(messages[-1]["content"])["result"]
        else:
            yield {
                "id": "math-1", "type": "function",
                "function": {"name": "calculator", "arguments": json.dumps({
                    "operation": "multiply", "left": "123.45", "right": "6",
                })},
            }

single, _ = build_delegation_tools(Path.cwd(), ToolRegistry(CALCULATOR), "ask")
call = {
    "id": "parent-1", "type": "function",
    "function": {"name": "delegate_task", "arguments": json.dumps({
        "agent": "math", "task": "核对 123.45 × 6",
    })},
}
with patch.object(ModelClient, "from_env", return_value=MathModel()):
    outcome = ToolRegistry(single).run(call, approve_tool=lambda proposal: True)
print(json.loads(outcome["result"])["reply"])
```

预期输出 `740.7`。自动确认只在这个固定输入的练习里使用。下面的真实对话由你确认预览。

## StepBot 动手练习与参考答案

1. 在 `.env` 设置 `STEPBOT_TOOL_DELEGATION=ask` 和 `STEPBOT_TOOL_CALCULATOR=allow`，重新启动。输入「请调用 `delegate_task`，交给 math 用计算器核对 123.45 × 6，然后总结」。主模型与专用模型都需要支持工具调用。
2. 核对预览后同意，预期主模型根据子结果回复 `740.7`。也可以试一次拒绝，终端会报告该次委派被拒绝。
3. 读 `Specialist.answer()`，找出专用模型收到的消息。参考答案是专用系统提示词、子任务，以及该子任务运行中产生的工具调用和结果。

[上一课](../phase-6/51-task-recovery.md) · [返回学习目录](../README.md) · [下一课](../phase-6/53-parallel-delegation.md) · 功能提交 `6172a6d`
