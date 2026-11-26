# 第 14 节 同一轮中的连续工具调用

读懂模型请求、工具结果和下一次模型请求如何组成一个有上限的循环。

## 读懂源码

- 每次模型响应可以包含多项调用。当前版本按调用索引收集流式片段，再按顺序执行同批请求。
- 每个结果都带回原来的调用 ID。调用上限按实际执行次数计算，每轮最多五次。达到上限后请求模型给出最终回复。
- 工具请求与结果在本轮内继续传给模型。完成时持久化一对用户与助手消息，中间工具记录仍属于本轮运行过程。

[chat.py](../../../stepbot/chat.py) · [model.py](../../../stepbot/model.py) · [tools.py](../../../stepbot/tools.py)

## 最小练习

```python
results = {"call-1": 6, "call-2": 18}
messages = [
    {"role": "tool", "tool_call_id": call_id, "content": str(value)}
    for call_id, value in results.items()
]
assert [message["tool_call_id"] for message in messages] == ["call-1", "call-2"]
```

列表推导式按迭代顺序生成结果消息，ID 保留了调用与结果的对应关系。

## 在 StepBot 中验证

启用计算器，要求「分三次调用计算器，先算 7×8，给结果加 4，再除以 3」。对照终端活动确认是否实际执行三次，预期结果是 20。

[返回学习目录](../README.md) · 功能提交 `6185158`
