"""The actual JavaScript disclosure with mocked fetch/dialogs; no uploads."""
import ast,json,subprocess,sys
from pathlib import Path
tree=ast.parse(Path(sys.argv[1] if len(sys.argv)>1 else "vp_poc_screener.py").read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="INDEX_HTML" for x in n.targets)))
js=html[html.index("async function labReadStatus()"):html.index("async function autostartUi()")]
test=r"""
const assert=require('assert'),vm=require('vm');
let checks=0;
function eq(a,b){assert.deepStrictEqual(a,b);checks++}
async function run(allow,token=true){
  const calls=[],questions=[],messages=[];
  const sandbox={confirm:m=>{questions.push(m);return allow},alert:m=>messages.push(m),prompt:()=> 'fixture',
    fetch:async (url,opts={})=>{
      calls.push(url);
      const x=url==='/api/lab'?{ok:true,token,repo:'public/fixture',branch:'lab-data'}:url==='/api/lab/token'?{ok:true,token:true}:url==='/api/lab/upload'?{ok:true,kb:2,n:{'vp_old.json':7},observations:{zm:{state:'local_snapshot',n:3,omitted:1},neuro:{state:'unavailable',n:0,omitted:0},rbx:{state:'local_snapshot',n:0,omitted:0}}}:null;
      assert(x);
      if(url==='/api/lab/upload')assert(opts.method==='POST');
      return {ok:true,json:async()=>x};
    }};
  vm.createContext(sandbox);vm.runInContext(CODE,sandbox);await vm.runInContext('labUploadUi()',sandbox);
  return {calls,questions,messages};
}
(async()=>{
  const cancelled=await run(false);
  eq(cancelled.calls,['/api/lab']);eq(cancelled.questions.length,1);
  const text=cancelled.questions[0];
  for(const term of ['ПУБЛИЧНЫЙ','Сильных зон','Neuro','Каскада EMA','Пробоя','виртуального 🚀 Пробоя 4ч','ID ордеров','ключей','балансов','источника','не означает, что R подтверждён биржей','не приватный архив','Termux'])eq(text.includes(term),true);
  const ok=await run(true);
  eq(ok.calls,['/api/lab','/api/lab/upload']);eq(ok.questions[0],text);
  for(const term of ['Новые сигналы','zm 3 (пропущено 1)','neuro нет данных','rbx 0','old 7'])eq(ok.messages[0].includes(term),true);
  const first=await run(false,false);
  eq(first.calls,['/api/lab','/api/lab/token']);eq(first.questions[0],text);
  console.log('PASS '+checks+' UI checks');
})().catch(e=>{console.error(e);process.exit(1)});
"""
subprocess.run(["node","-e","const CODE="+json.dumps(js)+";\n"+test],check=True)
