# ETL-data-management
ETL数据管理

## 电影数据仓库 · 组员 A

[工程与运行说明](member_a/README.md) · [B、C 交接说明](member_a/deliverables/交接说明.md) · [数据契约](member_a/docs/data_contract.md) · [接口约定](member_a/docs/api_contract.md)

组员 A 负责统一数据导出、openGauss 关系仓库和查询页面。正式版包含 15,578 部电影、21,918 个商品和 1,291,792 条去重评论。仓库保存源代码、版本清单、测试结果与报告。评论数据包和数据库通过组内渠道另行提供。

| 需要查看的内容 | 入口 |
|---|---|
| 数据导出与校验 | [脚本](member_a/tools/) · [样本清单](member_a/results/manifests/sample/manifest.csv) · [正式清单](member_a/results/manifests/v1/manifest.csv) |
| 关系库 | [ER 图与数据字典](member_a/docs/model.md) · [建表与查询](member_a/sql/) · [部署说明](member_a/env/README.md) |
| 查询与联调 | [页面使用说明](member_a/web/README.md) · [15 个查询定义](member_a/docs/query_catalog.json) · [FastAPI 适配器](member_a/app/fastapi_adapter.py) |
| Q15 正面评价电影 | [标签同步、查询与验收](docs/Q15情感标签接入与验收.md) · [独立实测记录](member_c/results/q15/) · 原三库基准仍覆盖 Q01–Q14 |
| 测试与报告 | [性能实验](member_a/docs/relational_report.md) · [治理与溯源](member_a/docs/governance.md) · [执行计划与实测记录](member_a/results/opengauss/v1/) |
| 组员 C 交付 | [Neo4j 图模型与优化](member_c/docs/graph_model.md) · [Neo4j 导入、Q01–Q15、质量校验和 FastAPI 接入](member_c/README.md) |
| 审核反馈 | [A1–A6 修复与复测记录](member_a/docs/review_fixes.md) · [同轮计时文件约定](member_a/exchange/README.md) |

### 使用样本预览

在仓库根目录把组内提供的 `movies-v1-sample.zip` 解压到 `member_a/release/`，确认能找到 `member_a/release/sample/manifest.json`。使用 Python 3.11 或更高版本执行以下命令。

```shell
cd member_a
python -B tools/release.py --verify release/sample
python -B app/load.py --engine sqlite --edition sample
python -B ../member_b/rebuild_labels.py sample
python -B app/sentiment.py --engine sqlite --edition sample
python -B app/serve.py --engine sqlite --edition sample --port 8781
```

打开 [本机预览页面](http://127.0.0.1:8781/#Q01)，把起止年份都设为 2001。样本应返回 1 部电影、2 个商品版本和 4 条评论。SQLite 仅用于本地校对，三库比较须接入 openGauss、Spark SQL 和 Neo4j。
