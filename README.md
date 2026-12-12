# RAGLens v0.2 · 本地 RAG 诊断

先看一条检索记录，回答三个具体问题。有没有返回候选？同一个片段是否占了多个名额？回答引用的 ID 是否真的进入了上下文？

v0.2 支持**无标注诊断、实时追踪、Python 装饰器、LangChain 和 LlamaIndex 检索回调、REST 接入**。核心只需 Python 3.10+ 标准库，无需 GPU、模型密钥或数据库。

![无标注工作台](docs/health.png)

## 两分钟上手

从 GitHub 下载并解压源码后，Windows 用户可双击根目录的 **启动 RAGLens.bat**。使用 Git 时，在终端运行以下命令。

```powershell
git clone https://github.com/wricke/RAGLens.git
cd RAGLens
python -m raglens serve --open
```

- [无标注诊断](http://127.0.0.1:8790/) 展示 12 条合成轨迹。点第一行查看重复 ID 和越界引用。点击「导入轨迹」替换示例。
- [实时追踪](http://127.0.0.1:8790/#live) 展示本机 API 收到的记录。点击「发送测试轨迹」核对接收、筛选和导出流程。这条测试会暂存在实时列表中。
- [标注评测](http://127.0.0.1:8790/labeled) 延续 v0.1 的证据追踪、Recall@K、MRR、基线对比和 CI 门槛。参见[标注模式文档](docs/labeled.md)。

服务仅监听本机。按 Ctrl+C 可停止当前终端启动的服务。端口冲突时可用 `--port 0` 自动分配空闲端口，使用网页「接入指南」里对应的地址。

## 接入 Python 项目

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

打开「实时追踪」，该次查询会标记为初检重复。函数仍返回原来的列表。支持同步和异步方法，默认读取名为 query 的参数，否则取首个字符串参数。若有多个字符串请用 `@raglens.observe(query_arg="question")` 指定。返回 generator 或流式回答时，请改为装饰上游返回候选列表的函数，采集器不会消耗流。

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
