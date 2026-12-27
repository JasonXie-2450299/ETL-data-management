# 成员 B · Hive、Spark SQL 与三库性能验收

## 复跑 movies-v3

将组内发布包解压至 `member_a/release/v3/` 后，在 `member_b/` 下运行。此版继续按作品去重，商品、评论和人物关系数量以[同版清单](../member_a/results/manifests/v3/manifest.json)为准。电影发行日存为 DATE，并区分主演与参演关系。Q05 按人和电影去重，缺少主演证据的演员保留空值。Q16 只计日期精确到日的电影，按发行日期所在年份过滤，星期一为 1。Q01 仍按原电影年份统计，Q02 仍按评论日期统计。

v3 有 14,959 部电影提供日级日期，51,704 条主演关系均能找到同一部电影的参演关系。用 2001 年验收 Q16，月、季、星期应分别加总到 454 部。Q12 覆盖 21 个商品页，其中第一部有 3 页。

```bash
python3 -B -m unittest test_member_b test_q15
python3 -B rebuild_labels.py v3
bash run.sh v3
bash local.sh query.py v3 Q05 '{"actor":"Tom Hanks"}'
bash local.sh query.py v3 Q16 '{"year":2001,"grain":"quarter"}'
python3 -B verify_results.py v3
```

运行后，Hive 指针在 `work/v3.json`，复测证据在 `results/v3/`。检查发行日覆盖量、主演关系数、同片演员键及 Q16 的月、季度、星期三组答案。Q15 使用 v3 回执。重建标签或核对清单不会生成 Spark 实测耗时。旧版计时不适用于 v3。

## 复跑 movies-v2

[修订版说明](../docs/修订版说明.md)列出了版本差异。v2 在同一作品内去除跨商品的重复评论，保留 645,264 条。Q11 仍按原商品审计，电影类为 1,291,792 条。Q12 的 8 部哈利波特合计 3,325 条。Q05 按演员分别计算已核实的主演作品数，缺少证据时返回空值。

先确认 `member_a/release/v2/manifest.json` 存在。在 `member_b/` 运行下列命令。回归测试、Q15 标签重建和已有结果核验无需 JVM。装载和查询需要下文的 Java 17、PySpark 和 Hive 环境。

```bash
python3 -B -m unittest test_member_b test_q15
python3 -B rebuild_labels.py v2
bash run.sh v2
bash local.sh query.py v2 Q12
bash local.sh query.py v2 Q15
python3 -B verify_results.py v2
```

Python 重建文件在 `work/q15/v2/`。Spark 实测导出到 `work/exchange/movies-v2/`，逐条对照评论键和标签。仓库内的 [v2 回执](results/v2/labels.json)注明生成来源，重建标签不产生 Spark 性能数据。Hive 使用独立数据库和 `work/v2.json` 指针，结果写入 `results/v2/`。旧版 sample、v1 和对应的实测图表保留。以下图表为旧版基线。

[v1 三库图表](results/team/v1/chart.html) · [审核意见与验收证据](审核整改与验收.md) · [报告章节](报告章节.md) · [v1 Spark 图表](results/v1/chart.html) · [v1 HDFS 图表](results/cluster/v1/chart.html) · [三库样本图表](results/team/sample/chart.html)

本目录与 `member_a` 同级。Spark 仓库复用 A 的发行清单、参数绑定与结果契约。单库与离线结果复核需要 A 和 B。完整单元测试和在线三库服务还使用 C 的接口，运行时请保留仓库中的三个成员目录。Git 包含源码、统计结果和可离线打开的 HTML，发行数据、完整评论、逐条标签、数据库及依赖都留在工作目录。

| 数据范围 | 作品 | 商品 | 去重评论 | 用途 |
|---|---:|---:|---:|---|
| [movies-v1-sample](results/sample/quality.json) | 8 | 20 | 8,285 | Spark 验收、Q11 并列顺序、三库联调 |
| [movies-v3](../member_a/results/manifests/v3/manifest.json) | 15,578 | 22,213 | 645,456 | 日级日期、主演及商品补录 |
| [movies-v2](../docs/修订版说明.md) | 15,578 | 21,918 | 645,264 | 跨商品去重与身份修订 |
| [movies-v1](results/v1/quality.json) | 15,578 | 21,918 | 1,291,792 | 正式电影仓库、三库实测及报告 |
| [local-hp14](results/demo/chart.html) | 8 | 14 | 5,810 | 早期本地回归，不能替代 A 的样本 |
| [MoviesDW_Full](results/formats/chart.html) | — | 253,059 | 7,844,476 | 包含 TV 和待确认商品的上游布局实验 |

## 先复核现有结果

从 `member_b/` 执行，Python 3.11 或 3.12 即可，无需 Java、服务或原始数据。缺少本地演示输入时，独立 SQLite 回归会跳过。SQLite 只用于单元测试。下列脚本不会向数据库写入数据。

```bash
python3 -B -m unittest -v test_member_b
python3 -B verify_results.py sample
python3 -B verify_results.py v1
python3 -B verify_results.py cluster/sample
python3 -B verify_results.py cluster/v1
python3 -B verify_results.py team/sample --full
python3 -B verify_results.py team/v1 --full
```

