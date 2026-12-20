---
name: corn-analysis-demo
description: 玉米到港量变化的合成样例分析流程（C51）。
---
1. 先调用 indicator_query 查询指标编码 C51，核对 unit、as_of、source。
2. 把来源标为 SYNTHETIC 的数值仅视为合成样例，不得写成实时行情。
3. 输出 JSON：{"summary": "...", "fields": {"topic_no": 1, "analyst_id": "data_1", "summary": "...", "indicator_value": 2380, "indicator_unit": "吨", "source": "SYNTHETIC"}, "evidence": ["C51=2380 吨 SYNTHETIC"]}。
