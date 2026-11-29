# StepBot 第七阶段开发文档

第七阶段为 StepBot 增加运行诊断、本地常驻进程和容器部署。先用日志定位一次操作，再观察后台服务如何收尾，最后从 Docker 容器复用原来的数据库与配置。本阶段对应学习目录第 55–57 节。

## 功能与入口

| 节次 | 功能 | 入口 |
| --- | --- | --- |
| 55 | 结构化运行日志 | `--diagnose` 查模型请求、工具调用与后台任务 |
| 56 | 常驻运行与正常退出 | `--worker` 持续处理 MySQL 中的重复提醒和后台问答 |
| 57 | 容器化自托管 | Compose 启动终端对话，重建后复用配置目录与 MySQL |

## 调用关系与存储

```text
main.py → cli.app.main()
  ├─ 普通对话 → 会话追踪 → 模型请求 / 工具调用
  ├─ --worker → 后台服务 → 重复提醒 / 后台任务
  │                         └─ 后台任务建立自己的追踪
  └─ --diagnose → 读取 runtime.jsonl → 标准输出 JSON Lines

Compose 容器
  ├─ /app              → 镜像里的代码和依赖
  ├─ /var/lib/stepbot   → 宿主机挂载的 .stepbot-container/
  │                       ├─ .env
  │                       └─ .stepbot-logs/
  └─ MySQL             → 会话、提醒计划和后台任务
```

## 55. 用日志定位一轮对话

完成一次计算器调用或后台问答后，在项目根目录运行下列命令。把 `T1` 换成实际任务编号。也可用会话 ID 查询，再用其中某个 `trace_id` 查这一轮包含的记录。

```powershell
uv run python main.py --diagnose
uv run python main.py --diagnose T1
```

`runtime.jsonl` 记录状态、耗时、工具名与关联 ID，诊断命令输出最近匹配的 30 条。`parent_id` 可以追溯子调用。请求正文存放在 `model-requests.jsonl`，已保存的对话回复可从 MySQL 会话历史查看。默认这两份日志和内置扩展日志都放在 `.stepbot-logs/`。设置 `STEPBOT_DATA_DIR` 时，程序会从该目录读取 `.env`，并使用它下面的日志目录。

## 56. 启动常驻进程并验证收尾

1. 先在普通对话中输入 `/schedule every 10 常驻模式演示`，记下 `R` 编号后退出。
2. 在同一工作目录运行 `uv run python main.py --worker`。稍后另开终端启动普通 StepBot，用 `/schedule show R1` 查看实际编号对应的触发次数。
3. 在常驻终端按 Ctrl+C。预期先停止领取新任务和重复调度，再等待已经开始的任务保存结果，最后关闭扩展服务。排队任务在下次启动后仍可继续。回到普通对话用 `/schedule cancel R1` 停止演示计划。

普通对话与常驻入口共用后台线程的退出流程。一次性提醒继续保存在创建它的进程。后台问答按工作目录和模型配置领取，跨进程练习时使用同一组配置。

## 57. Docker 部署与重建检查

按 [容器部署说明](container.md) 配置 `.stepbot-container/.env`，继续使用现有 MySQL。确认 Docker 能运行 Linux 容器，MySQL 和模型服务能从容器访问后，在项目目录运行：

```powershell
docker compose build
docker compose run --rm stepbot
```

完成一轮问答并记下会话 ID，退出后运行下列命令。预期可继续原来的对话，并从宿主机目录读到重建前的配置和日志。

```powershell
$sessionId = '替换为刚才的会话 ID'
docker compose build --no-cache
docker compose run --rm stepbot --resume $sessionId
```

## 源码阅读与验收

| 位置 | 关注点 |
| --- | --- |
| [runtime_log.py](../stepbot/logs/runtime_log.py)、[diagnostics.py](../stepbot/cli/diagnostics.py) | 追踪关联、固定字段和 CLI 查询 |
| [worker_mode.py](../stepbot/cli/worker_mode.py)、[background_jobs.py](../stepbot/cli/background_jobs.py) | 信号处理、停止调度和线程回收 |
| [paths.py](../stepbot/paths.py)、[config.py](../stepbot/config.py) | 配置和日志如何定位到挂载目录 |
| [Dockerfile](../Dockerfile)、[compose.yaml](../compose.yaml) | 镜像入口和宿主机目录映射 |

```powershell
uv run python -B -m unittest discover -s tests -p test_runtime_log.py
uv run python -B -m unittest discover -s tests -p test_worker_mode.py
uv run python -B -m unittest discover -s tests -p test_data_dir.py
```

第 55、56 节已完成验收。第 57 节已检查 Compose 配置和跨进程持久化，并用本地 MySQL 验证会话恢复。实际 Docker 镜像构建、容器启动及重建仍待验收。

[逐节讲义](learning/README.md) · [功能与配置帮助](help.md) · [开发计划](../PLAN.md)
