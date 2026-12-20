import json

INDICATOR_FIXTURES = {
    "C51": {"code": "C51", "name": "玉米到港量", "value": 2380, "unit": "吨",
            "change_pct": -12.0, "as_of": "2026-12-20", "source": "SYNTHETIC"},
}


def indicator_search(query: str) -> str:
    """按关键词检索可用指标（离线合成样例）。"""
    hits = [item for item in INDICATOR_FIXTURES.values()
            if query and (query in item["name"] or query.upper() in item["code"])]
    return json.dumps({"hits": hits, "source": "SYNTHETIC"}, ensure_ascii=False)


def indicator_query(code: str) -> str:
    """按指标编码查询合成指标值。"""
    item = INDICATOR_FIXTURES.get(code.upper())
    if item is None:
        return json.dumps({"error": "unknown_indicator", "code": code}, ensure_ascii=False)
    return json.dumps(item, ensure_ascii=False)
