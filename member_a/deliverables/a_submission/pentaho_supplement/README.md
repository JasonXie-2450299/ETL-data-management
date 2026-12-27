# 日期和主演补充测试

只下载本目录时，请解压 `supplement-tests.zip`。它包含三份脚本、测试用例、Q05 SQL、原有参考结果与历史评估。保留包中的 `member_a/` 目录结构。在解压目录或仓库根目录运行以下命令，Python 3.11 及以上即可，无需联网或数据库服务。

```bash
python -B -m unittest discover -s member_a/tests -p "test_supplements.py"
```

| 功能 | 仓库源码和独立包内的相对路径 |
|---|---|
| 读取 Wikidata 发行日期声明 | [fetch_release_evidence.py](../../../tools/fetch_release_evidence.py) |
| 从 IMDb 原始文件提取参演候选 | [select_principals.py](../../../tools/select_principals.py) |
| 评估日期、角色与 Q05 的缺失值 | [assess_supplements.py](../../../tools/assess_supplements.py) |

10 项离线边界测试和 1 项三脚本启动检查可独立运行。全量重跑需要另备 v1、IMDb 和 Wikidata 文件，见[测试报告](supplement_feasibility.md)末尾。报告保留当时的结论，测试以修复后的 Q05 为准。仓库根目录可运行 `python -B member_a/tools/pack_supplements.py` 重新打包并在空目录验收。
