"""Portable query contract. SQL placeholders are always bound, never interpolated from user input."""
import re,math,json
from db import ROOT,VERSION,value
GENRES=['Action','Adventure','Animation','Biography','Comedy','Crime','Documentary','Drama','Family','Fantasy','Film-Noir','History','Horror','Music','Musical','Mystery','Romance','Sci-Fi','Sport','Thriller','War','Western']
def num(k,l,d,lo,hi,step=1):return dict(key=k,label=l,default=d,type='number',min=lo,max=hi,step=step)
def text(k,l,d=''):return dict(key=k,label=l,default=d,type='text')
def select(k,l,d,opts):return dict(key=k,label=l,default=d,type='select',options=[dict(value=v,label=label) for v,label in opts])
def years(a=2000,b=2012):return [num('start_year','起始年份',a,1880,2100),num('end_year','结束年份',b,1880,2100)]
def genre(default='Action',all=False):return select('genre','电影类型',default,([('','全部类型')] if all else [])+[(g,g) for g in GENRES])
lim=num('limit','最多返回',20,1,200)
queries=[]
def add(name,group,desc,params,cols,sql):
    id='Q%02d'%(len(queries)+1)
    cs=[]
    for t in cols.split():
        k,l,d=t.split('|')
        cs.append(dict(key=k,label=l,type=d))
    queries.append(dict(id=id,name=name,group=group,description=desc,params=params,columns=cs,sql=sql.strip()))
yearcols='release_year|上映年份|int movie_count|电影数|int product_count|商品版本|int review_count|评论数|int'
add('上映年份统计','电影','按 IMDb 上映年份统计电影、商品版本及其有效评论。',years(),yearcols,
"""SELECT release_year,COUNT(*) AS movie_count,SUM(product_count) AS product_count,SUM(review_count) AS review_count
FROM dim_movie WHERE release_year BETWEEN :start_year AND :end_year GROUP BY release_year ORDER BY release_year""")
add('评论时间分布','评论','按 UTC 评论时间分组，星期一为 1。电影发行日另行统计。',
 [num('year','评论年份',2010,1997,2012),select('grain','分组', 'month',[('month','月份'),('quarter','季度'),('weekday','星期')])],
 'period_no|时段序号|int review_count|评论数|int avg_score|平均评分|number',
"""SELECT CASE CAST(:grain AS VARCHAR(12)) WHEN 'month' THEN d.month_no WHEN 'quarter' THEN d.quarter_no ELSE d.iso_weekday END AS period_no,
 COUNT(*) AS review_count,ROUND(CAST(AVG(r.score) AS NUMERIC),3) AS avg_score
FROM fact_review r JOIN dim_day d ON d.day_id=r.day_id WHERE d.calendar_year=:year GROUP BY 1 ORDER BY 1""")
add('片名与版本','电影','按片名或原名查找，版本按不同商品编号计数。',[text('title','片名关键词','Harry Potter'),lim],
 'title|电影|text release_year|上映年|int version_count|版本数|int review_count|评论数|int work_id|作品编号|text',
"""SELECT m.title,m.release_year,COUNT(*) AS version_count,m.review_count,m.work_id FROM dim_movie m
JOIN dim_edition e ON m.work_id=e.work_id
WHERE lower(m.title) LIKE lower(:title) ESCAPE '!' OR lower(m.original_title) LIKE lower(:title) ESCAPE '!'
GROUP BY m.work_id,m.title,m.release_year,m.review_count ORDER BY m.release_year,m.work_id LIMIT :limit""")
add('导演作品数','人物','姓名按关键词匹配，同名的不同身份分行显示。',[text('director','导演姓名','Steven Spielberg'),lim],
 'canonical_name|导演|text movie_count|作品数|int first_year|最早上映|int last_year|最晚上映|int identity_key|身份编号|text',
"""SELECT p.canonical_name,COUNT(*) AS movie_count,MIN(m.release_year) AS first_year,MAX(m.release_year) AS last_year,p.identity_key
FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key JOIN dim_movie m ON m.work_id=c.work_id
WHERE c.credit_role='director' AND lower(p.canonical_name) LIKE lower(:director) ESCAPE '!'
GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT :limit""")
add('演员参演作品','人物','每人每部电影只计一次。主演数只计已核实的作品，缺乏证据时留空。',[text('actor','演员姓名','Tom Hanks'),lim],
 'canonical_name|演员|text movie_count|参演数|int starring_count|主演数|int identity_key|身份编号|text',
"""SELECT p.canonical_name,COUNT(DISTINCT c.work_id) AS movie_count,
 NULLIF(COUNT(DISTINCT CASE WHEN c.credit_role='starring' THEN c.work_id END),0) AS starring_count,p.identity_key
 FROM dim_person p JOIN work_credit c ON p.identity_key=c.identity_key
 WHERE c.credit_role IN ('actor','starring') AND lower(p.canonical_name) LIKE lower(:actor) ESCAPE '!'
 GROUP BY p.identity_key,p.canonical_name ORDER BY movie_count DESC,p.identity_key LIMIT :limit""")
