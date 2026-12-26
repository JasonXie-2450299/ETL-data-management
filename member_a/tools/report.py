"""Build a local report from A's chapters, observed plans and measurements. pip install markdown-it-py"""
from pathlib import Path
from markdown_it import MarkdownIt
import base64,html,json,re
root=Path(__file__).resolve().parents[1]
docs=root/'docs'
og=root/'results/opengauss'
data=og/'v1'
def read(p):return json.loads(p.read_bytes())
def img(p):return "data:image/png;base64,"+base64.b64encode(p.read_bytes()).decode()
md=MarkdownIt('commonmark',{'html':False}).enable('table')
def chapter(file):
    block=md.render((docs/file).read_text(encoding='utf8'))
    for target,anchor in [('er.png',img(docs/'er.png')),('governance.md','#audit'),('model.md','#model'),('relational_report.md','#performance')]:
        block=block.replace('"'+target+'"','"'+anchor+'"')
    return block
def card(c):
    i=c['query_id']
    label=names[i]
    a,b=c['baseline_ms'],c['optimized_ms']
    if not (c.get('verified') and c.get('results_equal') and c.get('conditions_comparable')):
        raise ValueError(f'{i} 缺少同轮可比数据，保留上次报告。请从空 schema 一次完成两阶段。')
    def row(title,n):
        return f'<div class="bar"><span>{title}</span><div><i style="width:{n*100/max(a,b):.4f}%"></i></div><b>{n:.2f} ms</b></div>'
    return f'<article><b class="index">{i}</b> {label}'+row('基线',a)+row('调整后',b)+f'<small>耗时{("下降" if a>b else "增加")} {abs(1-b/a)*100:.1f}%</small></article>'
names={q['id']:q['name'] for q in read(docs/'query_catalog.json')}
pairs=read(data/'comparison.json')
latest=read(data/'benchmarks.json')
run_id=latest.get('run_id')
if not run_id or {c['query_id'] for c in pairs}!={'Q01','Q02','Q07','Q09'} or any(
        c.get('baseline_run_id')!=run_id or c.get('optimized_run_id')!=run_id for c in pairs):
    raise ValueError('本轮缺少配套的基线和优化记录，无法生成对照报告。')
monthly=next(c for c in pairs if c['query_id']=='Q02')
heading=f"月度统计的中位耗时从 {monthly['baseline_ms']:.2f} 毫秒变为 {monthly['optimized_ms']:.2f} 毫秒"
day=read(data/'optimized_environment.json')['started_at'][:10]
assert [r['matched'] for r in read(root/'results/comparison_reference.json').values()]==[14,14]
assert read(data/'qa.json')['status']=='passed'
assert len(read(og/'browser/report.json')['tested'])>=8
charts=''.join(card(c) for c in pairs)
table=''
for row in latest['records']:
    k=row['query_id']
    if row['runs']!=5 or row.get('run_id')!=run_id:
        raise ValueError(f'{k} 缺少本轮五次计时')
    plan=html.escape((data/(k+'_optimized.txt')).read_text(encoding='utf8'))
    table+=f'<tr><td>{k}</td><td>{names[k]}</td><td>{row["rows"]}</td>'+''.join(f'<td>{row[t+"_ms"]:.3f}</td>' for t in ['median','mean','min','max'])+'</tr>'
    table+='<tr class="plan"><td colspan="7"><details><summary>查看 SQL、绑定值和执行计划</summary><pre>'+html.escape(row['sql']+'\n\n'+json.dumps(row['args'],ensure_ascii=False))+'\n\n'+plan+'</pre></details></td></tr>'
screens=''.join('<figure><img alt="'+title+'" src="'+img(og/'browser'/(key+'.png'))+'"><figcaption>'+title+'</figcaption></figure>' for key,title in [
 ('benchmark','Q01　上映年份与 openGauss 基准耗时。其他两库尚未接入。'),('source','Q12　《魔法石》两个商品的来源与合并证据。')])
