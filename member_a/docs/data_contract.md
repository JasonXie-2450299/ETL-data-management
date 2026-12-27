# Movies v1 · 三库数据契约

> 当前版本请读 [movies-v3 日期、主演和补录规则](../../docs/movies-v3.md)。本文保留 v1 口径。上一版见 [movies-v2 数据契约变更和核对办法](../../docs/修订版说明.md)，特别注意 Q11 与作品级评论的区别。

组员 A 提交的联调基线。本文与冻结文件同版，未代替 B、C 确认或签字。变更 ID、电影范围、评分分母、角色或查询含义时先更新版本，再整体重导，保留此前清单和结果。

## 1　数据交接

| 范围 | 正式数据 | 联调样本 |
|---|---:|---:|
| 包名 | movies-v1.zip | movies-v1-sample.zip |
| 清单组合键 | movies-v1 / v1 | movies-v1 / sample |
| API version | movies-v1 | movies-v1-sample |
| 作品 work_id | 15,578 | 8 |
| 商品及版本 | 21,918 | 20 |
| 去重后评论 | 1,291,792 | 8,285 |
| 人物身份键 | 43,863 | 25 |
| 作品、身份、角色组合 | 52,570 | 37 |
| 筛选审计范围 | 253,059 商品 | 标题含 Harry Potter 的 106 个候选 |

解压至 release，得到 v1 或 sample 目录。目录内 manifest.json 是机器可读的版本、来源、导出时间、口径、数量和校验结果。manifest.csv 便于逐表核查，SHA256SUMS 包括数据表及两个清单。正式版 manifest.json 的 SHA-256 为 `353cc71984a53be296503f3585fd10b81c15572e584bd858840f8634e4c2646b`。发布后以该文件内容及版本为准。不要把两种数据相加，也不要与上一次作业的宽口径明细相加。

上游是本地 MoviesDW_HW1 的四个 SQLite 库及已核验严格明细，访问方式为只读。分工材料中另一批次 18,109 部影片的数字没有用于本次结果。没有重新爬取页面，也没有用旧版电影映射替换本次结果。详见 [数据治理](governance.md)。

## 2　统一键与事实粒度

| 对象 | 交接文件 | 主键或唯一组合 | 说明 |
|---|---|---|---|
| 电影作品 | movies.csv | work_id | 对应各库业务 movie_id。值形如 imdb:tt0241527，另保留 imdb_id |
| 本地匹配簇 | work_mapping.csv | movie_id | mv_ 前缀，保留做溯源，同一作品允许多个匹配簇 |
| 商品及版本 | product_edition.csv | asin、edition_id 分别唯一 | product_id 对应 asin。每个 ASIN 一条发行挂牌，不能据此推定不同剪辑数 |
| 商品页面 | product_page.csv | asin | 同一商品仅一条最终选用记录。URL、HTTP、时间、响应哈希、快照引用与复核标记分别存储 |
| 评论事实 | reviews/part-*.jsonl.gz | logical_review_id | 用作 review_id。保留 source_review_id 与 record_number。work_id 与 asin 必须同时匹配商品表 |
| 人物 | identity.csv | identity_key | 作为三库业务 person_id，保留 imdb_director、context_matched、provisional 三种状态 |
| 署名溯源 | person.csv、identity_map.csv、person_alias.csv | 本地 person_id 映射 identity_key | 本地人簇到正式身份的交叉表。仅有姓名相同不能合并 |
| 演职关系 | work_credit.csv | work_id、identity_key、role | 每人每作每角色一行。local_person_count 保留归并前簇数 |
| 原始关系 | movie_person.csv、credit_evidence.csv、director_evidence.csv | 作品、人物、角色、署名来源 | 多份证据可指向一条关系，不通过证据表计算合作次数 |
| 类型 | movie_genre.csv | work_id、genre | 每个成员独立一行。缺类型保留作品，按类别统计不可直接求和 |
| 审计与重点溯源 | audit.csv、product_audit.csv.gz、harry_potter.csv、harry_potter_evidence.csv | 分类、ASIN、作品、候选 ASIN | 审计数据含排除项，不能全部作为电影事实导入 |

