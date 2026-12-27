# Neo4j 正式版实验材料

打开 [实验报告](报告.md) 查看结论，或直接用浏览器打开 [交互式图表](chart.html)。图表自带数据，展开任意一行可查看主测、复测的原始时间和两棵 PROFILE 算子树。

## 文件说明

| 文件 | 内容 |
|---|---|
| environment.json | 同一组实验的编号、数据库标识、两个阶段的完整索引状态、运行环境、源码摘要、建索引及等待耗时 |
| import.json、graph_qa.json、graph_after.json | 正式版导入记录、索引前后节点及关系检查 |
| baseline.json、optimized.json | 主测的预热和正式耗时、每次结果摘要、每个查询的 EXPLAIN 计划 |
| baseline_repeat.json、optimized_repeat.json | 复测的相同数据，未与主测拼接 |
| baseline_profile.json、optimized_profile.json | 计时外的 PROFILE 树、Cypher、绑定参数、返回行数与逻辑访问数 |
| comparison.csv、comparison.json | 汇总表及扫描、索引算子摘要，CSV 可直接用 Excel 打开 |
| q06_followup.json、q06_check.py | Q06 两种查询计划的补充交替实验，与主实验分开。使用同一索引库，在主实验后执行 `python -B "$bundle/q06_check.py" new-run` |
| query_catalog.json、schema.cypher、optimize.cypher | 查询目录、基线约束和六个二级索引的原始定义 |
| reference_digests.json | 同版 openGauss 默认查询有序结果的摘要。统一按键名排序并以无空格 UTF-8 JSON 序列化 |
| verify_results.py、chart.py | 仅使用 Python 标准库的离线复核和图表生成脚本 |
| experiment.py、GraphLab.java、pom.xml | 两阶段采集脚本和本轮临时 Neo4j 环境的启动源码、依赖定义 |

## 离线复核

进入解压后的材料目录，使用 Python 3.11 或更高版本执行以下命令。第一条仅检查现有证据，第二条可重建图表。两者均无需数据库。

```powershell
python -B verify_results.py
python -B chart.py
```

复核器检查同一数据指纹、阶段索引、计时与结果一致性，重新计算各组中位数、均值、加速比和 DB Hits。发布包、评论原文、数据库文件和运行依赖未放进实验材料。

## 重新测量

在仓库主分支提交 `eb05651` 的根目录操作。准备 Python 驱动和组内原始 `movies-v1.zip`，将其解压至 `member_a/release/`。使用独立空的 Neo4j 5.26.0 Community 实例，按实际情况配置 NEO4J_URI、NEO4J_USER、NEO4J_PASSWORD 和 NEO4J_DATABASE。下例假定本目录位于 `member_c/results/neo4j/movies-v1`。如单独解压材料，请把 $bundle 改成实际路径。

```powershell
$bundle = 'member_c/results/neo4j/movies-v1'
python -m pip install neo4j==5.28.8
python -m member_c.graph.import_release --release member_a/release/v1 --batch-size 2000
python -m member_c.graph.verify_graph --release member_a/release/v1 --output graph_qa.json
python -B "$bundle/experiment.py" new-run graph_qa.json
Copy-Item -LiteralPath graph_qa.json -Destination new-run
Copy-Item -LiteralPath "$bundle/query_catalog.json" -Destination new-run
python -B "$bundle/verify_results.py" new-run --write
python -B "$bundle/chart.py" new-run
```

输出目录 new-run 必须是新目录。脚本在基线后创建项目索引，保留索引和数据，不触碰三库共享计时文件。后续复跑请另用未建二级索引的专用库。默认版查询校验依赖 A 的参考答案和 QA 文件。不同主机或缓存状态下，计时数值自然会有差异。

## 本轮嵌入式运行环境

本轮使用 JDK 17.0.2 和 Neo4j Harness，以 Bolt 连接同一台电脑上的 Java 进程。若需复用这一方式，在独立实验目录使用所附 pom.xml 和 GraphLab.java，确保已安装 JDK 17 和 Maven，然后在第一个终端执行以下命令。

```powershell
mvn org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies "-DoutputDirectory=lib"
javac -encoding UTF-8 -cp 'lib/*' GraphLab.java
java -Xms768m -Xmx1500m '-Dfile.encoding=UTF-8' -cp '.;lib/*' GraphLab run-local
```

run-local 应为尚不存在的目录。待输出 READY 后，从第二个终端读取 run-local/bolt.uri，使用该地址设置 NEO4J_URI。Harness 仅监听本机，默认无认证。本项目驱动要求 NEO4J_USER 与 NEO4J_PASSWORD 非空，临时库可设为 neo4j 和任意非空测试占位值。此配置只适用于该临时环境。再按上一节执行导入、验收和采集。保存所有结果后在 run-local 下新建名为 finish 的空文件即可结束 Java 进程。Harness 关闭时会清理自己的临时图数据，勿将持久化资料放入其内部数据库目录。
