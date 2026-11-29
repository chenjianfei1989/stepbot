# StepBot 第六阶段开发文档

第六阶段增加定时提醒、持久化后台问答和多 Agent 委派。可以从同一个终端查任务进度，也能把两项独立任务交给专用 Agent。本阶段对应学习目录第 47–54 节。

## 调用关系

| 节次 | 入口 | 运行方式与存储 |
| --- | --- | --- |
| 47–48 | `/schedule` | 一次性提醒保存在当前进程内，固定间隔和 UTC cron 的重复计划保存在 MySQL |
| 49–51、54 | `/tasks` | 在后台独立生成答复，MySQL 保存问题、状态、进度和结果，队列可选 MySQL 或 RabbitMQ 派发 |
| 52–53 | `delegate_task`、`delegate_tasks` | 主模型在当前轮发起委派，由专用 Agent 执行，主模型收到结果后汇总 |

```text
/schedule
  ├─ Scheduler           → 一次性提醒，工作线程到点记录完成
  └─ RecurringScheduler  → 到期后更新 MySQL 中的次数和下次时间

/tasks submit → TaskStore 写入排队记录 → 工作线程领取
  └─ MySQL 直接领取 / RabbitMQ 交付任务票据
      └─ 建立 MySQL 租约 → 请求模型 → 保存回复
                           ↑
                     心跳线程定期续租

主模型 → 委派工具与用户审批 → Specialist.answer()
         单项直接执行，两项进入线程池
     ← 专用 Agent 返回结构化结果或失败原因
  → 主模型汇总并保存一轮问答
```

## 提醒与持久化后台问答

在普通对话的 `你：` 后按行输入。命令中的 `R1`、`T1` 都要换成实际返回的编号，`#1` 这类一次性提醒查询时只输入数字。

```text
/schedule add 5 检查测试报告
/schedule every 10 检查回归结果
/schedule list
/tasks submit 用三个可运行的例子介绍 Python 生成器
/tasks list
/tasks show T1
```

- 一次性提醒到点后，可用 `/schedule show 1` 查看完成时间。重复计划用 `/schedule show R1` 查看累计次数和下一次时间。
- `/tasks append T1 请用 Java Iterator 作对比` 会保留编号并重新排队，使用包含补充说明的正文从头生成。`/tasks cancel T1` 可取消排队或运行中的任务。
- 领取时设置 45 秒租约，运行中每 5 秒续租。测试进程被强制终止后，从同一工作目录和模型配置重启，租约过期的任务可以重新领取。旧版本的迟到结果无法覆盖当前任务。已完成记录仍可查。
- RabbitMQ 模式传递任务编号和版本，MySQL 继续负责租约和结果。临时掉线时，已有记录留在数据库等下一次派发。

## 专用 Agent 验收

在 `.env` 启用 `STEPBOT_TOOL_DELEGATION=ask`、`STEPBOT_TOOL_CALCULATOR=allow` 和 `STEPBOT_TOOL_DATETIME=allow`，然后重启。`agents.toml` 为 Agent 分别配置模型、提示词包和工具名单。

1. 问「请调用 `delegate_task`，让 math 核对 123.45 × 6」。确认委派后，应看到核对结果 `740.7`。
2. 问「请调用 `delegate_tasks`，让 math 核对上面的乘法，同时让 calendar 查询本地时间和时区」。确认两项子任务，观察各自的状态和结果。主模型会汇总。
3. 按 [第 53 节讲义](learning/phase-6/53-parallel-delegation.md) 临时给 calendar 配置一个未录入的模型名称，重启后重试。预期 calendar 报错，math 仍返回结果。

## 源码阅读顺序

| 位置 | 关注点 |
| --- | --- |
| [scheduler.py](../stepbot/scheduling/scheduler.py)、[recurring.py](../stepbot/scheduling/recurring.py) | 一次性提醒与重复计划怎样等待和触发 |
| [worker.py](../stepbot/tasks/worker.py)、[store.py](../stepbot/tasks/store.py) | 任务生命周期、版本、租约和进度 |
| [dispatch.py](../stepbot/tasks/dispatch.py)、[rabbitmq.py](../stepbot/tasks/rabbitmq.py) | 选择派发方式，发布和确认消息 |
| [delegation.py](../stepbot/agents/delegation.py)、[delegation_batch.py](../stepbot/agents/delegation_batch.py) | 独立的模型上下文、并行执行和失败收集 |

## 自动化验收与当前进度

```powershell
uv run python -B -m unittest discover -s tests -p 'test_*schedul*.py'
uv run python -B -m unittest discover -s tests -p test_task_queue.py
uv run python -B -m unittest discover -s tests -p test_delegation.py
uv run --extra rabbitmq python -B -m unittest discover -s tests -p test_rabbit_tasks.py
```

第 47–53 节已完成验收。第 54 节的模拟派发已验证，真实 RabbitMQ 验收需要设置 `STEPBOT_RABBITMQ_TEST_URL` 后运行集成测试。用法见 [第 54 节讲义](learning/phase-6/54-rabbitmq-dispatch.md)。练习结束后，可以用 `/schedule cancel R1` 取消持续运行的演示计划。

[逐节讲义](learning/README.md) · [功能与配置帮助](help.md) · [开发计划](../PLAN.md)