所有标识按 UTF-8 字符串精确读取，区分大小写，保留前导零。CSV 首行字段名，按标准引号、双引号转义和换行读取。CSV 的空字段表示缺失，版本属性中的 JSON 数组可在需要时展开。JSONL 一行一条记录，读取全部 gzip 分片，保留 null 和空正文的区别。HDFS 和 Neo4j 由 B、C 按需转换物理格式，转换前后核对版本、行数、键集合和分母。

## 3　口径

* **入选范围**　只接受唯一匹配 IMDb movie、能确定单片归属的商品。规范片名和同商品导演全名必须吻合，并有年份或相近片长佐证。类型冲突、时间异常、合集、电视剧、未决均排除。若作品年比最早有效评论年份晚超过 1 年，本版暂停入仓。相同 tconst 合并到一个 work_id。筛选事实按互斥六类发布。把 tv、collection、other、pending、non_movie 分别报告。
* **时间**　release_year 是 IMDb startYear，按年精度。电影月、季度和星期不可由本版推出。月、季度、星期查询全部使用 UTC 评论时间。time_unix 是秒，review_time_utc 带 Z，周一为 1、周日为 7。发售日期属于商品。日期未知不填 1 月 1 日。
* **评论与评分**　只纳入有效、同 ASIN 八字段完全相同折叠后的逻辑评论，保留最早原始序号。不同 ASIN 不按相似文本去重。未展开合集。score 在 1 到 5 之间。0/0 的 helpfulness_ratio 为空。均分为总分除以去重评论数，正式电影表存 6 位小数。Q08 采用该精度，比较含等号。没有评论时数量为 0、均分为 null，31 部无评论作品仍保留。
* **演职与主演**　导演、演员以导演或演员证据入库。演员关系按 actor 统计，角色顺序只代表来源署名位置。本次没有 IMDb 主演次序或真实 starring 标记。Q05 参演按不同作品计，主演结果为 null，不以零或前三名代替。若三人决定使用近似角色，另发带依据和算法版本的映射，不覆盖原始角色。
* **合作与关注度**　同一作品的演员身份键按字节序递增组成二人或三人组合，每部作品每组至多一票。导演与演员组合有方向，排除相同身份。热度取入选类型内组合各作品的去重评论数之和，不乘以商品、类型或署名数量。
* **情感**　Q15 使用 B 的 `en-body-count-v1`。每个 logical_review_id 对应一条 review_sentiment，label 取 positive、negative、neutral、unknown，method_version 标出规则版本。空文本或未命中词典记 unknown。按正文判定，星级不参与。详见[标签同步与验收](../../docs/Q15情感标签接入与验收.md)。
* **溯源**　固定正传 8 个 IMDb 作品键保存在清单的 potter_work_ids。按 edition_id 计挂牌版本、ASIN 计商品页。历史引用有快照路径或哈希也不能代表本次读过原字节。第一部两个页面见 Q12。分类和映射的来源行、规则、证据见 [治理报告](governance.md)。

## 4　查询与计时

[机器可读目录](query_catalog.json) 定义 Q01 至 Q14 的参数、缺省值、结果列和类型。[接口说明](api_contract.md) 指定请求方式和结果顺序。空结果返回空数组，未接入的引擎耗时及行数为 null。跨库比较时用身份或作品键打破并列，英文关键词按小写字面子串匹配，保留真实标点。非 ASCII 人名应优先按 identity_key 校对，关注排序规则差异。

默认基准采用相同参数一次预热、五次正式执行，报告每次耗时、算术平均、中位、最小和最大值。计时从驱动发出 SQL 到取回最后一行，包含传输和驱动解码，不含建连、HTML、HTTP、预热或执行计划采集。未清空缓冲区，不宣称冷启动结果。B 可单列 Spark 启动和调度成本。只有输入版本、参数、结果、预热、计时边界及环境均一致时才讨论三库优劣。B 的汇总放入 exchange/benchmarks.json，C 的接口按目录注册；不要在页面对缺失的耗时补零。

## 5　上线与交接状态

本地发布和关系库验收由 A 执行。给 B、C 交接两个数据包、版本清单和本目录文档。B 负责审核评论与性能定义，C 负责审核人物键、角色及接口，确认后再以同一版本进行三库联合测评。当前没有 B 或 C 的确认记录，不代填姓名、签字和实测数据。正式数据与评论正文须放在获授权的课程小组空间，禁止把数据提交到 Git。

