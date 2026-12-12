"""Run after installing the local project with pip install ."""

import json
from dataclasses import dataclass
from pathlib import Path

from raglens import analyze, render_html, trace


@dataclass
class Hit:
    id: int
    text: str


# Replace these lists with ordered hits from your retriever and reranker.
policy = Hit(41, "退款处理时间为 1 至 3 个工作日。")
returns = Hit(42, "签收后 7 天内可以申请退货。")
row = trace(
    id="refund-1",
    query="退款多久到账？",
    relevant=["41"],
    retrieved=[returns, policy],
    reranked=[policy, returns],
    context=[returns],
    citations=["41"],
    key=lambda hit: str(hit.id),
    snippet=lambda hit: hit.text,
)
out = Path("reports")
out.mkdir(exist_ok=True)
(out / "sample.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
report = analyze([row], k=1)
(out / "sample.html").write_text(render_html(report), encoding="utf-8")
print(report["cases"][0]["evidence"])
