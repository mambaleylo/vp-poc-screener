"""Tests the actual upload/token UI code against synthetic HTTP and dialog fixtures.
No real GitHub, tokens, or exchange calls are made.
"""
import ast, json, subprocess, sys
from pathlib import Path

src=Path(sys.argv[1] if len(sys.argv)>1 else 'vp_poc_screener.py').read_text()
tree=ast.parse(src)
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='INDEX_HTML' for x in n.targets)))
assert html.count('onclick="labUploadUi()"')==1
assert html.count('onclick="labTokenUi()"')==1
js=html[html.index('async function labReadStatus()'):html.index('async function autostartUi()')]
if len(sys.argv)>2:
    old=ast.parse(Path(sys.argv[2]).read_text())
    oldf={n.name:ast.dump(n) for n in old.body if isinstance(n,ast.FunctionDef)}
    newf={n.name:ast.dump(n) for n in tree.body if isinstance(n,ast.FunctionDef)}
    assert oldf==newf,'backend was modified'
test=r"""
const assert=require('assert');
const vm=require('vm');
let checks=0;
function eq(a,b){assert.deepStrictEqual(a,b);checks++}
async function run({token, action='labUploadUi', prompts=[], confirms=[], statusOK=true, saveOK=true}) {
  let calls=[], messages=[], questions=[], promptCount=0;
  const st={ok:statusOK,token, repo:'example/repo',branch:'lab-data'};
  const sandbox={
    alert:m=>messages.push(m),
    prompt:()=>{promptCount++;return prompts.shift()??null},
    confirm:m=>{questions.push(m);return confirms.shift()??false},
    fetch: async (url,opts={})=>{
      calls.push(url);
      if(url==='/api/lab')return {ok:statusOK,json:async()=>st};
      if(url==='/api/lab/token')return {ok:saveOK,json:async()=>({ok:saveOK,token:!!JSON.parse(opts.body).token})};
      if(url==='/api/lab/upload')return {ok:true,json:async()=>({ok:true,kb:1,n:{}})};
      throw Error('unexpected '+url)
    },
  };
  vm.createContext(sandbox);
  vm.runInContext(CODE,sandbox);
  await vm.runInContext(action+'()',sandbox);
  return {calls,messages,questions,promptCount};
}
(async()=>{
  let r=await run({token:true,confirms:[false]});
  eq(r.calls,['/api/lab']);eq(r.promptCount,0);eq(r.questions.length,1);
  const disclosure=r.questions[0];
  for(const word of ['ПУБЛИЧНЫЙ','ошибки и предупреждения','Termux','плеча Binance','Классики','HTF','не приватный']){eq(disclosure.includes(word),true)}
  r=await run({token:true,confirms:[true]});eq(r.calls,['/api/lab','/api/lab/upload']);eq(r.questions[0],disclosure);
  r=await run({token:false,prompts:['fixture-token'],confirms:[false]});eq(r.calls,['/api/lab','/api/lab/token']);eq(r.questions[0],disclosure);
  r=await run({token:false,prompts:['fixture-token'],confirms:[true]});eq(r.calls,['/api/lab','/api/lab/token','/api/lab/upload']);eq(r.questions[0],disclosure);
  r=await run({token:false,prompts:[null]});eq(r.calls,['/api/lab']);
  r=await run({token:false,prompts:['']});eq(r.calls,['/api/lab']);
  r=await run({token:true,action:'labTokenUi',prompts:['fixture-token']});eq(r.calls,['/api/lab','/api/lab/token']);eq(r.questions.length,0);
  r=await run({token:true,action:'labTokenUi',prompts:[''],confirms:[false]});eq(r.calls,['/api/lab']);
  r=await run({token:true,action:'labTokenUi',prompts:[''],confirms:[true]});eq(r.calls,['/api/lab','/api/lab/token']);
  r=await run({token:false,prompts:['fixture-token'],saveOK:false});eq(r.calls,['/api/lab','/api/lab/token']);eq(r.questions.length,0);
  r=await run({token:true,statusOK:false});eq(r.calls,['/api/lab']);eq(r.questions.length,0);
  console.log('PASS '+checks+' dialog checks');
})().catch(e=>{console.error(e);process.exit(1)})
"""
subprocess.run(['node','-e','const CODE='+json.dumps(js)+';\n'+test],check=True)
