# 第 33 节 用关系图谱查找有向路径

## 跟做路线

1. **开跑前**　可先运行文末图谱测试。终端演示需要普通会话和 MySQL，用测试实体名称。
2. **读源码时**　顺着有向边画出队列中的候选，加入直达边后重新查找。
3. **学完后**　能说明为何路径缩成一条边，以及反向查询为什么可能无结果。

## 本节讲解内容

- 用 `/graph` 保存「实体、关系类型、实体」，查询入边、出边和最短有向路径。
- 用广度优先搜索理解为什么返回边数最少的路线。

## 功能是怎么跑起来的

`/graph` 在本地执行。终端命令模块解析实体和关系，存储模块按工作区组织 MySQL 中的有向边。查找路径时，搜索从起点出发，只沿出边扩展，直到到达目标或队列耗尽。

## 核心代码位置

| 阅读位置 | 负责的工作 |
| --- | --- |
| [graph_commands.py](../../../stepbot/knowledge/graph_commands.py) | `manage_graph()` 解析参数并显示关系。 |
| [graph.py](../../../stepbot/knowledge/graph.py) | `GraphStore` 保存关系，`find_shortest_path()` 执行广度优先搜索。 |
| [test_graph.py](../../../tests/test_graph.py) | 验证环、最短路径和工作区隔离。 |

## 核心代码逐段讲解

```python
pending = deque([source])
previous: dict[str, Edge | None] = {source: None}
# 以下位于逐个处理队列节点的循环中
for edge in outgoing.get(current, []):
    if edge.target not in previous:
        previous[edge.target] = edge
        pending.append(edge.target)
```

`previous` 同时记录访问状态和抵达实体的那条边。第一次到达目标时，沿这些边往回走，再反转顺序，即可得到从起点到终点的路径。已访问的实体不会重复入队，遇到环也能结束。

## Python 语法专题

- `deque.popleft()` 从左边取队首，`append()` 从右边入队，类似 Java 的 `ArrayDeque.pollFirst()` 和 `addLast()`。
- `Edge` 用 `NamedTuple` 定义，可用 `edge.source` 读字段，也可以解包成三个值。它类似一个不可变的 Java record。
- `Edge | None` 表示值可以是关系边或 `None`。`previous[source]` 为 `None`，回溯到它就到了起点。

## 最小可运行示例

在已配置 MySQL 的 StepBot 中逐行执行：

```text
/graph add "阶段四 项目" 使用 阶段四服务
/graph add 阶段四服务 连接 阶段四数据库
/graph neighbors 阶段四服务
/graph path "阶段四 项目" 阶段四数据库
/graph path 阶段四数据库 "阶段四 项目"
```

邻居查询应显示两条关系。正向能找到两条边的路径，反向没有路径。双引号把带空格的实体作为一个参数。

## StepBot 动手练习与参考答案

加一条直达边，再查询正向路径，结果应缩成一条边。

```text
/graph add "阶段四 项目" 直连 阶段四数据库
/graph path "阶段四 项目" 阶段四数据库
/graph delete "阶段四 项目" 直连 阶段四数据库
/graph delete 阶段四服务 连接 阶段四数据库
/graph delete "阶段四 项目" 使用 阶段四服务
```

[上一课](../phase-4/32-local-document-retrieval.md) · [返回学习目录](../README.md) · [下一课](../phase-4/34-read-public-web.md) · 功能提交 `83c43ac`
