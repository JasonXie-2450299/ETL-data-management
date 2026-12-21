# B 和 C 的接入点

B 将与 movies-v1 同批、同查询、同参数的测量结果保存为 benchmarks.json。具体字段见 ../docs/api_contract.md。首次启动时没有文件也可以运行。页面只在参数匹配时选择该项。建议 B 只追加 spark、neo4j，避免覆盖 A 已测得的 openGauss 成绩。

C 可把 ../app/fastapi_adapter.py 内的 execute_one 注册为只读 openGauss 适配器。SQL 与参数校验由 A 维护。请向浏览器返回同一批次的真实结果、耗时和状态，缺少任何引擎时一致性为 null。

三个引擎共同验收的最小案例见 ../docs/query_catalog.json 与 ../results/opengauss/sample/reference_results.json。后者仅适用于样本版。正式结果以 ../results/opengauss/v1/reference_results.json 为核对基线。

