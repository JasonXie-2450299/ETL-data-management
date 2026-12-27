# 查询接口与三库结果核对

**movies-v3** 增加 Q16，参数为 `{"year":2001,"grain":"month"}`，分组可用 `month`、`quarter`、`weekday`。返回 `period_no`、`movie_count`，星期一为 1。查询按所选电影发行日期的年份统计，忽略日级日期未知的作品。v1 和 v2 不提供 Q16。Q05 的主演数来自片内核实的 Stars 标记，未获证实时保留空值。见[复跑说明](../../docs/movies-v3.md)。

组员 A 提供只读的关系库查询和静态页面。组员 C 可把关系库函数接入已有 FastAPI，或在此处提供的 FastAPI 上注册另外两个引擎。两条路径共用 app/serve.py 的 Service 和 app/catalog.py 的参数及列定义。浏览器只发送查询编号、业务参数和版本号，不传 SQL、数据库地址或账号。

## Q15 正面评价电影

向 `POST /api/query` 提交 `{"version":"movies-v2","query_id":"Q15","params":{"min_positive":1,"limit":20}}`。两个参数均为可选整数，范围分别为 1–2,000,000 和 1–200。样本使用 movies-v1-sample。按 positive_reviews 降序、work_id 升序返回 work_id、title、positive_reviews。缺少同版标签的引擎返回 unavailable，成功查无结果返回 ok 和空数组。离线 SQLite 无法替代 openGauss 参与 matched 判定。详见[验收说明](../../docs/Q15情感标签接入与验收.md)。

## 启动和接入

以下命令均从 member_a 目录执行。使用已装载的数据库。Python 标准库版可单独运行，不依赖 FastAPI。

~~~powershell
python -B app/serve.py --engine sqlite --edition sample --port 8781
~~~

若要运行同源 FastAPI 版，在独立虚拟环境中安装可选依赖，选用另一个端口或先退出上面的标准库版。下面是本次实测的 FastAPI 和 Uvicorn 版本。

~~~powershell
python -m venv .venv-api
.\.venv-api\Scripts\python.exe -m pip install fastapi==0.168.3 uvicorn==0.58.0
.\.venv-api\Scripts\python.exe -B app/fastapi_adapter.py --engine sqlite --edition sample --port 8781
~~~

浏览器访问 http://127.0.0.1:8781/ 。在地址末尾加 #Q11 检查排除项，加 #Q12 查看正传溯源。命令行只监听 127.0.0.1。附加 --api-only 可禁用页面。关闭当前进程使用 Ctrl+C。

将 --edition 改成 v1 使用正式库。openGauss 运行环境按项目部署说明配置只读账户、libpq 及目标 schema，在其环境内运行下列命令。SQLite 服务实际返回的 engine 始终为 sqlite，不计入三库比较。

~~~sh
python3 -B app/fastapi_adapter.py --engine opengauss --edition v1 --port 8781
~~~

### C 已有服务时

将 member_a/app 放入该进程的 PYTHONPATH，导入以下函数。连接参数保留在服务端环境中。在进程启动时创建 Service，每次查询独立开关数据库连接。execute_one 只返回本库的实测结果，直接复用现有 SQL、参数校验与优化规则。比较函数和单库函数都可以在不安装 FastAPI 的情况下导入。

~~~python
from fastapi_adapter import Service, execute_one, compare
from catalog import validate

a = Service("opengauss", "v1")
payload = {"version": a.version, "query_id": "Q01",
           "params": validate("Q01", {"start_year": 2000, "end_year": 2012})}
a_result = execute_one(a, payload)
partial = compare(payload, [a_result])
assert partial["consistent"] is None
~~~

C 如已实现调度，可将真实的 Spark、Neo4j 返回与 a_result 一并传给 compare(payload, [a_result, spark_result, neo4j_result])。若需复用现成 HTTP 路由，在尚未注册同名接口的 FastAPI 实例上调用 register_routes。下面的函数由 C 在服务端配置，不允许客户端指定调用地址。只有真实接口上线后才注册。

~~~python
from fastapi_adapter import create_app, register_routes

def build_single_page_service(a, spark_reader, neo4j_reader):
    return create_app(a, {"spark": spark_reader, "neo4j": neo4j_reader}, with_web=True)

def attach_to_existing_api(app, a, spark_reader, neo4j_reader):
    return register_routes(app, a, {"spark": spark_reader, "neo4j": neo4j_reader},
                           with_web=False)
~~~

