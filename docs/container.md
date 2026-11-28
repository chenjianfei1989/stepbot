# 第 57 节 容器化自托管

StepBot 在 Linux 容器里继续通过终端交互。对话历史保存在你已有的 MySQL 中，配置、运行日志、模型请求日志和内置扩展日志保存在宿主机的 `.stepbot-container/`。镜像重建后，新的容器继续使用这两个存储位置。

## 准备配置

确保 Docker 可以运行 Linux 容器，现有 MySQL 也允许容器连接。Windows 上使用 Docker Desktop 时，容器可以通过 `host.docker.internal` 访问宿主机。如果 MySQL 只允许本机账户接入，需先确认容器使用的地址和数据库账户有对应权限。[Docker Desktop 网络说明](https://docs.docker.com/desktop/features/networking/)

在项目根目录的 PowerShell 执行：

```powershell
New-Item -ItemType Directory -Force .stepbot-container
if (-not (Test-Path .stepbot-container/.env)) {
    Copy-Item .env.example .stepbot-container/.env
}
```

编辑 `.stepbot-container/.env`，填入模型地址、模型 ID、API Key 和现有 MySQL 配置。在 Windows Docker Desktop 上，把 `STEPBOT_DB_HOST` 设为 `host.docker.internal`。如果模型也在宿主机运行，模型地址中的宿主机部分使用同一个名字。Linux Docker Engine 用当前容器能访问的 MySQL 地址。Windows DPAPI 凭据由 Windows 用户解密，Linux 容器从挂载的 `.env` 读取密钥和密码。

容器默认使用 UID 和 GID 1000。若 Linux 上挂载目录的所有者使用其他 ID，可在启动 Compose 的终端设置 `STEPBOT_UID` 和 `STEPBOT_GID` 为目录所有者的数字 ID。

## 启动

```powershell
docker compose build
docker compose run --rm stepbot
```

在 `你：` 后输入消息即可对话，输入 `/exit` 会退出并移除本次容器。可以给镜像传入原有命令行参数。例如 `docker compose run --rm stepbot --worker` 启动常驻处理，`docker compose run --rm -T stepbot --diagnose` 查询运行记录。

镜像附带基础对话、MCP 和 RabbitMQ 依赖。浏览器及音频转写依赖可在原有本地 Python 环境运行。

## 验收重建和恢复

1. 启动容器并记下终端显示的会话 ID。输入「我的测试名字是青藤七号」，收到回复后输入 `/exit`。
2. 运行 `docker compose build --no-cache` 重建镜像。
3. 运行 `docker compose run --rm stepbot --resume <会话ID>`，把占位符换成刚才的 ID。询问「我的测试名字是什么」，预期模型从原会话中读到「青藤七号」。
4. 检查 `.stepbot-container/.env` 和 `.stepbot-container/.stepbot-logs/`。重建前的配置和日志仍在宿主机上。该目录已加入 Git 忽略列表。

镜像使用固定工作目录 `/app`，同一配置下的容器可以共享容器模式提交的后台任务。宿主机直接运行 StepBot 时使用自己的工作目录，后台任务和重复提醒也按那个目录分组。
