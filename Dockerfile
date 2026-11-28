FROM ghcr.io/astral-sh/uv:0.11.21 AS uv
FROM python:3.11-slim-bookworm

WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STEPBOT_DATA_DIR=/var/lib/stepbot \
    PATH=/app/.venv/bin:$PATH

COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --extra mcp --extra rabbitmq

COPY main.py agents.toml ./
COPY stepbot ./stepbot
COPY docs ./docs
COPY prompts ./prompts
COPY extensions ./extensions
COPY skills ./skills

# 默认用普通用户运行。配置和日志通过 Compose 挂载到宿主机目录。
RUN groupadd --gid 1000 stepbot \
    && useradd --uid 1000 --gid 1000 --create-home stepbot \
    && install -d -o stepbot -g stepbot /var/lib/stepbot \
    && chown stepbot:stepbot /app
USER stepbot

ENTRYPOINT ["/app/.venv/bin/python", "/app/main.py"]
