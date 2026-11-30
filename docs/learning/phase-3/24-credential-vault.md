# 第 24 节 Windows 加密凭据库

追踪 API Key 和 MySQL 密码从终端录入、加密落盘到启动时被调用方读取的过程。

## 跟做路线

1. **开跑前**　需要 Windows。最小示例只使用临时目录和测试值。
2. **读源码时**　在凭据存取代码里跟踪「引用名 → 加密记录 → 运行时解密」三个边界。
3. **学完后**　能分清列表能看到的信息、磁盘保存的数据与运行时取得的值。

## 本节讲解内容

- `set-model`、`set-db` 和 `list` 的职责，以及默认模型与具名模型的凭据名称。
- 进程环境变量、加密凭据库和 `.env` 的读取优先级。
- Python 的 `getpass`、`bytes`、上下文管理器和 `ctypes` 在实现中的用途。

## 功能是怎么跑起来的

PowerShell 中运行凭据命令时，`main()` 在进入聊天模式前处理录入。程序收两次隐藏输入，再调用 Windows 的 DPAPI 加密。之后启动 StepBot 时，模型客户端取 API Key，MySQL 连接器取数据库密码。模型密钥用于 HTTP 认证头，聊天内容仍由对话消息和工具结果组成。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `_manage_credentials()` 隐藏输入、校验和分流 | [admin.py](../../../stepbot/cli/admin.py) |
| 2 | `read_settings()` 和 `model_config_names()` | [config.py](../../../stepbot/config.py) |
| 3 | `_protect()`、`save_credential()`、`list_credentials()` | [credentials.py](../../../stepbot/credentials.py) |
| 4 | 模型请求和 MySQL 连接如何使用凭据 | [model.py](../../../stepbot/model.py) · [session.py](../../../stepbot/session.py) |

## 核心代码逐段讲解

### 1. 查看读取顺序

```python
if name in os.environ:
    settings[name] = os.environ[name]
elif is_credential_name(name):
    try:
        credential = load_credential(name)
    except CredentialError as error:
        raise ConfigError(str(error)) from None
    if credential is not None:
        settings[name] = credential
```

这是 `read_settings()` 循环中的一段。只有当前进程缺少同名变量，才查询凭据库。`load_credential()` 找不到对应文件时返回 `None`。循环后，仍缺少的字段再从 `.env` 及默认值中补齐。判断 `name in os.environ` 看的是键是否存在，显式设置的空环境变量也会优先采用。凭据文件存在但无法解密时会报告错误。

### 2. 加密后再写临时文件

```python
encrypted = _protect(data, name)
```

`data` 是把录入的字符串编码成 UTF-8 后的字节。`_protect()` 通过 `ctypes` 把缓冲区交给 Windows DPAPI，并用凭据名称绑定密文。保存函数随后将密文写入同目录临时文件，再用 `Path.replace()` 替换目标文件。`list_credentials()` 从文件名提取名称即可，列出时无需解密。

## Python 语法专题

- `str | None` 表示返回值可能是字符串，也可能是 `None`。调用方用 `is not None` 判断是否找到了凭据，可以类比 Java 显式处理 `null`。
- `text.encode("utf-8")` 从文本得到 `bytes`，可以类比 Java 的 `text.getBytes(StandardCharsets.UTF_8)`。`decode()` 是反方向。
- `with NamedTemporaryFile(...) as temporary` 在离开语句块时关闭文件，类似 Java 的 try-with-resources。源码在关闭后替换目标文件，以兼容 Windows 上对打开文件的限制。
- `ctypes.Structure` 描述原生结构的字段布局。`ctypes.byref(blob)` 把结构的地址传给系统函数，作用类似从 Java 通过原生接口传递缓冲区。 `finally` 段负责清理缓冲区和释放 Windows 分配的内存。

## 最小可运行示例

将代码保存为 `demo_24.py`，在 Windows 项目根目录运行 `uv run python demo_24.py`。示例使用测试值，凭据保存在临时目录中。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from stepbot import credentials

name = "STEPBOT_API_KEY"
with TemporaryDirectory() as folder:
    vault = Path(folder) / "demo-vault"
    with patch.object(credentials, "VAULT_DIR", vault):
        credentials.save_credential(name, "demo-value")
        assert credentials.list_credentials() == [name]
        assert b"demo-value" not in (vault / f"{name}.dpapi").read_bytes()
        assert credentials.load_credential(name) == "demo-value"
print("临时凭据已完成加密保存和读取")
```

## StepBot 动手练习与参考答案

在 `你：` 后输入 `/exit`，回到 PowerShell 运行 `python main.py --credentials list`。如果准备好把自己的凭据保存到本机，可以用 `python main.py --credentials set-model`，等待专用提示后再录入两次。用 `--profile work` 加在命令末尾可单独设置名为 `work` 的模型配置。

**参考答案**

- 默认模型保存为 `STEPBOT_API_KEY`。工作模型示例保存为 `STEPBOT_PROFILE_WORK_API_KEY`。MySQL 密码使用 `--credentials set-db`。
- 列表只显示名称。启动时环境变量优先，其次查凭据库，仍缺少的字段才查 `.env`。API 地址和模型名继续通过普通配置提供。

[上一课](../phase-3/23-tool-permissions.md) · [返回学习目录](../README.md) · [下一课](../phase-3/25-process-execution.md) · 功能提交 `da3cb90`
