# 本机 HTTP 接入

基础地址为 http://127.0.0.1:8790 。请求须使用 Content-Type 为 application/json 的 UTF-8 JSON，单次请求体不超过 8 MiB。

| 方法及路径 | 作用 |
| --- | --- |
| GET /api/v1/health | 检查服务及版本 |
| POST /api/v1/traces | 接收单条对象或数组，成功返回 201、accepted 与 ids |
| GET /api/v1/traces | 最近记录与无标注报告，最新在前。传 ?after=上次的revision 可跳过未变化的内容 |
| POST /api/v1/diagnose | 传入 rows 数组或 jsonl 字符串以及可选正整数 k，返回诊断 JSON，不写入实时列表 |
| POST /api/v1/export | 输入同上，返回单文件离线 HTML |

## 数据契约

上报请求示例：

```json
{"query":"如何启用缓存？","retrieved":["a","a","b"],"reranked":["b","a"],"context":["b"],"citations":["a"],"latency_ms":81.4,"source":"spring-ai"}
```

- 实时上报可省略 id，由服务生成。其余模式必须提供唯一字符串 id。查询文本必须非空且无首尾空格。来源 source、非负耗时 latency_ms 和异常类型 error 可选。
- retrieved、reranked、context 为按顺序排列的字符串 ID 数组。每个后续阶段的 ID 必须来自前一已记录阶段。使用父文档扩展或二次召回时，请先映射到统一 ID 层级。citations 要求同时提供 context。
- 可选 snippets 为 ID 到文本的字典。默认 SDK 不传正文。请勿上报用户隐私、密钥或私有文件。
- 内存窗口按写入顺序最多保留 200 条，总计约 8 MiB 的序列化记录。超出后从最旧记录开始淘汰，重启清空。窗口内或批次内重复 ID、字段错误都会拒绝整个批次，返回 400。不要用同一个业务问题 ID 重复提交不同执行次数。
- 网页实时页每 2 秒刷新，使用 K=3。无状态诊断接口默认 K=5，可指定 k。工作台不支持跨域调用，请通过同机后端调用。

## Spring AI 集成片段

从已有检索方法调用以下 Java 方法。示例采用 Spring Web 的 RestClient 和 Spring AI Document。启动实时工作台后，传入检索得到的文档列表。将 getId 替换为与你的引用解析逻辑一致的稳定 ID。若同一次检索使用框架自动回调，应避免重复上报。

```java
private final RestClient lens = RestClient.create("http://127.0.0.1:8790");

void captureRetrieval(String query, List<Document> hits) {
    var ids = hits.stream().map(Document::getId).toList();
    lens.post().uri("/api/v1/traces")
        .contentType(MediaType.APPLICATION_JSON)
        .body(Map.of("query", query, "retrieved", ids, "source", "spring-ai"))
        .retrieve().toBodilessEntity();
}
```

这是同步集成片段。请按业务要求配置超时和异常处理。独立可运行的 [JDK 示例](../examples/RagLensDemo.java) 不需要引入 Spring。

## 无状态请求

```json
{"k":3,"rows":[{"id":"test-1","query":"缓存？","retrieved":["a","a"]}]}
```

返回的 cases 每项包含 issues。每个命中项给出 code、kind 和涉及的片段 ids。summary.counts 按触发规则的查询条数统计，summary.flagged 对查询去重。单条查询可触发多项规则。
