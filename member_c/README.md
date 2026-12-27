# 电影数据仓库 · 组员 C

## 复跑 movies-v3

先准备 `member_a/release/v3/` 和下文的 Neo4j 配置。使用独立空库，历史图与计时按版本分开。电影的 `release_date` 使用 Neo4j 日期类型，年精度记录保留空值。Q16 按发行日期的年份和月份、季度或星期统计，星期一为 1。主演及参演分别建立 `starring`、`actor` 两种角色的 `CREDITED_ON` 关系。验收同时核对 14,959 部电影的日级日期、51,704 条主演关系与每条主演关系的参演依据。Q12 按新清单核对 21 条图上的商品页到电影关系。

```powershell
python -m member_c.graph.import_release --release member_a/release/v3
python -m member_c.graph.verify_graph --release member_a/release/v3
python member_b/rebuild_labels.py v3
python -m member_c.graph.load_sentiment --edition v3
python -m member_c.graph.bench --dataset movies-v3 --phase baseline --runs 5
python -m member_c.graph.import_release --release member_a/release/v3 --optimize
python -m member_c.graph.bench --dataset movies-v3 --phase optimized --runs 5
python -m member_c.graph.bench --dataset movies-v3 --phase optimized --query Q15 --query Q16 --runs 5
```

原有 Q01–Q14 同轮基准保持独立。Q16 默认使用 2001 年月度结果与 openGauss 对账。三库均已装载同版后再运行 `python -m member_c.api --dataset movies-v3 --port 8781`。计时写入 `member_c/results/neo4j/movies-v3/` 和 `member_a/exchange/v3/benchmarks.json`。清单核验与离线接口测试不产生 Neo4j 实测数据。

## 复跑 movies-v2

按[修订版说明](../docs/修订版说明.md)准备 `member_a/release/v2/`，按下文安装依赖并配置专用空库。v2 有 15,578 部电影、21,918 个商品、645,264 条作品级评论。Q11 保留商品内审计计数。旧版 sample 和 v1 继续使用原有发布包、数据库和历史计时。

在仓库根目录执行以下命令。Q15 重建使用 Python，导入时按同版清单、文件摘要和评论键校验。若已重建同版标签，可直接执行标签装载。

```powershell
python -m member_c.graph.import_release --release member_a/release/v2
python -m member_c.graph.verify_graph --release member_a/release/v2
python member_b/rebuild_labels.py v2
python -m member_c.graph.load_sentiment --edition v2
python -m member_c.graph.bench --dataset movies-v2 --phase baseline --runs 5
python -m member_c.graph.import_release --release member_a/release/v2 --optimize
python -m member_c.graph.bench --dataset movies-v2 --phase optimized --runs 5
python -m member_c.graph.bench --dataset movies-v2 --phase optimized --query Q15 --runs 5
```

