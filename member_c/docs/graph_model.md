# Neo4j 图仓库设计

## 数据版本与边界

图仓库读取 A 发布并校验的 `movies-v1` 或 `movies-v1-sample` 数据目录。Neo4j 中保存单一 `DataRelease` 节点记录版本。样本与正式版不允许混装。唯一标识沿用共同契约中的 work_id、edition_id、ASIN、identity_key 和 logical_review_id。

## 图模型

```text
(Movie)-[:HAS_EDITION]->(Edition)-[:LISTED_AS]->(Product)
(Product)-[:HAS_SOURCE_PAGE]->(SourcePage)
(Review)-[:REVIEWS_PRODUCT]->(Product)
(User)-[:WROTE]->(Review)
(Person)-[:CREDITED_ON {role}]->(Movie)
(Movie)-[:IN_GENRE]->(Genre)
(AuditCategory)
(PotterWork)-[:DESCRIBES]->(Movie)
(SourcePage)-[:EVIDENCE_FOR]->(Movie)
(DataRelease)
```

评论以独立 Review 节点保存，便于按 UTC 年月季度星期、评分和版本路径查询。版本与商品页拆开表示，避免把同一电影、商品 ASIN、发行版本和网页快照混作一个实体。来源页保存哈希、URL、抓取状态和证据字段。正式包只提供历史快照引用，本次没有复核原始 HTML。

## 约束和索引

`schema.cypher` 为 Movie、Edition、Product、Person、Genre、Review、User、SourcePage、AuditCategory、PotterWork 和 DataRelease 建立业务键唯一约束。`optimize.cypher` 单独建立上映年份、规范化片名、人名、评论时间、评论年份和评分索引。导入关系使用 MERGE，角色作为 CREDITED_ON 关系属性。

## 查询与计时

`queries.py` 提供 Q01–Q15 的参数化 Cypher。查询名称、参数范围、字段和 JSON 类型继续使用 A 的机器目录。`reader.py` 计时覆盖 Cypher 执行和完整结果拉取，不含 Neo4j 建连、预热及网页渲染。Neo4j 的驱动整数会显式转换为 Python int，分数和均分转换为 float，空主演及三人组合列保留 null。

[索引对照实验](../results/neo4j/movies-v1/报告.md)在提交 `eb05651` 上完成，只覆盖 Q01–Q14。[离线复核](../results/neo4j/movies-v1/README.md)可直接在当前版本运行。复跑历史实验时请先将材料目录复制到单独检出的旧版工作区同一路径，旧提交本身不含这批实验文件。其环境记录按原 Windows 工作区计算源码摘要，图模块原文件使用 CRLF 换行。

[Q15](../../docs/Q15情感标签接入与验收.md) 后续增加。按逻辑评论键装载情感属性后，按作品预计算正面评论数。标签版本和总数核对通过后才允许读取，单独计时不参与上述索引对照。

## 优化方向

- 先用业务键唯一约束避免重复实体并为常见键查找提供索引。
- 图遍历优先从 Movie、Person、Genre 等受约束节点出发，避免把全图笛卡尔积用于演员合作统计。
- 合作组合按 identity_key 字典序组成无序组合，每部电影每组只计一次。
- 可对 Q09、Q13、Q14 使用 PROFILE 对比基础遍历与按身份键预聚合的持久化关系。预聚合额外占用空间，并把构建时间单独记录，不能从查询耗时中隐去。
- 对当前 15,578 部作品、约 129 万评论，图数据库可能不如 Spark 的全量扫描。Neo4j 的主要优势是人物和作品多跳关系，不预设它在所有查询上最快。

`graph/bench.py` 默认对 Q01–Q14 做一次预热和五次正式运行，按 baseline、optimized 阶段分别保存 JSON。报告的 `explain` 字段保留计时之外采集的 EXPLAIN 计划。若要分析实际行数和 DB hits，可在 Neo4j Browser 对代表性语句另行执行 `PROFILE`。

## 质量检查建议

验收工具校验唯一的发布记录、完成状态、文件内容指纹、11 类业务节点及 9 类关系数量。SourcePage 按商品页和候选证据的 ASIN 并集计数，只有匹配到已入库电影的证据才建立 EVIDENCE_FOR。缺少用户编号的评论不创建 WROTE。总量核对不能发现数量相抵的错连，建议另抽查原始 ASIN 和作品编号。

## Q15 正面评价电影

按逻辑评论键匹配 Review.review_id，写入 Review.sentiment。标签导入过程中 DataRelease.sentiment_stage 为 loading。校验四类数量后，沿 Review → Product ← Edition ← Movie 先按商品汇总正面评论，再按电影求和。写入 Movie.positive_reviews，检查汇总守恒，并在同一事务标记 complete、方法版本及 CSV 摘要。失败后可用同一包重跑，未完成时 Q15 不对外提供结果。查询只扫描电影并排序，预处理代价单独发生。

正式版 Q15 的[执行计划与五轮记录](../results/q15/neo4j.json)独立于原 Q01–Q14 实验。详见[接入与验收](../../docs/Q15情感标签接入与验收.md)。
