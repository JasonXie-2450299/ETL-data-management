"""Generate a self-contained HTML evidence sheet from measured records only."""
import argparse
from html import escape
from common import B, read, catalog, check

STYLE = """
*{box-sizing:border-box}body{margin:0;color:#182d43;background:#f5f5f1;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1040px;margin:auto;padding:34px 4vw}header{border-top:5px solid #15364a;padding:22px 0}
small{color:#006859;letter-spacing:.08em;font-weight:700}h1{font-size:clamp(24px,4vw,39px);margin:.25em 0;line-height:1.3}
h2{font-size:21px;margin:0 0 12px}p{margin:6px 0;color:#475a6a}section{padding:22px 24px;margin-bottom:20px;background:white;border:1px solid #dce2e3;border-radius:10px}
.grid{display:grid;grid-template-columns:minmax(95px,1.4fr) minmax(60px,3.5fr) 1fr 1fr 1.7fr;gap:12px;align-items:center;text-align:right;padding:10px 0;border-bottom:1px solid #edf0ef;font-variant-numeric:tabular-nums}
.grid>*:first-child{text-align:left}.head{font-size:13px;color:#506678}.bar{height:13px;background:#e6eeef;border-radius:2px}.bar i{display:block;height:100%;background:#147c70;border-radius:2px}.base i{background:#506989}
details{margin-top:15px;color:#3b5668}summary{cursor:pointer}code{font-size:13px;white-space:normal;overflow-wrap:anywhere}footer{color:#536876;font-size:13px}
.spark i{background:#b46823}.neo4j i{background:#5366a6}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{padding:7px 10px;border-bottom:1px solid #e6eeef;text-align:right;white-space:nowrap}td:first-child,th:first-child{text-align:left}
th{color:#4c6273;font-size:14px}a{color:#0f645c;text-underline-offset:3px}.scroll{overflow:auto}
@media(max-width:660px){section{padding:14px}.grid{font-size:13px;grid-template-columns:88px 1fr 66px;gap:6px}.grid>*:nth-child(n+4){display:none}}
@media print{section{break-inside:avoid}body{background:white}main{padding:0}.bar i{print-color-adjust:exact}}
"""


def overview(groups):
    names = ('opengauss','spark','neo4j')
    rows = []
    for qid,items in sorted(groups.items()):
        values = {k:r['median_ms'] for k,r in items}
        check(len(items)==3 and set(values)==set(names),'Incomplete team query')
        cells = ''.join(f'<td>{values[k]:,.2f}</td>' for k in names)
        label = escape(qid+' '+catalog.BY_ID[qid]['name'])
        rows.append(f'<tr><td><a href="#{qid}">{label}</a></td>{cells}</tr>')
    return ('<section><h2>同轮中位耗时（毫秒）</h2><div class="scroll"><table>'
            '<thead><tr><th>查询</th><th>openGauss</th><th>Spark SQL</th><th>Neo4j</th></tr></thead>'
            '<tbody>'+''.join(rows)+'</tbody></table></div></section>')


def panel(title, items, anchor=''):
    maximum = max(r['median_ms'] for _,r in items) or 1
    lines = [f'<section id="{escape(anchor)}"><h2>{escape(title)}</h2><div class="grid head"><span>方案</span><span>中位耗时</span><span>中位数</span><span>平均值</span><span>最小值 – 最大值</span></div>']
    detail = []
    for label,r in items:
        check(len(r['times_ms'])==5 and r['runs']==5,'Incomplete benchmark')
        name = escape({'opengauss':'openGauss','spark':'Spark SQL','neo4j':'Neo4j'}.get(label,label))
        base = label if label in ('spark','neo4j') else 'base' if label in ('CSV','明细') else ''
        lines.append(f"""<div class="grid"><span>{name}</span><div class="bar {base}"><i style="width:{100*r['median_ms']/maximum:.3f}%"></i></div>
        <b>{r['median_ms']:,.2f}</b><span>{r['mean_ms']:,.2f}</span><span>{r['min_ms']:,.2f} – {r['max_ms']:,.2f}</span></div>""")
        detail.append(f"<p>{name}　<code>"+' / '.join(f'{x:.4f}' for x in r['times_ms'])
                      +"　"+escape(str(r['params']))+"</code></p>")
    lines.append('<details><summary>查看五次原始耗时与参数</summary>'+''.join(detail)+'</details></section>')
    return ''.join(lines)


def build(target):
    root = B/'results'/target
    groups = {}
    team = target.startswith('team/')
    if target=='formats':
        data = read(root/'comparison.json')
        env = data['environment']
        head = '评论查询的四种存储方案'
        note = f"上游全品类 · {env['rows']:,} 条去重评论 · Spark {env['spark']} / {env['master']} · CSV 仅保留时间与评分"
        labels = dict(source_csv='CSV',flat='Parquet',partitioned='按年分区',dws='预聚合')
        for r in data['records']:
            groups.setdefault(r['query_id'],[]).append((labels[r['layout']],r))
        foot = '此实验包含电视及未确认商品。Q02 按月，Q07 按星级，四种布局的每次结果都已核对。'
    else:
        data = read(root/'benchmarks.json')
        head = '三库查询实测' if team else 'Spark SQL 查询实测'
        note = data['version'] + (' · 本地验证集 · 8 部作品 / 14 个商品 / 5,810 条评论' if target=='demo' else '')
        if team:
            check(data.get('all_defaults_matched') and not data['failures'] and
                  len(data['records'])==3*len(catalog.BASE_IDS),'Run all default queries successfully first')
            env = read(root/'environment.json')
            check(all(env[k]==data[k] for k in ('version','run_id','phase','started_utc')),'Wrong environment')
            note += f" · {len(catalog.BASE_IDS)} 项查询全部一致 · {env['configuration']['hardware']}"
            note += f" · {data['phase']} · 轮次 {data['run_id']}"
        elif target.startswith('cluster/'):
            note += ' · 单机双执行器 · HDFS 双副本'
        if not team:
            for r in read(root/'baseline.json'):
                groups[r['query_id']] = [('明细',r)]
        for r in data['records']:
            groups.setdefault(r['query_id'],[]).append((r['engine'] if team else '查询层',r))
        foot = '失败组数 '+str(len(data.get('failures',[])))+'。缺测项不参与比较。'
    panels = [overview(groups)] if team else []
    for qid,items in sorted(groups.items()):
        name = qid+'　'+catalog.BY_ID[qid]['name']
        if target=='formats':
            name += ' · '+str(items[0][1]['params']['year'])+' 年'
        if len(items)>1:
            panels.append(panel(name,items,qid))
    single = [(qid+' '+catalog.BY_ID[qid]['name'],v[0][1]) for qid,v in sorted(groups.items()) if len(v)==1]
    if single:
        panels.append(panel('其余查询',single))
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{head}</title><style>{STYLE}</style><main><header><small>电影数据仓库　 /　 B　 /　 性能实验</small>
<h1>{head}</h1><p>{escape(note)}</p><p>单位为毫秒。每组预热一次后测量五次。条形从零起，各图分别按最大中位数缩放。</p></header>
{''.join(panels)}<footer>{foot} 计时包含执行与结果取回，排除建连、启动和 HTTP 往返。</footer></main></html>"""
    (root/'chart.html').write_text(html,encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('target',choices=['formats','demo','sample','v1','v2','v3','cluster/sample','cluster/v1','cluster/v2','cluster/v3','team/sample','team/v1','team/v2','team/v3'])
    build(p.parse_args().target)
