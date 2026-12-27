"""Run the shared Q01–Q14 catalog and export benchmark records.

Every timed answer is compared with member A's reference result of the same
data version before a record is written.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "member_a" / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

from catalog import BY_ID
from fastapi_adapter import _same
from .reader import Neo4jReader


def reference_results(dataset: str, edition: str) -> dict:
    """Member A's default-query results for the same version, used as the answer key."""
    base = ROOT / "member_a" / "results" / "opengauss" / edition
    qa, reference = base / "qa.json", base / "reference_results.json"
    if not (qa.is_file() and reference.is_file()):
        raise FileNotFoundError(f"缺少 {edition} 版的参考结果 {reference}，无法核对计时结果。")
    release = json.loads(qa.read_text(encoding="utf-8")).get("release") or {}
    if release.get("version_id") != dataset:
        raise ValueError(f"参考结果版本 {release.get('version_id')} 与本次计时 {dataset} 不一致。")
    return json.loads(reference.read_text(encoding="utf-8"))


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


def benchmark(dataset: str, runs: int, query_ids: list[str] | None = None, reader=None) -> dict:
    edition = "sample" if dataset == "movies-v1-sample" else "v1"
    catalog_path = ROOT / "member_a" / "docs" / "query_catalog.json"
    queries = json.loads(catalog_path.read_text(encoding="utf-8"))
    reference = reference_results(dataset, edition)
    chosen = set(query_ids or [q["id"] for q in queries])
    known = {q["id"] for q in queries}
    if not chosen or chosen - known:
        raise ValueError(f"未知查询编号：{sorted(chosen - known)}")
    if chosen - set(reference):
        raise ValueError(f"同版参考结果缺少查询：{sorted(chosen - set(reference))}")
    own = reader is None
    reader = reader or Neo4jReader(version=dataset)
    records = []
    try:
        for q in queries:
            if q["id"] not in chosen:
                continue
            params = {p["key"]: p["default"] for p in q["params"]}
            request = {"version": dataset, "query_id": q["id"], "params": params}

            def timed() -> float:
                result = reader.execute(request)
                if result["status"] != "ok":
                    raise RuntimeError(f"{q['id']} 查询失败")
                wrong = differences(q["id"], result["rows"], reference[q["id"]])
                if wrong:
                    raise RuntimeError(f"{q['id']} 的结果与 {dataset} 参考结果不一致：" + "；".join(wrong))
                return float(result["elapsed_ms"])

            timed()  # one warm-up, excluded from measurements
            samples = [timed() for _ in range(runs)]
            records.append({
                "engine": "neo4j", "version": dataset, "query_id": q["id"],
                "params": params, "median_ms": round(statistics.median(samples), 3),
                "mean_ms": round(statistics.fmean(samples), 3), "min_ms": min(samples),
                "max_ms": max(samples), "runs": runs, "elapsed_ms": samples,
            })
    finally:
        if own:
            reader.close()
    return {
        "engine": "neo4j", "version": dataset, "measured_at": datetime.now(timezone.utc).isoformat(),
        "warmup_runs": 1, "runs_per_query": runs, "timer": "driver query through full result materialization",
        "reference": f"member_a/results/opengauss/{edition}/reference_results.json",
        "records": records,
    }


def record_key(record: dict) -> tuple:
    return record.get("query_id"), json.dumps(record.get("params"), sort_keys=True)


def merge_shared(shared: Path, dataset: str, records: list[dict]) -> Path:
    """Write this run's Neo4j records and keep same-version records of other engines."""
    kept: list[dict] = []
    if shared.is_file():
        candidate = json.loads(shared.read_text(encoding="utf-8-sig"))
        if candidate.get("version") == dataset and isinstance(candidate.get("records"), list):
            replaced = {record_key(r) for r in records}
            kept = [r for r in candidate["records"]
                    if not (r.get("engine") == "neo4j" and record_key(r) in replaced)]
    shared.parent.mkdir(parents=True, exist_ok=True)
    pending = shared.with_suffix(".tmp")
    pending.write_text(json.dumps({"version": dataset, "records": kept + list(records)},
                                  ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(shared)
    return shared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=["movies-v1", "movies-v1-sample"], default="movies-v1")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--query", action="append", dest="queries")
    parser.add_argument("--phase", choices=["baseline", "optimized"], required=True)
    args = parser.parse_args()
    if not 1 <= args.runs <= 50:
        parser.error("--runs 范围为 1 到 50")
    report = benchmark(args.dataset, args.runs, args.queries)
    out = ROOT / "member_c" / "results" / "neo4j" / args.dataset / f"{args.phase}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.phase == "optimized":
        print(merge_shared(ROOT / "member_a" / "exchange" / "benchmarks.json", args.dataset, report["records"]))
    print(out)
    print(json.dumps({"records": len(report["records"]), "phase": args.phase}, ensure_ascii=False))


if __name__ == "__main__":
    main()
