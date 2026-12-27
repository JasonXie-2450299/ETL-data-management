"""Create the offline HTML view from the checked archive."""
from pathlib import Path
from html import escape as e
import json,sys
from verify_results import read,summarize,walk
folder=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent
rows=summarize(folder)
names={item['id']:item['name'] for item in read(folder,"query_catalog")}
p=['baseline','optimized']
runs={item:read(folder,item) for item in ('baseline','optimized','baseline_repeat','optimized_repeat')}
profiles={phase:read(folder,phase+'_profile') for phase in p}
env=read(folder,'environment')
def tree(n,level=0):
    name=n['operatorType'].split('@')[0]
    text=n['args'].get('Details','')
    highlight=' class="index"' if 'Index' in name else ''
    parts=[f'<tr{highlight}><td style="padding-left:{10+level*12}px"><b>{e(name)}</b><small>{e(text)}</small></td><td>{n["rows"]:,}</td><td>{n["dbHits"]:,}</td></tr>']
    parts.extend(tree(c,level+1) for c in n.get('children',[]))
    return ''.join(parts)
def plan(q,phase):
    z=profiles[phase][q]
    name={'baseline':'基线','optimized':'加索引后'}[phase]
    return f'<section><h3>{name} · {z["db_hits"]:,} DB Hits</h3><table><thead><tr><th>PROFILE 算子</th><th>行数</th><th>DB Hits</th></tr></thead><tbody>{tree(z["plan"])}</tbody></table></section>'
def detail(i,row):
    q=row['query']
    a,b=row['baseline_ms'],row['optimized_ms']
    x,y=row['speedup'],row['repeat_speedup']
    color='good' if x>1 and y>1 else 'bad' if x<1 and y<1 else 'mixed'
    times=[]
    for r,n in zip(runs.values(),('首轮 · 基线','首轮 · 加索引后','复测 · 基线','复测 · 加索引后')):
        rec=r['records'][i]
        times.append('<tr><td>'+n+'</td>'+''.join(f'<td>{v:.3f}</td>' for v in rec['elapsed_ms']+[rec['median_ms']])+'</tr>')
    hits=row['hit_reduction_pct']
    label='持平' if not hits else f'{hits:+.1f}%'
    return f'''<details><summary>
    <b><em>{q}</em>{e(names[q])}</b><span>{a:.3f}</span><span>{b:.3f}</span>
    <span class="bars"><i style="width:{100*a/max(a,b):.3f}%"></i><i style="width:{100*b/max(a,b):.3f}%"></i></span>
    <span class="{color}">{x:.2f}×</span><span>{y:.2f}×</span><span>{label}</span></summary>
    <article><h3>查询参数与原始计时 · 毫秒</h3>
    <p>{e(json.dumps(row['params'],ensure_ascii=False))}　返回 {row['rows']} 行</p>
    <table><thead><tr><th>轮次与阶段</th><th>第 1 次</th><th>第 2 次</th><th>第 3 次</th><th>第 4 次</th><th>第 5 次</th><th>中位数</th></tr></thead><tbody>{''.join(times)}</tbody></table>
    <div class="plans">{plan(q,p[0])}{plan(q,p[1])}</div>
    <h3>参数化 Cypher</h3><pre>{e(profiles['baseline'][q]['cypher'])}</pre></article></details>'''
