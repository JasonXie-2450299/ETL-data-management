# B 组交付 · Hive、Spark SQL 与性能实验

[报告章节](报告章节.md) · [上游存储实验图](results/formats/chart.html) · [本地查询图](results/demo/chart.html) · [质量检查](results/demo/quality.json) · [实时接口示例](results/demo/Q01_2001.json) · [十四项结果](results/demo/reference_results.json)

本目录和 `member_a` 同级，复用 A 的参数、字段、通用 SQL 与校验器。移交压缩包只含 `member_b`，解压到已有工程根目录。原始评论、用户标识、Hive 库、事件日志、标签明细和 Java 环境均留在本机，不打包。查看报告及 HTML 不需要启动服务。

[14 项 Spark SQL](sql/queries.sql) 按默认参数导出，问号按各段注释中的数组顺序绑定。修改公共目录后可运行 `python3 -c "from spark_reader import catalog_sql; from pathlib import Path; Path('sql/queries.sql').write_text(catalog_sql(),encoding='utf8')"` 刷新。单元测试会核对导出文本与实时查询模板。

| 版本或范围 | 实际状态 | 用途 |
|---|---|---|
| MoviesDW_Full 上游 | 已核验 111 个文件、50 片有效评论、253,059 个 ASIN，已实测 4 种布局 | 全品类性能实验，包含电视和待确认 |
| local-hp14 | 本地 Hive 装载及 Spark 实测通过。8 部作品，14 个 ASIN，5,810 条评论 | 单机演示与接口回归。不得发到 A 的正式页面 |
| movies-v1-sample / movies-v1 | 仅有 A 的清单和参考输出，未取得两份数据包 | 收包后按下文校验、装载，对比 openGauss 参考结果 |
| 三库 | 有计时程序和协议测试，尚无同条件实测 | 需要 C 的统一接口接入三个真实引擎 |

## 在这台电脑上查看或复跑

PowerShell 在本目录执行。第一条只读取已经装载的库，首次启动 Spark 和 Hive 需要几十秒。第二条和第三条分别重跑本地验证与大样本实验，会刷新各自的结果文件。每次装载都创建独立的 Hive 数据库。内嵌 Derby 仅允许一个 JVM 访问，请串行运行。

~~~powershell
wsl.exe -d Ubuntu-24.04 -- bash local.sh query.py demo Q01
wsl.exe -d Ubuntu-24.04 -- bash run.sh demo
wsl.exe -d Ubuntu-24.04 -- bash run.sh formats
~~~

在 WSL 的 Bash 里可以直接传 JSON 参数。第一次启动会先输出环境信息，后面是查询响应。

~~~bash
bash local.sh query.py demo Q01 '{"start_year":2001,"end_year":2001}'
bash local.sh query.py demo Q02 '{"year":2010,"grain":"weekday"}'
bash local.sh query.py demo Q14 '{"genre":"Adventure","size":"3"}'
~~~

当前机器使用同一课程目录已有的 `../../../warehouse/.runtime` 中的 PySpark 3.5.6，以及本项目 `work/linux/runtime` 下的 Java 17。没有安装系统级 Java 包。换机推荐在 Linux 或 WSL 下使用 Python 3.11/3.12、Java 17，在虚拟环境执行 `python -m pip install -r requirements.txt`。确保 `java -version` 和 `python3 -c "import pyspark"` 可用。`local.sh` 找不到本机专用路径时沿用外部环境。脚本路径相对本目录。

上游目录为 `../../MoviesDW_Full`，只读。首次运行 `bash run.sh demo` 或 `bash run.sh formats` 会在缺少中间文件时运行 `source_check.py`。更换源文件后必须先手动执行 `bash local.sh source_check.py` 重新校验并生成实验输入，再运行下游。若只有 A 的发布包，可直接运行 sample 或 v1，不依赖上游目录。脚本按固定的上游清单哈希和已发布的版本校验，变更数据需重新约定版本。

## 收到 A 的发布包后

按 [A 的交接说明](../member_a/deliverables/交接说明.md) 解压，确保找到 `../member_a/release/sample/manifest.json` 与 `../member_a/release/v1/manifest.json`。无需复制评论到本目录。依次执行下面的命令，样本通过后再运行正式版。

~~~bash
bash run.sh sample
bash run.sh v1
~~~

