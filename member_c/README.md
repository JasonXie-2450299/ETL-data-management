# 电影数据仓库 · 组员 C

本模块提供 Neo4j 属性图仓库、Movies v1 发布数据导入器、Q01–Q14 查询适配器，以及挂载组员 A 查询接口的 FastAPI 服务。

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

先把组内数据包解压到 `member_a/release`，得到 `sample` 或 `v1` 目录。首次先导样本。

```powershell
# Sample and v1 must be loaded in separate clean databases. Switching release requires --reset.
python -m member_c.graph.import_release --release member_a/release/sample --reset
python -m member_c.graph.verify_graph --release member_a/release/sample
python -m member_c.graph.import_release --release member_a/release/v1 --reset
```

`--reset` 会清空当前 Neo4j 数据库，只能在明确用于项目的数据库中使用。导入过程可重复运行，使用业务键 MERGE 并写入版本节点。切换数据版本时应清空并重新导入，不能混装 sample 和 v1。

为采集优化前基线，使用约束但不创建二级索引导入。完成 baseline 计时后执行 `python -m member_c.graph.import_release --release member_a/release/v1 --optimize` 创建二级索引，再记录优化后计时。正式运行前应先装载同一数据版本。

```powershell
python -m member_c.graph.bench --dataset movies-v1 --phase baseline --runs 5
python -m member_c.graph.import_release --release member_a/release/v1 --optimize
python -m member_c.graph.bench --dataset movies-v1 --phase optimized --runs 5
```

样本验证时将数据集设为 `movies-v1-sample`。结果写入 `member_c/results/neo4j/<dataset>/`，分别保留 baseline 和 optimized JSON。optimized 结果也会合并到 A 的 `member_a/exchange/benchmarks.json`，让统一页面读取。文件只合并相同版本数据，替换同参数的 Neo4j 记录，并保留同版的其他引擎结果。为避免 B 同时写入覆盖，运行性能测试时应约定一人依次更新此共享文件。

## 启动联合 API

确认 A 的 openGauss 可连接，并将 `member_a/app` 加入导入路径。默认版本为正式版：

```powershell
$env:MOVIES_DATASET = 'movies-v1'
python -m member_c.api --port 8781
```

样本版本使用 `--dataset movies-v1-sample`。服务默认只监听本机。接口及网页由 A 的 `fastapi_adapter` 提供，C 在服务端注册 Neo4j reader。B 交付 Spark reader 后，可在 Python 中调用 `create_app(spark_reader=...)` 加入 Spark 引擎；未提供时 API 会如实显示 Spark unavailable，暂不作三库一致性结论。

## 测试

```powershell
python -m unittest discover -s member_c/tests -v
```

单元测试不需要 Neo4j 服务。数据库导入和实测性能需要可运行的 Neo4j 实例及相同版本数据包。

## 已知限制

此模块不会推导上映日期，也不会把 Q05 的主演数填为 0。若发布数据没有 starring 角色，遵照数据契约返回 null。哈利波特统计使用 A 发布的 `harry_potter.csv` 和证据文件。快照引用数与验证过的快照数保持分开。
