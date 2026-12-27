# Q15 三库联测结果 · 组员 B

本轮已在正式版 `movies-v1` 上完成 Q15 三库联测。环境为 WSL2 Ubuntu 24.04，openGauss 6.0.1、Spark SQL 3.5.6（local[4]）、Neo4j 5.26.0；阶段为 `optimized`。每组预热 1 次、正式测量 5 次。

## 交付文件

| 文件 | 用途 |
|---|---|
| `environment.json` | 本轮版本、run_id、阶段、数据计数和引擎配置 |
| `raw.json` | Q15 一次预热和五次正式请求的原始记录 |
| `benchmarks.json` | 三库五次测量的汇总成绩 |
| `validation.json` | 对上述三份文件的逐项校验记录 |
| `Q15网页耗时截图.png` | 网页 Q15 三库本次耗时图与“三库结果一致”状态 |
| `查询结果前10条.png` | Q15 结果列表第 1–10 行 |
| `查询结果后10条.png` | Q15 结果列表第 11–20 行 |
| `movies-v1_Q15_opengauss.csv` | 网页导出的 openGauss Q15 结果（20 行，额外留档） |

## 本轮结果

- `run_id`：`team-v1-3d84dfe18f4f4d919da409bb60cb554e`
- `version`：`movies-v1`
- `phase`：`optimized`
- 开始时间：2026-12-27 19:44:13（Asia/Shanghai）
- 数据计数：15,578 部电影、21,918 个商品、1,291,792 条去重评论
- Q15 参数：`min_positive=1`、`limit=20`
- Q15 默认返回：20 行，三库结果一致
- 前三名：The Departed（3,423）、The Big Lebowski（3,190）、Eternal Sunshine of the Spotless Mind（3,097）

| 引擎 | 中位耗时（ms） | 平均耗时（ms） | 最小值（ms） | 最大值（ms） | 预热（ms） |
|---|---:|---:|---:|---:|---:|
| openGauss | 1259.799 | 1260.9758 | 1191.659 | 1327.839 | 2369.025 |
| Spark SQL | 3367.9288 | 3435.44532 | 2952.2669 | 4091.0156 | 5387.1208 |
| Neo4j | 8.508 | 9.5378 | 7.736 | 11.708 | 104.59 |

## 验收检查

- `raw.json` 共 6 次尝试：1 次 warmup + 5 次 measured，全部 `matched`、`consistent=true`。
- 每次尝试中 openGauss、Spark、Neo4j 均为 `ok`，各返回 20 行。
- 三库在所有尝试中的结果摘要相同；`raw.json` 中三库的 `result_sha256` 一致。
- `benchmarks.json` 有 3 条记录，`failures` 为空；每库 `runs=5`、`times_ms` 五个值。
- `environment.json` 与 `raw.json`、`benchmarks.json` 的 `run_id` 相同。
- `all_defaults_matched=false`、`custom/exchange.json` 为空，符合“只跑 Q15、不重跑 Q01–Q14”的预期。
- 没有覆盖原有 `results/team/v1/` 下的 Q01–Q14 历史结果。

## 网页截图核对

- `Q15网页耗时截图.png` 显示 Q15 正面评价电影页面、openGauss / Spark SQL / Neo4j 的本次耗时和“三库结果一致”状态。
- `查询结果前10条.png` 显示第 1–10 行，首位 The Departed（3,423）。
- `查询结果后10条.png` 显示第 11–20 行，末位 Inglourious Basterds（1,639）。
- 两张结果截图合计覆盖 20 行，与 `benchmarks.json` 中每库 `rows=20` 一致。
