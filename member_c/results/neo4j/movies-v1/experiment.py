"""Run from the project root with PYTHONPATH pointing at the checkout.
Use an isolated, already loaded v1 database with only the project constraints.
This creates the six project indexes and never drops data or indexes.
"""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import platform
import sys
import time
import uuid

import neo4j

sys.path.insert(0, str(Path.cwd()))
from member_c.graph import bench
from member_c.graph.import_release import frozen_manifest_hash
from member_c.graph.queries import parameters
from member_c.graph.verify_graph import run_checks


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(rows):
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def walk(plan):
    yield plan
    for child in plan.get("children", []):
        yield from walk(child)


def require(ok, message):
    if not ok:
        raise ValueError(message)


class AuditedReader(bench.Neo4jReader):
    def execute(self, request):
        result = super().execute(request)
        qid = request["query_id"]
        self.audit.setdefault(qid, []).append(dict(rows=len(result["rows"]),
            elapsed_ms=result["elapsed_ms"], result_sha256=sha(result["rows"])))
        return result


def profile(reader, records, reference):
    plans = {}
    with reader.driver.session(database=reader.database) as session:
        for rec in records:
            qid = rec["query_id"]
            sql, args = parameters(qid, rec["params"])
            result = session.run("PROFILE " + sql, **args)
            rows = result.data()
            tree = result.consume().profile
            require(tree and not bench.differences(qid, rows, reference[qid]), f"PROFILE failed: {qid}")
            plans[qid] = dict(cypher=sql.strip(), bound=args, rows=len(rows),
                              db_hits=sum(n["dbHits"] for n in walk(tree)),
                              output_sha256=sha(rows), plan=tree)
    return plans


def measure(reader, output, phase, meta):
    version = reader.version
    reference = bench.reference_results(version, "v1")
    state = bench.check_phase(reader, phase)
    with reader.driver.session(database=reader.database) as session:
        indexes = session.run("SHOW INDEXES YIELD name,type,entityType,labelsOrTypes,properties,"
                              "state,owningConstraint RETURN * ORDER BY name").data()
        require(all(x["state"] == "ONLINE" for x in indexes), "Index not online")
        require(len([x for x in indexes if x['owningConstraint']]) == 11, "Expected 11 keys")
        require({x["name"] for x in indexes if x["type"] != "LOOKUP" and not x["owningConstraint"]}
                == set(state), "Unexpected indexes")
        data = session.run("MATCH (r:DataRelease) RETURN r.version AS version, "
                           "r.content_fingerprint AS fingerprint, r.stage AS stage").data()
        require(len(data) == 1 and data[0]['fingerprint'] == reader.fingerprint, "Different graph")
    meta[phase] = dict(indexes=indexes, release=data[0], started=now())
    for run in ("primary", "repeat"):
        reader.audit = {}
        print(now(), phase, run, flush=True)
        report = bench.benchmark(version, 5, reader=reader, phase=phase)
        require(len(report["records"]) == len(report["explain"]) == 14, "Missing queries")
        report.update(pair_id=meta["pair_id"], round=run, fingerprint=reader.fingerprint,
                      attempts=reader.audit, reference_matched=True)
        for rec in report["records"]:
            qid = rec["query_id"]
            sample = reader.audit[qid]
            require(len(sample) == 6 and [x['elapsed_ms'] for x in sample[1:]] == rec['elapsed_ms'], qid)
            require(len({x["result_sha256"] for x in sample}) == 1, "Unstable answers: "+qid)
            rec.update(rows=sample[0]["rows"], result_sha256=sample[0]["result_sha256"])
            print(qid, rec["median_ms"], flush=True)
        name = phase if run == "primary" else phase + "_repeat"
        bench.write_report(output / (name+".json"), report)
    print(now(), phase, "profile", flush=True)
    plans = profile(reader, report["records"], reference)
    bench.write_report(output / (phase+"_profile.json"), plans)
    require(bench.check_phase(reader, phase) == state, "Index state changed")
    meta[phase]["finished"] = now()
    bench.write_report(output / "environment.json", meta)


def run(output, qa):
    reader = AuditedReader(version="movies-v1")
    try:
        reader.check_version()
        require(qa["passed"] and qa["release_record"]["observed"]["fingerprint"] == reader.fingerprint,
                "Need passing graph QA on this release")
        output.mkdir(parents=True, exist_ok=False)
        with reader.driver.session(database=reader.database) as s:
            components=s.run("CALL dbms.components()").data()
            dbid=s.run("CALL db.info() YIELD id RETURN id").single()["id"]
        meta=dict(pair_id=uuid.uuid4().hex, version=reader.version, fingerprint=reader.fingerprint,
                  server=components, database_id=dbid, python=platform.python_version(),
                  driver=neo4j.__version__, os=platform.platform(), manifest_sha256=frozen_manifest_hash('v1'),
                  timer="Bolt session.run to full data() materialization, excluding session setup and conversion",
                  protocol="per phase: two ordered Q01-Q14 rounds with 1 warmup + 5 measured per query, then PROFILE")
        measure(reader,output,"baseline",meta)
        ddl=Path(bench.__file__).with_name("optimize.cypher").read_text(encoding="utf-8")
        print(now(), "index build", flush=True)
        start=time.perf_counter()
        with reader.driver.session(database=reader.database) as s:
            for stmt in ddl.split(";"):
                if stmt.strip():
                    s.run(stmt).consume()
            s.run("CALL db.awaitIndexes(600)").consume()
        meta["index_ddl_and_wait_seconds"]=round(time.perf_counter()-start,3)
        print(now(), "index ready",meta["index_ddl_and_wait_seconds"],flush=True)
        measure(reader,output,"optimized",meta)
        with reader.driver.session(database=reader.database) as s:
            require(s.run("CALL db.info() YIELD id RETURN id").single()["id"]==dbid, "DB changed")
            manifest=json.loads((bench.ROOT/"member_a/results/manifests/v1/manifest.json").read_bytes())
            expected={kind:{name:item["expected"] for name,item in qa[kind].items()}
                      for kind in ("nodes","relationships")}
            after=run_checks(s,expected,manifest)
            require(after["passed"], str(after["failures"]))
            bench.write_report(output/"graph_after.json",after)
        print(now(), "PASS", flush=True)
    finally:
        reader.close()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("qa",type=Path)
    opts=parser.parse_args()
    run(opts.output,json.loads(opts.qa.read_bytes()))