add('电影类型统计','电影','多类型作品会出现在多个类别中，不能对各类别电影数求和。',[genre('',True),*years(1914,2012)],
 'genre|电影类型|text movie_count|电影数|int review_count|评论数|int',
"""SELECT g.genre,COUNT(*) AS movie_count,SUM(m.review_count) AS review_count FROM movie_genre g JOIN dim_movie m ON m.work_id=g.work_id
 WHERE (:genre='*' OR g.genre=:genre) AND m.release_year BETWEEN :start_year AND :end_year GROUP BY g.genre ORDER BY movie_count DESC,g.genre""")
add('评分分布','评论','按指定 UTC 评论年份统计去重后各分值的评论数量。',[num('year','评论年份',2011,1997,2012)],
 'score|评分|number review_count|评论数|int',
"""SELECT score,COUNT(*) AS review_count FROM fact_review WHERE day_id BETWEEN :day_min AND :day_max GROUP BY score ORDER BY score""")
add('高分电影','评论','评分下限含边界，作品均分至少保留指定数量的评论。',[num('min_score','最低均分',4,1,5,0.1),num('min_reviews','最少评论',100,1,2000000),lim],
 'title|电影|text release_year|上映年|int avg_score|平均评分|number review_count|评论数|int work_id|作品编号|text',
"""SELECT title,release_year,avg_score,review_count,work_id FROM dim_movie
 WHERE avg_score>=:min_score AND review_count>=:min_reviews ORDER BY avg_score DESC,review_count DESC,work_id LIMIT :limit""")
add('演员合作排行','人物','每部电影中按身份键组成无序演员对，按共同参演的不同电影数排序。',[num('min_films','最少合作部数',2,1,500),lim],
 'actor_a|演员一|text actor_b|演员二|text movie_count|合作数|int id_a|身份一|text id_b|身份二|text',
"""SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,x.movie_count,x.id_a,x.id_b FROM
 (SELECT a.identity_key AS id_a,b.identity_key AS id_b,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<b.identity_key
 WHERE a.credit_role='actor' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=:min_films) x
 JOIN dim_person p ON x.id_a=p.identity_key JOIN dim_person q ON x.id_b=q.identity_key
 ORDER BY x.movie_count DESC,x.id_a,x.id_b LIMIT :limit""")
add('组合筛选','电影','片名、年份、类型、导演与演员条件取交集。留空表示不限制。',[text('title','片名'),*years(1990,2012),genre('Drama',True),text('actor','演员'),text('director','导演'),lim],
 'title|电影|text release_year|上映年|int avg_score|平均评分|number review_count|评论数|int work_id|作品编号|text',
"""SELECT m.title,m.release_year,m.avg_score,m.review_count,m.work_id FROM dim_movie m
 WHERE m.release_year BETWEEN :start_year AND :end_year AND (lower(m.title) LIKE lower(:title) ESCAPE '!' OR lower(m.original_title) LIKE lower(:title) ESCAPE '!')
 AND (:genre='*' OR m.work_id IN (SELECT g.work_id FROM movie_genre g WHERE g.genre=:genre))
 AND (:actor='%%' OR m.work_id IN (SELECT c.work_id FROM work_credit c JOIN dim_person p ON p.identity_key=c.identity_key WHERE c.credit_role='actor' AND lower(p.canonical_name) LIKE lower(:actor) ESCAPE '!'))
 AND (:director='%%' OR m.work_id IN (SELECT c.work_id FROM work_credit c JOIN dim_person p ON p.identity_key=c.identity_key WHERE c.credit_role='director' AND lower(p.canonical_name) LIKE lower(:director) ESCAPE '!'))
 ORDER BY m.review_count DESC,m.work_id LIMIT :limit""")
add('筛选与排除审计','溯源','按 ASIN 审计商品，评论仅在同一商品内去重。待确认含采集失败或匹配证据不足的商品。',[],
 'category|最终分类|text product_count|商品数|int raw_reviews|原始评论|int valid_reviews|有效评论|int dedup_reviews|商品内去重|int quarantine_reviews|隔离评论|int',
"""SELECT CASE category WHEN 'movie' THEN '电影' WHEN 'tv' THEN '电视作品' WHEN 'collection' THEN '合集'
 WHEN 'non_movie' THEN '明确非电影' WHEN 'other' THEN '其他' ELSE '待确认' END AS category,
 product_count,raw_reviews,valid_reviews,dedup_reviews,quarantine_reviews FROM scope_audit ORDER BY product_count DESC, scope_audit.category ASC""")
