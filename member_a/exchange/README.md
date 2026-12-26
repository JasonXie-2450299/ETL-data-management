# B 和 C 的接入点

B 将同一轮的 openGauss、Spark、Neo4j 完整计时写入 benchmarks.json，并附相同的 run_id、phase 和 version。组内以完整的 results/team/<版本>/benchmarks.json 为来源。文件格式见[接口契约](../docs/api_contract.md)。缺测项留空，A 的本机历史在独立选项中展示。没有交换文件时可单独运行。

C 可把 ../app/fastapi_adapter.py 内的 execute_one 注册为只读 openGauss 适配器。SQL 与参数校验由 A 维护。请向浏览器返回同一批次的真实结果、耗时和状态，缺少任何引擎时一致性为 null。

三个引擎共同验收的最小案例见 ../docs/query_catalog.json 与 ../results/opengauss/sample/reference_results.json。后者仅适用于样本版。正式结果以 ../results/opengauss/v1/reference_results.json 为核对基线。