Neo4j 计时写入 `member_c/results/neo4j/movies-v2/`。Q15 单独核对 [v2 正面评论排名](../member_b/results/v2/positive.json)。三库已装载同版后执行 `python -m member_c.api --dataset movies-v2 --port 8781`，再打开 [查询页](http://127.0.0.1:8781/)。导入验证和接口测试不能代替三库实测。

本模块提供 Neo4j 属性图仓库、Movies 发布数据导入器、Q01–Q16 查询适配器，以及挂载组员 A 查询接口的 FastAPI 服务。Q15 需在基础导入后加载同版标签，参见[同步与验收步骤](../docs/Q15情感标签接入与验收.md)。默认基准仍为 Q01–Q14。

## 接口和数据约定

- 数据契约和查询目录见 `member_a/docs/` 下的 `data_contract.md`、`api_contract.md` 和 `query_catalog.json`。v2 变更见[修订版说明](../docs/修订版说明.md)。
- 导入器读取 A 已校验的 `release/sample`、`release/v1`、`release/v2` 或 `release/v3` 发布目录，不重新清洗或生成业务 ID。
- 页面和 API 使用 A 的查询目录，Neo4j reader 返回目录所要求的原生 JSON 值。
- 如果无法访问 Neo4j 或 openGauss，服务会报告引擎不可用或启动失败，不会虚构查询耗时。

## 安装

```powershell
python -m pip install -r member_c/requirements.txt
```

配置 Neo4j 连接变量。密码不要写进 Git。

```powershell
$env:NEO4J_URI = 'bolt://127.0.0.1:7687'
$env:NEO4J_USER = 'neo4j'
$env:NEO4J_PASSWORD = '本机密码'
```

## 导入

先把组内数据包解压到 `member_a/release`，得到对应的 `sample`、`v1`、`v2` 或 `v3` 目录。下方演示样本和 v1 的导入。导入与验收调用 A 的 `tools/release.py`，按 `member_a/deliverables/release_verification.json` 中的冻结值核对清单、列顺序和文件哈希。需要完整保留包内的 manifest.csv、manifest.json 和 SHA256SUMS。

```powershell
python -m member_c.graph.import_release --release member_a/release/sample
python -m member_c.graph.verify_graph --release member_a/release/sample
# 切换到另一空库后再导入正式版
python -m member_c.graph.import_release --release member_a/release/v1
python -m member_c.graph.verify_graph --release member_a/release/v1
```

`--reset` 会清空当前 Neo4j 数据库，只能在明确用于项目的数据库中使用。导入过程可重复运行，使用业务键 MERGE 并写入版本节点。请为各版本指定不同的空库或独立实例。导入器拒绝通过 `--reset` 在 v2 或 v3 与其他版本之间相互覆盖。

导入和验收只读取 `manifest.json` 的 `files` 中列出的评论分片。发布目录里出现清单之外的文件（包括多放的评论分片）时，两步都会在开始前报错并列出文件名；清理后重试。

`verify_graph` 分别统计节点和关系。样本应得到 8 部电影、20 个版本、20 个商品、25 个人物、8 个正传、28 条类型关系、37 条演职关系和 8,285 条评论。通过时 `passed` 为 true；数量不符时 `failures` 逐项列出期望值、实际值和相差数量，脚本以退出码 1 结束。

为采集优化前基线，使用约束但不创建二级索引导入。完成 baseline 计时后执行 `python -m member_c.graph.import_release --release member_a/release/v1 --optimize` 创建二级索引，再记录优化后计时。正式运行前应先装载同一数据版本。

```powershell
python -m member_c.graph.bench --dataset movies-v1 --phase baseline --runs 5
python -m member_c.graph.import_release --release member_a/release/v1 --optimize
python -m member_c.graph.bench --dataset movies-v1 --phase optimized --runs 5
```

样本验证时将数据集设为 `movies-v1-sample`。结果写入 `member_c/results/neo4j/<dataset>/`，分别保留 baseline 和 optimized JSON。报告含实际项目索引状态、每条查询的 EXPLAIN 计划及独立的 run_id。指定 `--query Q01` 等局部测试会另存为 `*-partial.json`。清空数据不会移除索引，已有项目二级索引的库不能用于 baseline。optimized 要求全部项目索引已上线。

v2 和 v3 的 optimized 结果分别写入 `member_a/exchange/<edition>/benchmarks.json`，旧版 sample 和 v1 共享 `member_a/exchange/benchmarks.json`。同版联合计时的 run_id、phase 及三库记录均保留，C 的独立计时使用单独的轮次。在 sample 和 v1 之间切换会替换旧版交换文件，请先归档历史文件。与 B 约定按顺序写入，答辩横向比较应使用 B 导出的同一轮完整三库数据。

Q01–Q14 每次计时（含预热）的查询结果都先与 A 的同版参考结果 `member_a/results/opengauss/<edition>/reference_results.json` 逐行核对。结果不一致、行数不同或缺少参考文件时直接报错，不写入计时记录。

## 启动联合 API

在项目根目录启动联合服务前，先启动已导入同一版数据的 openGauss 和 Neo4j。将 B 分支的 `member_b` 与 `member_a`、`member_c` 放在同一目录，按 B 的说明配置 PySpark、Java 并建好对应的 Hive 仓库与 `work/<edition>.json`。以下命令启动 API 和 Spark 会话，默认使用 v1，运行修订版需显式选择 `movies-v2` 或 `movies-v3`。

```powershell
$env:MOVIES_DATASET = 'movies-v1'
python -m member_c.api --port 8781
```

样本版本使用 `--dataset movies-v1-sample`。Spark 的数据版本始终跟随本服务的 `--dataset`，在启动时按同一版本初始化 B 的 `spark_reader`。如果环境变量 `MOVIES_B_EDITION` 或 `EDITION` 与 `--dataset` 不一致，服务会报错而不是读取另一个版本。

没有 `member_b` 或 Spark 环境时，加 `--no-spark` 只启动 openGauss 与 Neo4j，此时 Spark 显示为未接入，页面不给出三库一致性结论：

```powershell
python -m member_c.api --dataset movies-v1-sample --no-spark
```

服务默认只监听本机。接口及网页由 A 的 `fastapi_adapter` 提供，C 在服务端注册 Neo4j 和 Spark 两个 reader。

## 测试

```powershell
python -m pip install httpx
python -m unittest discover -s member_c/tests -v
```

使用 Python 3.11 或更新版本。单元测试不需要 Neo4j 服务，覆盖冻结清单、节点与关系、计时导出和 Spark 版本绑定。HTTP 测试使用模拟引擎，缺少 FastAPI 或 httpx 时跳过。数据库导入和实测性能需要可运行的 Neo4j 实例及相同版本数据包。

## 已知限制

此模块不会推导上映日期，也不会把 Q05 的主演数填为 0。按身份键分别统计已核实的 starring 作品数，缺少证据的演员仍返回 null，不受他人已确认主演记录的影响。哈利波特统计使用 A 发布的 `harry_potter.csv` 和证据文件。快照引用数与验证过的快照数保持分开。
