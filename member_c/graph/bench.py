"""Run the shared Q01–Q14 catalog and export benchmark records.

Use A's reference for the original catalog and Q16, and B's label reference for Q15.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "member_a" / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from catalog import BASE_IDS, BY_ID
from fastapi_adapter import _checked, _same
from .import_release import EDITIONS
from .reader import Neo4jReader


def reference_results(dataset: str, edition: str) -> dict:
    """Member A's default-query results for the same version, used as the answer key."""
    base = ROOT / "member_a" / "results" / "opengauss" / edition
    qa, reference = base / "qa.json", base / "reference_results.json"
    if not (qa.is_file() and reference.is_file()):
        raise FileNotFoundError(f"缺少 {edition} 版的参考结果 {reference}，无法核对计时结果。")
    checks = json.loads(qa.read_text(encoding="utf-8"))
    if checks.get("engine") != "opengauss" or checks.get("status") != "passed":
        raise ValueError("openGauss 参考结果未通过验收。")
    release = checks.get("release") or {}
    if release.get("version_id") != dataset:
        raise ValueError(f"参考结果版本 {release.get('version_id')} 与本次计时 {dataset} 不一致。")
    answers = json.loads(reference.read_text(encoding="utf-8"))
    for qid, rows in answers.items():
        check = checks["queries"][qid]
        if len(rows) != check["row_count"] or rows[:2] != check["first_two"]:
            raise ValueError(f"{qid} 的参考结果与同版本 QA 记录不一致。")
    return answers


def differences(query_id: str, rows, reference: list) -> list[str]:
    """Where the ordered answer differs from the reference, most specific first."""
    columns = BY_ID[query_id]["columns"]
    if not isinstance(rows, list) or len(rows) != len(reference):
        size = len(rows) if isinstance(rows, list) else type(rows).__name__
        return [f"行数 {size}，参考 {len(reference)}"]
    found = []
    for number, (row, expected) in enumerate(zip(rows, reference), 1):
        for col in columns:
            key = col["key"]
            if not _same(col["type"], row.get(key), expected[key]):
                found.append(f"第 {number} 行 {key}")
                break
        if len(found) == 3:
            break
    return found


def check_phase(reader, phase):
    schema = Path(__file__).with_name("optimize.cypher").read_text(encoding="utf-8")
    required = set(re.findall(r"CREATE INDEX (\w+)", schema))
    with reader.driver.session(database=reader.database) as session:
        rows = session.run("SHOW INDEXES YIELD name, state RETURN name, state").data()
    indexes = {r["name"]: r["state"] for r in rows if r["name"] in required}
    if phase == "baseline" and indexes:
        raise ValueError("当前库已有项目二级索引，不能记录 baseline。请使用未优化的独立库。")
    if phase == "optimized" and indexes != dict.fromkeys(required, "ONLINE"):
        raise ValueError("项目二级索引不全或尚未上线，请先运行 --optimize。")
    return indexes