每个 reader 接收一个含展开默认参数的请求字典，执行一次对应引擎的只读业务查询，返回后文所述的单引擎对象。reader 应从目标库的发布元数据取得实际版本，不能用请求中的版本覆盖它。当前调度器在工作线程中依次执行同步 reader。组员 C 如有并行调度服务，可直接使用 execute_one 和 compare 两个函数。各库连接、超时和查询计划分别管理。适配器异常不会暴露底层连接信息。未注册的引擎显示 unavailable。

若三库使用不同操作系统，可让 C 的后端在受信任的服务端通过 HTTP 调用 A 的单机接口，从 results 里按 engine=opengauss 取唯一对象。禁止将 SQLite 包装成 openGauss。默认仅提供本机访问，异机访问需要团队自行部署经授权的内网转发和访问控制。跨域使用时，C 应显式允许前端的可信来源、GET、POST、Content-Type 及预检请求。默认同源模式无需 CORS。

## HTTP 契约

| 方法和路径 | 内容 |
|---|---|
| GET /api/catalog | version、mode、stats、queries。每项包含 id、name、group、description、params、columns，不向页面下发 SQL |
| POST /api/query | 接收 UTF-8 JSON 请求，最多 16,000 字节。返回 query_id、version、results、consistent。FastAPI 版还返回实际 params、status、difference |
| GET /api/benchmarks | 返回当前版本可用的基准记录。空数组表示尚无数据 |
| GET /api/lineage?work_id=imdb%3Att0241527 | 返回 version 和 rows。按 ASIN 展示正传商品的状态、原始和最终 URL、证据路径、抓取时间、网页哈希、匹配理由及本地核验标记 |

当前版为 movies-v3，历史版为 movies-v2 和 movies-v1，样本为 movies-v1-sample。历史 15 项查询保留相同的参数、排序和响应结构。v2 的评论按作品去重，Q11 保留原始商品内去重统计。切换数据集后须重新读目录。非本次版本的请求返回 HTTP 400，不能混合两版行数和耗时。请求参数的合法范围、默认值及结果列见 [查询目录](query_catalog.json)，确定排序见 [关系库 SQL](../sql/queries.sql)。完整查询结果只受业务 limit 约束，页面分页不改变结果比较的行数。

~~~json
{"version":"movies-v1-sample","query_id":"Q01","params":{"start_year":2000,"end_year":2012}}
~~~

FastAPI 返回对象中的每个成功 results 项都具有下列字段。FastAPI 之外的旧单机接口可能只在外层提供 query_id 和 version，接入外部 reader 前需按其真实记录核对并补齐。

| 字段 | 约束 |
|---|---|
| engine | opengauss、spark、neo4j 参加横向比较。sqlite 仅作预览 |
| version、query_id、params | 与经 validate 展开默认参数和修剪文本后的完整请求一致 |
| status | ok、error 或 unavailable |
| elapsed_ms | 查询执行和拉取全部结果的毫秒数，有限且非负。错误或未接入时为 null |
| rows、row_count | 完整的、有序对象数组和实际行数。成功且无结果时为 [] 和 0 |
| error | 成功时为 null。错误时提供脱敏说明，行数和耗时为 null |

未知查询、参数越界、版本错误及非法 work_id 返回 400 和 error 文本。FastAPI 版对非 JSON 请求返回 415，对超长请求返回 413。某个引擎执行失败时 HTTP 仍可以是 200，应检查各项 status 和整体判断。

## 结果一致性

1. 使用同一版数据清单、同一查询和全部展开后的参数。未接入、版本或参数不匹配、异常、缺字段、字段类型不符、非有限数值、行数与 rows 长度不符时，停止下三库一致性结论。部分可用为 partial，全不可用为 error，consistent 均为 null。
2. 同一引擎只可返回一次。列名集合必须与目录完全相同。对象键书写顺序可以不同，行顺序和重复次数必须相同。按 SQL 的排序定义及末级主键打破并列，先排序后截取。Q11 按商品数降序、原始分类码升序排列。A 的 SQL 已包含第二排序键，B 复用时无需再追加，C 的 Cypher 应使用 `ORDER BY product_count DESC, a.name ASC`。
3. int 列按整数精确比较，布尔值不能冒充整数。text 列逐字符比较，应保留 ASIN 前导零、中文、大小写和空格。null 只等于 null，不等于空字符串或零。number 列使用 math.isclose，绝对误差 1e-6，相对误差 1e-9，取两者允许差值的较大者。先按查询定义的精度取整，再比较返回值。Decimal、Spark Row 和 Neo4j Record 应在 reader 中显式转换为约定的 JSON 原生类型。
4. 对三库两两比较，不使用单库做唯一参照，不把执行时间和引擎名纳入结果值。三份成功的空列表也是匹配。全部相同为 matched、consistent=true。有差异为 mismatch、consistent=false，difference 给出首对不同的引擎、列名和从 1 开始的行号。总行数不同则 field 为 row_count。
5. 排查差异时先比较导入版本、业务主键、零评论作品是否保留、UTC 分组、类型和人物去重及候选作品排除范围。评分比对前检查评分分母。按人名查询时保留不同身份的同名行。

