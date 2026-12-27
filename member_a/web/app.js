"use strict";
const $ = id => document.getElementById(id);
const icons = {
  menu:"M3 6h18M3 12h18M3 18h18", close:"M6 6l12 12M18 6L6 18",
  settings:"M3 6h7m4 0h7M3 12h12m4 0h2M3 18h3m4 0h11M10 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0m5 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M6 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  grid:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z", calendar:"M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2zM7 3v4m10-4v4M3 10h18M7 14h2M14 14h2M7 17h2",
  clock:"M12 3a9 9 0 1 0 .01 0zM12 7v5l4 2", history:"M3 4v5h5M3 9a9 9 0 1 1 .3 7M12 7v5l3 2",
  movie:"M4 3h16q1 0 1 1v16q0 1-1 1H4q-1 0-1-1V4q0-1 1-1zM7 3v18M17 3v18M3 9h4M3 15h4M17 9h4M17 15h4M7 12h10",
  camera:"M3 8h11q1 0 1 1v9q0 1-1 1H3q-1 0-1-1V9q0-1 1-1zM15 12l6-3v9l-6-3M3 5h4m3 0h4",
  person:"M8 7a4 4 0 1 0 8 0 4 4 0 1 0-8 0zM4 21v-2a8 6 0 0 1 16 0v2",
  star:"M12 2l3 6 6.8 1-5 5 1.3 7-6.1-3.2L5.8 21l1.3-7-5-5 6.8-1z",
  chart:"M4 3v17h17M8 15v-4m5 4V6m5 9V9", tag:"M3 3h8l10 10-8 8L3 11zM7 7l1 1",
  people:"M3 21v-1a6 5 0 1 1 12 0v1M5 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0M17 5a3 3 0 0 1 0 6m0 4q5 1 4 6",
  filter:"M3 5h18l-7 8v6l-4 2v-8z", wand:"M3 18l12-12 3 3L6 21zM11 10l3 3M6 2v6M3 5h6M19 13v6M16 16h6",
  audit:"M4 5h5l2-2h2l2 2h5v16H4zM8 12l3 3 5-6", link:"M10 13a4.5 4.5 0 0 0 6.7.3l3-3a4.5 4.5 0 0 0-6.4-6.4l-1.8 1.8M14 11a4.5 4.5 0 0 0-6.7-.3l-3 3a4.5 4.5 0 0 0 6.4 6.4l1.8-1.8",
  search:"M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0M15 15l6 6", next:"M9 5l7 7-7 7", prev:"M15 5l-7 7 7 7",
  database:"M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0M3 6v12a9 3.5 0 1 0 18 0V6M3 12a9 3.5 0 1 0 18 0",
  play:"M6 4l14 8-14 8z",reset:"M4 4v6h6M4 10a8.5 8.5 0 1 1 1 7",
  download:"M12 3v12M7 10l5 5 5-5M4 16v4h16v-4",sort:"M8 20V4L4 8m12-4v16l4-4",
  up:"M12 20V4L6 10m6-6 6 6",down:"M12 4v16l6-6m-6 6-6-6",
  info:"M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 11v5M12 8h.01",check:"M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M8 12l3 3 5-6"
};
function icon(name,size=17){
  return '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="'+(name==="play"?"currentColor":"none")+'" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+(icons[name]||icons.grid)+'"/></svg>';
}
document.querySelectorAll("[data-icon]").forEach(e=>e.innerHTML=icon(e.dataset.icon,e.dataset.icon==="play"?15:17));
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
const num = n=>new Intl.NumberFormat("zh-CN",{maximumFractionDigits:4}).format(n);
const asNumber = v=>v!==null && v!=="" && v!==undefined && Number.isFinite(+v);
const timeText = v=>asNumber(v)?Number(v).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:3}):"—";
const val = v=>v==null||v===""?"—":typeof v==="number"?num(v):String(v);
const stable = obj=>JSON.stringify(Object.keys(obj||{}).sort().map(k=>[k,String(obj[k])]));
const isNumeric=c=>["int","integer","number","float","decimal","real"].includes(c.type);
const queryIcons=["calendar","clock","movie","camera","person","tag","chart","star","people","filter","audit","wand","link","people","check"];
const E={sqlite:"SQLite",opengauss:"openGauss",spark:"Spark SQL",neo4j:"Neo4j"};
const targets=["opengauss","spark","neo4j"];
const colors={opengauss:"#3f75c6",spark:"#e27832",neo4j:"#1b9687",sqlite:"#667891"};
let base="", cat=null, q=null, data=null, rows=[], columns=[], engine="", metric="", params={}, querySeq=0, req=null, benchRows=[], benchMsg="", tab="now", page=1, size=10, sortKey="", direction=1, recent=[], toastTimer, pending=false;
let benchSeq=0, benchWarnings="", benchSelection="";
try{base=localStorage.getItem("movielabBase")||"";}catch{}
function toast(t){
  $("toast").textContent=t;$("toast").hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$("toast").hidden=true,2800);
}
function notice(t,retry=false){
  $("notice").hidden=!t;
  $("notice").innerHTML=esc(t)+(retry?' <button class="link" id="retry">重试</button>':"");
  if(retry)$("retry").onclick=()=>cat?execute():boot();
}
function menu(show){
  document.body.classList.toggle("open",show);$("shade").hidden=!show;
}
async function api(endpoint,options={},deadline=15000,url=base){
  const ctrl=new AbortController();
  const timer=setTimeout(()=>ctrl.abort(),deadline);
  if(options.signal)options.signal.addEventListener("abort",()=>ctrl.abort(),{once:true});
  try{
    const response=await fetch(url+"/api/"+endpoint,{cache:"no-store",...options,signal:ctrl.signal});
    let obj;
    try{obj=await response.json();}catch{throw new Error("接口未返回有效 JSON，请检查服务地址。");}
    if(!response.ok || obj.error) throw new Error(obj.error?.message||obj.error||obj.detail||("HTTP "+response.status));
    return obj;
  } catch(err){
    if(err.name==="AbortError")throw new Error("请求已中止或超时。");
    if(err instanceof TypeError)throw new Error("无法访问 API，请检查服务地址、网络及跨域配置。");
    throw err;
  } finally {clearTimeout(timer);}
}
function nav(){
  const groups=new Map(), filter=$("search").value.trim().toLowerCase();
  for(const item of cat?.queries||[]){
    if(filter && ![item.id,item.name,item.group,item.description].join(" ").toLowerCase().includes(filter))continue;
    const group=item.group||"常用查询";
    if(!groups.has(group))groups.set(group,[]);
    groups.get(group).push(item);
  }
  $("queries").innerHTML=Array.from(groups,([name,list])=>"<h3>"+esc(name)+"</h3>"+list.map(i=>
    '<button data-id="'+esc(i.id)+'" title="'+esc(i.id+" "+i.name)+'" aria-current="'+(i.id===q?.id)+'">'+icon(queryIcons[Number(i.id.slice(1))-1])+'<span>'+esc(i.name)+'</span></button>'
  ).join("")).join("")||'<div class="empty">没有匹配的查询</div>';
}
function fields(values){
  $("fields").replaceChildren();
  for(const p of q.params||[]){
    const label=document.createElement("label");
    label.textContent=p.label;
    const e=document.createElement(p.type==="select"?"select":"input");
    e.name=p.key;
    if(p.type==="select"){
      for(const opt of p.options||[])e.add(new Option(opt.label??opt,opt.value??opt));
    }else{
      e.type=p.type==="number"?"number":"text";
      if(p.min!=null)e.min=p.min;if(p.max!=null)e.max=p.max;
      if(p.type==="number")e.step=p.step??(Number.isInteger(p.default)?"1":"any");
      if(p.placeholder)e.placeholder=p.placeholder;
    }
    e.value=values?.[p.key]??p.default??"";
    e.required=p.required===true || (p.type==="number" && p.required!==false && p.default!=null);
    label.append(e);$("fields").append(label);
  }
}
function values(){
  const raw=new FormData($("params")), result={};
  for(const p of q.params||[]){
    const v=String(raw.get(p.key)??"").trim();
    if(p.type==="number" && v==="")continue;
    result[p.key]=p.type==="number"?Number(v):v;
  }
  return result;
}
function selectQuery(id,override){
  const next=cat?.queries.find(x=>x.id===id);if(!next)return;
  q=next;menu(false);
  // Keep the query identifier shareable; search strings and API URLs stay out of links.
  if(window.location && window.location.hash!=="#"+q.id && /^Q\d+$/.test(q.id)){
    const method=/^#Q\d+$/.test(window.location.hash)?"pushState":"replaceState";
    window.history[method](null,"","#"+q.id);
  }
  $("hero").hidden=false;
  $("qid").textContent=q.id;
  $("name").textContent=q.name;
  $("description").textContent=q.description||"";
  $("group").textContent=q.group||q.id;
  $("reset").hidden=!(q.params||[]).length;
  document.title=q.name+" · 电影数据仓库";
  fields(override);nav();window.scrollTo(0,0);
  execute();
}
function setPrompt(message){
  $("hint").hidden=!message;
  $("hint").textContent=message;
}
function modified(){
  if(data)setPrompt(stable(values())!==stable(params)?"条件已更改，执行查询后更新下方结果。":"");
}
function loading(message){
  $("summary").hidden=$("result").hidden=true;
  $("loading").hidden=!message;
  $("loading").innerHTML=message?'<span class="spinner"></span>'+esc(message):"";
}
function submitting(v){
  pending=v;$("execute").disabled=v;
  $("execute").innerHTML=(v?'<span class="spinner"></span>':icon("play",15))+(v?"查询中":"执行查询");
}
async function boot(supplied){
  const seq=++querySeq;
  req?.abort();cat=null;q=null;data=null;benchRows=[];recent=[];benchMsg="正在读取基准结果";
  benchWarnings="";benchSelection="";
  notice("");setPrompt("");loading("正在连接数据服务");
  $("hero").hidden=true;$("queries").replaceChildren();
  $("mode").textContent="连接中";$("mode").classList.remove("off");
  $("vname").textContent="连接中";
  try{
    const catalog=supplied||await api("catalog");
    if(seq!==querySeq)return;
    if(!catalog?.queries?.length||!catalog.version)throw new Error("查询目录为空或缺少数据版本。");
    cat=catalog;
    $("mode").textContent=({sqlite:"SQLite 本地预览",opengauss:"openGauss",compare:"多库对比"}[cat.mode]||"服务在线");
    $("vname").textContent=cat.version;$("search").value="";
    const hash=window.location?.hash.slice(1);
    selectQuery(cat.queries.find(x=>x.id===hash)?.id||cat.queries.find(x=>x.id==="Q01")?.id||cat.queries[0].id);
    benchmarkData(catalog);
  }catch(err){
    if(seq!==querySeq)return;
    $("mode").classList.add("off");$("mode").textContent="未连接";$("vname").textContent="服务不可用";
    loading("");notice(err.message+" 可在右上角的接口设置中修改服务地址。",true);
  }
}
async function benchmarkData(catalog){
  const seq=++benchSeq;
  try{
    const r=await api("benchmarks");
    if(cat!==catalog||seq!==benchSeq)return;
    if(r.version!==cat.version)throw new Error("基准数据版本与当前查询不一致。");
    if(!Array.isArray(r.records))throw new Error("基准数据格式不符合约定。");
    benchRows=r.records;
    benchWarnings=[r.rejected>0?"已排除 "+num(r.rejected)+" 条无效记录。":"",
                   r.file_errors>0?num(r.file_errors)+" 个基准文件读取失败。":""].join("");
    benchMsg=r.records.length?"当前查询及参数尚无同版本基准记录。":"暂无同版本基准记录。";
  } catch(err){
    if(cat!==catalog||seq!==benchSeq)return;
    benchRows=[];benchWarnings="";
    benchMsg="基准结果不可用。"+err.message;
  }
  if(tab==="bench"&&data)timings();
}
async function execute(){
  if(!q || !$("params").reportValidity())return;
  const args=values();
  for(const k of Object.keys(args)){
    if(k.startsWith("start_")){
      const end=k.replace(/^start_/,"end_");
      if(end in args && args[k]>args[end]){
        notice("起始值不能大于结束值，请调整查询条件。");return;
      }
    }
  }
  const seq=++querySeq;
  req?.abort();req=new AbortController();
  data=null;params=args;
  notice("");setPrompt("");submitting(true);loading("正在查询 "+q.name);
  try{
    const result=await api("query",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({query_id:q.id,params,version:cat.version}),signal:req.signal},120000);
    if(seq!==querySeq)return;
    if(result.query_id!==q.id||result.version!==cat.version)throw new Error("返回的查询编号或数据版本不一致，请刷新目录。");
    if(!Array.isArray(result.results))throw new Error("返回结果格式异常。");
    data=result;loading("");$("summary").hidden=false;
    const usable=targets.concat("sqlite").map(id=>data.results.find(r=>r.engine===id&&r.status==="ok"&&Array.isArray(r.rows))).filter(Boolean);
    $("engine").innerHTML=usable.map(r=>'<option value="'+esc(r.engine)+'">'+esc(E[r.engine])+(r.engine==="sqlite"?" · 本地":"")+"</option>").join("");
    $("result").hidden=!usable.length;
    if(!usable.length){
      const msg=q.id==="Q15"?"正面评价查询不可用，请确认已加载同版本的情感标签并检查引擎连接。":
        data.results.find(r=>r.error&&r.status==="error")?.error||"没有可用的查询引擎。";
      notice(String(msg),true);
    } else {
      recent.unshift({id:q.id,name:q.name,params,time:new Date().toLocaleTimeString("zh-CN"),total:usable[0].row_count??usable[0].rows.length});
      recent=recent.slice(0,30);
    }
    engine=usable[0]?.engine||"";metric="";
    changeEngine();timings();modified();
  }catch(err){
    if(seq!==querySeq)return;
    loading("");notice(err.message,true);
  }finally{if(seq===querySeq)submitting(false);}
}
function changeEngine(){
  engine=$("engine").value;
  const active=data?.results.find(r=>r.engine===engine);
  rows=active?.rows?.slice()||[];
  columns=q.columns?.length?q.columns:Object.keys(rows[0]||{}).map(k=>({key:k,label:k,type:typeof rows[0][k]==="number"?"number":"text"}));
  page=1;sortKey="";direction=1;
  const count=active?.row_count??rows.length;
  $("count").textContent=num(rows.length)+(count!==rows.length?" / "+num(count):"")+" 行";
  $("export").disabled=!rows.length;
  chart();table();
}
function benchmarkGroups(){
  const groups=new Map(), expected=stable(params);
  const phases={baseline:"优化前",optimized:"优化后",unspecified:"阶段未注明"};
  for(const row of benchRows){
    if(row.query_id!==q.id||stable(row.params)!==expected||row.version&&row.version!==cat.version)continue;
    const source=row.source, run=row.run_id, phase=row.phase||row.mode||"unspecified";
    const local=source==="local";
    // Older APIs returned all sources in a flat list. Never combine those engines.
    const separate=local||(!source&&!run);
    const key=JSON.stringify([source,run,phase,separate?row.engine:null]);
    if(!groups.has(key)){
      const label=local?"本机历史":run?"联合测试":separate?E[row.engine]:"交换文件";
      const stage=Object.hasOwn(phases,phase)?phases[phase]:phase;
      groups.set(key,{key,rows:[],local,unknown:!local&&!run,priority:local?2:run?0:1,
                      label:[label,stage,run||(!local?"轮次未确认":"")].filter(Boolean).join(" · ")});
    }
    groups.get(key).rows.push(row);
  }
  return [...groups.values()].sort((a,b)=>a.priority-b.priority);
}
function timings(){
  const isBench=tab==="bench";
  $("bench").setAttribute("aria-pressed",String(isBench));$("now").setAttribute("aria-pressed",String(!isBench));
  if(!data)return;
  const groups=isBench?benchmarkGroups():[];
  const group=groups.find(g=>g.key===benchSelection)||groups[0];
  const sample=isBench?group?.rows||[]:data.results;
  const engines=group?.local?[sample[0].engine]:targets;
  const lookup=engines.map(id=>sample.find(r=>r.engine===id));
  const score=r=>isBench?r?.median_ms:(r?.status==="ok"?r.elapsed_ms:null);
  const measures=lookup.map(score).filter(asNumber), max=Math.max(.00001,...measures);
  const valid=lookup.filter(r=>r?.status==="ok");
  const sql=data.results.find(r=>r.engine==="sqlite"&&r.status==="ok");
  const matched=typeof data.consistent==="boolean"&&valid.length===3;
  let footer;
  if(isBench){
    const note=!measures.length?benchMsg:group.unknown?"缺少轮次编号，无法确认是否同轮。":
               group.local?"本机单库历史，仅展示该库中位数。":"柱长按本轮中位数比较，缺测项留空。";
    footer='<span>'+esc(note)+'</span>'+(benchWarnings?'<span class="benchWarning" role="status">'+esc(benchWarnings)+'</span>':"");
  }
  else footer='<span class="consistency '+(matched?(data.consistent?"good":"bad"):"")+'">'+icon(matched&&data.consistent?"check":"info",15)+
      (matched?(data.consistent?"三库结果一致":"三库结果不一致"):"三库一致性未验证")+
      '</span>'+(sql?'<span>SQLite <b>'+timeText(sql.elapsed_ms)+'</b> ms</span>':"");
  const picker=groups.length?'<label class="benchPicker">轮次<select id="benchRun" aria-label="基准测试轮次" title="'+esc(group.label)+'">'+
      groups.map((g,i)=>'<option value="'+i+'" '+(g===group?"selected":"")+'>'+esc(g.label)+'</option>').join("")+'</select></label>':"";
  $("timings").innerHTML=picker+engines.map((id,i)=>{
    const r=lookup[i],n=score(r);
    const error=!isBench&&r?.status==="error";
    const txt=error?"执行失败":isBench?(group?"缺测":"暂无记录"):r?.status==="ok"?"未计时":"未连接";
    return '<div style="--mark:'+colors[id]+'"><div class="timing"><span class="spot">'+E[id]+'</span>'+
      (asNumber(n)?'<b>'+timeText(n)+'</b>':'<small class="'+(error?"err":"")+'">'+txt+'</small>')+
      '</div><div class="track">'+(asNumber(n)?'<i style="width:'+Math.max(0,Number(n)*100/max)+'%"></i>':"")+'</div>'+
      (isBench&&asNumber(n)?'<p class="note">均值 '+timeText(r.mean_ms)+' ms · '+esc(val(r.runs))+' 次</p>':"")+
      (error?'<p class="note">'+esc(String(r.error||"接口未提供错误详情").slice(0,180))+'</p>':"")+'</div>';
  }).join("")+'<div class="footperf">'+footer+'</div>';
  if(picker)$("benchRun").onchange=e=>{
    benchSelection=groups[Number(e.target.value)].key;
    timings();
    $("benchRun").focus();
  };
}
function chart(){
  const box=$("chart"), select=$("metric"), title=$("chartTitle");
  select.hidden=true;title.textContent="数据概览";
  const items=data?.results.find(r=>r.engine===engine)?.rows||[];
  if(!items.length){box.innerHTML='<div class="empty">'+(engine?"没有符合条件的记录，请调整查询条件。":"本次没有可展示的结果。")+"</div>";return;}
  if(q.id==="Q12"){
    title.textContent="正传溯源概览";
    const sum=k=>items.reduce((s,r)=>s+Number(r[k]||0),0);
    const ref=items.some(r=>r.verified_snapshots!=null);
    box.innerHTML=facts([["作品",new Set(items.map(r=>r.work_id)).size],["商品版本",sum("version_count")],["商品页",sum("page_count")],["成功采集",sum("success_count")],["快照引用",sum("snapshot_refs")],["已验快照",ref?sum("verified_snapshots"):"—"]])+
      '<p class="note">快照引用不代表本机已验证原文。可在下表逐部查看来源。</p>';return;
  }
  const dims=columns.filter(c=>!isNumeric(c));
  const dim=columns.find(c=>["release_year","review_year","year","period","period_no","month","category","score","title","genre","canonical_name"].includes(c.key))||dims.find(c=>!c.key.endsWith("_id"))||columns[0];
  let opts=columns.filter(c=>c!==dim && (isNumeric(c)||items.some(r=>typeof r[c.key]==="number")) && !c.key.endsWith("_id") && !c.key.endsWith("_year"));
  if(items.length===1||!opts.length){
    box.innerHTML=facts((opts.length?opts:columns).slice(0,4).map(c=>[c.label,items[0][c.key]]))+'<p class="note">'+esc(val(items[0][dim.key]))+'</p>';return;
  }
  const preferred={Q03:"version_count",Q08:"avg_score",Q14:"attention",Q15:"positive_reviews",Q16:"movie_count"}[q.id];
  if(!opts.some(c=>c.key===metric))metric=opts.find(c=>c.key===preferred)?.key||opts.find(c=>["movie_count","review_count","product_count"].includes(c.key))?.key||opts[0].key;
  select.innerHTML=opts.map(c=>'<option value="'+esc(c.key)+'">'+esc(c.label)+'</option>').join("");
  select.value=metric;select.hidden=opts.length<=1;
  function label(r){
    if(q.id==="Q09"||q.id==="Q14")return [r.actor_a,r.actor_b,r.actor_c].filter(Boolean).join(" × ");
    if(q.id==="Q13")return [r.director,r.actor].join(" × ");
    if(["Q02","Q16"].includes(q.id)&&r.period_no!=null){
      if(params.grain==="weekday")return "周"+"一二三四五六日"[r.period_no-1];
      return params.grain==="quarter"?"Q"+r.period_no:r.period_no+"月";
    }
    return r[dim.key]==null?"—":String(r[dim.key]);
  }
  const points=items.filter(r=>asNumber(r[metric])).map(r=>({k:label(r),v:+r[metric]}));
  if(!points.length){box.innerHTML='<p class="empty">该指标没有可用的数值。</p>';return;}
  const max=Math.max(1,...points.map(p=>p.v));
  if(["Q01","Q02","Q07","Q16"].includes(q.id)&&points.length<=50){
    title.textContent=q.id==="Q01"?"年度趋势":q.id==="Q02"?params.year+" 年评论分布":q.id==="Q16"?params.year+" 年影片发行分布":"评分分布";
    const unit=10**Math.floor(Math.log10(max/4));
    const step=Math.ceil(max/4/unit)*unit, ceil=step*4;
    const axis=n=>n>=10000?Number((n/10000).toFixed(2))+"万":num(Number(n.toPrecision(5)));
    const maxIdx=points.findIndex(p=>p.v===max);
    const space=Math.max(26,axis(ceil).length*7+8);
    const stride=Math.max(1,Math.ceil((points[0].k.length*6.5+9)*points.length/Math.max(208,box.clientWidth-space)));
    let html='<div class="chart" style="--y:'+space+'px">';
    for(let i=0;i<=4;i++)html+='<div class="rule '+(i===0?"base":"")+'" style="bottom:'+i*25+'%"><span>'+axis(i*step)+'</span></div>';
    html+='<div class="columns">'+points.map((p,i)=>{
      const label=i%stride===0 && !(i!==points.length-1&&i>points.length-stride-1)||i===points.length-1;
      return '<div class="column '+(i===maxIdx?"max":"")+'" tabindex="0" aria-label="'+esc(p.k+" · "+num(p.v))+'">'+
        (i===maxIdx?'<span class="barNum">'+num(p.v)+'</span>':"")+'<i class="bar" style="height:'+Math.max(0,100*p.v/ceil)+'%"></i>'+
        (label?'<span class="x">'+esc(p.k)+'</span>':"")+'</div>';
    }).join("")+'</div></div><div class="tooltip" hidden></div>';
    box.innerHTML=html;
    const tip=box.querySelector(".tooltip");
    box.querySelectorAll(".column").forEach((el,i)=>{
      const p=points[i];
      el.onmouseenter=el.onfocus=()=>{
        tip.textContent=p.k+" · "+opts.find(c=>c.key===metric).label+" "+num(p.v);
        tip.hidden=false;
        tip.style.left=Math.max(0,Math.min(box.clientWidth-tip.offsetWidth,el.getBoundingClientRect().left-box.getBoundingClientRect().left+el.clientWidth/2-tip.offsetWidth/2))+"px";
      };
      el.onmouseleave=el.onblur=()=>tip.hidden=true;
    });
  }else{
    title.textContent=q.id==="Q11"?"商品筛选审计":"指标排行";
    const display=points.slice().sort((a,b)=>b.v-a.v).slice(0,q.id==="Q11"?12:5);
    box.innerHTML='<div class="rank">'+display.map(p=>'<div class="rankRow"><span title="'+esc(p.k)+'">'+esc(p.k)+'</span><div class="track"><i style="width:'+Math.max(0,p.v*100/max)+'%"></i></div><b>'+num(p.v)+'</b></div>').join("")+'</div>'+
      (q.id==="Q11"?'<p class="note">Q11 统计商品内去重评论。待确认商品单列，不能直接计入非电影商品。</p>':points.length>display.length?'<p class="note">按所选指标展示当前结果前五项。</p>':"");
  }
}
function facts(items){return '<div class="facts">'+items.map(([k,v])=>'<div class="fact">'+esc(k)+'<b>'+esc(val(v))+'</b></div>').join("")+'</div>';}
function table(){
  const details=q.id==="Q12";
  const offset=(page-1)*size, end=Math.min(offset+size,rows.length);
  const heads=columns.map((c,i)=>{
    const order=sortKey===c.key?(direction>0?"ascending":"descending"):"none";
    return '<th scope="col" class="'+(isNumeric(c)?"num":"")+'" aria-sort="'+order+'"><button data-sort="'+i+'">'+esc(c.label)+icon(order==="none"?"sort":direction>0?"up":"down",14)+'</button></th>';
  }).join("");
  const cells=rows.slice(offset,end).map(r=>'<tr>'+(details?'<td><button class="link" data-evidence="'+esc(r.work_id)+'">查看来源</button></td>':"")+columns.map(c=>{
    const raw=r[c.key], isDate=/(year|month|period)$/i.test(c.key);
    return '<td class="'+(isNumeric(c)?"num":"text")+'">'+esc(isDate&&raw!=null?raw:val(raw))+'</td>';
  }).join("")+'</tr>').join("");
  $("table").innerHTML='<table><thead><tr>'+(details?"<th>溯源</th>":"")+heads+'</tr></thead><tbody>'+cells+'</tbody></table>'+(rows.length?"":'<div class="empty">未找到符合条件的记录</div>');
  $("table").querySelectorAll("[data-sort]").forEach(el=>el.onclick=()=>{
    const key=columns[+el.dataset.sort].key;direction=sortKey===key?-direction:1;sortKey=key;
    rows.sort((a,b)=>a[key]==null?(b[key]==null?0:1):b[key]==null?-1:direction*(typeof a[key]==="number"?a[key]-b[key]:String(a[key]).localeCompare(String(b[key]),"zh-CN",{numeric:true})));
    page=1;table();
  });
  $("table").querySelectorAll("[data-evidence]").forEach(el=>el.onclick=()=>evidence(el.dataset.evidence));
  const n=Math.ceil(rows.length/size);
  const start=Math.max(1,Math.min(n-4,page-2));
  const keys=Array.from({length:Math.min(5,n)},(_,i)=>i+start);
  $("pages").hidden=!rows.length;
  $("pages").innerHTML='<span>显示 '+num(offset+1)+' – '+num(end)+' 行，共 '+num(rows.length)+' 行</span><div><select aria-label="每页行数" id="pageSize">'+
      [10,25,50,100].map(s=>'<option value="'+s+'" '+(s===size?"selected":"")+'>'+s+' 行</option>').join("")+
      '</select><button aria-label="上一页" data-p="'+(page-1)+'" '+(page<=1?"disabled":"")+'>'+icon("prev",14)+'</button>'+
      keys.map(i=>'<button data-p="'+i+'" '+(i===page?'aria-current="page"':"")+'>'+i+'</button>').join("")+
      '<button aria-label="下一页" data-p="'+(page+1)+'" '+(page>=n?"disabled":"")+'>'+icon("next",14)+'</button></div>';
  $("pages").querySelectorAll("[data-p]").forEach(b=>b.onclick=()=>{page=+b.dataset.p;table();$("result").scrollIntoView({block:"nearest"});});
  $("pageSize").onchange=e=>{page=1;size=+e.target.value;table();};
}
function download(){
  if(!rows.length)return;
  function quote(v){
    let s=String(v??"");
    if(typeof v==="string"&&/^[\s]*[=+\-@]/.test(v))s="'"+s;
    return '"'+s.replaceAll('"','""')+'"';
  }
  const csv=[columns.map(c=>quote(c.label)).join(","),...rows.map(row=>columns.map(c=>quote(row[c.key])).join(","))].join("\r\n");
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob(["\uFEFF"+csv],{type:"text/csv;charset=utf-8"}));
  link.download=(cat.version+"_"+q.id+"_"+engine+".csv").replace(/[^\w.-]/g,"_");
  link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000);
  toast("已导出 "+rows.length+" 行");
}
function dialog(title,html){
  $("dialogHeading").textContent=title;
  $("dialogBody").innerHTML=html;
  if(!$("dialog").open)$("dialog").showModal();
  $("dialog").scrollTop=0;
}
let requestID=0;
async function evidence(id){
  const seq=++requestID;
  dialog("商品页与采集证据",'<p class="placeholder"><span class="spinner"></span>正在查询来源</p>');
  try{
    const r=await api("lineage?work_id="+encodeURIComponent(id));
    if(seq!==requestID||!$("dialog").open)return;
    if(r.version!==cat.version||!Array.isArray(r.rows))throw new Error("来源版本或格式不符。");
    const entries=[["asin","ASIN"],["edition_id","版本编号"],["status","采集状态"],["http_status","HTTP 状态"],["fetched_at","采集时间"],["source_line","原始行号"],["url","原网址"],["final_url","最终网址"],["snapshot_path","快照引用"],["verified","快照核验"],["source_sha256","页面哈希"],["reason","匹配依据"]];
    $("dialogBody").innerHTML=r.rows.map(item=>'<article class="evidence"><h3>'+esc(item.title||id)+'</h3><dl>'+entries.map(([k,label])=>{
      const value=item[k];
      let text=esc(value==null||value===""?"—":String(value));
      if(k==="verified")text=value===true?"已核验原文":"未核验原文";
      if((k==="url"||k==="final_url")&&/^https?:\/\//i.test(value))text='<a target="_blank" rel="noopener noreferrer" href="'+esc(value)+'">'+text+'</a>';
      return '<dt>'+label+'</dt><dd>'+text+'</dd>';
    }).join("")+'</dl></article>').join("")||"没有可展示的来源。";
  }catch(err){if(seq===requestID)$("dialogBody").textContent=err.message;}
}
function config(){
  dialog("接口设置",'<form id="endpoint"><label>服务地址<input type="url" id="apiBase" placeholder="留空使用当前站点" value="'+esc(base)+'"></label><p class="note">填写可信 API 的根地址，不包含 /api。留空使用当前站点。切换前先检查查询目录，跨域服务需要允许此页面访问。</p><p id="connectionError" role="alert"></p><div class="actions"><button class="secondary" type="button" id="restore">使用当前站点</button><button class="primary">连接并保存</button></div></form>');
  $("restore").onclick=()=>{$("apiBase").value="";$("apiBase").focus();};
  $("endpoint").onsubmit=async e=>{
    e.preventDefault();
    const form=e.currentTarget,btn=form.querySelector(".primary"),errBox=$("connectionError");
    btn.disabled=true;btn.textContent="连接中";
    try{
      const addr=$("apiBase").value.trim().replace(/\/+$/,"");
      if(addr){
        const u=new URL(addr);
        if(!["http:","https:"].includes(u.protocol)||u.username||u.password||u.search||u.hash)throw new Error("请填写不含账号和查询参数的 HTTP 或 HTTPS 地址。");
      }
      const result=await api("catalog",{},12000,addr);
      if(!result?.queries?.length||!result.version)throw new Error("该地址未提供有效的查询目录。");
      if(!form.isConnected||!$("dialog").open)return;
      base=addr;try{localStorage.setItem("movielabBase",base);}catch{}
      $("dialog").close();tab="now";boot(result);
    }catch(err){errBox.textContent=err.message;}
    finally{btn.disabled=false;btn.textContent="连接并保存";}
  };
}
function showHistory(){
  dialog("本次会话的查询",recent.map((r,i)=>'<button class="historyLine" data-run="'+i+'"><div>'+esc(r.id+" · "+r.name)+'<span>'+esc(r.time+" · "+r.total+" 行 · "+(Object.values(r.params).filter(Boolean).join(" / ")||"默认条件"))+'</span></div>'+icon("play",14)+'</button>').join("")||'<div class="empty">尚无成功查询</div>');
  $("dialogBody").querySelectorAll("[data-run]").forEach(b=>b.onclick=()=>{
    const r=recent[+b.dataset.run];$("dialog").close();$("search").value="";selectQuery(r.id,r.params);
  });
}
$("version").onclick=()=>{
  if(!cat){config();return;}
  const s=cat.stats||{};
  dialog("数据版本 · "+cat.version,facts([["电影作品",s.movies],["商品版本",s.products],[["movies-v2","movies-v3"].includes(cat.version)?"作品去重评论":"商品内去重评论",s.reviews],["人物身份标识",s.people]])+
      (cat.version==="movies-v3"?'<p class="note">已补回 295 个商品页。14,959 部电影有具体发行日，13,860 部有主演记录。Q16 仅统计有完整日期的电影，Q11 仍按商品审计。</p>':"")+
      (cat.version==="movies-v2"?'<p class="note">电影评分、关注度与正面评论按作品去重，Q11 保留商品内去重数。42 部作品仍有同名演员待复核。</p>':"")+
      '<p class="note">按作品编号统计电影，按 ASIN 统计商品。上映年份与评论时间分别统计，快照引用不等于已验证快照。</p><p class="note">SQLite 预览耗时独立列出，不计入三库基准结果。</p>');
};
$("history").onclick=showHistory;$("config").onclick=config;
$("search").oninput=nav;
$("search").onkeydown=e=>{if(e.key==="Enter")$("queries").querySelector("button")?.click();};
$("queries").onclick=e=>{const b=e.target.closest("[data-id]");if(b)selectQuery(b.dataset.id);};
$("openSide").onclick=()=>menu(true);$("shade").onclick=$("closeSide").onclick=()=>menu(false);
$("closeDialog").onclick=()=>$("dialog").close();
$("dialog").onclose=()=>{requestID++;};
$("params").onsubmit=e=>{e.preventDefault();execute();};
$("params").oninput=modified;
$("reset").onclick=()=>{fields();notice("");modified();};
$("engine").onchange=changeEngine;$("export").onclick=download;
$("metric").onchange=e=>{metric=e.target.value;chart();};
$("now").onclick=()=>{tab="now";timings();};
$("bench").onclick=()=>{tab="bench";timings();benchmarkData(cat);};
window.addEventListener("keydown",e=>{
  if($("dialog").open)return;
  if(e.key==="Escape")menu(false);
  if(e.key==="/"&&!["INPUT","SELECT","TEXTAREA"].includes(document.activeElement.tagName)){
    e.preventDefault();if(innerWidth<=1010)menu(true);$("search").focus();
  }
  if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)&&!pending&&q){e.preventDefault();execute();}
});
let resizing;
window.addEventListener("resize",()=>{
  if(innerWidth>1010)menu(false);
  clearTimeout(resizing);resizing=setTimeout(()=>{if(data&&!$("summary").hidden)chart();},130);
});
window.addEventListener("hashchange",()=>{
  const id=window.location.hash.slice(1);
  if(id!==q?.id && cat?.queries.some(item=>item.id===id)){
    $("search").value="";selectQuery(id);
  }
});
boot();

