const vm=require('vm'), assert=require('assert');
const turn=()=>new Promise(r=>setImmediate(r));
const fs=require('fs'),path=require('path');
const full=fs.readFileSync(process.argv[2]||path.resolve(__dirname,'../../vp_poc_screener.py'),'utf8');
const cut=(a,b)=>full.slice(full.indexOf(a),full.indexOf(b,full.indexOf(a)+1));
const source=cut("let _settingsTail =","async function refreshGateApiStatus()")
+cut("async function loadSettings()","async function loadModelAge()")
+cut("function syncMirrors()","document.getElementById('settingsBtn').onclick")
+cut("async function _settingsOnChange","document.getElementById('saveGateApiBtn').onclick");
const t={autotrade_dry_run:{checked:true,disabled:false},telegrams:{checked:false,disabled:false}};
const elem={setTelegramSub:{},settingsSaveState:{textContent:'',hidden:true}};
const calls=[],alerts=[],mirror={checked:false,disabled:false,dataset:{mirror:'x'}};
let bodyCallback,p1;
const context=vm.createContext({setTimeout,clearTimeout,setInputs:t,setValueInputs:{},alert:x=>alerts.push(x), updateHeaderButtonVisibility:()=>{}, Event:function(){},AbortController,
loadLiq:()=>{},loadModelAge:()=>{},loadWd:()=>{},loadWatch:()=>{},loadBackup:()=>{},loadReport:()=>{},loadBoost:()=>{},
document:{getElementById:id=>id==='settingsBody'?{addEventListener:(name,cb)=>{if(name==='change') bodyCallback=cb;}}: id==='x'?t.telegrams:elem[id],querySelectorAll:()=>[mirror]},
_uiReadJson:(url)=>new Promise(resolve=>calls.push({resolve,method:'GET',url})),
fetch:(url,opts)=>new Promise(resolve=>calls.push({resolve,method:opts.method,url,updates:JSON.parse(opts.body)}))
});
vm.runInContext(source,context);
const run=s=>vm.runInContext(s,context);
const response=(body,ok=true)=>({ok,json:async()=>body});
(async()=>{
  const open=run('loadSettings()'); await turn();assert.equal(calls.length,1); assert.equal(calls[0].method,'GET');
  t.telegrams.dispatchEvent=()=>{p1=t.telegrams.onchange({target:t.telegrams});};
  mirror.checked=true;bodyCallback({target:mirror});assert(mirror.disabled);
  t.autotrade_dry_run.checked=false;const p2=t.autotrade_dry_run.onchange({target:t.autotrade_dry_run});
  await turn();assert.equal(calls.length,1);
  calls[0].resolve({status:200,data:{autotrade_dry_run:true,telegrams:false}});
  await open;await turn();
  assert.equal(t.autotrade_dry_run.checked,false);assert.equal(t.telegrams.checked,true);
  assert.deepEqual(calls[1].updates,{telegrams:true});assert.equal(calls.length,2);
  // Delayed first save resolves with old dry-run value. Pending dry-run is protected.
  calls[1].resolve(response({ok:true,applied:true,persisted:true,settings:{autotrade_dry_run:true,telegrams:true}}));
  await p1;await turn();
  assert.equal(t.autotrade_dry_run.checked,false);assert(!mirror.disabled);assert.equal(mirror.checked,true);
  assert.deepEqual(calls[2].updates,{autotrade_dry_run:false});
  calls[2].resolve(response({ok:true,applied:true,persisted:true,settings:{autotrade_dry_run:false,telegrams:true}}));
  await p2;assert.equal(t.autotrade_dry_run.checked,false);
  t.autotrade_dry_run.checked=true;const p3=t.autotrade_dry_run.onchange({target:t.autotrade_dry_run});await turn();
  calls[3].resolve(response({ok:false,applied:true,persisted:false,settings:{autotrade_dry_run:true,telegrams:true},warning:"не записано на диск"},false));
  await p3;
  assert.equal(t.autotrade_dry_run.checked,true);assert(!t.autotrade_dry_run.disabled);
  assert.equal(alerts[0],"не записано на диск");assert(!elem.settingsSaveState.hidden);assert.equal(calls.length,4);
  const after=run('loadSettings()');await turn();
  calls[4].resolve({status:200,data:{autotrade_dry_run:true,telegrams:true,settings_persisted:false}});
  await after;assert(!elem.settingsSaveState.hidden);assert(elem.settingsSaveState.textContent.includes("не записаны"));
  run('applySettingsToInputs({telegram_configured:true,telegram_queue_ready:false})');
  assert(elem.setTelegramSub.textContent.includes('числовой ID'));
  console.log("PASS: serialized GET then writes, no stale dry-run repaint, mirror unlock, 503 applied remains on and warning persists");
})().catch(e=>{console.error(e);process.exitCode=1});