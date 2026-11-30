# 第 57 节 用 Docker 部署并恢复会话

这节把 StepBot 打包成 Linux 镜像，在容器里用原来的命令行对话。重建后，用相同的配置目录和 MySQL 找回原会话。

## 跟做路线

1. **开跑前**　先做第 05 节的会话恢复。配置练习只需 Python；容器验收另需 Docker、MySQL 和模型。
2. **读源码时**　分别标出镜像内代码、挂载目录配置和 MySQL 会话；用同一会话 ID 对照重建前后。
3. **学完后**　本地能验证配置跨进程读写，真实验收要看到重建后的容器通过原 ID 恢复已有问答。

## 本节讲解内容

- 区分镜像里的代码与运行依赖、宿主机挂载的配置与日志，以及 MySQL 的会话数据。
- 跟踪 `STEPBOT_DATA_DIR`、配置加载、终端 `--resume` 与 MySQL 查找。
- 读懂 `Path`、环境变量和 `NamedTemporaryFile`，并复现进程间保存配置的效果。

## 功能是怎么跑起来的

`Dockerfile` 先用 `uv.lock` 安装固定依赖，再复制代码和项目示例。镜像入口直接运行 `main.py`。Compose 给对话保留标准输入和 TTY，并把宿主机的 `.stepbot-container/` 挂载为容器内的 `/var/lib/stepbot`。镜像设置 `STEPBOT_DATA_DIR=/var/lib/stepbot`，程序从挂载目录读取 `.env`，也把核心日志和内置扩展日志写到那里。

| 内容 | 存放位置 | 重建后怎样找到 |
| --- | --- | --- |
| Python 代码、依赖和内置示例 | 镜像中的 `/app` | 由 Docker 构建时重新装入 |
| `.env` 和日志 | 宿主机 `.stepbot-container/` | Compose 挂载同一个目录 |
| 会话与问答历史 | 现有 MySQL 数据库 | `--resume` 把原会话 ID 交给 `SessionStore.load()` |

配置和会话需要分别保留。怀疑配置丢失时先查挂载目录，怀疑会话丢失时确认容器读到的 MySQL 地址、数据库名和会话 ID。

## 核心代码位置

| 阅读顺序 | 位置 | 关注点 |
| --- | --- | --- |
| 1 | [Dockerfile](../../../Dockerfile)、[.dockerignore](../../../.dockerignore) 和 [compose.yaml](../../../compose.yaml) | 镜像依赖、入口、构建文件范围和挂载映射 |
| 2 | [paths.py](../../../stepbot/paths.py)、[config.py](../../../stepbot/config.py) 的 `read_settings()` 和 `_save_settings()` | 选择数据目录，读取和保存 `.env` |
| 3 | [chat.py](../../../stepbot/conversation/chat.py) 的 `Conversation.__init__()` 和 [session.py](../../../stepbot/session.py) 的 `SessionStore.load()` | 用会话 ID 恢复问答 |
| 4 | [test_data_dir.py](../../../tests/test_data_dir.py) 与 [容器部署](../../container.md) | 验证进程共享外部目录，跟做实际镜像验收 |

## 核心代码逐段讲解

`paths.py` 在读取模块时确定数据目录。

```python
PROJECT_ROOT = Path(__file__).resolve().parent.parent
_configured = os.environ.get("STEPBOT_DATA_DIR", "").strip()
DATA_DIR = Path(_configured).expanduser().resolve() if _configured else PROJECT_ROOT
LOG_DIR = DATA_DIR / ".stepbot-logs"
```

容器把 `STEPBOT_DATA_DIR` 设在进程环境里，所以 Python 还没读 `.env` 就知道去哪里找配置。直接从本机运行时，可以沿用项目根目录作为默认数据位置。配置向导先把新内容写进同目录的临时文件，复查原配置后用 `replace()` 替换目标。Compose 挂载的是整个目录，临时文件与目标文件都在同一挂载内。

## Python 语法专题

- `Path(...) / ".env"` 是 `pathlib` 拼接路径的运算符，可以对照 Java 的 `path.resolve(".env")`。
- `__file__` 指当前模块文件。`Path(__file__).resolve()` 是从文件位置出发，`Path.cwd()` 则取进程启动后的当前工作目录。数据路径和工具工作区因此可以分别设置。
- `a if condition else b` 是 Python 条件表达式，类似 Java 的 `condition ? a : b`。`os.environ.get(...)` 类似获取环境变量并给缺项提供默认值。
- `NamedTemporaryFile(delete=False)` 使临时文件在关闭后仍可用于替换目标。代码用 `finally` 清理由向导创建的临时文件。

## 最小可运行示例

保存为项目根目录的 `demo_57.py`，运行 `uv run python demo_57.py`。这个示例用两个独立 Python 进程模拟重建前后共享配置目录，数据只写入临时目录，`STEPBOT_DEMO_LABEL` 只是练习字段。

```python
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as directory:
    data = Path(directory)
    env = os.environ | {"STEPBOT_DATA_DIR": str(data)}
    env.pop("STEPBOT_DEMO_LABEL", None)
    subprocess.run(
        [sys.executable, "-B", "-c",
         'from stepbot.config import _save_settings\n'
         '_save_settings(None, {"STEPBOT_DEMO_LABEL": "kept-after-restart"})'],
        env=env, check=True,
    )
    second = subprocess.run(
        [sys.executable, "-B", "-c",
         'from stepbot.config import read_settings\n'
         'print(read_settings({"STEPBOT_DEMO_LABEL": ""})["STEPBOT_DEMO_LABEL"])'],
        env=env, capture_output=True, text=True, check=True,
    )
    assert second.stdout.strip() == "kept-after-restart"
    assert (data / ".env").is_file()
    print(second.stdout.strip())
```

预期输出 `kept-after-restart`。这个练习验证 Python 的配置读写。真实 MySQL 会话恢复和 Docker 挂载由下面的演示来验收。

## StepBot 动手练习与参考答案

1. 在有 Docker 的环境中，按 [部署配置](../../container.md) 填好 `.stepbot-container/.env`。使用 Docker Desktop 访问宿主机 MySQL 时，检查容器配置的数据库主机地址和账户权限。
2. 运行 `docker compose build` 和 `docker compose run --rm stepbot`。记下会话 ID，输入「我的测试名字是青藤七号」，收到回复后输入 `/exit`。
3. 运行 `docker compose build --no-cache`，再用 `docker compose run --rm stepbot --resume $sessionId` 启动，其中 PowerShell 变量 `$sessionId` 是刚才的实际 ID。询问测试名字，预期可以得到「青藤七号」，宿主机上的配置文件和日志也仍可查看。

做完后，用这三个观察值分别核对是否通过。

| 验证对象 | 通过时看到什么 |
| --- | --- |
| 配置目录 | 两个 Python 进程解析同一个目录，第二个输出 `kept-after-restart` |
| 容器挂载 | 退出并重新运行容器后，宿主机挂载目录仍能看到配置和新写入的日志 |
| MySQL 会话 | 用容器重建前记下的会话 ID 恢复，使用原会话 ID 启动后，再问测试名字，回复能引用之前保存的「青藤七号」 |

Compose 配置、跨进程持久化与本地 MySQL 会话恢复已有验证。实际 Docker 镜像构建和容器重建仍待验收，进度见 [开发计划](../../../PLAN.md)。

[上一课](../phase-7/56-local-worker-lifecycle.md) · [返回学习目录](../README.md) · 功能提交 `31077f8`
