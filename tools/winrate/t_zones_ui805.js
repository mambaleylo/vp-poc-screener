#!/usr/bin/env node
// Zones panel regression: actual refresh and card-rendering functions, fake DOM and mocked GETs only.
const fs = require('fs'), vm = require('vm'), assert = require('assert'), path = require('path');
const src = fs.readFileSync(process.argv[2] || path.resolve(__dirname, '../../vp_poc_screener.py'), 'utf8');
 // v806 separates live data from subtab details. The expanded test covers
 // the same v805 timeout/cache/retry cases on the new routes.
 if (src.includes("APP_VERSION = \"0.99.806\"") || src.includes("function _zonesDetails(ctx, sub)")) {
   require('child_process').execFileSync(process.execPath, [path.join(__dirname,'t_zones_ui806.js'),process.argv[2] || path.resolve(__dirname,'../../vp_poc_screener.py')], {stdio:'inherit'});
   process.exit(0);
 }
function between(a,b) { const i=src.indexOf(a), j=src.indexOf(b,i+1); assert(i>=0&&j>i,a); return src.slice(i,j); }
const code = between('// v0.99.804 — UI reads only.', "document.querySelectorAll('.tab').forEach(el => {")
  + between('const ZONE_ST =','function zonesSub(k)')
  + between('function ownSpark(','function zutHistFormHtml(')
  + between('function zoneTradesHtml(','async function zoneChart(');
function makePanel() {
  return {innerHTML:'', insertAdjacentHTML(_, html){ this.innerHTML=html+this.innerHTML; },
    querySelector(sel) {
      if (sel==='[data-zones-loading]' && this.innerHTML.includes('data-zones-loading')) return {
        remove:()=>{this.innerHTML=this.innerHTML.replace(/<div data-zones-loading[^>]*>[^<]*<\/div>/,'');}
      };
      if (sel==='[data-zones-error]' && this.innerHTML.includes('data-zones-error')) {
        const panel=this;
        return {querySelector:()=>({set textContent(v){panel.innerHTML=panel.innerHTML.replace(/<span>[^<]*<\/span>/,'<span>'+v+'</span>');}})};
      }
      return null;
    }
  };
}
const turn=()=>new Promise(r=>setImmediate(r));
(async () => {
  const data={params:{},stats:{},deps:{ok:true},learned:{risk_tab:{rows:[]}},posts:[],zones:[
    {id:'strong-test',symbol:'TEST_USDT',status:'watch',side:'short',levels:[12.34],zm:true,oc:true}
  ],zm:{on:true,auto:true,active:1}};
  if(process.env.VP_EXPECT_804_BUG) delete data.learned.risk_tab;
  const box=makePanel(), requests=[], errors=[];
  let behavior='timeoutAux', releaseAux, renderCount=0, overlay=false;
  const response=(data,status=200)=>({status,json:async()=>data});
  const sandbox={activeTab:'zones',document:{visibilityState:'visible',getElementById:()=>box,querySelectorAll:()=>[]},
    window:{},localStorage:{getItem:()=>null},AbortController,Map,Promise,
    setTimeout:(fn,ms)=>setTimeout(fn,ms===3000||ms===20000?10:ms),clearTimeout,
    anyOverlayOpen:()=>overlay,setPanelHtml:(p,h)=>{if(p._vpHtml===h)return;p.innerHTML=h;p._vpHtml=h;},fxNew:()=>'',fxCountUp:()=>renderCount++,zonesRSpark:()=>'',fxSgR:v=>String(v)+'R',
    console:{error:(...args)=>errors.push(args)},
    fetch:async (url, {signal}={})=>{
      requests.push({url,signal});
      if(url==='/api/zones/status'){
        if(behavior==='badPrimary')return response({error:'failed'},500);
        if(behavior==='timeoutPrimary')return new Promise(()=>{});
        if(behavior==='badRender')return response({...data, posts:[{notes:[null]}]});
        if(behavior==='badOptionalCard')return response({...data, own_exams:{last:[{}]}});
        return response(data);
      }
      assert.equal(url,'/api/zones/ut/status');
      if(behavior==='timeoutAux')return new Promise(()=>{}); // browser ignores abort deliberately
      if(behavior==='pendingAux')return new Promise(r=>{releaseAux=()=>r(response({deps:false}));});
      if(behavior==='remote')return response({},403);
      if(behavior==='badAux')return {status:500,json:async()=>{throw Error('bad JSON');}};
      return response({deps:false});
    }
  };
  vm.createContext(sandbox);vm.runInContext(code,sandbox);
  const run=s=>vm.runInContext(s,sandbox);
  await run('refreshZones(_uiPoll)');
  const old=process.env.VP_EXPECT_804_BUG;
  if(old){
    assert(!box.innerHTML.includes('Сильные зоны'));assert.equal(renderCount,0);
    console.log('REPRODUCED v804: optional GET timeout aborts whole Zones render');return;
  }
  assert(box.innerHTML.includes('Сильные зоны'));assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('статус Telegram временно недоступен'));assert.equal(renderCount,1);
  assert.notStrictEqual(requests[0].signal,requests[1].signal);
  assert.equal(run('_uiJobs.size'),0);
  behavior='badAux';await run('refreshZones(_uiPoll)');assert.equal(renderCount,2);assert(box.innerHTML.includes('TEST'));
  behavior='remote';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('только на телефоне с ботом'));
  let n=requests.length;await run('refreshZones(_uiPoll)');assert.equal(requests.length,n+1);delete sandbox.window._zutRemote;
  behavior='badPrimary';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Не удалось загрузить зоны'));assert(box.innerHTML.includes('Повторить'));
  behavior='timeoutPrimary';box.innerHTML='';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('Не удалось загрузить зоны'));assert(!box.innerHTML.includes('Загружаю зоны'));
  behavior='success';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(!box.innerHTML.includes('data-zones-error'));
  // stablePanels skips identical HTML; the warning must still disappear.
  const same=box.innerHTML;
  behavior='badPrimary';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('data-zones-error'));
  behavior='success';await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,same);
  behavior='badOptionalCard';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Карточка временно недоступна'));assert(!box.innerHTML.includes('data-zones-error'));
  behavior='badRender';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Не удалось отобразить данные зон'));
  behavior='success';await run('refreshZones(_uiPoll)');assert(!box.innerHTML.includes('data-zones-error'));
  behavior='pendingAux';const oldRender=renderCount, before=box.innerHTML, p=run('refreshZones(_uiPoll)');await turn();
  run("_uiInvalidate(true); activeTab='neuro'");await p;releaseAux();await turn();
  assert.equal(renderCount,oldRender);assert.equal(box.innerHTML,before);assert(requests.at(-1).signal.aborted);
  run("activeTab='zones'");behavior='success';await run('refreshZones(_uiPoll)');assert.equal(renderCount,oldRender+1);
  overlay=true;n=requests.length;await run('refreshZones(_uiPoll)');assert.equal(requests.length,n);
  console.log('PASS Zones: optional timeout, invalid JSON, cached remote refusal, primary failure/retry, malformed optional card, render failure/recovery, tab cancellation and resume');
})().catch(e=>{console.error(e);process.exit(1)});
