# 电影数据仓库 · 组员 A

**[movies-v3 运行与复核](../docs/movies-v3.md)**　重新导入 v3 后双击 [start-v3.cmd](start-v3.cmd)，在 8767 端口查看 Q05 主演数、Q12 哈利波特新增商品和 Q16 发行日期。原有启动脚本继续用于历史库。另有[独立补充测试包](deliverables/a_submission/pentaho_supplement/supplement-tests.zip)，可在仅下载测试目录时使用。

**[movies-v2 运行说明](../docs/修订版说明.md)**　新版采用作品级评论和经核实的演员身份。已装载 v2 的机器可双击 [start-v2.cmd](start-v2.cmd) 或使用 `bash member_a/env/warehouse.sh serve --edition v2 --port 8766`。下文 `start.cmd`、样本和 v1 试验保留旧版口径。

**补充测试**　[完整上映日期与主演身份的可行性评估](deliverables/a_submission/pentaho_supplement/supplement_feasibility.md)　[全量统计和回归结果](deliverables/a_submission/pentaho_supplement/supplement_feasibility.json)。候选数据未写入 movies-v1。

**从 GitHub 克隆后**　先读 [B、C 交接说明](deliverables/交接说明.md)。仓库已包含工程源码，可跳过工程 ZIP 的解压步骤。组内数据包需另行取得。首次预览请按[仓库首页](../README.md)的样本命令操作。

