"""Headless end-to-end smoke test against the running local service, real local data only."""
import sys,os,json,time,argparse
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--port',type=int,default=8765)
p.add_argument('--engine',default='opengauss')
p.add_argument('--embedded-sqlite',action='store_true')
args=p.parse_args()
base='http://127.0.0.1:'+str(args.port)
if args.embedded_sqlite:
    sys.path.insert(0,str(ROOT/'app'))
    from serve import Service,Handler,ThreadingHTTPServer
    import threading
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    server.api=Service('sqlite')
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base='http://127.0.0.1:'+str(server.server_port)
folder=ROOT/'results'/args.engine/'browser'
folder.mkdir(exist_ok=True,parents=True)
errors=[]
with sync_playwright() as sync:
    paths=[Path('C:/Program Files/Google/Chrome/Application/chrome.exe'),Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'),Path(sync.chromium.executable_path)]
    executable=next(str(path) for path in paths if path.exists())
    browser=sync.chromium.launch(executable_path=executable,headless=True,args=['--disable-gpu','--no-first-run'])
    page=browser.new_page(viewport={'width':1440,'height':980},accept_downloads=True)
    page.set_default_timeout(45000)
    page.on('pageerror',lambda e:errors.append(str(e)))
    def view(name):
        page.wait_for_timeout(400)
        page.screenshot(path=folder/(name+'.png'),full_page=True)
    def check(q):
        page.goto(base+'/?screen='+q+'#'+q,wait_until='domcontentloaded')
        page.wait_for_selector('#table tbody tr')
        assert page.locator('#qid').inner_text().strip()==q, page.locator('#qid').inner_text()
    try:
        check('Q01');view('year')
        assert page.locator('#queries button').count()>=14
        tested=['Q01','CSV','Q11','Q12','ASIN details','390px viewport']
        if args.engine=='opengauss':
            assert 'openGauss' in page.locator('#mode').inner_text()
            page.locator('#bench').click()
            page.locator('#timings .note').first.wait_for()
            assert '5 次' in page.locator('#timings').inner_text()
            view('benchmark')
            page.locator('#now').click()
            assert '未验证' in page.locator('#timings').inner_text()
            tested.append('openGauss benchmark')
            refs=json.loads((ROOT/'results/opengauss/v1/reference_results.json').read_bytes())
            for q,expected in refs.items():
                answer=page.request.post(base+'/api/query',data=dict(version='movies-v1',query_id=q,params={})).json()
                local=next(r for r in answer['results'] if r['engine']=='opengauss')
                assert local['status']=='ok' and local['rows']==expected and local['elapsed_ms']>=0 and answer['consistent'] is None,q
            tested.append('HTTP Q01-Q14 matched')
        with page.expect_download() as e:page.locator('#export').click()
        download=e.value
        assert '2000' in download.path().read_text(encoding='utf-8-sig')
        page.locator('#fields input').first.fill('2013')
        page.locator('#execute').click()
        page.wait_for_timeout(300)
        assert page.locator('#notice').is_visible() or '年份' in page.locator('#params').inner_text()
        check('Q11');view('audit')
        assert page.locator('#table tbody tr').count()==6
        check('Q12');view('hp')
        assert page.locator('#table tbody tr').count()==8
        page.locator('[data-evidence="imdb:tt0241527"]').click()
        page.get_by_text('B000E1MXVE',exact=False).first.wait_for()
        assert 'B004WQ1Z0C' in page.locator('#dialogBody').inner_text()
        view('source')
        page.locator('#closeDialog').click()
        page.set_viewport_size({'width':390,'height':844})
        check('Q01');view('mobile')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        assert not errors,errors
        print('Real data UI tests passed',args.engine,flush=True)
        (folder/'report.json').write_text(json.dumps({'engine':args.engine,'tested':tested,'page_errors':errors},indent=2),encoding='utf8')
    except Exception:
        view('error')
        print(page.locator('body').inner_text()[:700],errors)
        raise
    finally:
        browser.close()

