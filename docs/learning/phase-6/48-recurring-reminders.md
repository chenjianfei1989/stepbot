# 第 48 节 在 MySQL 保存重复提醒

把提醒做成每 5 秒一次，或者按 UTC cron 定时触发。退出后记录留在 MySQL，下次启动会继续处理。

## 跟做路线

1. **开跑前**　先做第 47 节。先用固定时间算周期，恢复练习需要 MySQL。
2. **读源码时**　对照周期规则计算出的 `next_at` 与数据库更新条件，重启后再检查同一编号。
3. **学完后**　能说明下一次触发时间怎样推进，以及重启后为何保留原计划编号。

## 本节讲解内容

- 比较固定间隔和五字段 cron，理解 `next_time()` 为什么保留原定节拍。
- 跟踪一次提醒从读取到期记录，到保存触发次数和下次时间的过程。
- 理解两个进程同时发现提醒已到期时，SQL 如何避免重复计数。

## 功能是怎么跑起来的

`/schedule every` 或 `/schedule cron` 创建一条 `stepbot_recurring_schedules` 记录。数据库保存工作区摘要、表达式、下次触发时间、累计次数和最近完成时间。调度线程周期性寻找当前工作区最早的一条未取消计划。到期时更新计数和下次时间，提醒正文仍用于展示查询结果。

用 `R` 前缀区分重复计划。`/schedule show R1` 显示下次时间和最近结果。固定间隔按原计划向后推算，cron 用五个字段确定下个日历时间。进程停运期间错过多次触发，重启后合并补记一次，再回到原节拍。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [commands.py](../../../stepbot/scheduling/commands.py) 的 `_manage_recurring()` | 识别 `R` 编号，解析引号里的 cron |
| 2 | [recurrence.py](../../../stepbot/scheduling/recurrence.py) 的 `next_time()` | 算出严格晚于当前时间的下一次触发 |
| 3 | [recurring.py](../../../stepbot/scheduling/recurring.py) 的 `RecurringScheduler._work()` | 按到期时间等待，调用存储层执行更新 |
| 4 | [store.py](../../../stepbot/scheduling/store.py) 的 `RecurringStore.record_run()` | 更新时核对原 `next_at` |

## 核心代码逐段讲解

固定间隔的关键是把 `previous` 当作原定的触发点。

```python
step = timedelta(seconds=int(expression))
if previous is None:
    return after + step
return previous + step * ((after - previous) // step + 1)
```

例如原定 12:00:05 执行，间隔 5 秒，恢复时已到 12:00:17。相差 12 秒，除以 5 向下取整得 2，再加 1 得 3。下次为 12:00:20。如果直接从恢复时刻再加 5 秒，会变成 12:00:22。

两个进程可能同时读到相同的 `next_at`。更新 SQL 的 `WHERE` 也带上这个值。先更新成功的进程推进时间，后一个进程更新时原值已经变了，`rowcount` 为 0。数据库中的计划时间统一用 UTC，展示时可以转换为本机时区。

## Python 语法专题

- 参数里的 `*` 表示后面的 `previous` 必须写参数名。调用时写 `previous=due`，读者能分辨两个时间的用途。
- `datetime - datetime` 得到 `timedelta`，相当于 Java 的 `Duration.between()`。两个 `timedelta` 用 `//` 相除，得到向下取整的整数。
- 类型别名 `Literal["interval", "cron"]` 告诉类型检查器两个合法选项，类似一个很小的枚举约束。配置文本仍由程序实际验证。
- `.replace(tzinfo=…)` 是给时刻附上或移除时区标记，`astimezone()` 会按同一时刻换算。源码从数据库读出的无时区时间原本就约定为 UTC，所以还原时用 `replace`。

## 最小可运行示例

保存为项目根目录的 `demo_48.py`，运行 `uv run python demo_48.py`。用固定输入观察两种规则，无需等待。

```python
from datetime import datetime, timezone
from stepbot.scheduling.recurrence import next_time

due = datetime(2026, 1, 1, 12, 0, 5, tzinfo=timezone.utc)
now = datetime(2026, 1, 1, 12, 0, 17, tzinfo=timezone.utc)
print(next_time("interval", "5", now, previous=due).strftime("%H:%M:%S"))
print(next_time("cron", "* * * * *", now).strftime("%H:%M:%S"))
```

预期依次输出 `12:00:20` 和 `12:01:00`。

## StepBot 动手练习与参考答案

1. 在 StepBot 中输入 `/schedule every 5 重复提醒练习` 和 `/schedule cron "* * * * *" 整分钟练习`，记下两个 `R` 编号。
2. 退出约 15 秒后，从原工作目录重新启动，用 `/schedule show R1` 查看实际编号对应的计划。在恢复时应能看到原计划，错过的触发不会逐条补跑。需要确定性观测可运行 `uv run python -m unittest discover -s tests -p test_recurring_schedule.py`。
3. 五字段 `0 1 * * 1-5` 表示工作日 UTC 01:00，对应北京时间 09:00。观察完，可用 `/schedule cancel R1` 和实际的第二个编号停止测试计划。

[上一课](../phase-6/47-one-time-reminders.md) · [返回学习目录](../README.md) · [下一课](../phase-6/49-background-task-queue.md) · 功能提交 `bc5dfe7`
