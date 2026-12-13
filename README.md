# RAGLens v0.3 · 可嵌入的 Python 检索诊断框架

把 RAGLens 装进已有 Python 项目，直接检查检索结果、记录调用轨迹、注册业务规则。默认只在进程内存中运行，核心仅需 Python 3.10+ 标准库。网页、HTTP 上报、文件导出和框架适配均可选。

## 安装

安装 Python 3.10+ 和 Git 后，在你的应用环境中直接从 GitHub 安装。

```bash
python -m pip install "git+https://github.com/wricke/RAGLens.git@main"
```

没有 Git 时，可下载 [源码 ZIP](https://github.com/wricke/RAGLens/archive/refs/heads/main.zip)，解压后进入项目目录执行 `python -m pip install .`。边开发边调试时使用 `python -m pip install -e .`。本版未发布到 PyPI。

## 一次调用，直接拿到结果

```python
from raglens import RAGLens

lens = RAGLens(k=3)
result = lens.check(
    query="退款多久到账？",
    retrieved=["refund", "refund", "delivery"],
    context=["refund"],
    citations=["delivery"],
)
print([issue["code"] for issue in result["issues"]])
# ['duplicate_retrieved', 'unknown_citation']
```

check 只分析本次输入，不保存或上报。要汇总多条请求，可用 record 或装饰器。接入时把样例列表替换为真实检索结果，阶段之间使用同一套片段 ID。

## 装饰已有函数，注册业务规则

```python
from raglens import RAGLens

lens = RAGLens(k=3)


@lens.rule("few_hits", title="候选不足", advice="检查初检过滤条件和相似度阈值。")
def few_hits(row):
    return len(set(row["retrieved"])) < 2


@lens.observe
def search(query):
    return [{"id": "faq-7"}, {"id": "faq-7"}]


hits = search("如何配置缓存？")
report = lens.diagnose()
print(report["summary"]["counts"])
# {'duplicate_retrieved': 1, 'custom.few_hits': 1}
```

原函数的返回值和业务异常保持不变。可调用 `lens.save_html("report.html", report=report)` 生成离线报告。完整示例见 [embedded.py](examples/embedded.py)。

| 接口 | 使用场景 |
|---|---|
| `lens.check(query, retrieved, ...)` | 返回单次诊断字典，含 issues 列表 |
| `lens.record(query, retrieved, ...)` | 保存并返回轨迹 ID。可选 id、source、latency_ms、error、relevant、reranked、context、citations、snippet |
| `@lens.observe`、`@lens.observe(query_arg="prompt")` | 自动记录同步或异步函数返回的检索列表或阶段字典 |
| `lens.traces` | 按采集顺序读取独立快照，修改快照不会影响内部数据 |
| `lens.diagnose()` | 汇总内置与本实例注册的规则。也可传入轨迹列表 |
| `lens.evaluate(baseline=...)` | 在带 relevant 标注的轨迹上计算检索指标，基线可选 |
| `lens.langchain()`、`lens.llamaindex()` | 创建绑定当前实例的框架回调，替换下文全局示例的 client 即可 |

每个实例有自己的规则和数据窗口，默认最多 200 条、8 MiB 序列化记录。满载后淘汰最早的数据。诊断与评测至少需要一条记录。对于完整问答函数，可在函数内调用 `raglens.stage(retrieved=docs, context=used)` 标明实际阶段。默认识别 query 和 question 参数名，其他名称请显式设置 query_arg。

规则仅在 check 或 diagnose 时执行。每个规则收到独立的轨迹副本，要求同步返回 bool。默认 kind 为 signal，可设为 fact。规则报错会在分析时抛出。自定义规则只在注册它的实例内运行，独立工作台只执行内置规则。

## 可选的后台上报

```python
from raglens import Collector, RAGLens

target = Collector(path="private/traces.jsonl")
with RAGLens(exporter=target.submit, queue_size=128) as lens:
    lens.record("如何配置缓存？", ["cache", "cache"])

print(lens.export_stats)
```

要发送到本机工作台，先启动服务，将 target 改为 `Collector("http://127.0.0.1:8790")`。自定义 exporter 应为有超时上限的同步函数。单个后台线程按顺序上报原始轨迹。queue_size 包含正在处理的记录，满载时仍写入内存窗口，跳过新记录的上报，dropped 加一。失败计入 failed，不自动重试。用 `flush(timeout=2)` 等待队列清空，或在退出应用时调用 `close()`。不要在 exporter 内等待自身队列。

## 可选的本地工作台

![无标注工作台](docs/health.png)

Windows 源码用户可双击根目录的 **启动 RAGLens.bat**。安装包之后，可在任意目录执行以下命令。

```powershell
python -m raglens serve --open
```

- [无标注诊断](http://127.0.0.1:8790/) 展示 12 条合成轨迹。点第一行查看重复 ID 和越界引用。点击「导入轨迹」替换示例。
- [实时追踪](http://127.0.0.1:8790/#live) 展示本机 API 收到的记录。点击「发送测试轨迹」核对接收、筛选和导出流程。这条测试会暂存在实时列表中。
- [标注评测](http://127.0.0.1:8790/labeled) 延续 v0.1 的证据追踪、Recall@K、MRR、基线对比和 CI 门槛。参见[标注模式文档](docs/labeled.md)。

服务仅监听本机。按 Ctrl+C 可停止当前终端启动的服务。端口冲突时可用 `--port 0` 自动分配空闲端口，使用网页「接入指南」里对应的地址。

## 兼容 v0.2 的全局接口

请在**你的应用使用的 Python 环境**里安装源码。进入克隆或解压后的 RAGLens 目录，运行以下命令。工作台可以在另一个终端运行。

```powershell
python -m pip install .
```

### 返回检索列表的函数

```python
import raglens

client = raglens.init()  # 默认目标 http://127.0.0.1:8790


@raglens.observe()
def search(query):
    return [{"id": "faq-1"}, {"id": "faq-1"}, {"id": "faq-2"}]


hits = search("如何修改缓存策略？")
```

打开「实时追踪」，该次查询会标记为初检重复。函数仍返回原来的列表。支持同步和异步方法，v0.3 默认只识别 query 或 question，避免采集不相关的字符串。其他参数名请用 `@raglens.observe(query_arg="prompt")` 指定。返回 generator 或流式回答时，请改为装饰上游返回候选列表的函数，采集器不会消耗流。

### 只返回最终答案的应用

```python
import raglens

raglens.init()


@raglens.observe()
def answer(query):
    hits = retriever.search(query)
    raglens.stage(retrieved=hits)
    ranked = reranker.rank(query, hits)
    used = ranked[:3]
    raglens.stage(reranked=ranked, context=used)
    return llm.answer(query, used)
```

上面是集成片段，请换成你的检索、重排和生成函数。也可直接返回包含 retrieved、reranked、context、citations 的字典，装饰器只取这些字段。若回答中有引用，在返回前用 `raglens.stage(citations=["faq-1"])` 记录已解析的 ID。完整可运行版本见 [examples/live.py](examples/live.py)。

### 框架检索回调

在已有项目中注册一次回调即可。核心包不会在导入时加载框架或修改全局框架方法。没有框架时，可在本项目目录使用 `python -m pip install ".[langchain]"` 或 `python -m pip install ".[llamaindex]"` 安装可选依赖。

**LangChain**（已有 retriever）

```python
import raglens

client = raglens.init()
handler = client.langchain()
docs = retriever.invoke("如何修改缓存策略？", config={"callbacks": [handler]})
```

**LlamaIndex**（已有 retriever）

```python
import raglens

client = raglens.init()
retriever.callback_manager.add_handler(client.llamaindex())
nodes = retriever.retrieve("如何修改缓存策略？")
```

回调对每次检索单独生成一条轨迹。重复注册或在同一调用上同时使用装饰器和框架回调，可能产生多条记录。回调仅采集检索阶段。需要同一条轨迹串联重排、上下文和引用时，使用装饰器加 stage。两个框架的可运行最小检索器见 [tests/test_integrations.py](tests/test_integrations.py)。

默认提取字符串或整数 ID、metadata.chunk_id、对象 id、node_id、id_、chunk_id。缺少 ID 时对 page_content 或 text 取 SHA-256 前 24 位，相同文本会得到相同的标识。建议通过 `raglens.init(key=lambda doc: str(doc.metadata["chunk_id"]))` 提供自己的稳定键。

### 采集去向与开销

- `raglens.init(path="private/traces.jsonl")` 只向本地文件追加，工作台未启动也可用。`raglens.Collector(sink=records.append)` 可在进程内收集并通过 `@raglens.observe(collector=client)` 指定实例。
- HTTP 默认超时 0.5 秒，可通过 timeout 调整。同步调用会等待提交，异步装饰器在线程中提交并等待完成。装饰器和框架回调在采集失败时记警告并保留业务返回值或原异常，不自动补发。需要明确错误时调用 `client.submit(row)`。
- 默认记录问题原文、阶段 ID、来源和耗时，出现异常时仅记录异常类型。不会自动采集回答或片段正文。请先脱敏再上报。耗时范围取决于采集位置，请勿混合比较检索器和完整管线的耗时。

## Java、Spring AI 与 REST

安装 JDK 17+ 后，在仓库根目录运行 `java examples/RagLensDemo.java`。示例只用 JDK HTTP 客户端。Spring AI 项目可在获取文档后用 Jackson 序列化业务对象，传稳定的片段 ID 列表。参考[本地 API 和 Spring 示例](docs/api.md)。

## 无标注诊断与 CI

一行 JSON 表示一条轨迹。文件内的 id 必须唯一，query 和 retrieved 必填。所有片段 ID 用字符串。只记录确实能观察到的阶段，省略表示未知，空列表表示该阶段没有结果。

```json
{"id":"q1","query":"如何修改缓存策略？","retrieved":["a","a","b"],"context":["a"],"citations":["b"]}
```

```powershell
python -m raglens diagnose raglens/unlabeled.jsonl -k 3 -o reports/check.html --json reports/check.json
python -m raglens diagnose private/traces.jsonl --fail-on fact
```

- **规则命中（fact）** 包括执行异常、空召回、重排清空、空上下文、三个阶段的重复 ID、不同 ID 的同文片段、引用越界。检查同文需要显式传 snippets，比较前会合并空白字符。
- **待复核信号（signal）** 包括重排前后 Top-K 无交集、最终首位未进入非空上下文。正常的多样性重排或权限过滤也可能触发信号。
- 未提供 relevant 时不会计算召回率或判断幻觉。无标注视图即使收到 relevant 也只检查结构。需要语义质量评估时进入标注评测。P95 只取提供耗时的轨迹，采用向上取整的最近秩。
- 命令默认返回 0。设置 `--fail-on fact` 或 `--fail-on signal` 后命中对应类别返回 1，可重复传入。参数或数据无效返回 2。

## 开发验证

```powershell
python -m unittest discover -s tests
python -m pip install ".[langchain,llamaindex]" playwright ruff
python -m unittest discover -s tests
python -m tests.browser_smoke
```

框架未安装时跳过其专用测试。浏览器测试需要 Chrome。参见[贡献指南](CONTRIBUTING.md)。本地服务没有多用户隔离，不要转发到公网。导出的 JSONL、JSON、HTML 含已上报的数据，分享前请检查。

## 许可证

[MIT](LICENSE) © 2026 wricke