add('哈利波特溯源','溯源','按 8 部正传的作品编号核对。快照引用和本次已核验 HTML 分开统计。',[],
 'work_id|作品编号|text title|电影|text release_year|年份|int version_count|版本|int page_count|商品页|int success_count|采集成功|int snapshot_refs|快照引用|int verified_snapshots|已核验原文|int review_count|评论数|int',
 'SELECT work_id,title,release_year,version_count,page_count,success_count,snapshot_refs,verified_snapshots,review_count FROM hp_work ORDER BY release_year,work_id')
add('导演与演员合作','人物','按合作作品数统计导演与演员，排除同一身份的自导自演。',[num('min_films','最少合作部数',2,1,500),lim],
 'director|导演|text actor|演员|text movie_count|合作数|int director_id|导演编号|text actor_id|演员编号|text',
"""SELECT p.canonical_name AS director,q.canonical_name AS actor,x.movie_count,x.director_id,x.actor_id FROM
 (SELECT a.identity_key AS director_id,b.identity_key AS actor_id,COUNT(*) AS movie_count FROM work_credit a JOIN work_credit b
 ON a.work_id=b.work_id AND a.identity_key<>b.identity_key
 WHERE a.credit_role='director' AND b.credit_role='actor' GROUP BY a.identity_key,b.identity_key HAVING COUNT(*)>=:min_films) x
 JOIN dim_person p ON x.director_id=p.identity_key JOIN dim_person q ON x.actor_id=q.identity_key
 ORDER BY x.movie_count DESC,x.director_id,x.actor_id LIMIT :limit""")
add('类型内演员组合','人物','以合作电影的去重评论总数衡量关注度。每部电影对同一无序组合只计一次。',[genre(),select('size','组合人数','2',[('2','两人'),('3','三人')]),lim],
 'actor_a|演员一|text actor_b|演员二|text actor_c|演员三|text movie_count|电影数|int attention|评论总数|int id_a|身份一|text id_b|身份二|text id_c|身份三|text',
"""SELECT p.canonical_name AS actor_a,q.canonical_name AS actor_b,s.canonical_name AS actor_c,x.movie_count,x.attention,x.id_a,x.id_b,x.id_c
 FROM (SELECT a.identity_key AS id_a,b.identity_key AS id_b,c.identity_key AS id_c,COUNT(*) AS movie_count,SUM(m.review_count) AS attention
 FROM movie_genre g JOIN dim_movie m ON g.work_id=m.work_id JOIN work_credit a ON a.work_id=m.work_id AND a.credit_role='actor'
 JOIN work_credit b ON b.work_id=a.work_id AND b.credit_role='actor' AND b.identity_key>a.identity_key
 LEFT JOIN work_credit c ON c.work_id=a.work_id AND c.credit_role='actor' AND c.identity_key>b.identity_key AND :size='3'
 WHERE g.genre=:genre AND (:size='2' OR c.identity_key IS NOT NULL) GROUP BY a.identity_key,b.identity_key,c.identity_key) x
 JOIN dim_person p ON p.identity_key=x.id_a JOIN dim_person q ON q.identity_key=x.id_b LEFT JOIN dim_person s ON s.identity_key=x.id_c
 ORDER BY x.attention DESC,x.movie_count DESC,x.id_a,x.id_b,x.id_c LIMIT :limit""")
# Existing versioned QA and comparison runs cover exactly these fourteen queries.
BASE_IDS=tuple(q['id'] for q in queries)
add('正面评价电影','评论','按正面评论数降序，同数按作品编号升序。英文正文中正面词出现次数超过负面词即为正面。未命中词典的评论不计入，星级不参与判断。',
 [num('min_positive','最少正面评论数',1,1,2000000),lim],
 'work_id|作品编号|text title|电影|text positive_reviews|正面评论数|int',
"""SELECT m.work_id,m.title,COUNT(*) AS positive_reviews
 FROM fact_review r JOIN review_sentiment s ON s.logical_review_id=r.logical_review_id
 JOIN dim_movie m ON m.work_id=r.work_id
 WHERE s.label='positive' AND s.method_version='en-body-count-v1'
 GROUP BY m.work_id,m.title HAVING COUNT(*)>=:min_positive
 ORDER BY positive_reviews DESC,m.work_id ASC LIMIT :limit""")