[复核程序](verify_results.py)根据 A 的同版参考结果、清单和每轮原值检查行数、字段、顺序、结果摘要、计时统计、事件记录和三库状态。`--probes` 另外检查在线与断库的真实 Q01 响应。`--full` 同时检查本轮归档的 openGauss 约束、Neo4j 节点与关系、索引状态、三库行数和网页返回记录。普通计时只生成计时文件，完成后用不带参数的 `verify_results.py team/v1` 核验。重新测量后需要重新采集同一轮的网页证据，不能混入旧的 `page_qa.json`。

## 装载并复跑 Spark

在 Linux 或 WSL2 的 Bash 中使用 Java 17 和 Python 虚拟环境。先设置 `JAVA_HOME`，再执行 `python3 -m pip install -r requirements.txt`。本机已有 PySpark 3.5.6 和 Java 17 时，[local.sh](local.sh) 可复用课程目录 `../../../warehouse/.runtime` 和 `work/linux/runtime`。Windows 可在本目录运行 `wsl.exe -d Ubuntu-24.04 -- bash run.sh sample`。

复跑旧版时，按 [A 的交接说明](../member_a/deliverables/交接说明.md)解压对应发布包，确认 `../member_a/release/sample/manifest.json` 与 `../member_a/release/v1/manifest.json` 存在。无需复制评论到 B。内嵌 Derby 只允许一个 JVM 访问，装载、基准和 API 串行运行。重跑会更新对应结果目录。

```bash
bash run.sh sample
bash run.sh v1
bash local.sh query.py v1 Q01 '{"start_year":2001,"end_year":2001}'
bash local.sh query.py v1 Q02 '{"year":2010,"grain":"weekday"}'
bash local.sh query.py v1 Q14 '{"genre":"Adventure","size":"3"}'
```

1. [warehouse.py](warehouse.py) 校验清单 SHA-256，调用 A 的校验器检查发布文件。按字符串读取 CSV，按显式类型读评论分片。每次装载创建独立 Hive 库。[分层定义](sql/model.sql)和[质量检查](sql/checks.sql)通过后，写入 `release_info` 和 `work/<edition>.json`。装载失败保持原指针。
2. [bench.py](bench.py) 执行 [14 条默认查询](sql/queries.sql)，Q01、Q02、Q07 另跑明细基线。每组预热 1 次，测量 5 次，逐次核对 A 的同版有序结果。参数和 SQL 随记录保存。查询契约见 [A 的目录](../member_a/docs/query_catalog.json)与 [Spark 适配器](spark_reader.py)。
3. `results/<edition>/` 保存质量报告、Hive 地址和文件清单、实测环境、各轮耗时、执行计划、默认结果、阶段及测试记录。核对版本、库名、应用 ID 和 `tests.json`，避免把失败重跑前的旧图表作为本轮成绩。
4. [export_labels.py](export_labels.py) 重新检查评论分片哈希，将全部逻辑评论键与标签逐条对账，生成 `work/exchange/<version>/review_sentiment.csv` 和 `manifest.json`。可单独运行 `bash local.sh export_labels.py v1`。A、C 私下接收同版文件，按 `logical_review_id` 关联。Git 保留[样本回执](results/sample/labels.json)、[v1 回执](results/v1/labels.json)、[v2 回执](results/v2/labels.json)和 [v3 回执](results/v3/labels.json)。v1 的 `ads_positive` 结果见 [positive.json](results/v1/positive.json)。[Q15](../docs/Q15情感标签接入与验收.md) 与原 14 项分开验收。缺少私发 CSV 时可用 `python rebuild_labels.py v1` 从冻结包重建。

## 验证 HDFS 与执行器

[cluster_lab.py](cluster_lab.py) 在本机临时启动 1 个 NameNode、2 个 DataNode 和 Spark 的两个执行器进程。需设置 Java 17 的 `JAVA_HOME`，使用 PySpark 3.5.6 对应的 Hadoop 3.3.4 测试运行库。脚本在启动前校验 JAR 的 SHA-256。使用本机已有 JAR 时可跳过下载。

```bash
mkdir -p work/cluster
curl -fL https://repo.maven.apache.org/maven2/org/apache/hadoop/hadoop-client-minicluster/3.3.4/hadoop-client-minicluster-3.3.4.jar -o work/cluster/hadoop-client-minicluster-3.3.4.jar
bash local.sh cluster_lab.py sample
python3 verify_results.py cluster/sample
python3 charts.py cluster/sample
bash local.sh cluster_lab.py v1
python3 verify_results.py cluster/v1
python3 charts.py cluster/v1
```