def benchmark(dataset: str, runs: int, query_ids: list[str] | None = None, reader=None, *, phase=None) -> dict:
    edition = EDITIONS[dataset]
    queries = [q for q in BY_ID.values() if edition == "v3" or q["id"] != "Q16"]
    reference = reference_results(dataset, edition)
    chosen = set(query_ids or BASE_IDS)
    sources = {}
    if chosen.intersection(BASE_IDS):
        sources["base"] = f"member_a/results/opengauss/{edition}/reference_results.json"
    if "Q15" in chosen:
        q15 = f"member_b/results/{edition}/positive.json"
        reference["Q15"] = json.loads((ROOT / q15).read_bytes())
        sources["Q15"] = q15
    if "Q16" in chosen:
        if edition != "v3":
            raise ValueError("Q16 仅支持 movies-v3。")
        q16 = f"member_a/results/opengauss/{edition}/release_dates.json"
        reference["Q16"] = json.loads((ROOT / q16).read_bytes())["month"]
        sources["Q16"] = q16
    known = {q["id"] for q in queries}
    if not chosen or chosen - known:
        raise ValueError(f"未知查询编号：{sorted(chosen - known)}")
    if chosen - set(reference):
        raise ValueError(f"同版参考结果缺少查询：{sorted(chosen - set(reference))}")
    own = reader is None
    reader = reader or Neo4jReader(version=dataset)
    records = []
    plans = {}
    run_id = "neo4j-" + uuid.uuid4().hex
    try:
        indexes = check_phase(reader, phase) if phase else {}
        for q in queries:
            if q["id"] not in chosen:
                continue
            params = {p["key"]: p["default"] for p in q["params"]}
            request = {"version": dataset, "query_id": q["id"], "params": params}

            def timed() -> float:
                result = _checked("neo4j", request, reader.execute(request))
                if result["status"] != "ok":
                    raise RuntimeError(f"{q['id']} 查询失败：{result['error']}")
                wrong = differences(q["id"], result["rows"], reference[q["id"]])
                if wrong:
                    raise RuntimeError(f"{q['id']} 的结果与 {dataset} 参考结果不一致：" + "；".join(wrong))
                return float(result["elapsed_ms"])

            timed()  # one warm-up, excluded from measurements
            samples = [timed() for _ in range(runs)]
            if phase:
                plans[q["id"]] = reader.explain(q["id"], params)
            records.append({
                "run_id": run_id, "phase": phase or "unspecified",
                "engine": "neo4j", "version": dataset, "query_id": q["id"],
                "params": params, "median_ms": round(statistics.median(samples), 3),
                "mean_ms": round(statistics.fmean(samples), 3), "min_ms": min(samples),
                "max_ms": max(samples), "runs": runs, "elapsed_ms": samples,
            })
    finally:
        if own:
            reader.close()
    return {
        "run_id": run_id, "phase": phase or "unspecified", "indexes": indexes, "explain": plans,
        "engine": "neo4j", "version": dataset, "measured_at": datetime.now(timezone.utc).isoformat(),
        "warmup_runs": 1, "runs_per_query": runs, "timer": "driver query through full result materialization",
        "reference": next(iter(sources.values())) if len(sources) == 1 else sources,
        "records": records,
    }


def record_key(record: dict) -> tuple:
    return record.get("query_id"), json.dumps(record.get("params"), sort_keys=True)


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pending.replace(path)


def merge_shared(shared: Path, dataset: str, records: list[dict]) -> Path:
    """Keep team runs intact. Only replace previous standalone Neo4j measurements."""
    kept: list[dict] = []
    if shared.is_file():
        candidate = json.loads(shared.read_text(encoding="utf-8-sig"))
        if not isinstance(candidate, dict) or not isinstance(candidate.get("records"), list):
            raise ValueError("共享计时文件格式错误，已保留原文件。")
        isolated_versions = ("movies-v2", "movies-v3")
        if (candidate.get("version") != dataset and
                (dataset in isolated_versions or candidate.get("version") in isolated_versions)):
            raise ValueError("v2 和 v3 必须使用单独的计时文件，已保留原文件。")
        if candidate.get("version") == dataset:
            replaced = {record_key(r) for r in records}
            defaults = {k: candidate[k] for k in ("run_id", "phase", "mode") if k in candidate}
            history = [{**defaults, **r} for r in candidate["records"]]
            other_runs = {r.get("run_id") for r in history if r.get("engine") != "neo4j"}
            for row in history:
                run_id = row.get("run_id")
                standalone = not run_id or (run_id.startswith("neo4j-") and run_id not in other_runs)
                if row.get("engine") == "neo4j" and standalone and record_key(row) in replaced:
                    continue
                kept.append(row)
    write_report(shared, {"version": dataset, "records": kept + list(records)})
    return shared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=sorted(EDITIONS), default="movies-v1")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--query", action="append", dest="queries")
    parser.add_argument("--phase", choices=["baseline", "optimized"], required=True)
    args = parser.parse_args()
    if not 1 <= args.runs <= 50:
        parser.error("--runs 范围为 1 到 50")
    report = benchmark(args.dataset, args.runs, args.queries, phase=args.phase)
    suffix = "-partial" if args.queries else ""
    out = ROOT / "member_c" / "results" / "neo4j" / args.dataset / f"{args.phase}{suffix}.json"
    write_report(out, report)
    if args.phase == "optimized":
        exchange = ROOT / "member_a" / "exchange"
        if EDITIONS[args.dataset] in ("v2", "v3"):
            exchange = exchange / EDITIONS[args.dataset]
        print(merge_shared(exchange / "benchmarks.json", args.dataset, report["records"]))
    print(out)
    print(json.dumps({"records": len(report["records"]), "phase": args.phase}, ensure_ascii=False))


if __name__ == "__main__":
    main()