add('上映日期分布','电影','仅统计有日级发行日期的电影。按记录日期的年份筛选，周一为 1，不用评论日代替。',
 [num('year','发行年份',2001,1880,2100), select('grain','分组','month',[('month','月份'),('quarter','季度'),('weekday','星期')])],
 'period_no|期间|int movie_count|电影数|int',
"""WITH parts AS (
 SELECT CAST(substr(CAST(release_date AS VARCHAR(32)),1,4) AS INTEGER) AS yy,
        CAST(substr(CAST(release_date AS VARCHAR(32)),6,2) AS INTEGER) AS mm,
        CAST(substr(CAST(release_date AS VARCHAR(32)),9,2) AS INTEGER) AS dd
 FROM dim_movie WHERE release_date IS NOT NULL
), calendar AS (
 SELECT mm,dd,yy-CASE WHEN mm<3 THEN 1 ELSE 0 END AS y,
        mm+CASE WHEN mm<3 THEN 12 ELSE 0 END AS m
 FROM parts WHERE yy=:year
)
SELECT CASE CAST(:grain AS VARCHAR(12)) WHEN 'month' THEN mm
 WHEN 'quarter' THEN CAST(FLOOR((mm-1)/3.0) AS INTEGER)+1
 ELSE 1+CAST(dd+FLOOR(13*(m+1)/5.0)+y+FLOOR(y/4.0)-FLOOR(y/100.0)+FLOOR(y/400.0)+5 AS INTEGER)%7 END AS period_no,
 COUNT(*) AS movie_count FROM calendar GROUP BY 1 ORDER BY 1""")
BY_ID={q['id']:q for q in queries}
def public(version=None):
    return [{k:v for k,v in q.items() if k!='sql'} for q in queries
            if q['id']!='Q16' or version in (None,'movies-v3')]
def validate(qid,args):
    if qid not in BY_ID or not isinstance(args,dict):raise ValueError('查询编号或参数格式错误')
    fields=BY_ID[qid]['params']
    if set(args)-{x['key'] for x in fields}:raise ValueError('包含未定义参数')
    out={}
    for f in fields:
        k=f['key'];x=args.get(k,f['default'])
        if f['type']=='number':
            if isinstance(x,bool):raise ValueError(k)
            try:y=float(x)
            except (ValueError,TypeError,OverflowError):raise ValueError('数值参数无效 '+k)
            if not f['min']<=y<=f['max'] or (f.get('step')==1 and not y.is_integer()):raise ValueError('参数超出范围 '+k)
            x=int(y) if f.get('step')==1 else y
        else:
            if not isinstance(x,str) or len(x)>160 or '\x00' in x:raise ValueError('字符串参数无效 '+k)
            x=x.strip()
            if f['type']=='select' and x not in {s['value'] for s in f['options']}:raise ValueError('枚举参数错误 '+k)
        out[k]=x
    if out.get('start_year',0)>out.get('end_year',9999):raise ValueError('起始年份不能晚于结束年份')
    return out
def bind(qid,params,sql=None):
    env=validate(qid,params)
    sql=sql or BY_ID[qid]['sql']
    if qid=='Q10':
        # Only retain the relevant, fixed semi-joins. No user-supplied SQL.
        # A generic openGauss plan can otherwise evaluate optional branches for each work.
        lines=[]
        for line in sql.splitlines():
            optional=re.fullmatch(r" AND \(:(genre|actor|director)='(?:\*|%%)' OR (m\.work_id IN .+)\)",line)
            if not optional:lines.append(line)
            elif env[optional[1]]:lines.append(" AND "+optional[2])
        sql='\n'.join(lines)
    if 'year' in env:env.update(day_min=env['year']*10000+101,day_max=env['year']*10000+1231)
    for k in ('actor','title','director'):
        if k in env:env[k]='%'+env[k].replace('!','!!').replace('%','!%').replace('_','!_')+'%'
    if env.get('genre')=='':env['genre']='*'
    args=[]
    def repl(m):
        args.append(env[m.group(1)])
        return '?'
    return re.sub(r':([a-z_]+)',repl,sql),args
def normalize(qid,rows):
    cast={'text':str,'number':float,'int':int}
    return [{col['key']:None if r[col['key']] is None else cast[col['type']](r[col['key']]) for col in BY_ID[qid]['columns']} for r in rows]
if __name__=='__main__':
    (ROOT/'sql/queries.sql').write_text('\n\n'.join('-- '+q['id']+' '+q['name']+'\n'+q['sql']+';' for q in queries)+'\n',encoding='utf8')
    (ROOT/'docs').mkdir(exist_ok=True)
    (ROOT/'docs/query_catalog.json').write_text(json.dumps(public(),ensure_ascii=False,indent=2),encoding='utf8')

