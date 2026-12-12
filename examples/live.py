"""After pip install ., start raglens serve, then run python examples/live.py."""

import raglens

raglens.init()


@raglens.observe()
def answer(query):
    # In your app, take these lists from the retriever, reranker and final prompt.
    hits = [{"id": "policy"}, {"id": "returns"}, {"id": "returns"}]
    sorted_hits = [hits[1], hits[0]]
    raglens.stage(
        retrieved=hits, reranked=sorted_hits, context=sorted_hits[:1], citations=["policy"]
    )
    return "这段业务返回文本不会自动写入轨迹。"


if __name__ == "__main__":
    print(answer("如何申请退货？"))
