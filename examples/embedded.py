"""Run from any project with RAGLens 0.3 installed. No service required."""

from raglens import RAGLens

lens = RAGLens(k=3)


@lens.rule("few_hits", title="候选不足", advice="查看初检过滤条件和相似度阈值。")
def few_hits(row):
    return len(set(row["retrieved"])) < 2


@lens.observe
def search(query):
    # Substitute the result of a real vector search.
    return [{"id": "faq-7"}, {"id": "faq-7"}]


if __name__ == "__main__":
    result = search("如何配置缓存？")
    print("Original results:", result)
    report = lens.diagnose()
    print("Issues:", report["summary"]["counts"])
    print("Report:", lens.save_html("reports/embedded.html", report=report))
