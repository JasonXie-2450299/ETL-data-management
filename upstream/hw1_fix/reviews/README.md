# 作业 1 评论处理与复核

本目录为增量补充。数据库仅保存定位、规范字段、映射和证据。正文与显示名仍在同级原包 `MoviesDW_Full/reviews`，请保留原文件及目录名。附带读取脚本只使用 Python 3.11 以上标准库。查询无需原任务工程。

## 从哪里读

在本目录打开 `reviews.sqlite`，可直接执行 `examples.sql`。完整正文、原字段和清洗前后差异按源序号或完整的 `source_review_id` 读取，例如

```powershell
python -B read_review.py 1
python -B read_review.py 1106517
python -B read_review.py 415
```

前两条仅读取数据库和原包。最后一条还会复核项目里的任务 1 分批记录，并取回原文件行号和解压后字节区间。脚本每次核对分片 SHA-256、行号及记录号。原始的八项文本值见 `raw_fields`，展示清洗见 `cleaned_fields`。对有效记录重新序列化的字节哈希比对结果见 `raw_bytes_match`，不一致时应查任务 1 批次。隔离记录另保留原始字节的 Base64。

| 查询入口 | 用途 |
|---|---|
| `review` | 全部 7,911,696 个原始解析片段，含源 ID、用户、商品、票数、评分、Unix 秒与 UTC、分片相对路径及行号 |
| `review_mapping` | 原始 ID、逻辑 ID、保留序号与处理状态 |
| `review_reassembled` | 7,911,684 条按候选边界重组的记录，含隔离，不作为评分事实 |
| `review_clean` | 7,844,476 条有效且去重的记录，可按 ASIN 关联已识别单片 |
| `reviewer` | 按非空用户原始 ID 汇总，889,176 个用户，其中有效记录涉及 886,304 个用户 |
| `review_field_lineage` | 指定 record_number 和 target 查询字段规则、来源键、记录哈希及两级定位，不建议无条件导出 |
| `asin_stats` | 253,059 个商品的评论计数与去重前后评分，含商品详情可用标记 |
| `quality_issue`、`cleaning_delta` | 异常标记及显示清洗差异。同一记录可能同时触发多种异常，勿将标记次数直接相加 |
| `shard`、`batch`、`metadata`、`etl_run` | 两套分片位置、SHA-256、规则版本、执行与断点记录 |

## 统计差额和处理依据

1. 原始分批解析得到 7,849,510 个有效片段及 62,186 个隔离片段。检查所有隔离记录后发现，12 条缺 ASIN 的片段都紧跟缺少后五字段的片段。前段止于 profileName，后段首行无字段标签，随后恰好包含剩余五字段。两段之间有一个单字节间隔，行号中间只隔一行。两段互补，支持显示名跨行造成误切分的解释。
2. `split_candidate` 保存 12 组前后片段、字节区间和判定依据，`review_reassembled` 保留前片段编号，并额外列出后片段编号。在读取脚本中可看到八字段候选。原分隔字节没有保存在片段内，故显示名换行仅为展示恢复，重组候选仍留在隔离区，不用于评分。24 个原片段均保留。重组后有效 7,849,510 条与隔离 62,174 条合计 7,911,684 条。
3. 任务 8 的严格规则只合并有效且身份可靠、原始 ASIN、用户、显示名、票数、评分、时间、摘要及正文全部相同的记录。原始序号最小者作为代表，4,465 组中有 5,034 个重复项，不跨商品自动合并。对未满足去重条件的记录，以源 ID 区分。逻辑 ID 继承任务 8，详见 `review_views.sql`。
4. 43 条有用票数大于总票数的记录留在隔离区。1,991,726 条 0/0 票数的比值为 NULL。有效记录的评分均在 1 至 5 之间，评论时间为 Unix 秒转 UTC；不将评论日期当作上映日期。
5. `review_clean` 仅排除隔离和完全重复的多余记录。计算电影评分时还需使用可靠的商品与单片对应关系，排除合集和未确认商品，避免按商品的多对多关联重复贡献评分。商品均分按有效评分的条数加权，勿对不同商品的均分再做简单平均。

## 来源与复现

上游 SNAP 介绍页为 https://snap.stanford.edu/data/web-Movies.html 。任务 1 报告登记的下载地址为 https://snap.stanford.edu/data/movies.txt.gz ，本地记录的下载时间为 2026-10-14 19:18:10（UTC+8），源文件 3,321,791,660 字节，解析程序版本 1.0.0。原始压缩文件不在本包内，本次核验基于原分片及其清单，没有重新下载原文件。源文件 SHA-256 和初次抽取的运行时间见原包 `audit/review_source.json`。任务 8 只复用核验过的评论、异常和清洗结果，未引入旧的电影映射。

从仓库根目录运行 `python -B upstream/hw1_fix/run_etl.py --rebuild`，具体输入见 upstream/README.md。默认从 Full 分片重算，按分片和行号定位。仅历史归档模式会读取旧任务 8 索引和原始 task1 文件，提供额外的 task1_path、task1_line 和 task1_sha256。

`build_review.py` 逐分片提交。随后 `audit_reviews.py` 和 `review_views.sql` 检查异常及建立视图，`verify_lines.py` 逐行核对有效评论的定位及重复项。审计见 `review_audit.json`、`valid_line_checks.json` 和 `query_test.json`。
