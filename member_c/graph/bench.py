"""Run the shared Q01–Q14 catalog and export benchmark records."""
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

from .reader import Neo4jReader


def benchmark(dataset: str, runs: int, query_ids: list[str] | None = None) -> dict:
    edition = "sample" if dataset == "movies-v1-sample" else "v1"
    catalog_path = ROOT / "member_a" / "docs" / "query_catalog.json"
    queries = json.loads(catalog_path.read_text(encoding="utf-8"))
    chosen = set(query_ids or [q["id"] for q in queries])
    known = {q["id"] for q in queries}
    if not chosen or chosen - known:
        raise ValueError(f"未知查询编号：{sorted(chosen - known)}")
    reader = Neo4jReader(version=dataset)
    records = []
    try:
        for q in queries:
            if q["id"] not in chosen:
                continue
            params = {p["key"]: p["default"] for p in q["params"]}
            request = {"version": dataset, "query_id": q["id"], "params": params}
            reader.execute(request)  # one warm-up, excluded from measurements
            samples = []
            for _ in range(runs):
                result = reader.execute(request)
                if result["status"] != "ok":
                    raise RuntimeError(f"{q['id']} 查询失败")
                samples.append(float(result["elapsed_ms"]))
            records.append({
                "engine": "neo4j", "version": dataset, "query_id": q["id"],
                "params": params, "median_ms": round(statistics.median(samples), 3),
                "mean_ms": round(statistics.fmean(samples), 3), "min_ms": min(samples),
                "max_ms": max(samples), "runs": runs, "elapsed_ms": samples,
            })
    finally:
        reader.close()
    return {
        "engine": "neo4j", "version": dataset, "measured_at": datetime.now(timezone.utc).isoformat(),
        "warmup_runs": 1, "runs_per_query": runs, "timer": "driver query through full result materialization",
        "records": records,
    }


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
        shared = ROOT / "member_a" / "exchange" / "benchmarks.json"
        shared.parent.mkdir(parents=True, exist_ok=True)
        prior = {"version": dataset, "records": []}
        if shared.is_file():
            candidate = json.loads(shared.read_text(encoding="utf-8-sig"))
            if candidate.get("version") == dataset and isinstance(candidate.get("records"), list):
                prior = candidate
        new_keys = {(r["query_id"], json.dumps(r["params"], sort_keys=True)) for r in report["records"]}
        records = [
            r for r in prior["records"]
            if not (r.get("engine") == "neo4j" and
                    (r.get("query_id"), json.dumps(r.get("params"), sort_keys=True)) in new_keys)
        ]
        records.extend(report["records"])
        pending = shared.with_suffix(".tmp")
        pending.write_text(json.dumps({"version": dataset, "records": records}, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
        pending.replace(shared)
    print(out)
    print(json.dumps({"records": len(report["records"]), "phase": args.phase}, ensure_ascii=False))


if __name__ == "__main__":
    main()