1. `warehouse.py` 校验 A 公布的清单 SHA-256，再调用 A 的只读校验器逐文件核验。CSV 按字符串读入，JSONL 按显式类型读取全部分片。分层定义在 [model.sql](sql/model.sql)，约束与对账在 [checks.sql](sql/checks.sql)。
2. 每次在独立库装载并检查，最后写入 `release_info` 和 `work/<edition>.json` 指针。加载失败不会更新指针，排查后重新运行。标签 CSV 位于指针中 labels 目录的 `part-*.csv`，含表头。只给 A、C 传递同一正式版本的文件及对应质量报告。保留原有 work_id 和 logical_review_id。
3. `bench.py` 复用会话执行 14 项默认查询，Q01、Q02、Q07 加跑明细基线。正式与样本逐项对照 A 的同版 openGauss 参考输出。各库参数定义见 [目录](../member_a/docs/query_catalog.json)，SQL 由 [spark_reader.py](spark_reader.py) 和 [A 的 catalog.bind](../member_a/app/catalog.py) 绑定。每条实际执行的 SQL 和参数保存在 benchmarks.json 或 baseline.json 中。
4. `results/<edition>/` 保存质量、测试、原始时长、物理计划、默认结果和图表。核对 `quality.json` 和 `environment.json` 的库名及清单散列，确认 `tests.json` 通过后再交付。不要将历史图表当作失败重跑的新结果。单独运行 `bash local.sh -m unittest -v test_member_b` 可验证协议。小样本输入不存在时独立 SQLite 检查自动跳过。

### 迁移到已有集群

在可访问本地发布包的 Spark 客户端运行。配置好团队的 Hadoop 与 Hive 配置文件，将 hive-site.xml 放在 Spark 配置目录，确认 metastore 和仓库目录指向实际共享服务，当前用户可创建库。以集群的真实值设置 `HADOOP_CONF_DIR`、`SPARK_CONF_DIR`、`MOVIES_MASTER`（例如 yarn）、`MOVIES_EXTERNAL_HIVE=1`、`MOVIES_HDFS_ROOT`（hdfs:// 开头的可写 ODS 根路径）和 `MOVIES_SHUFFLE`。配置好 Python 和 PySpark 后直接执行 `python3 warehouse.py sample`、`python3 bench.py sample`。正式版替换末尾的 sample。驱动端需可访问本地 work 和 results。

装载程序将完整已校验目录复制到 HDFS 唯一子目录，Spark 在共享 Hive 仓库创建 Parquet 表。查询端用相同 Hive 配置和版本指针。集群路径未在本机实测。本次只验证了 WSL 本地模式，未部署常驻 HDFS、HiveServer2 或外部 metastore。

## C 如何接入

用同一台可访问 Hive 库的机器启动统一服务。将本目录和 `member_a/app` 加入 Python 模块路径。在 A 的服务入口创建 app 之前加入下面两行注册代码和一次初始化。先设置 `MOVIES_B_EDITION=sample` 或 `v1`，使它与 `EDITION` 一致。使用内嵌 metastore 时启动一个服务进程，装载、独立基准和服务不要并发。该进程也要有 Java 和 PySpark。

~~~python
from spark_reader import initialize, spark_reader
initialize()
readers["spark"] = spark_reader
~~~

函数接收 version、query_id、params，返回带 rows、row_count 和 elapsed_ms 的单引擎对象。版本取自 Hive。版本不匹配或非法参数会抛出异常，由 C 的适配器处理。当前版本没有在页面目录增加第十五个查询。情感结果可从 `ads_positive` 视图读取，也可看 `positive.json`。

## 统一三库测试

复制 `team-env.example.json` 到 `work/team-env.json`，填入机器、缓存、三个引擎版本与资源配置，不填写密码。保持统一 API 和三个引擎在线。运行下面的测试时，客户端只需要 Python 标准库和相邻的 A 工程。示例使用 Bash。

~~~bash
python3 team_bench.py sample --config work/team-env.json --base http://127.0.0.1:8781
python3 charts.py team/sample
~~~

正式版将 sample 换成 v1。默认跑 14 项，也支持 `--cases work/cases.json`，内容例如 `{"Q01":{"start_year":2001,"end_year":2001},"Q02":{"year":2010,"grain":"quarter"}}`。每组一次预热、五次正式，单次 HTTP 超时 120 秒。工具既检查服务的 matched 状态，又用 A 的逐字段比较器复核三份有序结果，默认参数还校对同版参考答案。一次失败就排除整组，并在 raw.json 中记录失败情况。SQLite 不计入三库。

- `results/team/<edition>/raw.json` 记录每次 HTTP 耗时、引擎耗时、行数、结果摘要和状态。
- `benchmarks.json` 与 `chart.html` 展示同轮三库成绩，用于报告。
- `exchange.json` 仅保留 Spark 和 Neo4j。交给运行 API 的同学，核对版本后放到 `member_a/exchange/benchmarks.json`。A 页面会优先读 A 自带的 openGauss 记录，因此页面历史基准可能跨轮。答辩的同条件比较以本轮完整表为准。失败时不要拿旧记录补齐。

## 交付边界

`work/` 存放可重建的中间数据与本机环境，已忽略。以 [分工表](../../分工_修改版_复用既有ETL.md) 为准，B 建议占新增工作量 35%，最终以小组核定为准。B 的实验图可直接用于答辩，三库横向比较需要同版同轮结果。
