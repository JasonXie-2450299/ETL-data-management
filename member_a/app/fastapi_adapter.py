"""Read-only adapter for C. Uses the shared catalog and Service, no business SQL.
Import from member_a/app. FastAPI is optional for compare() and execute_one().
"""
import argparse
import json
import math
from itertools import combinations
from catalog import BY_ID, validate
from serve import Service, WEB

ENGINES = ('opengauss', 'spark', 'neo4j')
ABS_TOL, REL_TOL = 1e-6, 1e-9
ASSETS = {
    'index.html': 'text/html', 'app.js': 'text/javascript', 'style.css': 'text/css',
    'cinema.svg': 'image/svg+xml', 'logo.svg': 'image/svg+xml',
}


def _payload(version, data):
    if not isinstance(data, dict) or data.get('version') != version:
        raise ValueError('数据版本不匹配，请刷新目录。')
    if set(data) - {'version', 'query_id', 'params'}:
        raise ValueError('请求只接受 version、query_id 和 params。')
    qid = data.get('query_id')
    if not isinstance(qid, str) or qid not in BY_ID or (qid=='Q16' and version!='movies-v3'):
        raise ValueError('查询编号无效。')
    return dict(version=version, query_id=qid, params=validate(qid, data.get('params', {})))


def execute_one(service, payload):
    """C can call this function without any HTTP server. Return only A's engine."""
    request = _payload(service.version, payload)
    response = service.request(request)
    local = next(r for r in response['results'] if r['engine'] == service.engine)
    return {**local, 'version': response['version'], 'query_id': response['query_id'],
            'params': request['params']}


def _bad(engine, reason, status='error'):
    return dict(engine=engine, status=status, elapsed_ms=None, row_count=None, rows=[], error=reason)


def _finite(n):
    try:
        return type(n) in (float, int) and math.isfinite(n)
    except OverflowError:
        return False


def _checked(engine, req, result):
    if not isinstance(result, dict) or result.get('engine') != engine:
        return _bad(engine, '引擎标识不匹配')
    if result.get('status') != 'ok':
        state = 'unavailable' if result.get('status') == 'unavailable' else 'error'
        if state == 'unavailable' and req['query_id'] == 'Q15':
            return _bad(engine, '请检查引擎连接和同版本的情感标签。', state)
        return _bad(engine, '尚未接入本服务' if state == 'unavailable' else '引擎未能完成查询', state)
    if result.get('version') != req['version'] or result.get('query_id') != req['query_id']:
        return _bad(engine, '引擎数据版本或查询编号不匹配')
    params = result.get('params')
    if not isinstance(params, dict) or params != req['params'] or any(type(v) is bool for v in params.values()):
        return _bad(engine, '引擎返回的实际参数与本次查询不匹配')
    rows, n, ms = result.get('rows'), result.get('row_count'), result.get('elapsed_ms')
    if not isinstance(rows, list) or type(n) is not int or n != len(rows):
        return _bad(engine, '结果列表和总行数不符')
    if not _finite(ms) or ms < 0:
        return _bad(engine, '缺少有效计时')
    types = {col['key']: col['type'] for col in BY_ID[req['query_id']]['columns']}
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != set(types):
            return _bad(engine, f'第 {i} 行字段与目录不一致')
        for k, typ in types.items():
            v = row[k]
            if v is None:
                continue
            if ((typ == 'int' and type(v) is not int) or (typ == 'number' and not _finite(v))
                    or (typ == 'text' and not isinstance(v, str))):
                return _bad(engine, f'第 {i} 行 {k} 类型不符合约定')
    return dict(engine=engine, status='ok', rows=rows, row_count=n, elapsed_ms=ms, error=None, **req)


def _same(typ, a, b):
    if a is None or b is None:
        return a is b
    if typ == 'number':
        return math.isclose(a, b, abs_tol=ABS_TOL, rel_tol=REL_TOL)
    return a == b


