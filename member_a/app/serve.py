"""Loopback-only web adapter. Services for B and C can use the same catalog and execute_one()."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
import sys,os,json,time,argparse,re,math,traceback
from db import database,ROOT,value,VERSION
from catalog import BY_ID,public,bind,normalize,validate
WEB=ROOT/'web'
def execute_one(db,qid,params):
    sql,args=bind(qid,params)
    if value(db,'select stage from dw_release')=='optimized':
        from bench import optimized
        sql,args=bind(qid,params,optimized(qid))
    start=time.perf_counter_ns()
    rows=db.sql(sql,args)
    ms=(time.perf_counter_ns()-start)/1e6
    return dict(engine=db.engine,status='ok',elapsed_ms=round(ms,3),row_count=len(rows),rows=normalize(qid,rows),error=None)
class Service:
    def __init__(self,engine='opengauss',edition='v1'):
        self.engine=engine;self.edition=edition
        self.version=VERSION if edition=='v1' else VERSION+'-sample'
        d=self.open()
        try:
            self.stats={k:int(value(d,'select count(*) from '+t)) for k,t in
                [('movies','dim_movie'),('products','dim_edition'),('people','dim_person')]}
            self.stats['reviews']=int(value(d,'select sum(loaded_rows) from load_progress'))
        finally:d.close()
    def open(self):
        db=database(self.engine,self.edition)
        rows=db.sql('select version_id,stage from dw_release')
        if len(rows)!=1 or rows[0]['version_id']!=self.version or rows[0]['stage'] not in ('baseline','optimized'):
            db.close();raise RuntimeError('Complete the matching load first.')
        return db
    def catalog(self):return dict(version=self.version,mode=self.engine,stats=self.stats,queries=public())
    def request(self,data):
        if not isinstance(data,dict) or data.get('version')!=self.version:raise ValueError('数据版本不匹配，请刷新目录')
        qid=data.get('query_id')
        if not isinstance(qid,str):raise ValueError('缺少查询编号')
        params=validate(qid,data.get('params',{}))
        db=self.open()
        try:result=execute_one(db,qid,params)
        finally:db.close()
        missing=[dict(engine=k,status='unavailable',elapsed_ms=None,row_count=None,rows=[],error='尚未接入本服务') for k in
                   ('opengauss','spark','neo4j') if k!=self.engine]
        return dict(query_id=qid,version=self.version,results=[result]+missing,consistent=None)
    def lineage(self,work):
        if not re.fullmatch(r'imdb:tt[0-9]{6,12}',work):raise ValueError('作品标识无效')
        db=self.open()
        try:
            rows=db.sql("""SELECT asin,title,original_url AS url,final_url,source_line,content_sha256 AS source_sha256,
             source_snapshot AS snapshot_path,snapshot_verified AS verified,match_reason AS reason,
             fetch_status AS status,http_status,fetched_at,edition_id,match_evidence
             FROM hp_evidence WHERE work_id=? AND category='movie' ORDER BY asin""",(work,))
            for row in rows:
                row['verified']=bool(int(row['verified']))
                for k in ('source_line','http_status'):row[k]=int(row[k]) if row[k] is not None else None
                for k in ('url','final_url'):
                    if not (row[k] or '').startswith(('https://','http://')):row[k]=None
            return dict(version=self.version,rows=rows)
        finally:db.close()
    def benchmarks(self):
        records=[]
        for path in [ROOT/'results'/self.engine/self.edition/'benchmarks.json',ROOT/'exchange'/'benchmarks.json']:
            if not path.is_file():continue
            d=json.loads(path.read_text(encoding='utf-8-sig'))
            if d.get('version')!=self.version:continue
            for row in d['records']:
                if row['engine'] not in ('opengauss','spark','neo4j',self.engine) or row['query_id'] not in BY_ID:continue
                if not all(isinstance(row[k],(float,int)) and math.isfinite(row[k]) and row[k]>=0 for k in ['median_ms','mean_ms','runs']) or row['runs']<1:continue
                row['params']=validate(row['query_id'],row['params'])
                records.append(row)
        return dict(version=self.version,records=records)
class Handler(BaseHTTPRequestHandler):
    def payload(self,status,body,mime='application/json; charset=utf-8'):
        raw=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(status)
        for h,v in [('Content-Type',mime),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('Content-Length',str(len(raw)))]:self.send_header(h,v)
        self.end_headers();self.wfile.write(raw)
    def run_request(self):
        s=self.server.api;url=urlsplit(self.path)
        try:
            if self.command=='POST':
                if url.path!='/api/query':return self.payload(404,{'error':'未知接口'})
                n=int(self.headers.get('Content-length',0))
                if not 1<=n<=16000:raise ValueError('请求长度不合法')
                if self.headers.get_content_type()!='application/json':raise ValueError('需要 JSON 请求')
                return self.payload(200,s.request(json.loads(self.rfile.read(n))))
            if url.path=='/api/catalog':return self.payload(200,s.catalog())
            if url.path=='/api/benchmarks':return self.payload(200,s.benchmarks())
            if url.path=='/api/lineage':return self.payload(200,s.lineage(parse_qs(url.query).get('work_id',[''])[0]))
            name='index.html' if url.path=='/' else url.path[1:]
            files={'index.html':'text/html; charset=utf-8','app.js':'text/javascript; charset=utf-8','style.css':'text/css; charset=utf-8','logo.svg':'image/svg+xml','cinema.svg':'image/svg+xml'}
            if name not in files:return self.payload(404,{'error':'未找到资源'})
            self.payload(200,(WEB/name).read_bytes(),files[name])
        except (BrokenPipeError,ConnectionResetError):pass
        except (ValueError,UnicodeError) as e:self.payload(400,{'error':str(e)})
        except Exception:
            traceback.print_exc()
            self.payload(500,{'error':'数据库请求未完成，请检查本地服务日志。'})
    do_GET=do_POST=run_request
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','opengauss'],default='opengauss')
    p.add_argument('--edition',choices=['sample','v1'],default='v1')
    p.add_argument('--port',type=int,default=8765)
    a=p.parse_args()
    s=Service(a.engine,a.edition)
    http=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
    http.api=s
    print('http://127.0.0.1:%d/ %s %s'%(a.port,s.engine,s.stats),flush=True)
    http.serve_forever()

