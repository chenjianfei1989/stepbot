"""使用本地 Whisper 模型将音频文件转成文字。"""

import sys
from pathlib import Path


DEFAULT_MODEL_DIR = Path(".stepbot-models") / "whisper-tiny"
MODEL_FILES = ("config.json", "model.bin", "tokenizer.json")


class TranscriptionError(Exception):
    """可直接显示在终端的转写错误。"""


def transcribe_audio(audio_path: Path, model_dir: Path) -> str:
    """在 CPU 上转写本地音频，按顺序合并识别到的片段。"""
    if not audio_path.is_file():
        raise TranscriptionError(f"找不到本地音频文件：{audio_path}")
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        if error.name == "faster_whisper":
            raise TranscriptionError("请用 uv run --extra audio 启动，加载音频转写依赖。") from None
        raise TranscriptionError(f"无法加载音频转写组件：{error}") from None

    # 检查分词器和模型文件，确保推理时只加载本地资源。
    missing = [name for name in MODEL_FILES if not (model_dir / name).is_file()]
    if missing:
        raise TranscriptionError(
            f"转写模型目录 {model_dir} 缺少 {', '.join(missing)}。"
            "请先下载模型，或通过 --audio-model 指定已下载的模型目录。"
        )
    try:
        model = WhisperModel(str(model_dir.resolve()), device="cpu", compute_type="int8", local_files_only=True)
    except (OSError, RuntimeError, ValueError) as error:
        raise TranscriptionError(f"无法加载本地转写模型：{error}") from None
    try:
        with audio_path.open("rb") as audio:
            # segments 是生成器，遍历时才完成转写。
            segments, _ = model.transcribe(audio, vad_filter=True)
            text = " ".join(part for segment in segments if (part := segment.text.strip()))
    except (OSError, RuntimeError, ValueError) as error:
        raise TranscriptionError(f"无法转写此音频：{error}") from None
    if not text:
        raise TranscriptionError("未识别到可转写的语音。")
    return text


def run_transcription(audio_path: Path, model_dir: Path) -> int:
    """将转写文字写到标准输出，提示写到标准错误。"""
    # 管道中的 UTF-8 文字可直接交给 --once - 读取。
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if not sys.stderr.isatty():
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        text = transcribe_audio(audio_path, model_dir)
    except TranscriptionError as error:
        print(f"StepBot：{error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print(text)
    return 0
