# 电影数据仓库与查询平台

[项目报告 PDF](docs/项目报告.pdf) · [报告源稿](docs/项目报告.md) · [数据存储设计说明与测试](docs/数据存储设计说明.md) · [提交前收尾清单](docs/提交前收尾清单.md)

**当前推荐 [movies-v3](docs/movies-v3.md)**。15,578 部电影中，14,959 部有具体发行日，13,860 部有主演记录。已找回 295 个商品页，合计 22,213 个商品和 645,456 条作品级评论。Q16 可按月、季和星期统计发行数量。已装载的机器可双击 [启动 v3](member_a/start-v3.cmd)。[三脚本独立测试包](member_a/deliverables/a_submission/pentaho_supplement/supplement-tests.zip)在空目录即可测试。

**[movies-v2 历史版](docs/修订版说明.md)**。相同的 15,578 部电影和 21,918 个商品，按作品去重后保留 645,264 条评论。参见[上游 ETL](upstream/README.md)、[发布清单](member_a/results/manifests/v2/manifest.json)和 [openGauss 复测](member_a/results/opengauss/v2/qa.json)。v2 已接入三库代码，Spark 与 Neo4j 的 v2 全量实测待复跑。下文原始样本和三库性能证据属于 v1。

原版 `movies-v1` 已完成 Q01–Q14 的同轮三库核对。Q15 已在独立联测轮次完成 openGauss、Spark SQL 和 Neo4j 三库核对。各成员章节保留各自实验当时的范围，整体验收状态以总报告和清单为准。

| 模块 | 实现与实测 |
|---|---|
| A　数据发布、openGauss、页面 | [工程说明](member_a/README.md) · [关系库实验](member_a/docs/relational_report.md) |
| B　Hive、Spark SQL、三库联测 | [工程说明](member_b/README.md) · [分布式实验](member_b/报告章节.md) · [三库同轮结果](member_b/results/team/v1/benchmarks.json) |
| C　Neo4j、FastAPI | [工程说明](member_c/README.md) · [索引优化与执行计划](member_c/results/neo4j/movies-v1/报告.md) · [复核方法](member_c/results/neo4j/movies-v1/README.md) |

## 电影数据仓库 · 组员 A

[工程与运行说明](member_a/README.md) · [B、C 交接说明](member_a/deliverables/交接说明.md) · [数据契约](member_a/docs/data_contract.md) · [接口约定](member_a/docs/api_contract.md)

组员 A 负责统一数据导出、openGauss 关系仓库和查询页面。原版按商品内去重得到 1,291,792 条评论观测。仓库保存源代码、版本清单、测试结果与报告。评论数据包和数据库通过组内渠道另行提供。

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
