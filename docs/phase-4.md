# StepBot 第四阶段开发文档

第四阶段为终端 Agent 加入长期记忆、文档检索、关系图谱、网络资料和多媒体。本阶段对应学习目录第 30–38 节。

## 功能与数据流

| 节次 | 功能 | 数据存放与使用方式 |
| --- | --- | --- |
| 30–31 | 保存与管理长期偏好 | `/remember` 写入 MySQL，`/memory` 查询和维护。普通问答会加入最近保存的偏好 |
| 32 | 本地文档检索 | `/docs import` 保存 UTF-8 文本的索引快照，`/docs ask` 取相关片段并附上文件和行号 |
| 33 | 关系图谱 | `/graph` 在 MySQL 中存有向关系，支持邻居和最短有向路径查询 |
| 34、38 | 公开网页与天气 | 注册为模型工具，分别提取网页正文和当前天气信息 |
| 35–36 | 浏览器测试页与截图 | `--browser` 启动独立 Playwright 会话，通过 `browser>` 命令操作测试页 |
| 37 | 本地音频转文字 | `--transcribe` 在本机运行 Whisper 模型，识别文字可作为普通单次问答的输入 |

## 调用关系

```text
普通终端或 TUI
  ├─ /remember、/memory、/graph、/docs import
  │   └─ 本地命令 → 对应的 MySQL 存储 → 终端结果
  ├─ /docs ask
  │   └─ DocumentIndex.search() → 组装命中片段 → 模型 → 回复附检索来源
  └─ 普通问题
      └─ 读取长期偏好 → 模型 → 可请求网页或天气工具 → 最终回复

main.py --browser       → Playwright 测试页 → 读状态或保存 PNG
main.py --transcribe    → 本地 Whisper 模型 → 标准输出文本
```

文档和图谱按启动工作区隔离。文档问答最多选取四个片段，中文按双字组合、英文按词匹配。模型根据片段回答，程序会在回复末尾列出实际检索来源。语音转写与浏览器测试模式可独立启动，普通对话和天气工具仍使用配置好的对话模型。

## 本地演示

先在工作区创建一份 `demo-rag.md`，写入「墨鱼灯的电池每 90 天更换」。启动 StepBot，在 `你：` 后按行输入。

```text
/remember 我喜欢带 Java 示例的简短回答
/memory search Java
/docs import demo-rag.md
/docs ask 墨鱼灯多久换一次电池？
/graph add 演示项目 使用 演示服务
/graph add 演示服务 连接 演示数据库
/graph path 演示项目 演示数据库
```

预期能查到偏好，文档回复带 `90 天` 和来源，图谱展示两条有向关系。记下演示记录的 ID，完成后可用 `/memory delete ID` 和 `/docs delete ID` 清理练习记录。删除文档索引后，源文件仍可在工作区读取。

查询公开资料时，在 `.env` 分别启用 `STEPBOT_TOOL_WEB` 或 `STEPBOT_TOOL_WEATHER` 后重启。天气可以直接问「查一下北京市现在的天气」，以终端展示的数据时间和来源为准。网页正文进入工具消息时会带来源信息。

## 浏览器和音频

Windows 可用已安装的 Edge 验证浏览器能力。音频命令需要事先下载本地模型，并把文件名替换成自己的 WAV 或 MP3。详细准备步骤见 [功能与配置帮助](help.md)。

```powershell
uv run --extra browser python main.py --browser msedge
uv run --extra audio python main.py --transcribe .\question.wav
```

在 `browser>` 下依次输入 `open`、`read`、`click`、`read`、`screenshot`、`exit`。预期点击数从 0 变成 1，截图命令会打印保存的 PNG 路径。语音转写完成后，终端会输出识别文本。

## 源码阅读与验收

| 位置 | 关注点 |
| --- | --- |
| [memory.py](../stepbot/knowledge/memory.py)、[prompts.py](../stepbot/conversation/prompts.py) | 偏好如何读写并进入系统消息 |
| [retrieval/index.py](../stepbot/knowledge/retrieval/index.py)、[retrieval/text.py](../stepbot/knowledge/retrieval/text.py) | 文档导入、切片与搜索排序 |
| [graph.py](../stepbot/knowledge/graph.py) | 有向路径的广度优先搜索 |
| [web_reader.py](../stepbot/tools/web_reader.py)、[weather.py](../stepbot/tools/weather.py) | 外部结果的来源、限制和错误处理 |
| [browser_demo.py](../stepbot/browser/browser_demo.py)、[audio.py](../stepbot/audio.py) | 两个独立启动模式的执行入口 |

可先运行不依赖实际模型服务的文档和图谱测试，再按上面的演示核对真实接口、浏览器与音频环境。

```powershell
uv run python -B -m unittest discover -s tests -p test_retrieval.py
uv run python -B -m unittest discover -s tests -p test_graph.py
```

[逐节讲义](learning/README.md) · [功能与配置帮助](help.md) · [开发计划](../PLAN.md)
