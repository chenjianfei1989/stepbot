# 第 54 节 将后台任务派发切换到 RabbitMQ

同一个 `/tasks submit` 可以走 MySQL 或 RabbitMQ 派发。切换后，已有任务仍用原来的 `T` 编号查询。

## 跟做路线

1. **开跑前**　先做第 49 节。验证票据只需 RabbitMQ 可选依赖；真实联调还需要 RabbitMQ 和 MySQL。
2. **读源码时**　从派发消息取出任务编号，再看数据库何时领取及保存结果。
3. **学完后**　能解释消息队列传的是什么，并区分模拟票据测试与真实代理联调的证据。

## 本节讲解内容

- 对照默认 MySQL 队列和 RabbitMQ 派发，看清可替换的是哪一层。
- 跟踪一条只包含任务编号与版本的消息，理解发布确认、消费确认和重复投递。
- 读懂可调用对象、延迟导入、字节和 JSON 字典。

## 功能是怎么跑起来的

默认模式下，工作线程直接查 MySQL 并领取任务。RabbitMQ 模式下，工作线程先判断数据库里是否有待派发记录，再尝试从 RabbitMQ 取消息。若队列没有消息，则把待派发记录的 `id` 与 `revision` 发布进去，再取出一条消息。拿到有效票据后才向 MySQL 申请租约。

问题、进度、取消记录和结果均存于 MySQL。采用 RabbitMQ 时也由同一套数据库条件判断是否可领，防止旧版本消息重复执行。RabbitMQ 暂时离线时，任务继续留在数据库排队，连接恢复后再派发。当前默认队列仍为 MySQL。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [dispatch.py](../../../stepbot/tasks/dispatch.py) 的 `load_task_dispatch()` | 按配置选择领取函数，按需加载 Pika |
| 2 | [worker.py](../../../stepbot/tasks/worker.py) 的 `TaskQueue.__init__()`、[store.py](../../../stepbot/tasks/store.py) 的 `pending()` 和 `claim()` | 工作线程持有领取函数，数据库处理隔离和原子领取 |
| 3 | [rabbitmq.py](../../../stepbot/tasks/rabbitmq.py) 的 `RabbitTaskDispatch.claim()` 和 `_decode_ticket()` | 持久消息、发布确认、消费确认和票据校验 |
| 4 | [test_rabbit_tasks.py](../../../tests/test_rabbit_tasks.py) | 模拟派发异常，提供真实 RabbitMQ 的可选集成测试 |

## 核心代码逐段讲解

工作线程持有一个可以调用的 `_claim_task`。注入的函数存在时，使用它；否则直接调用存储层的 `claim()`。

```python
self._claim_task = store.claim if claim_task is None else claim_task
# 工作线程调用时传入当前模型配置名。
claimed = self._claim_task(self._profile)
```

RabbitMQ 的发送过程使用 `durable=True` 声明队列、`delivery_mode=2` 标记持久消息，使用发布确认检查 RabbitMQ 是否接受消息。读取时用 `auto_ack=False`，对照票据办理数据库领取后再执行 `basic_ack()`。这个 ack 确认的是派发交接，模型输出会在后续单独保存。若数据库领取已经成功，但 ack 因断线失败，消息重投时旧版本会被数据库条件挡住。进程此后中断，则由第 51 节的租约过期规则负责恢复。

## Python 语法专题

- `store.claim` 保存绑定方法，调用时自动携带 `self`。写成 `store.claim(...)` 会立即执行。Java 里可以类比赋值 `store::claim` 与直接调用 `store.claim(...)`。
- `Callable[[str], ClaimedTask | None]` 描述「接收一个字符串，返回任务或 `None`」的函数形状，可以类比 `Function<String, Optional<ClaimedTask>>`。
- `from .rabbitmq import RabbitTaskDispatch` 写在分支内，所以默认 MySQL 模式不会加载可选的 Pika。
- `b'...'` 是字节字面量。消息里的 `true` 解码成 `True`，而 Python 的 `bool` 是 `int` 的子类。用 `type(identifier) is int` 可以拒绝把布尔值误当成任务编号。

## 最小可运行示例

保存为项目根目录的 `demo_54.py`，运行 `uv run --extra rabbitmq python demo_54.py`。这个示例只验证实际票据解析，不连接 RabbitMQ。

```python
from stepbot.tasks.rabbitmq import _decode_ticket

valid = _decode_ticket(b'{"id":31,"revision":4}')
assert valid is not None
print(valid.id, valid.revision)
assert _decode_ticket(b'{"id":true,"revision":4}') is None
assert _decode_ticket(b'{"id":31,"revision":-1}') is None
print("拒绝非法票据")
```

预期输出 `31 4` 和「拒绝非法票据」。可接着运行下方模拟测试，检查发布、读取和确认调用。

```powershell
uv run --extra rabbitmq python -m unittest discover -s tests -p test_rabbit_tasks.py
```

## StepBot 动手练习与参考答案

1. 先使用默认 MySQL 模式，提交 `/tasks submit 用一句话说明 Python 生成器的作用`。记下编号，查询得出回复后退出。
2. 若本机已经启动 RabbitMQ，在 `.env` 设置 `STEPBOT_TASK_BACKEND=rabbitmq`，并配置 `STEPBOT_RABBITMQ_URL`。用 `uv run --extra rabbitmq python main.py` 开启对话，提交同一个问题，查询新的任务编号。两个任务都应结束并有结果，真实模型的答案文字可能有差异。
3. 需要逐字比较时，按 [真实集成测试步骤](../../help.md#切换为-rabbitmq-派发) 设置测试地址。这个用例用模拟模型，并连接真实的 MySQL 和 RabbitMQ 验证相同的回复。没有测试地址时，该用例会跳过。

第 54 节代码已实现，模拟派发和本地 MySQL 路径已验证。真实 RabbitMQ 联调仍待完成，验收状态以 [开发计划](../../../PLAN.md) 为准。

[上一课](../phase-6/53-parallel-delegation.md) · [返回学习目录](../README.md) · [下一课](../phase-7/55-structured-runtime-logs.md) · 功能提交 `7b306c5`
