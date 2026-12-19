---
name: inventory-demo
description: 评估供应中断时的库存覆盖天数、需求总量、缺口与应急措施。
---
按 INV-07 规则计算。必须调用 divide(库存,日耗) 算覆盖天数，multiply(日耗,中断天数) 算需求量。收到需求量后调用 subtract(需求量,库存)，差值与零取大为缺口。缺口大于零为高风险，否则为低风险。
仅输出 JSON 对象，不要代码围栏。字段 rule 为 INV-07，days、demand、gap 为数字，risk 为高或低，action 为一句中文处置建议。不得假设已落实补货。
