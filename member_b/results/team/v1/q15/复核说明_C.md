# Q15 联测复核说明

组员 C 对 B 交付的原始联测 ZIP 独立复核。正式数据版本为 movies-v1，轮次为 team-v1-3d84dfe18f4f4d919da409bb60cb554e。

- environment.json、raw.json 和 benchmarks.json 的版本、轮次、执行阶段和时间一致。
- 参数为 min_positive=1、limit=20。包含 1 次预热和 5 次正式请求。六次均为 matched、consistent=true。
- openGauss、Spark SQL、Neo4j 每次均返回 20 行，18 份引擎响应的结果摘要一致。
- 各库 5 次正式中位耗时分别为 1,259.799 ms、3,367.9288 ms、8.508 ms。
- openGauss 导出的 20 行 CSV 顺序、作品编号、片名和正面评论数与 Spark 参考结果逐项一致。
- 该轮只运行 Q15，all_defaults_matched=false 符合预期，原 Q01–Q14 成绩未被覆盖。

此复核检查归档证据，不表示 C 在本机重新启动并计时三库。