page="""<!DOCTYPE html><html lang="zh-CN"><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>电影数据仓库 | 组员 A 实验报告</title>
<style>
:root{--ink:#18283d;--blue:#195c9c;--gold:#fbc45e;--soft:#f0f4fa}
*{box-sizing:border-box}body{margin:0;color:var(--ink);background:#f4f6fa;font:16px/1.86 "Microsoft YaHei","PingFang SC",sans-serif}
main,header>div,nav>div{max-width:1080px;padding:0 36px;margin:auto}
header{background:#122338;color:white;border-top:6px solid var(--gold);padding:40px 0 36px}header h1{font-size:clamp(32px,6vw,54px);letter-spacing:.02em;line-height:1.15;margin:12px 0 10px}
header b{color:var(--gold);letter-spacing:.12em;font-size:14px}header p{color:#d0deec;margin:6px 0 22px}
.grid,.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.grid div{border-left:2px solid #e7b75c;padding-left:18px;line-height:1.55;color:#c9d8ea}.grid strong{display:block;color:white;font-size:28px;font-variant-numeric:tabular-nums}
nav{background:white;border-bottom:1px solid #d7e0ed}nav>div{display:flex;gap:12px 28px;flex-wrap:wrap;padding-block:14px}a,.index,summary{color:var(--blue)}a{text-underline-offset:4px}nav a{text-decoration:none;font-weight:bold;font-size:15px}
section{background:white;margin:28px auto;padding:30px 36px;border:1px solid #dde5ed;border-radius:12px}
section h1{font-size:26px;line-height:1.5;margin:0 0 18px}h2{font-size:21px;margin:31px 0 8px;color:var(--blue)}h3{font-size:18px;margin:25px 0 6px}p{margin:9px 0 15px}li{margin:9px 0}ul,ol{padding-left:22px}
img{width:100%;height:auto;display:block}figure{margin:0 0 28px}figcaption,small,footer{color:#536985;font-size:14px}figcaption{margin-top:9px}
.cards{grid-template-columns:repeat(2,minmax(0,1fr))}article{padding:14px;background:var(--soft);border-radius:8px}article small{display:block;text-align:right}.index{margin-right:6px}
.bar{display:grid;grid-template-columns:55px minmax(0,1fr) 95px;align-items:center;font-size:14px;margin:7px 0;gap:5px}.bar div{background:#e1e8f0}.bar b{text-align:right;font-variant-numeric:tabular-nums}.bar i{display:block;background:#8496ad;height:10px;min-width:1px}.bar+.bar i{background:#1965a5}
table{width:100%;border-collapse:collapse;font-size:14px;line-height:1.65;margin:17px 0;font-variant-numeric:tabular-nums}th,td{padding:9px;border-bottom:1px solid #dbe2ec;vertical-align:top;text-align:left}th{background:#eaf1fa;color:#22496c;white-space:nowrap}td{overflow-wrap:anywhere}
.plan td{padding:1px 9px 8px}summary{cursor:pointer;font-size:13px}code,pre{font:14px/1.5 Consolas,monospace;background:var(--soft);overflow-wrap:anywhere}pre{padding:15px;white-space:pre-wrap}code{padding:2px}
.scroll{overflow:auto}#evidence table{table-layout:fixed;min-width:650px}#evidence td:nth-child(n+3){text-align:right}#evidence th:nth-child(2){width:26%}#evidence th:nth-child(n+3){text-align:right}
footer{text-align:center;padding:12px 0 40px}section{overflow-wrap:anywhere}
@media(max-width:760px){main,nav>div,header>div{padding-inline:14px}.grid{grid-template-columns:1fr 1fr}.grid strong{font-size:23px}.cards{grid-template-columns:1fr}section{padding:19px 14px}section h1{font-size:22px}table{min-width:610px}nav>div{gap:5px 18px}}
@media print{body{background:white;font-size:10.5pt;color:#152234}header{background:#14243a;print-color-adjust:exact}nav,footer{display:none}main{max-width:none;padding:0}section{border:none;margin:0;padding:12px 0}section+section{break-before:page}figure,tr,article{break-inside:avoid}h1,h2,h3{break-after:avoid}table{font-size:9pt}.bar{print-color-adjust:exact}.plan{display:none}th,td{padding:4px}.scroll{overflow:visible}img{max-height:245mm;object-fit:contain}}
</style><body id="top"><header><div><b>MOVIES-V1　/　组员 A</b><h1>电影数据仓库</h1>
<p>统一数据发布、openGauss 关系模型与查询性能　·　"""+html.escape(day)+""" UTC</p>
<div class="grid"><div><strong>15,578</strong>电影作品</div><div><strong>21,918</strong>商品版本</div><div><strong>1,291,792</strong>去重评论</div><div><strong>14 / 14</strong>查询与对照库一致</div></div></div></header>
<nav><div><a href="#overview">实验结论</a><a href="#performance">关系仓库</a><a href="#model">ER 图与字典</a><a href="#audit">治理与溯源</a><a href="#evidence">执行计划</a><a href="#ui">界面演示</a></div></nav>
<main><section id="overview"><h1>"""+heading+"""</h1>
<p>冻结版本上的四项对照都返回相同结果。按日期和评分汇总的两项查询获益最大。演员合作排行仍要从演职关系构造演员对，本轮中位耗时略有增加。</p>
<div class="cards">"""+charts+"""</div>
<p><small>热态五次中位数。每组条形以本组较长耗时为满格，组间请比较数字。校对库为 SQLite，尚无 Spark SQL、Neo4j 的实测成绩。</small></p></section>
<section id="performance">"""+chapter('relational_report.md')+"""</section><section id="model">"""+chapter('model.md')+"""</section>
<section id="audit">"""+chapter('governance.md')+"""</section><section id="evidence"><h1>附录 A　正式库的 14 条默认查询</h1>
<p>各列单位为毫秒。展开查询行可查看优化阶段的执行语句、绑定值及另一次 EXPLAIN ANALYZE 记录。</p>
<table><thead><tr><th>编号</th><th>查询</th><th>行数</th><th>中位数</th><th>平均值</th><th>最短</th><th>最长</th></tr></thead><tbody>"""+table+"""</tbody></table></section>
<section id="ui"><h1>附录 B　查询页与来源证据</h1>"""+screens+"""</section>
<footer><a href="#top">回到开头</a>　·　<a href="../README.md">工程说明</a>　·　<a href="http://127.0.0.1:8765/">本机查询页</a></footer></main></body></html>"""
page=page.replace('<table>','<div class="scroll"><table>').replace('</table>','</table></div>')
(docs/'report.html').write_text(page,encoding='utf8')
print('Report created',len(page),len(names))