def compare(payload, results):
    """Return the API response. Require one real result per target before judging equality."""
    if not isinstance(payload, dict) or not isinstance(payload.get('version'), str) or not payload['version']:
        raise ValueError('需要指定同一数据版本。')
    req = _payload(payload['version'], payload)
    seen = {}
    for r in results:
        if not isinstance(r, dict) or r.get('engine') not in (*ENGINES, 'sqlite'):
            raise ValueError('出现未定义的引擎。')
        name = r['engine']
        if name in seen:
            raise ValueError('同一引擎重复返回。')
        seen[name] = _checked(name, req, r)
    ordered = [seen.get(name) or _bad(name, '尚未接入本服务', 'unavailable') for name in ENGINES]
    out = dict(**req, results=ordered + ([seen['sqlite']] if 'sqlite' in seen else []),
               status='partial', consistent=None, difference=None)
    if not all(r['status'] == 'ok' for r in ordered):
        if not any(r['status'] == 'ok' for r in out['results']):
            out['status'] = 'error'
        return out
    for a, b in combinations(ordered, 2):
        mismatch = dict(left=a['engine'], right=b['engine'])
        if a['row_count'] != b['row_count']:
            out.update(status='mismatch', consistent=False, difference=dict(**mismatch, field='row_count'))
            return out
        for i, (x, y) in enumerate(zip(a['rows'], b['rows']), 1):
            for col in BY_ID[req['query_id']]['columns']:
                k = col['key']
                if not _same(col['type'], x[k], y[k]):
                    out.update(status='mismatch', consistent=False,
                               difference=dict(**mismatch, field=k, row=i))
                    return out
    out.update(status='matched', consistent=True)
    return out


def dispatch(service, payload, adapters=None):
    """Adapters are server-configured synchronous read-only callables with their own timeouts."""
    req = _payload(service.version, payload)
    calls = dict(adapters or {})
    if any(x not in ENGINES or x == service.engine for x in calls):
        raise ValueError('外部适配器和本地引擎不能重名。')
    calls[service.engine] = lambda data: execute_one(service, data)
    results = []
    for engine, call in calls.items():
        try:
            answer = call(dict(req, params=dict(req['params'])))
            results.append(_checked(engine, req, answer))
        except Exception:
            results.append(_bad(engine, '查询失败，请检查对应引擎的服务端日志'))
    return compare(req, results)


def register_routes(app, service, adapters=None, with_web=False):
    """Mount in C's existing FastAPI application. Use once, before any catch-all routes."""
    from fastapi import Request
    from fastapi.responses import JSONResponse, FileResponse
    from starlette.concurrency import run_in_threadpool

    adapters = dict(adapters or {})
    if any(k not in ENGINES or k == service.engine or not callable(v) for k, v in adapters.items()):
        raise ValueError('仅允许注册未占用的目标引擎和可调用适配器。')
    headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}

    def result(fn, *args):
        try:
            return JSONResponse(fn(*args), headers=headers)
        except ValueError as err:
            return JSONResponse({'error': str(err)}, status_code=400, headers=headers)
        except Exception:
            return JSONResponse({'error': '服务端处理失败，请检查本地日志。'}, status_code=500, headers=headers)

    @app.get('/api/catalog')
    def catalog():
        data = service.catalog()
        if adapters:
            data = dict(data, mode='compare')
        return JSONResponse(data, headers=headers)

    @app.post('/api/query')
    async def query(request: Request):
        if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
            return JSONResponse({'error': '需要 JSON 请求。'}, status_code=415, headers=headers)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 16000:
                return JSONResponse({'error': '请求长度超过限制。'}, status_code=413, headers=headers)
            body.extend(chunk)
        try:
            payload = json.loads(body)
        except (ValueError, RecursionError):
            return JSONResponse({'error': 'JSON 解析失败。'}, status_code=400, headers=headers)
        return await run_in_threadpool(result, dispatch, service, payload, adapters)

    @app.get('/api/lineage')
    def lineage(work_id: str = ''):
        return result(service.lineage, work_id)

    @app.get('/api/benchmarks')
    def benchmarks():
        return result(service.benchmarks)

    if with_web:
        def asset(name):
            def send():
                return FileResponse(WEB / name, media_type=ASSETS[name], headers=headers)
            return send
        for path in ('', *ASSETS):
            app.add_api_route('/' + path, asset(path or 'index.html'), methods=['GET'],
                              include_in_schema=False)
    return app


def create_app(service, adapters=None, with_web=True):
    from fastapi import FastAPI
    app = FastAPI(title='电影数据仓库', docs_url=None, redoc_url=None, openapi_url=None)
    return register_routes(app, service, adapters, with_web)


if __name__ == '__main__':
    import uvicorn
    p = argparse.ArgumentParser()
    p.add_argument('--engine', choices=['opengauss', 'sqlite'], default='opengauss')
    p.add_argument('--edition', choices=['v1', 'sample', 'v2', 'v3'], default='v1')
    p.add_argument('--port', type=int, default=8781)
    p.add_argument('--api-only', action='store_true')
    args = p.parse_args()
    app = create_app(Service(args.engine, args.edition), with_web=not args.api_only)
    uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False)