win=sum(r['speedup']>1 and r['repeat_speedup']>1 for r in rows)
loss=sum(r['speedup']<1 and r['repeat_speedup']<1 for r in rows)
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Neo4j 正式版 · 索引实验</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f6;color:#172d42;font:15px/1.6 'Microsoft YaHei',sans-serif;font-variant-numeric:tabular-nums}main{max-width:1230px;margin:auto;padding:30px}
header{background:#112d43;color:white;padding:28px 34px;border-radius:12px}header p{margin:0;color:#c5daea}h1{font-size:30px;margin:6px 0}strong{color:#74dec5;letter-spacing:2px;font-size:13px}h2{font-size:20px;margin:25px 0 4px}p{color:#516476;margin:6px 0 16px}
.sheet{overflow-x:auto;background:white;border:1px solid #dde5e9;border-radius:10px}.body{min-width:930px}
summary,.legend{display:grid;grid-template-columns:2fr .85fr .95fr 1.5fr .9fr .9fr 1fr;align-items:center;text-align:right;padding:11px 18px;gap:12px}
summary{cursor:pointer;border-top:1px solid #e2e8ea;list-style:none}summary:hover,details[open] summary{background:#e5f4f2}
summary b,.legend b{text-align:left}em{font:600 14px monospace;color:#61778b;margin-right:10px}
summary b:before{content:'＋';margin-right:6px}details[open] summary b:before{content:'−'}
.legend{background:#e6ecf0;font-size:13px;color:#385067}.bars i{display:block;height:7px;background:#7793ae;margin:3px 0;border-radius:2px}.bars i+i{background:#03836e}
.good,.bad,.mixed{font-weight:bold}.good{color:#007362}.bad{color:#ad4626}.mixed{color:#657583}
article{padding:6px 20px 20px;background:#f8fbfc}table{width:100%;border-collapse:collapse;font-size:13px;line-height:1.55}
th,td{text-align:right;padding:7px 10px;border-bottom:1px solid #d8e2e6;white-space:nowrap}th:first-child,td:first-child{text-align:left;white-space:normal;overflow-wrap:anywhere}th{background:#e6ecf0}section{min-width:0}small{display:block;color:#486075;font:12px/1.45 Consolas,monospace}.plans{display:grid;grid-template-columns:1fr 1fr;gap:18px}.index{background:#d8f2e8}pre{background:#19374b;color:#f8fafc;padding:15px;white-space:pre-wrap}footer{margin-top:22px;color:#607683;font-size:13px}button{padding:7px 12px;background:#fff;border:1px solid #98adb9;border-radius:6px;cursor:pointer;float:right}
@media(max-width:650px){main{padding:10px}header{padding:16px}h1{font-size:23px}button{float:none;margin-top:12px}}@media print{body{background:white}main{padding:0}.sheet{overflow:visible}.body{min-width:0}summary,.legend{font-size:11px;padding:6px;gap:2px}button{display:none}header{background:white;color:black}header p,strong{color:black}}
</style><main><header><strong>MOVIES-V1　/　NEO4J 5.26.0</strong><h1>六个二级索引改变了哪些查询？</h1>
<p>15,578 部电影　·　1,291,792 条评论　·　14 组默认参数　·　同库配对实验</p></header>"""
html+=f"""<button onclick="document.querySelectorAll('details').forEach(d=>d.open=false)">收起全部计划</button>
<h2>两轮都加快 {win} 项，两轮都变慢 {loss} 项，其余 {14-win-loss} 项方向不一</h2>
<p>点击查询展开原始耗时和 PROFILE 计划。蓝灰条为基线，绿色条为加索引后。条长只在同一行比较，时间为首轮中位数。</p>
<div class="sheet"><div class="body"><div class="legend"><b>查询与计划</b><span>基线 ms</span><span>索引后 ms</span><span>相对耗时</span><span>首轮加速比</span><span>复测加速比</span><span>访问减少率</span></div>"""
html+=''.join(detail(i,r) for i,r in enumerate(rows))
html+=f"""</div></div>
<h2>读图说明</h2><p>加速比为基线中位数除以索引后中位数，大于 1 表示更快。访问减少率按 PROFILE 的 DB Hits 总量计算，正值表示逻辑访问减少。索引算子以浅绿色标记。DB Hits 不能直接换算成物理磁盘读取次数。</p>
<p>每阶段两轮，每轮各预热 1 次、实测 5 次。两轮按同一查询顺序执行，未清空缓存。PROFILE 单独采集，不计入耗时。两轮方向一致也不等于统计显著，尤其应结合访问量和查询计划解读短查询。</p>
<footer>Neo4j Community · Windows 11 · 成员 C 单库实验 · 配对编号 {env['pair_id']}</footer></main></html>"""
(folder/"chart.html").write_text(html,encoding="utf-8")