**本机演示**　访问 [电影查询工作台](http://127.0.0.1:8765/)。如果服务已关闭，双击 [start.cmd](start.cmd)，看到网址后打开浏览器。窗口要保持开启，按 Ctrl+C 可停止该查询进程。数据库没有设置开机自启。已有正式库无需重复装载。

**交付入口**　[打开综合报告](docs/report.html)　·　[模型与 ER 图](docs/model.md)　·　[性能实验](docs/relational_report.md)　·　[数据治理](docs/governance.md)　·　[答辩演示](docs/demo.md)

## 交给 B 和 C 的材料

| 文件 | 用途 |
|---|---|
| member-a-project.zip | 解压得到 member_a。包含工程、报告、测试结果、执行计划和清单副本，不含源数据库及评论分片 |
| movies-v1-sample.zip | 八部哈利波特正传的 20 个商品及 8,285 条评论。先用它验证导入和接口 |
| movies-v1.zip | 15,578 部电影、21,918 个商品、1,291,792 条去重评论。正式三库导入只用这一份 |
| [release_verification.json](deliverables/release_verification.json) | 两个数据包的 SHA-256、体积、记录数与内部校验结果 |

数据 ZIP 另行提供。本机上述文件在 deliverables 目录。将工程 ZIP 解压后，把两个数据 ZIP **分别解压到同一个 member_a/release 目录**，确认直接得到 release/sample/manifest.json 和 release/v1/manifest.json。样本是正式集的子集，不能重复导入。不要通过 Git 分发原始数据或凭据。共享位置及团队确认由小组决定，当前文件均在本地。

先阅读[共用数据契约](docs/data_contract.md)与[接口说明](docs/api_contract.md)。分工文档给出的单库和 18,109 部电影是复核基线。本机使用上一作业 MoviesDW_HW1 里四个只读 SQLite 库和严格入仓明细，另从 MoviesDW_Full 回查提取证据。详见治理章节。A 的测试库与性能结果可供联调，不代替三人确认和正式三库比较。

## 从交付包复现

下列命令从解压后的 member_a 目录在 Windows PowerShell 执行。Python 3.11 以上，业务程序仅用标准库和 openGauss 的 libpq。保留原始工程归档，复测会刷新当前副本的 results。请使用普通模式运行 Python，避免关闭断言。

### 1　验证发布数据

~~~powershell
python -B tools/release.py --verify release/sample
python -B tools/release.py --verify release/v1
~~~

每份目录均有 manifest.json、manifest.csv 和 SHA256SUMS。正式版包含 29 个数据文件，样本含 20 个。若需从上一次作业重新构建，请在含原始数据的独立工程副本按[治理章节](docs/governance.md)运行 python -B tools/release.py 和 python -B tools/release_pack.py。验证已有数据包不需要原始数据库。装载器会在打开可写连接前再次核对版本、数据集、冻结清单摘要、文件集合、列顺序与 SHA-256。缺少任一文件、错放数据包或新增分片都会中止装载。

### 2　准备 openGauss

本机已完成部署。新电脑按 [WSL 环境步骤](env/README.md)建立实例。默认数据库 movies_a，样本与全量分别存入 movies_a_sample 和 movies_a_v1。数据及登录文件留在 WSL 用户私有目录。不要将认证文件打包。

~~~powershell
wsl.exe -d Ubuntu -- bash -c '~/.local/movies-a/control.sh start'
wsl.exe -d Ubuntu -- bash env/warehouse.sh ping
~~~

### 3　装载、优化和验收

~~~powershell
wsl.exe -d Ubuntu -- bash env/warehouse.sh load --edition sample
wsl.exe -d Ubuntu -- bash env/warehouse.sh bench --edition sample --runs 5
wsl.exe -d Ubuntu -- bash env/warehouse.sh qa --edition sample
wsl.exe -d Ubuntu -- bash env/warehouse.sh load
wsl.exe -d Ubuntu -- bash env/warehouse.sh bench --runs 5
wsl.exe -d Ubuntu -- bash env/warehouse.sh qa
wsl.exe -d Ubuntu -- bash env/warehouse.sh pair
wsl.exe -d Ubuntu -- bash env/start-ui.sh 8765
~~~

- 新库首次 load 可附加 --pause-after 1。重新执行不带暂停选项的 load 时按分片摘要跳过已提交内容。相同版本下的来源变动会被拒绝。请勿并发装载。
- 首次 bench 在基线状态测量四条查询，再建索引及两张汇总表，运行全部 14 条查询。基线和优化结果各有独立的环境快照。已有优化库再次计时会获得新的 run_id，保留原基线供核对结果，跨轮或环境条件不同均不计算加速比。需要成对测量时，用同一发布包在空 schema 一次完成两阶段。
- qa 运行 12 项异常检查、3 项故意错误并回滚、默认查询及边界测试。pair 额外评估临时演员合作汇总，执行后回滚。结果见 [results/opengauss/v1](results/opengauss/v1/)。
- [sql/queries.sql](sql/queries.sql) 使用命名参数，参数边界、转义和动态条件在 app/catalog.py。实际优化 SQL 和绑定值记录于 [benchmarks.json](results/opengauss/v1/benchmarks.json)。执行计划文件名带 baseline 或 optimized。
- 希望在正式库之外演示样本时，可使用 wsl.exe -d Ubuntu -- bash env/warehouse.sh serve --edition sample --port 8767。

### 4　回归测试与本地校对

~~~powershell
python -B -m unittest discover -s tests -v
node tests/test_history.js
~~~

Python 测试使用临时库，真实样本续传用例在缺少组内样本包时跳过。Node 测试直接运行页面计时函数，使用的计时值仅用于验证。两个 SQLite 库均已装载时，可执行 `python -B tests/test_qa_releases.py --output results/qa_releases.json`，在临时表上模拟六类异常并核对回滚结果。参见[修复与复测记录](docs/review_fixes.md)。

### 5　可选的校对及浏览器测试

未安装 WSL 时可先用 SQLite 预览样本，脚本会在 var 下建立本地副本。SQLite 不参与三库排名。

~~~powershell
python -B app/load.py --engine sqlite --edition sample
python -B app/qa.py --engine sqlite --edition sample
python -B app/serve.py --engine sqlite --edition sample --port 8766
~~~

停止预览后，若需重新生成全量对照也可运行下面两条装载和验收命令。已有工程证据时可直接运行第三条，核对样本和全量两套结果。

~~~powershell
python -B app/load.py --engine sqlite
python -B app/qa.py --engine sqlite
python -B tests/compare.py
~~~

本机正式页面开启时，可在已安装 Python Playwright 及 Chrome、Edge 或 Chromium 的环境运行 python -B tests/browser_smoke.py。该测试仅针对 A 独立服务。报告为可离线阅读的 HTML，如需重新生成，安装 markdown-it-py 后执行 python -B tools/report.py。打包工程执行 python -B tools/project_pack.py。

## 交接检查

- **B** 按查询目录、UTC 和评分口径用同一数据核对，将同一轮 openGauss、Spark、Neo4j 的真实记录及 run_id、phase 一并写入 exchange/benchmarks.json。情感标签如启用需另发统一版本。
- **C** 接入 [FastAPI 适配器](app/fastapi_adapter.py) 与 [查询目录](docs/query_catalog.json)，对照 [样本结果](results/opengauss/sample/reference_results.json) 及 [全量结果](results/opengauss/v1/reference_results.json)。页面右上角可以切换接口地址。
- **A** 已提供同版本导出、关系模型、装载、查询、实测、追溯和页面。B、C 真实服务尚未接入，因此界面保留“未连接”和“三库一致性未验证”。分工中的 30% 为建议比例，最终按实际投入确认。
