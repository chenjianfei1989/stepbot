# 第 40 节 预览并安装已发布的 Skills

## 跟做路线

1. **开跑前**　先做第 39 节。先跑本节离线测试，真实安装练习使用空闲的测试技能名。
2. **读源码时**　在预览、取消、确认三个时点观察技能列表和目标目录。
3. **学完后**　能指出预览产生了什么状态，并核对取消后没有新增技能。

## 本节讲解内容

- 从公开 HTTPS 原文链接获取单个 Markdown 技能。
- 区分预览、确认保存和激活三个操作。

## 功能是怎么跑起来的

`/skills install 名称 链接` 下载并校验 UTF-8 Markdown，显示最终来源、目标文件和完整正文，同时在内存保存下载的字节。`/skills confirm` 把那一版文件写进新的技能目录，再用 `/skills use` 激活。预览后可以取消，已有同名目录时会停止安装。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [install.py](../../../stepbot/skills/install.py) | `preview_install()` 生成包含正文和来源的预览。 |
| [web_reader.py](../../../stepbot/tools/web_reader.py) | `fetch_public_document()` 负责公开 HTTPS 请求和字节限制。 |
| [local.py](../../../stepbot/skills/local.py) | `SkillPreview` 保存原始字节，`install()` 写入新技能目录。 |
| [test_skills.py](../../../tests/test_skills.py) | 覆盖预览、取消、同名检查和安装后调用。 |

## 核心代码逐段讲解

```python
instructions = decode_skill(data)
skills.pending_install = SkillPreview(Skill(name, instructions), source, data)
```

`instructions` 用于显示和理解，`data` 用于保留原文件的字节。确认时直接使用这个对象，服务器即使在预览后修改文件，也不会影响这次保存的内容。

## Python 语法专题

- `source, _, _, data = ...` 是序列解包，按位置取最终链接和字节。这里重复使用 `_` 表示两个中间值都不需要。
- `pending_install` 是可空状态。取消或消费预览时设为 `None`，类似 Java 对象字段持有待确认的记录。
- `NamedTemporaryFile` 用 `with` 关闭文件句柄。写入完整内容后，安装器用硬链接把它发布为 `SKILL.md`，目标已存在时写入失败。

## 最小可运行示例

离线复现预览和确认流程，在 PowerShell 运行：

```powershell
uv run python -B -m unittest discover -s tests -p test_skills.py -k test_install -v
```

测试用固定下载响应检查确认前目录不存在、确认后字节一致、技能可以列出和激活。在线练习可以直接下载 orz-markdown 1.6.3 发布包中的技能原文。[发布包说明](https://app.unpkg.com/orz-markdown@1.6.3/files/README.md)

从项目根目录启动 `uv run python main.py`。在 `你：` 后先输入安装命令，看到来源和正文预览后，再逐条执行下面的命令。

```text
/skills install demo-skill https://unpkg.com/orz-markdown@1.6.3/orz-markdown-skills/SKILL.md
/skills confirm
/skills list
/skills use demo-skill
```

确认后会生成 `skills/demo-skill/SKILL.md`。列表应出现 `demo-skill`，最后一条应提示已激活。本例用来验证单个 Markdown 文件的安装和激活流程。发布包中的参考文件和资源需要另行准备。

## StepBot 动手练习与参考答案

用新名称 `demo-skill-cancel` 预览同一个链接，然后输入 `/skills cancel`，再输入 `/skills confirm`。终端应提示没有待确认的技能，列表里仍没有这个新名字。

[上一课](../phase-5/39-local-skills.md) · [返回学习目录](../README.md) · [下一课](../phase-5/41-prompt-packs.md) · 功能提交 `7ea506c`
