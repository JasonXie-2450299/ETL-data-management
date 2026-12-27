# movies-v3 数据交接与验收

使用组内分发的 `movies-v3.zip`，解压到 `member_a/release/`。应看到 `member_a/release/v3/manifest.json`。文件大小为 384,715,039 字节，SHA-256 为 `16be2d555c9e0083b481fd9a62231574371cd5742951195c0e763fa62bfc7800`。Git 保存代码、[数据清单](../member_a/results/manifests/v3/manifest.json)、[包校验记录](../member_a/deliverables/release_verification.json)和汇总结果。原文评论、外部整库、逐行证据通过组内包分发。

## 变更与证据

| 项目 | 旧版 movies-v2 | 新版 movies-v3 |
|---|---:|---:|
| 作品 | 15,578 | 15,578 |
| 有日级发行日期 | 0 | 14,959 |
| 有主演证据的作品 | 0 | 13,860 |
| 明确的主演关系 | 0 | 51,704 |
| 电影商品页 | 21,918 | 22,213 |
| 待确认商品 | 206,195 | 205,900 |
| 商品内去重的电影评论观测 | 1,291,792 | 1,311,922 |
| 作品内去重的评论事实 | 645,264 | 645,456 |
| 正面评论 | 342,096 | 342,181 |

**日期。** [筛选脚本](../member_a/tools/add_dates.py)通过 IMDb 作品号关联。优先同年日级资料，先用 [TMDB 快照](https://huggingface.co/datasets/ada-datadruids/full_tmdb_movies_dataset/blob/13ba9f3a87c60eaa07b235e1cfd2e16cc1c9105c/TMDB_movie_dataset_v11.csv)，其次用单一实体、有地区与参考来源、无发行格式限定且日期唯一的 [Wikidata P577](https://www.wikidata.org/wiki/Property:P577)，再取 [IMDb 扩展数据](https://github.com/wesleybeckner/technology_explorers/blob/main/assets/imdb_movies.csv) 的 date_published。同年没有合格记录时，接受 TMDB 或 IMDb 明确到日、相邻年份的发行记录并保留差异。最终三种来源分别提供 14,499、56 和 404 部。629 部日期年份与电影年份相邻。

`release_evidence.csv` 记录原年份、候选日期、采用的来源与原始定位，`movies.csv` 用 `precision=day` 标记入选日期。这些日期受市场与发行方式影响，不能统称全球首映。只有年份、日期无效、可能是 1 月 1 日占位或存在较大年份冲突的 619 部，保留年精度。没有用评论日或商品发售日补空值。

**主演。** [增强脚本](../member_a/tools/add_stars.py)先取 [IMDb 分类型数据的 star 与 star_id](https://www.kaggle.com/datasets/rajugc/imdb-movies-dataset-based-on-genre)，未覆盖作品再使用 [MovieLens 扩充数据的 stars](https://huggingface.co/datasets/krishnakamath/movielens-32m-movies-enriched)与 [GroupLens 编号映射](https://grouplens.org/datasets/movielens/32m/)。两者是第三方名单，分别贡献 46,163 和 5,541 条。以同一电影的 [IMDb 人物号、演员角色与姓名](https://data.imdb.com/non-commercial-datasets/)复核，跳过不唯一或有身份冲突的候选。单独出现在主要演职表中不能证明主演。证据在 `starring_evidence.csv`。每条主演关系都对应一条参演关系。Q05 按作品去重，主演数反映已核实的下界，缺证返回空值。1,718 部作品仍没有可用主演标签。

**漏配。** [复核规则与测试](../upstream/rematch/README.md)仅恢复原有作品的商品页。规整片名后须唯一对应一部影片，并核对导演、演员、片长、标题年份、首评时间、原页摘要及冲突记录。只接纳通过检查的 ASIN，不把同一旧簇的其它商品一并转正。295 页对应 254 部作品，其中 293 页有至少两名演员佐证，另 2 页以一名演员、明确年份和完全相同片长核对。未确认商品继续单列。

[重算脚本](../member_a/tools/restore_pages.py)读取原始有效分片和评论索引。20,130 条恢复观测中 19,938 条可归到已有代表评论，净增 192 条。旧版的 645,264 条事实和旧关联行原样保留，见[逐条核验](../member_a/results/manifests/v3/lineage_check.json)。在 `rematch_evidence.csv` 查 `B00003CXI0` 可复核《魔法石》的导演、152 分钟片长和 4 位演员。该片由 2 个商品页增至 3 个，仍只有 2 条作品级评论。八部正传现有 21 个商品页、3,325 条作品级评论。

## 查询和实测

- Q01 使用原始电影年份，Q02 使用评论时间。Q16 使用具体发行日，按日期中的年份筛选，支持月、季度和星期，星期一为 1。2001 年的三种分组均汇总为 454 部。四个季度分别为 97、99、131、127 部，星期二有 40 部。[实际分组结果](../member_a/results/opengauss/v3/release_dates.json)
- Q05 默认 Tom Hanks 的参演和有证据的主演作品均为 33 部。Q11 仍按 ASIN 审计，Q12 查看商品页溯源，Q15 需同版标签。查看 [openGauss 检查](../member_a/results/opengauss/v3/qa.json)、[优化对比](../member_a/results/opengauss/v3/comparison.json)、[B/C 离线核对](../member_b/results/v3/offline_regression.json)。
- [项目报告](项目报告.pdf)第 7 页是原版 Q01–Q14 三库同轮实测，第 9 页为原版 Q15 独立轮次和 v3 变更。v3 已做 openGauss 实际装载、查询和优化测试。Spark 和 Neo4j 的输入、接口与离线答案已校验，两套服务的全量实测和同轮三库计时尚未执行。

## 使用发布包

以下命令从仓库根目录运行。先完成 [WSL/openGauss 环境配置](../member_a/env/README.md)，默认使用独立模式 `movies_a_v3`，不要复用原模式。首次 QA 校验关系表，最后一次还会核对已装载的正面标签。

```bash
python3 -B member_a/tools/release.py --verify member_a/release/v3
python3 -B member_b/rebuild_labels.py v3
~/.local/movies-a/control.sh start
bash member_a/env/warehouse.sh load --edition v3
bash member_a/env/warehouse.sh qa --edition v3
bash member_a/env/warehouse.sh sentiment --edition v3
bash member_a/env/warehouse.sh bench --edition v3 --runs 5
bash member_a/env/warehouse.sh qa --edition v3
bash member_a/env/warehouse.sh serve --edition v3 --port 8767
```

已装载的 Windows 机器可直接双击 [start-v3.cmd](../member_a/start-v3.cmd)。三库联测先按 [B 的说明](../member_b/README.md) 和 [C 的说明](../member_c/README.md) 分别导入同版，再运行 `python -m member_c.api --dataset movies-v3 --port 8781`。测试补充脚本可单独下载 [三脚本离线包](../member_a/deliverables/a_submission/pentaho_supplement/supplement-tests.zip)。

## 从上一版重建

重建需组内原始快照，日常查询不需要。保留 v2，目标目录不存在时运行。使用 Python 3.11 以上，读取 Parquet 这一步另需 PyArrow。假设 `../inputs` 保存下列快照及上次的 IMDb 演员子集与 Wikidata 批次。草稿目录可自定，文件名保持不变，源和版本见[输入指纹](../member_a/docs/v3_sources.json)。Wikidata 的批次快照已冻结，重新联网获取可能发生变化。

```bash
W=../inputs
M=member_a/release/v2/movies.csv
python -B member_a/tools/extract_tmdb_dates.py "$M" "$W/tmdb.csv" "$W"
python -B member_a/tools/extract_imdb_dates.py "$M" "$W/git-imdb.csv" "$W"
python -B member_a/tools/extract_stars.py "$M" "$W/stars_source.zip" "$W/actors.csv" "$W/stars.csv"
python -B member_a/tools/extract_ml.py "$W/links.csv" "$W/ml_stars.parquet" "$W/actors.csv" "$W/stars.csv" "$W/ml_extra.csv"
python -B upstream/rematch/recheck.py ../数据仓库小组数据包/MoviesDW_HW1 member_a/release/v2 "$W/actors.csv" "$W/rematch"
python -B member_a/tools/build_v3.py --group ../数据仓库小组数据包 --tmdb "$W/tmdb_dates.csv" --imdb "$W/imdb_dates.csv" --wd "$W/wikidata" --actors "$W/actors.csv" --stars "$W/stars.csv" --extra "$W/ml_extra.csv" --match "$W/rematch"
python -B member_a/tools/check_v3.py --group ../数据仓库小组数据包
```
