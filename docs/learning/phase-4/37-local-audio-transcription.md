# 第 37 节 在本机把音频转成文字

## 跟做路线

1. **开跑前**　准备 Whisper 模型、音频依赖和本节样例音频，先阅读下载与运行命令。
2. **读源码时**　从命令行路径跟到 `transcribe_audio()`，观察音频文字片段如何拼成完整文本。
3. **学完后**　能指出识别输出从哪里进入标准输出，以及为什么再次遍历需要重新取得片段。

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

在 PowerShell 进入项目根目录。首次使用时运行下面的命令下载 Whisper Tiny 模型。模型已在本机时可跳过这一步。

```powershell
uv run --extra audio hf download Systran/faster-whisper-tiny --local-dir .stepbot-models/whisper-tiny
```

### 1. 转写之前演示的普通话样例

样例是用 Windows 的 `System.Speech` 和「Microsoft Huihui Desktop」语音在本机合成的，朗读内容是「北京是中国的首都吗？请告诉我答案。」。如果之前生成的临时文件还在，可以直接运行：

```powershell
uv run --extra audio python main.py --transcribe "$env:TEMP\stepbot-lesson-audio-6449010f.wav"
```

实测输出如下。标点和用词可能随模型版本有所变化。

```text
北京是中国的首都吗? 请告诉我答案
```

### 2. 临时文件找不到时重新生成

在 Windows PowerShell 中执行下面的代码。系统需要装有「Microsoft Huihui Desktop」中文语音。代码会在临时目录生成一份新的 WAV，再交给 StepBot 转写。

```powershell
Add-Type -AssemblyName System.Speech
$audioPath = Join-Path $env:TEMP ("stepbot-lesson-audio-" + [guid]::NewGuid().ToString("N") + ".wav")
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $voice.SelectVoice("Microsoft Huihui Desktop")
    $voice.SetOutputToWaveFile($audioPath)
    $voice.Speak("北京是中国的首都吗？请告诉我答案。")
} finally {
    $voice.Dispose()
}
uv run --extra audio python main.py --transcribe "$audioPath"
```

### 3. 用识别文字发起问答

把检查过的文字粘贴到 StepBot 的 `你：` 后即可发起对话。如果用的是项目目录下自己录制的 `question.wav`，也能用下面的命令把识别文本直接交给已配置的对话模型。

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

[上一课](../phase-4/36-browser-screenshot.md) · [返回学习目录](../README.md) · [下一课](../phase-4/38-city-weather.md) · 功能提交 `209d20a`
