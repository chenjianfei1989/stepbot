# 第 10 节 使用 Textual 构建终端界面

理解终端界面的事件处理与模型请求怎样分工，以及两个入口如何复用同一个会话对象。

## 读懂源码

- `compose()` 用 `yield` 声明界面部件，包括可滚动会话、编辑器和按钮。`@on` 把按钮事件绑定到处理方法。
- `@work(thread=True)` 让网络请求在后台线程运行。`call_from_thread()` 再把界面更新交给 UI 线程，可以对照 Swing 的事件分发线程理解。
- 界面层负责显示、快捷键和确认控件。`Conversation` 负责发送历史、保存完整问答和分配新会话。

[tui.py](../../../stepbot/tui.py) · [chat.py](../../../stepbot/chat.py) · [main.py](../../../main.py)

## 最小练习

```powershell
uv run python main.py --tui
```

界面打开后，Enter 换行，Ctrl+S 发送，Ctrl+Q 退出。

## 在 StepBot 中验证

输入两行新消息，发送后滚动查看历史。再从 `action_send()` 跟到 `_ask_model()`，找出哪个线程发请求、哪个线程更新控件。

[返回学习目录](../README.md) · 功能提交 `26ebe1e`
