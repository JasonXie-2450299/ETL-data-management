# movies-v1 同批次上游 ETL

本目录补交正式仓库所用的作业 1 转换程序。它从已采集的 Amazon 商品候选字段、SNAP 评论分片和当批 IMDb 数据出发，生成 `MoviesDW_HW1` 的四个 SQLite 库与 `warehouse_ready`。组员 A 的 [release.py](../member_a/tools/release.py) 再生成三库共享的 v1。旧的独立批次 ZIP 不参与这里的核验。

## 先核实既有数据

以下命令从仓库根目录运行。使用 Python 3.11 及以上标准库，原项目在 Python 3.14 上运行。保留断言，不用 `-O`。全程离线。数据单独保管，Git 中只有代码、模板和哈希。

```powershell
python -B upstream/test_upstream.py
python -B upstream/hw1_fix/films/test_films.py
python -B upstream/hw1_fix/run_etl.py --plan
python -B upstream/check_batch.py --root .. --mode published
```

`--root` 指向包含 `数据仓库小组数据包` 的目录。上例假设它与仓库并排，也可使用其他本地路径。默认指向 `upstream/`。四个模式均为只读。

| 模式 | 需要的本地数据 | 核验内容 |
|---|---|---|
| `published` | Full 清单与原版 HW1 四库及入仓目录 | 对照[正式 v1 清单](../member_a/results/manifests/v1/manifest.json)核查六项来源，再核查入仓目录 26 项摘要 |
| `source` | Full 整包、IMDb 三表及其元数据 | 对照 [batch.json](batch.json) 锁定 Full 清单，核查其 111 个文件、SNAP 源编号与 IMDb 输入 |
| `archive` | source 加 task1、task6、task8 归档 | 额外核查八项历史输入，以及任务 8 索引记录的 1,583 对任务 1 分批文件 |
| `all` | 上述全部 | 依次执行所有核验 |

原始 SNAP 来自 [Stanford SNAP Movies](https://snap.stanford.edu/data/web-Movies.html)。可选的 [check_acquisition.py](check_acquisition.py) 从已保存的任务 1 批次按 32 批一组重建 Full 评论行，检查八字段、原文摘要、空摘要警告及隔离记录。省略 `--part` 会遍历全部分片。若另有原始压缩文件，可附加 `--snap 路径/movies.txt.gz` 验证源文件字节数与 SHA-256。[check_replay.py](check_replay.py) 从一个 Full 分片在内存中重算评论索引，并和原版 HW1 按源序号逐项比较。

```powershell
python -B upstream/check_acquisition.py --root .. --part 6
python -B upstream/check_replay.py --root .. --part 6
```

连续编号 7,911,696 对应解析片段。原始文件中有 12 对拆开的片段，将它们配对后为 7,911,684 条。原件与候选重组记录均留在隔离区。原始解析器及首次 Amazon 抓取和打包程序未保存在这批源码内，不能单凭 SNAP 压缩文件生成整包。商品入口是 `products/products_with_candidates.jsonl.gz`，含初采和补采合并结果、ASIN、字段候选、快照标识与摘要。仅有旧标题 CSV 或 v1 导出目录无法替代这些证据。

## 在独立副本中重建

在干净仓库副本中放入下列私有输入，给新生成的库、导出和临时排序预留至少 10 GB，另计源数据。不要将已有正式库放入重建目录。

```text
upstream/
  数据仓库小组数据包/
    MoviesDW_Full/                 # 整包，含 manifest.json、products、reviews、audit 等
    MoviesDW_HW1/                  # 运行后生成
  hw1_fix/imdb/
    title.basics.tsv.gz            # 同目录保存 title.basics.json
    title.crew.tsv.gz              # 同目录保存 title.crew.json
    name.basics.tsv.gz             # 同目录保存 name.basics.json
```

IMDb 来自[非商业数据集](https://data.imdb.com/non-commercial-datasets/)，表版本、来源和摘要见 `batch.json` 的 `imdb`。每日更新的文件不能替代该历史批次。以下默认模式直接读取 Full，无需任务 1、6、8 的旧数据库。原任务 3、4、6、7、8、9 仅保留本处理流程使用的函数，任务 5 演职处理见 `hw1_fix/people/`。

```powershell
python -B upstream/hw1_fix/run_etl.py --rebuild
python -B upstream/hw1_fix/pack_ready.py
python -B upstream/数据仓库小组数据包/MoviesDW_HW1/warehouse_ready/verify.py
```

如保留了任务 1 的 `task1/batches/` 和 `batch.json` 中 `legacy` 列出的文件，按其相对路径放到 `upstream/`。第一条命令可改用 `--rebuild --archive`，沿用原任务 8 严格去重分组和任务 6 最早评论见证。默认模式从 Full 逐条重算，以 Full 分片路径和行号定位，历史任务 1 定位列留空。两种模式分别使用独立工作目录。

| 阶段 | 处理规则与输出 |
|---|---|
| 评论 | 7,849,510 条有效记录、62,186 条隔离记录。八个原始字段完全相同才在同一 ASIN 内折叠，逐项复查 5,034 对，写入 `review_layer/reviews.sqlite` |
| 商品与人物 | 根据 ASIN、HTTP 状态、详情与快照摘要对齐 253,059 个商品，其中 212,673 个有成功详情。区分电影、非电影和待确认，保留人物署名证据。输出 `film_layer/films.sqlite` 与 `people_layer/people.sqlite` |
| 作品 | 片名和导演加年份或片长佐证，冲突候选暂缓。最早有效评论仅作时间约束，不补造具体上映日。输出 `integration/warehouse.sqlite` |
| 导出和治理 | 按作品、商品复读核对计数与均分，保留字段血缘、版本和人物证据。v1 目标为 15,578 部作品、21,918 个单片商品、1,291,792 条商品口径评论 |

日志位于 `upstream/hw1_fix/runs/`。中断后留在原重建副本，核对失败阶段及暂存文件，再用 `--rebuild --from-stage 阶段名` 恢复，历史模式仍需带 `--archive`。每次均会先核对输入。只有评论按分片提交，其他阶段可能需要完整重跑。避免在原版上启动恢复命令。

## 接回共享发行

在没有旧输出的副本中运行以下命令。若使用既有的归档输入，可将第一行改指向已核验的 `../数据仓库小组数据包`。

```powershell
$env:MOVIESDW_GROUP = (Resolve-Path -LiteralPath 'upstream/数据仓库小组数据包').Path
python -B member_a/tools/release.py
python -B member_a/tools/release.py --verify member_a/release/v1
```

`MOVIESDW_GROUP` 只指定组员 A 发布程序的读取目录。重新构建会记录新的运行时间、SQLite 文件摘要和脚本版本。`published` 用来认证历史原件。新建的候选批次应单独保存并按业务键对账，不得替换已冻结清单。后续 [build_v2.py](../member_a/tools/build_v2.py) 以已核验的正式 v1 和单独的演员证据为输入，按作品重新统计评论并整合身份。此处的数字均为 v1 上游口径。