本实验把 `fs.defaultFS` 设为 HDFS，ODS 和 15 张物理表都使用 HDFS。Spark 事件日志显式使用驱动端的 `file://` 绝对 URI，应用停止后按应用 ID 定位已关闭的日志，校验内部 ID 并统计每个阶段和执行器。服务、HDFS 数据和临时 Derby 随实验结束释放，留存[正式版 HDFS 文件和块位置](results/cluster/v1/storage.json)、[环境](results/cluster/v1/environment.json)、[阶段](results/cluster/v1/stages.json)及[样本图表](results/cluster/sample/chart.html)。集群实验中的标签导出只用于验证。该独立实验保留合并前的测量，三库联测用的是新建的本地 Hive 仓库。不同执行器的 CSV 输出行序可能不同，对外交接使用本地导出目录和随附清单。临时 URI 仅供回溯。此实验验证单机多进程运行，跨物理主机及外部 Hive metastore 仍需另测。

接入课程集群时，在可读取发行包的客户端配置 `HADOOP_CONF_DIR`、`SPARK_CONF_DIR` 和 `hive-site.xml`。按实际值设置 `MOVIES_MASTER`、`MOVIES_EXTERNAL_HIVE=1`、`MOVIES_HDFS_ROOT=hdfs://<主机:端口>/<可写目录>` 和 `MOVIES_SHUFFLE`。仓库使用根目录下的 `hive/`，ODS 放在独立库目录。用相同的配置执行 `bash run.sh v3`，样本或历史复跑可改用 `sample`、`v1` 或 `v2`。驱动端必须可读写本地 `work/` 和 `results/`。统计程序与驱动共享本地路径，未实现从远端历史服务器读取日志。

## 三库联合运行

以下以 sample 为例。A 和 C 已经统一 Q11，并更新了基准页面和 Spark 接入方式。不要再应用 `team-contract.patch` 或设置 `MOVIES_TEAM_BENCHMARKS`。旧补丁只用于追溯此前 A `e8c80a1`、C `6bbed54` 的隔离联测。本轮已将 Neo4j 会话进出和 openGauss 预热的字段归一化移出计时区间。每版三库按同一组参数预热一次、正式五次。

在仓库根目录安装 C 的依赖。

```bash
python3 -m pip install -r member_c/requirements.txt
```

按 A、C 各自说明在独立的同版库加载并优化。Neo4j 使用 C 的导入器和 `--optimize`，各版使用不同的空库。配置好 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、`NEO4J_DATABASE`，以及 openGauss 的 `MOVIES_DSN` 与可用的 `MOVIES_LIBPQ`。不要把凭据填进实验配置。B 先完成相同版本的 `run.sh`。以下两组命令均在 `member_b/` 执行。

```bash
# 终端一。用单进程启动 C 的 FastAPI，注册 Spark reader，挂载 A 的页面
bash local.sh team_api.py sample --port 8781
```

```bash
# 终端二。首次复制配置后填写实际环境
cp -n team-env.example.json work/team-env.json
# 编辑 work/team-env.json，按实际部署填写 phase 为 baseline 或 optimized，三库阶段必须相同
python3 team_bench.py sample --probe Q01
python3 team_bench.py sample --config work/team-env.json --base http://127.0.0.1:8781
python3 verify_results.py team/sample
python3 charts.py team/sample
# 将本轮完整汇总交给 A 的页面后，单独检查页面实际读取的轮次
python3 team_bench.py sample --probe history
```

切换版本时先停止样本服务，再将数据库、环境配置、路径及命令中的 `sample` 换为 `v3`、`v2` 或 `v1`。在隔离测试库中停用一个引擎、保留 API 和另两个引擎后执行 `python3 team_bench.py sample --probe outage`，再执行 `python3 verify_results.py team/sample --probes`。探针只发送请求，不会操作数据库进程。正常使用时保持三个服务在线。

- [team_bench.py](team_bench.py) 固定同版、同参数，单次 HTTP 超时 120 秒。逐次检查三库状态、顺序及 A 的默认参考值。失败组不发布成绩。自定义 `--cases work/cases.json` 可传入 `{"Q02":{"year":2010,"grain":"quarter"}}`，输出到版本目录下的 `custom/`，保留默认验收结果。
- `results/team/<edition>/raw.json` 保存每轮引擎耗时、HTTP 往返、状态与摘要。新测量在开始时统一生成 `run_id`，并记录配置中的 `phase`。完整的默认测试通过后，`benchmarks.json` 和 `exchange.json` 均包含 42 条记录。旧版的 `exchange.json` 只有两个引擎，不能直接沿用。
- 用 [A 的新版约定](../member_a/docs/api_contract.md)交接。确认三库同版、同阶段且没有失败项后，先备份已有交换文件，再将该轮完整的 `benchmarks.json` 放到对应目录。v3 和 v2 各自使用 `member_a/exchange/<edition>/benchmarks.json`，旧版 sample 和 v1 使用 `member_a/exchange/benchmarks.json`。刷新页面后执行 `python3 team_bench.py v3 --probe history` 核对 v3 的轮次。与 C 协调写入顺序，避免覆盖其他轮次。

## 历史实验

读取 `../../MoviesDW_Full` 的独立入口为 `bash run.sh demo` 与 `bash run.sh formats`。换源后先运行 `bash local.sh source_check.py` 重新校验。历史图表包含字段转换耗时，新测试在 `collect()` 返回时停止计时。旧实验单独解释，不能合并进正式三库计时表。
