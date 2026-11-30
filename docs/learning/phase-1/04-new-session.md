# 第 04 节 开启新会话

把终端命令和普通消息分开处理，理解新会话与旧会话的状态边界。

## 跟做路线

1. **开跑前**　先做第 03 节。真实对照使用测试会话，先记下旧会话 ID。
2. **读源码时**　输入 `/new`，从 `run_interactive()` 跟到 `start_new()`，记录创建前后的 ID 与历史长度。
3. **学完后**　新会话 ID 不同、历史为空，旧 ID 仍可交给 `--resume`。

## 本节讲解内容

- 普通终端先匹配 `/new`，完成后用 `continue` 进入下一次输入。该命令由 StepBot 在本地处理。
- `Conversation.start_new()` 先拿到新会话 ID，再清空内存历史和裁剪标记。创建失败时，旧会话仍能继续使用。
- `list.clear()` 会修改原列表。它通常比直接赋值 `history = []` 更容易让持有同一个列表引用的代码观察到变化。

## 功能是怎么跑起来的

输入 `/new` 时，程序将其识别为本地命令，先新建数据库会话，再清空当前对象中的历史。旧会话保留原有 ID。随后输入的第一条新问题只会带上新会话的上下文。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `run_interactive()` 中的 `/new` 分支 | [terminal.py](../../../stepbot/cli/terminal.py) |
| 2 | Conversation.start_new()，看内存与持久化的切换顺序 | [chat.py](../../../stepbot/conversation/chat.py) |
| 3 | SessionStore.create()，看新会话 ID 怎样生成 | [session.py](../../../stepbot/session.py) |

## 核心代码逐段讲解

### 1. 在输入循环本地分流

当前源码 [terminal.py](../../../stepbot/cli/terminal.py)

```python
if command == "/new":
    conversation.start_new()
    print(f"StepBot：已开启新会话，ID：{conversation.session_id}")
    continue
```

调用完成后执行 `continue`，循环直接等待下一条消息。正因为跳过了 `_show_reply()`，`/new` 自身没有进入模型请求。

### 2. 先建新会话，再清空内存

当前源码 [chat.py](../../../stepbot/conversation/chat.py)

```python
def start_new(self) -> None:
    """创建独立的会话，清空当前上下文。"""
    self.session_id = self._sessions.create()
    self.history.clear()
    self._context_start = 0
```

Python 先执行赋值号右边的 `create()`。若数据库出错，赋值尚未发生，当前 ID、历史和裁剪位置都保留原值。

## Python 语法专题

### `continue` 与 `break`

两者都作用于最内层循环。`continue` 开始下一次迭代，`break` 则结束循环。普通命令行的 `/new` 前者，`/exit` 后者。

### 引用与原地修改

`history.clear()` 作用在列表对象上，和 Java 的 `List.clear()` 类似。把属性重新赋值为 `[]` 会让属性指向另一个列表，原先保留列表引用的代码仍能看到旧值。

## 最小可运行示例

将下方独立示例保存为 `demo_04.py`。在项目根目录用 `uv run python demo_04.py` 运行。

```python
history = ["第一轮"]
view = history
history.clear()

assert view == []
assert view is history
```

现有引用看到的是同一个被清空的列表。

## StepBot 动手练习与参考答案

告诉 StepBot 一个名字，记下会话 ID，然后输入 `/new` 再追问。观察新 ID 和上下文变化。原 ID 仍应能通过 `--resume` 恢复。

**参考答案**

- `/new` 后会显示一个不同的会话 ID。追问旧名字时，新会话没有提供此前的问答。
- 旧记录仍可用原 ID 恢复，因为 `start_new()` 只创建一条新会话并清理当前内存中的历史。

[上一课](../phase-1/03-multi-turn.md) · [返回学习目录](../README.md) · [下一课](../phase-1/05-mysql-session.md) · 功能提交 `57a6ea8`
