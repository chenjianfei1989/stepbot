# 第 39 节 加载和激活本地 Skills

## 跟做路线

1. **开跑前**　用内置示例技能和普通会话。记下激活前的列表与当前技能。
2. **读源码时**　跟 `/skills` 命令到 `activate()`，再看活跃技能如何进入系统消息。
3. **学完后**　能解释新会话为什么清空激活状态，以及文件仍能在列表出现的原因。

## 本节讲解内容

- 在工作区添加 Markdown 技能，通过 `/skills` 列出、激活和停用。
- 从模型请求日志确认技能说明何时进入系统消息。

## 功能是怎么跑起来的

StepBot 在启动目录的 `skills/<名称>/SKILL.md` 寻找技能。列表命令只列出可定位的文件，`use` 才读取并校验正文。激活会保存一份内存快照。之后每轮问答把它加到系统消息里，工具调用仍遵守配置和审批。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [commands.py](../../../stepbot/skills/commands.py) | 识别和分派 `/skills`。 |
| [local.py](../../../stepbot/skills/local.py) | `names()` 发现技能，`activate()` 保存激活状态。 |
| [prompts.py](../../../stepbot/conversation/prompts.py) | `build_system_message()` 加入激活技能的说明。 |
| [示例 SKILL.md](../../../skills/three-point-summary/SKILL.md) | 要求模型把摘要写成三行。 |

## 核心代码逐段讲解

```python
with self._skill_file(name).open("rb") as source:
    data = source.read(MAX_SKILL_BYTES + 1)
instructions = decode_skill(data).strip()
```

先按字节读取，额外多读一个字节可判断有没有超过 16 KiB。解码和校验成功后才创建 `Skill` 对象，所以读取失败时当前技能仍然有效。

## Python 语法专题

- `@dataclass(frozen=True)` 自动生成初始化方法等，并限制给字段重新赋值，可类比 Java 的 record。
- `Skill | None` 表示该字段可能装着技能，也可能为空。新会话开始时把它清为 `None`。
- `open("rb")` 读出 `bytes`，随后用 `decode("utf-8-sig")` 转成 `str`，可对照 Java 里用字符集把字节转成字符串。

## 最小可运行示例

从项目根目录运行 `uv run python main.py`。在 `你：` 后逐行输入：

```text
/skills list
/skills use three-point-summary
请总结：团队在 6 月 12 日完成首轮测试，发现 2 个问题。下一步做回归测试。
/skills list
/skills off
```

列表应先显示当前技能为「无」，激活后显示 `three-point-summary`。摘要预期分成「主题」「要点」「下一步」三行。可以在 `.stepbot-logs/model-requests.jsonl` 的模型系统消息里核对实际发送的技能说明。

## StepBot 动手练习与参考答案

激活后输入 `/new`，再输入 `/skills list`。当前技能应回到「无」，可用列表仍含示例。对话内存保存的是激活状态，技能文件一直在工作区中。

[上一课](../phase-4/38-city-weather.md) · [返回学习目录](../README.md) · [下一课](../phase-5/40-install-published-skills.md) · 功能提交 `e5c25de`
