"""Additional Q06 paired test on the indexed v1 graph. Leave catalog and data unchanged."""
from pathlib import Path
import json,sys,time,statistics
sys.path.insert(0, str(Path.cwd()))
from member_c.graph import bench
from member_c.graph.queries import parameters

def walk(p):
    yield p
    for node in p.get('children',[]):
        yield from walk(node)

def test(folder):
    env=json.loads((folder/'environment.json').read_bytes())
    query=bench.BY_ID["Q06"]
    params={item["key"]:item["default"] for item in query["params"]}
    sql,args=parameters("Q06",params)
    statements={"default":sql,"scan_genre":sql.replace("WHERE m.release_year", "USING SCAN g:Genre\n    WHERE m.release_year",1)}
    expected=bench.reference_results("movies-v1","v1")["Q06"]
    results={k:dict(cypher=v,measured_ms=[],warmup_ms=[]) for k,v in statements.items()}
    reader=bench.Neo4jReader(version="movies-v1")
    try:
        reader.check_version()
        bench.check_phase(reader,"optimized")
        with reader.driver.session(database=reader.database) as s:
            if env["database_id"]!=s.run("CALL db.info() YIELD id RETURN id").single()["id"]:
                raise ValueError("Database instance mismatch")
            for i in range(12):
                for key in (list(statements) if i%2==0 else list(reversed(statements))):
                    start=time.perf_counter_ns()
                    rows=s.run(statements[key],**args).data()
                    ms=round((time.perf_counter_ns()-start)/1e6,3)
                    if bench.differences("Q06",rows,expected): raise ValueError("Q06 mismatch")
                    results[key]["warmup_ms" if i<2 else "measured_ms"].append(ms)
            for k,x in results.items():
                res=s.run("PROFILE "+statements[k],**args)
                if bench.differences("Q06",res.data(),expected): raise ValueError("PROFILE mismatch")
                plan=res.consume().profile
                x.update(median_ms=statistics.median(x["measured_ms"]),plan=plan,
                         hits=sum(n['dbHits'] for n in walk(plan)))
                print(k,x['median_ms'],x['hits'],x['measured_ms'],[n['operatorType'] for n in walk(plan)])
        bench.write_report(folder/'q06_followup.json',dict(pair_id=env["pair_id"],params=params,bound=args,
            version=reader.version,all_matched=True,rows=len(expected),order="AB BA alternating, two warmup pairs and ten measured pairs",results=results))
    finally:
        reader.close()

if __name__=='__main__':
    test(Path(sys.argv[1]))
