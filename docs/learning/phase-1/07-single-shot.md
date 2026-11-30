# 第 07 节 单次问答与标准输入

把 StepBot 当作一个能放进命令管道的程序使用。

## 跟做路线

1. **开跑前**　先了解第 02 节的单轮请求。完整练习使用 PowerShell、模型和 MySQL。
2. **读源码时**　分别从命令参数和管道送入问题，在 `read_once_question()` 对照取得的字符串。
3. **学完后**　能指出两条输入路径汇合的位置、空输入行为与退出码。

## 本节讲解内容

- `argparse` 读取命令行参数。`--once` 传入普通文本，`--once -` 则用 `sys.stdin.read()` 读取直到输入结束。
- 单次模式会先拿到并保存完整回复，再把正文写到 stdout。错误和启用后的工具状态输出到 stderr，便于脚本从 stdout 取结果。
- 调用方可以通过退出码区分成功和失败。无效或空白输入返回非零退出码。

## 功能是怎么跑起来的

启动时 `argparse` 选择执行模式，`--once` 接受问题参数。参数为 `-` 时，从标准输入读取到 EOF。程序发出一轮请求，成功保存后打印回复并退出。在管道里，后续程序可以直接消费正文。

## 核心代码位置

| 阅读顺序 | 关注的位置 | 源码 |
| --- | --- | --- |
| 1 | `parse_args()` 选择模式，`read_once_question()` 读取问题，`run_once()` 输出回复 | [arguments.py](../../../stepbot/cli/arguments.py) · [terminal.py](../../../stepbot/cli/terminal.py) |
| 2 | Conversation.answer() 的共享会话逻辑 | [chat.py](../../../stepbot/conversation/chat.py) |

## 核心代码逐段讲解

### 1. 排除同时选择多个运行模式

当前源码 [arguments.py](../../../stepbot/cli/arguments.py)

```python
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--once", metavar="问题", help="回答一个问题后退出，使用 - 从标准输入读取")
mode.add_argument("--configure", action="store_true", help="在终端创建或更新项目的 .env")
mode.add_argument(
    "--credentials", choices=("list", "set-model", "set-db"),
    help="列出已保存的凭据名称，或录入模型密钥和 MySQL 密码",
)
mode.add_argument("--tui", action="store_true", help="打开支持多行编辑和历史浏览的终端界面")
args = parser.parse_args()
```

`--once`、`--configure`、`--credentials` 和 `--tui` 属于同一个组，最多只能选一种。`--resume` 等普通参数由解析器另行添加。

### 2. 从标准输入读取整段文本

当前源码 [terminal.py](../../../stepbot/cli/terminal.py)

```python
if question == "-":
    try:
        if not sys.stdin.isatty():
            sys.stdin.reconfigure(encoding="utf-8-sig")
        question = sys.stdin.read()
    except (OSError, UnicodeError):
        raise ConfigError("无法读取标准输入，请检查输入是否为 UTF-8。") from None
```

CLI 约定 `-` 是从标准输入读文本的标记。遇到重定向输入时选择 `utf-8-sig`，可以读取 UTF-8 文本并去掉开头可选的 BOM。读取失败时，`main()` 捕获 `ConfigError`，把诊断写入 stderr，并返回退出码 `2`。

## Python 语法专题

### `isatty()` 与流编码

`isatty()` 用来判断流是否连接到终端。写入管道或文件时，StepBot 显式指定 UTF-8，以便下游程序正确解码。可以对照 Java 中为 `InputStreamReader` 明确指定字符集的做法。

### 标准输出、错误输出和退出码

回复写到 stdout，诊断写到 stderr。它们类似 Java 的 `System.out` 和 `System.err`。`raise SystemExit(main())` 用 `main()` 的整数返回值作为进程退出码。

## 最小可运行示例

在项目根目录的 PowerShell 中执行下方命令。启动真实会话前，确认模型和 MySQL 配置已可用。

```powershell
uv run python main.py --once "用一句话解释生成器"
"用一句话解释字典" | uv run python main.py --once -
$LASTEXITCODE
```

每条命令独立输出一次回答并退出，成功时退出码为 0。

## StepBot 动手练习与参考答案

在 PowerShell 7 把第二条改成两行文本的管道输入，确认模型收到的是一个问题。再用空字符串试一次，观察非零退出码。

**参考答案**

- 通过管道传两行中文时，`sys.stdin.read()` 读到 EOF，模型会收到一个含两行内容的问题。
- 空白问题会在请求模型之前报错并返回状态码 2。可以检查 PowerShell 的 `$LASTEXITCODE`。

[上一课](../phase-1/06-streaming.md) · [返回学习目录](../README.md) · [下一课](../phase-1/08-config-wizard.md) · 功能提交 `5c5a1ae`
