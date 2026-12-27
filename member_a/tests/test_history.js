// Node only. Exercise the actual page renderer with synthetic measurements.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const elements = {};
const context = vm.createContext({
  document:{
    querySelectorAll:()=>[],
    getElementById:id=>elements[id]??={setAttribute(){},focus(){}}
  },
  window:{addEventListener(){}}
});
const script = fs.readFileSync(path.join(__dirname,"../web/app.js"),"utf8");
vm.runInContext(script.replace(/boot\(\);\s*$/,""), context);
vm.runInContext('cat={version:"movies-v1-sample"};q={id:"Q01"};params={start_year:2000,end_year:2012};'+
                'data={results:[{engine:"opengauss",status:"ok",elapsed_ms:7}]};tab="bench"', context);
const row = (engine,ms,extra={})=>({
  source:"exchange",run_id:"team",phase:"optimized",version:"movies-v1-sample",engine,
  query_id:"Q01",params:{end_year:2012,start_year:2000},median_ms:ms,mean_ms:ms,runs:5,...extra
});
const local = row("opengauss",0.56,{source:"local"});
const team = [row("opengauss",111),row("spark",222),row("neo4j",333)];
function render(rows){
  context.fixture=rows;
  vm.runInContext('benchSelection="";benchRows=fixture;timings()',context);
  return elements.timings.innerHTML;
}
function numbers(){
  return Array.from(elements.timings.innerHTML.matchAll(/<b>([\d.]+)<\/b>/g),m=>Number(m[1]));
}
render([local,...team]);
assert.deepEqual(numbers(),[111,222,333]);
const html=render([local,...team.slice(1),row("opengauss",44,{run_id:"other"}),
  row("opengauss",55,{phase:"baseline"}),row("opengauss",66,{version:"movies-v1"}),
  row("opengauss",77,{params:{end_year:2001,start_year:2000}})]);
assert.deepEqual(numbers(),[222,333]);
assert.match(html,/缺测/);
elements.benchRun.onchange({target:{value:"3"}});
assert.deepEqual(numbers(),[0.56]);
assert.match(elements.timings.innerHTML,/本机单库历史/);
assert.match(render([local,row("neo4j",88,{run_id:null})]),/轮次未确认/);
assert.deepEqual(numbers(),[88]);
vm.runInContext('benchWarnings="已排除 2 条无效记录。"', context);
assert.match(render(team),/已排除 2 条无效记录/);
vm.runInContext('tab="now";timings()',context);
assert.deepEqual(numbers(),[7]);
assert.doesNotMatch(elements.timings.innerHTML,/已排除|轮次/);
console.log('Benchmark display checks passed.');
