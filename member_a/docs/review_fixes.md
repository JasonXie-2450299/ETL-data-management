# 组员 A 代码复测记录

在 openGauss 6.0.1 中新建两个独立的测试 schema，分别装载样本版和正式版。样本重复装载后仍有 8,285 条评论。正式版在第一片提交后暂停，续跑时复用第一片，最终共 1,291,792 条评论。测试结束后移除临时 schema。原来的两套仓库继续保留。

| 审核项 | 修复和验证 | 记录 |
|---|---|---|
| A1 首次装载 | 打开可写连接前检查冻结清单、版本、文件集合、列顺序与 SHA-256。模拟缺清单、错版本、改清单、换分片、多分片、表头错序，均在建表前拒绝。 | [装载回归](../tests/test_release.py) · [正式版续传](../results/opengauss/v1/load.jsonl) |
| A2 历史性能图 | 按来源、版本、轮次、阶段、查询和参数分组。模拟三库分别为 111、222、333，删除本轮第一项后只显示后两项，未补入本机的 0.56。这四个值仅供测试。 | [页面测试](../tests/test_history.js) · [交接格式](api_contract.md) |
| A3 Q11 并列 | 按商品数降序、原始分类码升序。反向插入后仍是“明确非电影”先于“其他”。样本与正式版各 14 项有序结果均与 SQLite 对照一致。 | [SQL](../sql/queries.sql) · [逐项结果](../results/comparison_reference.json) |
| A4 质量检查 | 两个版本正常数据均通过 12 条 SQL 检查。分别制造页面缺字段、缺版本、空均分、Unix 秒偏移、缺分类、正传证据冲突，每项均检出 1 条异常，回滚后均为 0。 | [openGauss 样本](../results/opengauss/sample/qa_rollback.json) · [正式版](../results/opengauss/v1/qa_rollback.json) · [SQLite](../results/qa_releases.json) |
| A5 优化对照 | 两版均从空库一次完成两个阶段，每阶段预热 1 次、正式运行 5 次。4 条优化对照均通过。另测 3 次对 5 次、跨轮、历史环境缺失，条件不可比时不输出加速比。 | [样本对照](../results/opengauss/sample/comparison.json) · [正式版对照](../results/opengauss/v1/comparison.json) · [回归测试](../tests/test_bench.py) |
| A6 容错 | 无效或重复记录单独排除，响应返回排除数，日志标记文件和序号。损坏的交换文件不会遮住本机有效成绩。 | [接口测试](../tests/test_history.py) |

浏览器实测覆盖正式库 14 个查询、基准页、CSV 导出、来源详情和 390 像素窄屏。[页面验收](../results/opengauss/browser/report.json)记录了测试项目和脚本错误。

## 联调前的约定

- B 从同轮的完整汇总中提供三个引擎的记录，携带 `run_id`、`phase` 和数据版本。C 保留这些字段并按原始类别码处理 Q11 并列。三库同时在线的正式联测仍待进行。
- 正面评论需要同版本、可按 `logical_review_id` 关联的情感标签及方法版本。现有演示汇总未用于正式版。当前保留 14 项共同查询。
- 上映时间只有年份，Q02 统计 UTC 评论日期。缺乏可靠主演证据时，Q05 的主演数返回空值。
