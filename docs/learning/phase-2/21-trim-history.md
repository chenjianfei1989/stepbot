# 第 21 节 查看历史并裁剪模型上下文

分清持久化的完整历史与本次请求发送的上下文。

## 跟做路线

1. **开跑前**　先做第 03 和第 05 节，准备两轮已经保存的测试对话。
2. **读源码时**　在 `/trim 0` 前后比较 `_context_start` 和 `len(self.history)`，再恢复同一个 ID。
3. **学完后**　能说明裁剪影响本次运行发给模型的内容，并核对恢复后仍可读取已存轮次。

## 本节讲解内容

- `/history` 报告两组轮数。每轮对应历史列表中一条用户消息和一条助手消息，因此消息数除以 2 得到轮数。
- `/trim N` 更新切片起点，发送时使用 `self.history[self._context_start :]`。同一次运行里继续调大 N 不会把已经裁掉的消息重新加回。
- MySQL 轮次编号始终依据完整历史。用 `--resume` 重启会从 MySQL 加载全部历史，并从完整上下文开始。

## 功能是怎么跑起来的

`/history` 从当前会话对象计算已保存轮数和模型上下文轮数。`/trim N` 只改变从历史列表哪里开始取消息。后续请求使用这个后缀，新一轮仍按完整历史编号写进 MySQL。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | Conversation.history_command() 和 answer() | [chat.py](../../../stepbot/conversation/chat.py) |
| 2 | 普通命令行的历史命令分流 | [terminal.py](../../../stepbot/cli/terminal.py) |
| 3 | TUI 的 action_send() | [tui.py](../../../stepbot/cli/tui.py) |
| 4 | SessionStore.load() 的完整历史恢复 | [session.py](../../../stepbot/session.py) |

## 核心代码逐段讲解

### 1. 更新切片起点并计算轮数

当前源码 [chat.py](../../../stepbot/conversation/chat.py)

```python
def history_command(self, command: str) -> str | None:
    """查看或裁剪本次运行发给模型的历史上下文。"""
    words = command.split(maxsplit=1)
    if not words:
        return None
    if words[0] == "/history":
        if len(words) != 1:
            return "用法：/history"
    elif words[0] == "/trim":
        count = words[1] if len(words) == 2 else ""
        if not count.isascii() or not count.isdecimal():
            return "用法：/trim N，N 为要保留的最近轮数，0 表示清空上下文。"
        try:
            keep = int(count)
        except ValueError:
            return "保留轮数过大。"
        # 切片起点只能后移，本次运行中已经裁掉的历史不会重新加入上下文。
        self._context_start = max(self._context_start, len(self.history) - keep * 2)
    else:
        return None

    saved_turns = len(self.history) // 2
    context_turns = (len(self.history) - self._context_start) // 2
    return f"已保存 {saved_turns} 轮对话，当前模型上下文保留 {context_turns} 轮。"
```

`max()` 让起点只向后移。保留 0 轮时起点等于整个列表的长度。已保存轮数始终从完整历史条数计算。

### 2. 发给模型的消息从裁剪位置开始

当前源码 [chat.py](../../../stepbot/conversation/chat.py)

```python
# 请求只带裁剪后的历史，保存时仍用完整历史计算数据库轮次。
messages: list[ModelMessage] = [*self.history[self._context_start :], user_message]
```

构造请求时才做切片，并在末尾加上当前用户问题。这样展示历史、数据库编号和请求上下文可以各自满足需要。

## Python 语法专题

### 省略的切片边界

`history[start:]` 表示从 `start` 一直到末尾。与 Java `subList(start, size)` 的直觉类似，但 Python 列表切片构造了新列表，Java 的 `subList` 通常返回视图。

### 面向用户的轮数与底层索引

每轮两个元素，所以保留 `N` 轮要从列表末尾留 `N * 2` 个元素。`// 2` 是向下取整除法。项目中的历史总是成对保存，因此能用它计算完整轮数。

## 最小可运行示例

将下方独立示例保存为 `demo_21.py`。在项目根目录用 `uv run python demo_21.py` 运行。

```python
history = ["用户一", "助手一", "用户二", "助手二"]
keep_turns = 1
start = max(0, len(history) - keep_turns * 2)
assert history[start:] == ["用户二", "助手二"]
assert len(history) == 4
```

请求只拿到第二轮，保存历史仍包含四条消息。

## StepBot 动手练习与参考答案

在测试会话聊两轮后运行 `/history`，再执行 `/trim 0` 和 `/history`。退出并用 `--resume` 进入，比较裁剪前、裁剪后和恢复后的轮数。

**参考答案**

- 如果已经完成两轮，第一次 `/history` 应显示已保存两轮且上下文两轮。`/trim 0` 后已保存仍是两轮，上下文变成零。
- `--resume` 从数据库恢复时会重新建立上下文起点。MySQL 仍能完整加载裁剪前的两轮。

[上一课](../phase-2/20-patch-file.md) · [返回学习目录](../README.md) · [下一课](../phase-2/22-runtime-help.md) · 功能提交 `d58f406`
