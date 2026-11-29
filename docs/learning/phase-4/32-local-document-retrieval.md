# 第 32 节 检索本地文档并引用来源

## 本节讲解内容

- 学会导入、查询和删除文档索引。
- 理解文本切片、关键词排名，以及文件名和行号如何出现在回答里。

## 功能是怎么跑起来的

`/docs import` 读取启动目录内最多 64 KiB 的 UTF-8 文本，切分并记录片段的起止行号，再将快照写到当前工作区的 MySQL 索引。`/docs ask` 先检索相关片段，再把问题和最多 4 条命中一起发给模型。没有命中时，程序直接给提示。重新导入同一路径会替换快照，所以编辑源文件后要再导入一次。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [commands.py](../../../stepbot/knowledge/retrieval/commands.py) | 分派导入、列表与删除，校验文件路径和类型。 |
| [index.py](../../../stepbot/knowledge/retrieval/index.py) | 保存工作区快照，读取片段供检索。 |
| [text.py](../../../stepbot/knowledge/retrieval/text.py) | `split_document()` 保留行号，`rank_matches()` 计算相关度。 |
| [chat.py](../../../stepbot/conversation/chat.py) | `answer()` 处理检索问答。 |
| [prompts.py](../../../stepbot/conversation/prompts.py) | `document_prompt()` 组装问题与来源。 |

## 核心代码逐段讲解

```python
found = query_terms & _terms(normalized)
found.update(term for term in single_han if term in normalized)
if found:
    yield (len(found) + (len(query_terms) if normalized_query in normalized else 0), match)
```

英文按单词切分，连续中文按相邻两字切分，例如「更换电池」得到「更换」「换电」「电池」。匹配的不同词越多，得分越高。整个规范化问题出现在来源路径或正文里时会再加分。模型收到编号后的片段，StepBot 会在回复末尾附上本轮检索到的来源。

## Python 语法专题

- `query_terms & ...` 得到两个集合的交集，类似复制一个 Java `Set` 后调用 `retainAll()`。
- `yield` 让候选片段逐个交给排序逻辑，调用函数时可以先拿到一个惰性迭代器。
- `key=lambda item: item[0]` 取元组的第一个值作排名依据，类似 Java 的 `Comparator.comparing(...)`。

## 最小可运行示例

在项目根目录用 PowerShell 新建一份演示文件并启动：

```powershell
Set-Content -Encoding utf8 .\phase4-rag-demo.md '墨鱼灯的电池每 90 天更换一次。'
uv run python main.py
```

在 `你：` 后输入：

```text
/docs import phase4-rag-demo.md
/docs list
/docs ask 墨鱼灯多久换一次电池？
```

应看到导入的 ID、相应片段数，以及查询回复末尾指向 `phase4-rag-demo.md` 第 1 行的来源。回答应从片段中得出 90 天。

## StepBot 动手练习与参考答案

把文件里的 90 改成 60，比较重新导入前后的回答。索引用导入时的快照，所以重导后检索结果才会更新。最后用 `/docs delete ID` 删除测试索引，源文件仍可打开。完整测试可运行 `uv run python -B -m unittest discover -s tests -p test_retrieval.py`。

[返回学习目录](../README.md) · 功能提交 `92f2fe6`
