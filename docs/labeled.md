# RAGLens · 标注评测

**沿着检索链路追踪每个标注片段，找出证据在哪一步消失。**

RAGLens 是一个本地 Python 诊断工具。输入一组标注问题和检索轨迹，就能比较初检、重排和送入模型的上下文。它可以分析已有日志，无需重新调用模型。仅依赖 Python 3.10+ 标准库。

![本地工作台](workbench.png)

## 先试一次

在 Windows 双击 **启动 RAGLens.bat**，浏览器会打开工作台，请点击「标注评测」。关闭终端或按 Ctrl+C 可停止服务。也可以在项目根目录运行以下命令。

```powershell
python -m raglens serve --open
```

默认地址为 http://127.0.0.1:8790/labeled 。如果端口已占用，加上 `--port 0` 自动选择端口。示例为 12 条合成查询，内容不代表真实产品政策。

1. 点击「重排移除」打开 Q-003。目标片段 dedup 在初检排名第 2，重排列表中完全消失。增加最终 K 无法找回被移除的片段。
2. 取消筛选，打开 Q-001。weights 在重排中排名第 4，实际上下文只有前三条，回答却引用了 weights。工具会同时标记上下文缺失与引用越界。检查调用方的拼接规则和引用映射才能确认根因。
3. 调整图表旁的 K。切换到 K=1，最终排序 Recall@1 为 66.7%。证据覆盖率仍为 75%，因为示例提供了实际的 context 列表，K 不会改写已记录的输入。
4. 选择「覆盖退步」筛选出 3 条退步记录。点击任意一条查看两版中标注片段的排名。
5. 在「导入数据」中下载两份样例，选取自己的当前记录和可选基线。工作台的请求体上限为 8 MiB。更大的文件可用 CLI，注意分析和 HTML 渲染均会占用内存。

## 数据格式

每个 UTF-8 JSONL 文件一行一条查询，ID 均使用非空字符串。先从最小记录开始。

```json
{"id":"Q1","query":"如何更新索引？","relevant":["doc-3"],"retrieved":["doc-2","doc-3"]}
```

完整记录如下。

```json
{"id":"Q1","query":"如何更新索引？","relevant":["doc-3"],"retrieved":["doc-2","doc-3"],"reranked":["doc-3","doc-2"],"context":["doc-2"],"citations":["doc-3"],"snippets":{"doc-3":"索引更新说明"}}
```

| 字段 | 要求 | 用法 |
| --- | --- | --- |
| id、query | 必填 | 数据集内唯一的问题 ID 与问题文本 |
| relevant | 必填 | 人工或已有测试集标注的正确片段 ID，至少 1 个，不重复 |
| retrieved | 必填 | 初检排名列表，可为空。混合检索时记录合并后的候选 |
| reranked | 可选 | 重排输出，必须来自初检。省略时沿用初检，空列表代表全部移除 |
| context | 可选 | 实际放入提示词的片段，必须来自上一阶段。省略时用最终排序前 K 条模拟，空列表表示实际没有放入片段 |
| citations | 可选 | 从回答提取的引用 ID，仅在提供 context 时支持 |
| snippets | 可选 | ID 到原文的映射，可在详情页查看标注片段原文 |

所有阶段都要使用同一种粒度的稳定 ID。父子文档扩展或额外补召回的流程需先映射 ID 或按阶段拆开分析。当前版本只支持单条线性链路。缺少相关性标注时，不能用模型自己的检索结果充当真值。

## CLI 与持续集成

```powershell
python -m raglens demo --json reports/demo.json
python -m raglens analyze raglens/demo.jsonl --baseline raglens/baseline.jsonl -k 3 -o reports/current.html --json reports/current.json
python -m raglens analyze raglens/demo.jsonl --baseline raglens/baseline.jsonl -k 3 --fail-under 0.7 --fail-on-regression
```

退出码 0 表示通过，1 表示覆盖率低于门槛或出现指定的回归，2 表示输入或命令错误。最后一条示例**预期返回 1**。尽管平均覆盖率达到 0.75，仍有 3 条查询退步。门槛不通过时仍会生成报告。

安装本地源码后可将 `python -m raglens` 简写成 `raglens`。当前为本地预览版，请使用本项目目录安装。

```powershell
python -m pip install .
python examples/capture.py
```

## Python 接入

```python
from pathlib import Path
from raglens import analyze, render_html, trace

hits = [{"id": 12}, {"id": 37}]
record = trace(
    id="QA-01",
    query="如何启用缓存？",
    relevant=["37"],
    retrieved=hits,
    reranked=hits[::-1],
    context=hits[:1],
    key=lambda hit: str(hit["id"]),
)
report = analyze([record], k=1)
print(report["cases"][0]["evidence"])
Path("check.html").write_text(render_html(report), encoding="utf-8")
```

`trace` 接受有序对象序列。可以传入向量库返回的命中对象并用 `key=lambda p: str(p.id)` 取 ID，也可以从文档元数据取出自己的 chunk_id。默认不采集正文。更多示例见 [examples/capture.py](../examples/capture.py)。

## 如何读指标

- **证据覆盖率**按每条查询的最终命中标注数除以标注总数，再对查询取平均。混合提供和未提供 context 的记录时，概览包含观测与模拟结果，报告底部会显示模拟数量。
- **Recall@K** 按查询平均。重复 ID 占用位置，但同一相关 ID 只记一次命中。曲线只使用给定的候选，调高 K 不会发起新检索。
- **MRR** 是最终排序完整列表中首个相关片段的倒数排名均值，未命中记 0。
- **流失分布**按标注片段计数，依次判断初检未召回、重排移除、实际上下文缺失或模拟 Top-K 截断。单个片段只归一个阶段。额外的排名下降、引用越界和重复告警可同时出现。
- **回归**按 ID 配对。要求查询集合、问题文本、相关标注集合和是否提供 context 一致。按每条查询对比覆盖率，覆盖减少即标记退步。引用检查只能发现 ID 未进入上下文，不能判断回答的语义正确性。

## 隐私与开发

工作台仅监听 127.0.0.1，导入数据在本机进程内处理。无数据库、遥测或外部模型请求。以下说明适用于标注评测，实时追踪使用单独的内存缓冲。HTML 和 JSON **含查询原文、ID 以及传入的片段内容**。请先脱敏，再分享报告。真实数据放在 private/，输出放在 reports/。不要将本地服务暴露到公网。

```powershell
python -m unittest discover -s tests
```

可选浏览器测试要求 Chrome 与 Playwright，执行 `python -m tests.browser_smoke`。参见 [贡献指南](../CONTRIBUTING.md)。
