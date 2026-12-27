"""Small DB-API subset for SQLite offline QA and openGauss's native libpq. No database credentials in code."""
from pathlib import Path
import sqlite3,os,ctypes as ct,ctypes.util,re,io,csv,json
ROOT=Path(__file__).resolve().parents[1]
VERSION='movies-v1'
VERSIONS={'sample':VERSION+'-sample','v1':VERSION,'v2':'movies-v2','v3':'movies-v3'}
def split_sql(s):
    return [q.strip() for q in re.sub(r'(?m)^\s*--.*$','',s).split(';') if q.strip()]
class SQLite:
    engine='sqlite'
    def __init__(self,path,write=False):
        self.path=Path(path)
        if write:self.path.parent.mkdir(exist_ok=True,parents=True)
        self.db=sqlite3.connect(self.path.resolve().as_uri()+('?mode=rwc' if write else '?mode=ro'),uri=True,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        for p in ('foreign_keys=on','cache_size=-80000','temp_store=memory','busy_timeout=5000'):
            self.db.execute('pragma '+p)
        if write:self.db.execute('pragma synchronous=normal')
    def sql(self,q,args=()):
        cur=self.db.execute(q,args)
        return [dict(r) for r in cur]
    def copy(self,name,records):
        it=iter(records);first=next(it,None)
        if first is None:return
        import itertools
        self.db.executemany('insert into '+name+' values ('+','.join('?'*len(first))+')',itertools.chain((first,),it))
    def close(self):self.db.close()
class Gauss:
    engine='opengauss'
    def __init__(self,schema,write=False):
        if not re.fullmatch(r'movies_a_[a-z0-9_]{1,30}',schema):raise ValueError('Invalid warehouse schema')
        self.schema=schema
        lib=os.getenv('MOVIES_LIBPQ') or os.path.join(os.environ.get('GAUSSHOME',''),'lib','libpq.so')
        if not Path(lib).is_file():lib=ctypes.util.find_library('pq')
        if not lib: raise RuntimeError('Source the openGauss environment first, or set MOVIES_LIBPQ.')
        p=self.p=ct.CDLL(lib)
        v,s,i=ct.c_void_p,ct.c_char_p,ct.c_int
        def fn(name,out,*args):
            f=getattr(p,'PQ'+name);f.restype=out;f.argtypes=list(args)
        fn('connectdb',v,s);fn('status',i,v);fn('errorMessage',s,v);fn('exec',v,v,s)
        fn('execParams',v,v,s,i,v,ct.POINTER(s),v,v,i);fn('resultStatus',i,v)
        fn('nfields',i,v);fn('ntuples',i,v);fn('fname',s,v,i);fn('getvalue',s,v,i,i)
        fn('getisnull',i,v,i,i);fn('clear',None,v);fn('finish',None,v)
        fn('putCopyData',i,v,s,i);fn('putCopyEnd',i,v,s);fn('getResult',v,v)
        dsn=os.environ.get('MOVIES_DSN','dbname=movies_a port=15432 connect_timeout=6')
        self.conn=p.PQconnectdb(dsn.encode())
        if not self.conn or p.PQstatus(self.conn):
            msg=self.err();self.close();raise RuntimeError(msg)
        self.sql("SET client_encoding='UTF8'")
        self.sql("SET timezone='UTC'")
        if write and not self.sql("SELECT nspname FROM pg_namespace WHERE nspname=?",(schema,)):
            self.sql('CREATE SCHEMA '+schema)
        self.sql('SET search_path TO '+schema)
        if not write:self.sql('SET default_transaction_read_only=on')
    def err(self):return (self.p.PQerrorMessage(self.conn) or b'libpq error').decode('utf8','replace')
    def sql(self,q,args=()):
        p=self.p
        if args:
            n=iter(range(1,len(args)+1))
            sql=re.sub(r'\?',lambda m:'$'+str(next(n)),q)
            vals=(ct.c_char_p*len(args))(*(None if x is None else str(x).encode('utf8') for x in args))
            r=p.PQexecParams(self.conn,sql.encode('utf8'),len(args),None,vals,None,None,0)
        else:r=p.PQexec(self.conn,q.encode('utf8'))
        try:
            if not r or p.PQresultStatus(r) not in (1,2):raise RuntimeError(self.err())
            fields=[p.PQfname(r,j).decode() for j in range(p.PQnfields(r))]
            return [{k:None if p.PQgetisnull(r,i,j) else p.PQgetvalue(r,i,j).decode('utf8') for j,k in enumerate(fields)} for i in range(p.PQntuples(r))]
        finally:
            if r:p.PQclear(r)
    def copy(self,name,records):
        if not re.fullmatch('[a-z_]+',name):raise ValueError(name)
        p=self.p
        r=p.PQexec(self.conn,('COPY '+name+' FROM STDIN').encode())
        if not r or p.PQresultStatus(r)!=4:
            if r:p.PQclear(r)
            raise RuntimeError(self.err())
        p.PQclear(r)
        def encode(v):
            if v is None:return r'\N'
            if not isinstance(v,str):return str(v)
            if '\x00' in v:raise ValueError('NUL in source value')
            return v.replace('\\','\\\\').replace('\r','\\r').replace('\n','\\n').replace('\t','\\t')
        def send(b):
            if p.PQputCopyData(self.conn,b,len(b))!=1:raise RuntimeError(self.err())
        buf=bytearray()
        try:
            for row in records:
                buf.extend(('\t'.join(map(encode,row))+'\n').encode('utf8'))
                if len(buf)>512*1024:send(bytes(buf));buf.clear()
            if buf:send(bytes(buf))
        except BaseException:
            p.PQputCopyEnd(self.conn,b'load stopped')
            while (res:=p.PQgetResult(self.conn)):p.PQclear(res)
            raise
        if p.PQputCopyEnd(self.conn,None)!=1:raise RuntimeError(self.err())
        error=None
        while (res:=p.PQgetResult(self.conn)):
            if p.PQresultStatus(res)!=1:error=self.err()
            p.PQclear(res)
        if error:raise RuntimeError(error)
    def close(self):
        if self.conn:self.p.PQfinish(self.conn);self.conn=None
def database(engine,edition,write=False):
    if edition not in VERSIONS:raise ValueError(edition)
    if engine=='sqlite':return SQLite(ROOT/'var'/(edition+'.sqlite'),write)
    return Gauss(os.environ.get('MOVIES_SCHEMA','movies_a_'+edition),write)
def value(db,q,args=()):return next(iter(db.sql(q,args)[0].values()))
def statements(db,file):
    for q in split_sql((ROOT/'sql'/file).read_text(encoding='utf8')):db.sql(q)

