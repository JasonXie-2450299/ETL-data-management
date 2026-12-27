# 电影数据仓库 · 组员 C

本模块提供 Neo4j 属性图仓库、Movies v1 发布数据导入器、Q01–Q15 查询适配器，以及挂载组员 A 查询接口的 FastAPI 服务。Q15 需在基础导入后加载同版标签，参见[同步与验收步骤](../docs/Q15情感标签接入与验收.md)。默认基准仍为 Q01–Q14。

## 接口和数据约定

- 唯一依据为 `member_a/docs/data_contract.md`、`api_contract.md` 和 `query_catalog.json`。
- 导入器只读取 A 已校验的 `release/sample` 或 `release/v1` 发布目录，不重新清洗或生成业务 ID。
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

先把组内数据包解压到 `member_a/release`，得到 `sample` 或 `v1` 目录。首次使用空的项目专用库，先导样本。导入与验收调用 A 的 `tools/release.py`，按 `member_a/deliverables/release_verification.json` 中的冻结值核对清单、列顺序和文件哈希。需要完整保留包内的 manifest.csv、manifest.json 和 SHA256SUMS。

```powershell
python -m member_c.graph.import_release --release member_a/release/sample
python -m member_c.graph.verify_graph --release member_a/release/sample
# 切换到另一空库后再导入正式版
python -m member_c.graph.import_release --release member_a/release/v1
python -m member_c.graph.verify_graph --release member_a/release/v1
```

`--reset` 会清空当前 Neo4j 数据库，只能在明确用于项目的数据库中使用。导入过程可重复运行，使用业务键 MERGE 并写入版本节点。切换数据版本时应清空并重新导入，不能混装 sample 和 v1。

导入和验收只读取 `manifest.json` 的 `files` 中列出的评论分片。发布目录里出现清单之外的文件（包括多放的评论分片）时，两步都会在开始前报错并列出文件名；清理后重试。

`verify_graph` 分别统计节点和关系。样本应得到 8 部电影、20 个版本、20 个商品、25 个人物、8 个正传、28 条类型关系、37 条演职关系和 8,285 条评论。通过时 `passed` 为 true；数量不符时 `failures` 逐项列出期望值、实际值和相差数量，脚本以退出码 1 结束。

为采集优化前基线，使用约束但不创建二级索引导入。完成 baseline 计时后执行 `python -m member_c.graph.import_release --release member_a/release/v1 --optimize` 创建二级索引，再记录优化后计时。正式运行前应先装载同一数据版本。

```powershell
python -m member_c.graph.bench --dataset movies-v1 --phase baseline --runs 5
python -m member_c.graph.import_release --release member_a/release/v1 --optimize
python -m member_c.graph.bench --dataset movies-v1 --phase optimized --runs 5
```

样本验证时将数据集设为 `movies-v1-sample`。结果写入 `member_c/results/neo4j/<dataset>/`，分别保留 baseline 和 optimized JSON。报告含实际项目索引状态、每条查询的 EXPLAIN 计划及独立的 run_id。指定 `--query Q01` 等局部测试会另存为 `*-partial.json`。清空数据不会移除索引，已有项目二级索引的库不能用于 baseline。optimized 要求全部项目索引已上线。

optimized 结果会写入 A 的 `member_a/exchange/benchmarks.json`。同版联合计时的 run_id、phase 及三库记录均保留，C 的独立计时使用单独的轮次。切换数据版本会替换交换文件，请先归档历史文件。与 B 约定按顺序写入，答辩横向比较应使用 B 导出的同一轮完整三库数据。

每次计时（含预热）的查询结果都先与 A 的同版参考结果 `member_a/results/opengauss/<edition>/reference_results.json` 逐行核对。结果不一致、行数不同或缺少参考文件时直接报错，不写入计时记录。

## 启动联合 API

在项目根目录启动联合服务前，先启动已导入同一版数据的 openGauss 和 Neo4j。将 B 分支的 `member_b` 与 `member_a`、`member_c` 放在同一目录，按 B 的说明配置 PySpark、Java 并建好对应的 Hive 仓库与 `work/<edition>.json`。以下命令启动 API 和 Spark 会话，默认使用正式版。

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

此模块不会推导上映日期，也不会把 Q05 的主演数填为 0。若发布数据没有 starring 角色，遵照数据契约返回 null。哈利波特统计使用 A 发布的 `harry_potter.csv` 和证据文件。快照引用数与验证过的快照数保持分开。
