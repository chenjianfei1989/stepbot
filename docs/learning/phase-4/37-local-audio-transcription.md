# 第 37 节 在本机把音频转成文字

## 本节讲解内容

- 从终端转写 WAV 或 MP3，并用识别文本发起一次问答。
- 用 Java 的 record、Stream 和资源管理对照理解转写代码。

## 功能是怎么跑起来的

`--transcribe` 将音频路径传给本地 Whisper。默认从 `.stepbot-models/whisper-tiny` 读取模型，在 CPU 上推理。转写结果写到标准输出，错误写到标准错误。纯转写模式无需模型 API 或 MySQL，后续发起问答时才会使用现有的对话配置。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [arguments.py](../../../stepbot/cli/arguments.py) | 将 `--transcribe` 和 `--audio-model` 的参数转成 `Path`。 |
| [app.py](../../../stepbot/cli/app.py) | 在初始化聊天依赖前进入转写分支。 |
| [audio.py](../../../stepbot/audio.py) | `transcribe_audio()` 加载模型并合并片段，`run_transcription()` 输出文字。 |
| [terminal.py](../../../stepbot/cli/terminal.py) | `read_once_question()` 用 UTF-8 读取管道文本。 |

## 核心代码逐段讲解

```python
with audio_path.open("rb") as audio:
    segments, _ = model.transcribe(audio, vad_filter=True)
    text = " ".join(part for segment in segments if (part := segment.text.strip()))
```

第一行以二进制方式打开文件。`vad_filter=True` 开启语音活动检测。遍历 `segments` 时，识别结果逐段产生，每一段去掉两端空白，空段跳过，最后用空格拼起来。循环放在 `with` 里面，音频资源在迭代期间仍然有效。

## Python 语法专题

- `segments, _ = ...` 把两个返回值解包。可以类比 Java 中先接收一个 record，再分别读两个字段。`_` 是普通变量，这里约定表示本段代码不使用的值。
- 生成器表达式 `part for ...` 惰性地产出值，类似 Java Stream 的中间操作。`join()` 消费这些值，可对照 `Collectors.joining(" ")`。
- `part := segment.text.strip()` 先给 `part` 赋值，同一个表达式再拿它判断是否为空。读不顺时可以改写成 `for` 循环、赋值和 `if part:`。

## 最小可运行示例

在项目根目录准备一段 `question.wav`，例如录一句「北京是中国的首都吗？」。首次使用运行下载命令，已经有模型时可直接执行第二行：

```powershell
uv run --extra audio hf download Systran/faster-whisper-tiny --local-dir .stepbot-models/whisper-tiny
uv run --extra audio python main.py --transcribe ".\question.wav"
```

终端应显示识别文字。标点和用词可能因录音而异。把检查过的文本粘贴到 StepBot 发起对话。也可以在 PowerShell 用下面的管道直接问，右侧会把识别文本交给已配置的对话模型：

```powershell
cmd /d /c 'uv run --extra audio python main.py --transcribe question.wav | uv run --extra audio python main.py --once -'
```

## StepBot 动手练习与参考答案

把拼接表达式用普通循环改写，仍放在打开音频文件的 `with` 代码块内。参考写法如下，两种写法先后运行时要分别获取新的 `segments`，因为生成器遍历一次后就耗尽了。

```python
parts = []
for segment in segments:
    part = segment.text.strip()
    if part:
        parts.append(part)
text = " ".join(parts)
```

再用不存在的文件路径试一次，应看到错误并得到非零退出码。PowerShell 中可用 `$LASTEXITCODE` 查看。

[返回学习目录](../README.md) · 功能提交 `209d20a`
