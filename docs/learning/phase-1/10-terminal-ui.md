# 第 10 节 使用 Textual 构建终端界面

理解终端界面的事件处理与模型请求怎样分工，以及两个入口如何复用同一个会话对象。

## 跟做路线

1. **开跑前**　先跑通普通终端和第 06 节流式输出。实际界面练习需要模型和 MySQL。
2. **读源码时**　从 `action_send()` 跟到 `_ask_model()`，区分输入控件、工作线程和界面更新。
3. **学完后**　能指出请求由哪里发出、回复片段在哪里显示，并验证历史可滚动。

## 本节讲解内容

- `compose()` 用 `yield` 声明界面部件，包括可滚动会话、编辑器和按钮。`@on` 把按钮事件绑定到处理方法。
- `@work(thread=True)` 让网络请求在后台线程运行。`call_from_thread()` 再把界面更新交给 UI 线程，可以对照 Swing 的事件分发线程理解。
- 界面层负责显示、快捷键和确认控件。`Conversation` 负责发送历史、保存完整问答和分配新会话。

## 功能是怎么跑起来的

`--tui` 启动 Textual 界面，`compose()` 创建历史、活动区、输入框和按钮。发送后，界面安排后台任务获取模型回复。后台收到新片段时，把更新操作交回界面线程。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | ChatApp.compose()、action_send() 和 _ask_model() | [tui.py](../../../stepbot/cli/tui.py) |
| 2 | Conversation.answer()，了解界面共用的核心逻辑 | [chat.py](../../../stepbot/conversation/chat.py) |
| 3 | main() 中的 --tui 分支 | [app.py](../../../stepbot/cli/app.py) |

## 核心代码逐段讲解

### 1. 按部件声明多行编辑器与按钮

当前源码 [tui.py](../../../stepbot/cli/tui.py)

```python
yield TextArea(id="composer", placeholder="回车换行，/history 查看历史，/trim N 裁剪上下文")
with Horizontal(id="file-controls"):
    yield Button("确认操作", id="approve-file", variant="warning")
    yield Button("拒绝操作", id="reject-file")
with Horizontal(id="controls"):
    yield Button("发送 Ctrl+S", id="send", variant="primary")
    yield Button("停止 Esc", id="stop", disabled=True)
    yield Button("新会话", id="new")
    yield Button("退出 Ctrl+Q", id="quit")
```

`compose()` 通过 `yield` 依次把部件交给 Textual。`with Horizontal(...)` 声明同一行里的控件组，标题和 ID 对应可见操作以及代码查找。

### 2. 在后台接收回复并回到界面线程

当前源码 [tui.py](../../../stepbot/cli/tui.py)

```python
@work(thread=True)
def _ask_model(self, message: str, response: Static, turn: TurnControl) -> None:
    """在工作线程接收回复，通过界面线程更新显示。"""
    parts: list[str] = []

    def show_chunk(part: str) -> None:
        parts.append(part)
        # 网络请求在后台执行，控件更新交回界面线程。
        self.call_from_thread(self._show_chunk, turn, response, "StepBot：" + "".join(parts))
```

`@work(thread=True)` 把耗时工作交给线程。每收到一段文字，后台线程通过 `call_from_thread()` 让界面更新文本。

## Python 语法专题

### 装饰器绑定行为

装饰器可拿到被修饰的函数并返回包装后的函数。可以用 Java 框架注解作使用方式的类比，区别在于 Python 的 `@work(...)` 表达式本身就在函数定义时参与包装。

### 异步事件方法与后台线程

`async def action_send()` 可以等待控件挂载完成。耗时网络调用走线程工作函数，类似在 Swing 中用后台线程做 I/O，再回事件分发线程修改控件。

## 最小可运行示例

在项目根目录的 PowerShell 中执行下方命令。启动真实会话前，确认模型和 MySQL 配置已可用。

```powershell
uv run python main.py --tui
```

界面打开后，Enter 换行，Ctrl+S 发送，Ctrl+Q 退出。

## StepBot 动手练习与参考答案

输入两行新消息，发送后滚动查看历史。再从 `action_send()` 跟到 `_ask_model()`，找出哪个线程发请求、哪个线程更新控件。

**参考答案**

- 在 TUI 中按 Enter 会换行。Ctrl+S 将输入框里的整段内容作为一条消息提交。
- 后台线程可以等待模型返回，界面线程继续处理键盘、绘制和滚动。会话保存由 `Conversation.answer()` 统一完成。

[上一课](../phase-1/09-model-profiles.md) · [返回学习目录](../README.md) · [下一课](../phase-1/11-cancel-turn.md) · 功能提交 `26ebe1e`