## B 的基准数据

将同轮的 openGauss、Spark、Neo4j 实测汇总一起写入 `member_a/exchange/benchmarks.json`。B 请使用同轮完整的 `results/team/<edition>/benchmarks.json`，在产生测量时分配唯一的 `run_id` 并记录 `phase`。C 传递时保留这两个字段。不要把各自独立的历史结果补到同一轮。下面演示尚未产生结果的文件。

~~~json
{"version":"movies-v1","run_id":"team-v1-example","phase":"optimized","records":[]}
~~~

每条记录须有 engine、query_id、params、median_ms、mean_ms、runs。engine 使用三库的准确标识，params 是展开后的完整业务参数，不含 SQL 绑定阶段附加的通配符。统计值以毫秒为单位，取同一环境、同一优化阶段、同一参数的重复运行结果。runs 为正整数。B 应另存测试明细、首次启动时间、预热次数、资源配置和失败原因。样本和正式库分开发布。每个版本按来源、轮次、阶段、查询和参数分组。每组每个引擎最多一条，重复记录全部排除。

- `run_id` 和 `phase` 可以写在文件顶层或每条记录中。若两处都写，值必须一致。包含多轮的文件把这两个字段写在记录里，阶段用 `baseline` 或 `optimized`。旧记录可读取 `mode`，没有轮次编号时页面提示未确认。
- `GET /api/benchmarks` 返回 `version`、`records`、`rejected` 和 `file_errors`。有效记录附带 `source`、`run_id` 和 `phase`。畸形条目逐条排除，服务日志含文件名和序号。文件无法解析时单独计数。其他版本的文件不参加展示。
- 页面优先显示有编号的联合测量。缺少某库时显示“缺测”，本机 `results/<engine>/<edition>/benchmarks.json` 单独作为历史轮次供选择。

~~~python
from statistics import mean, median
from catalog import validate

def summarize(engine, qid, params, successful_ms):
    if not successful_ms:
        raise ValueError("无成功运行，不生成记录")
    return dict(engine=engine, query_id=qid, params=validate(qid, params),
                median_ms=median(successful_ms), mean_ms=mean(successful_ms),
                runs=len(successful_ms))
~~~

页面的“本次”只展示刚执行的实测时间。“基准测试”按当前版本、查询编号及实际参数匹配中位数、均值和次数。未提交数据时保留空状态。基准文件不包含业务结果，不能用它替代实时三库一致性检查。

## 已完成的验证

FastAPI 本地验证使用 Python 3.14、FastAPI 0.168.3、Uvicorn 0.58.0、Starlette 1.11.2、Pydantic 2.13.0。使用临时隔离依赖与 127.0.0.1 的系统分配端口，验证后已关闭并确认端口释放。样本 SQLite 包含 8 部作品、20 个商品、25 个身份、8,285 条评论。

- 同源首页和全部五个静态文件均可访问。目录及基准结果版本核对通过。
- Q01 至 Q14 按默认参数的成功行数依次为 8、12、8、0、0、6、5、1、2、2、6、8、4、1。Q04、Q05 在样本中的空结果按成功处理。Q12 第一部作品返回 2 条商品页来源。
- 错误版本、起止年份反转、未知查询、额外 SQL 字段、错误作品编号和请求长度上限均经过 HTTP 验证。
- 比较函数另用构造的单元输入测试了浮点边界、空值、错序、缺库、错误版本、非整数类型、重复引擎、总行数错误和三份空表。单元输入未写入基准文件。

以上记录只证明单机 HTTP 调用和比较逻辑可运行。Spark、Neo4j 的真实读库接口及 B 汇总的三库计时在验证时尚未提供。三库一致性和正式跨库性能需等同一版本实测后才能确认。

