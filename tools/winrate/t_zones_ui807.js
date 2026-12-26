#!/usr/bin/env node
// Actual Zones renderer and UI scheduler; all GETs and minimal DOM mocked.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const src=fs.readFileSync(process.argv[2]||path.resolve(__dirname,'../../vp_poc_screener.py'),'utf8');
function between(a,b){let i=src.indexOf(a),j=src.indexOf(b,i+1);assert(i>=0&&j>i,a);return src.slice(i,j);}
const code=between('// v0.99.804 — UI reads only.',"document.querySelectorAll('.tab').forEach(el => {")
 +between('const ZONE_ST =','async function zonesPost(')
 +between('function ownSpark(','async function zutPostJson(')
 +between('function zoneTradesHtml(','async function zoneChart(');
const box={innerHTML:'',insertAdjacentHTML(_,h){this.innerHTML=h+this.innerHTML;},querySelector(sel){
 if(sel==='[data-zones-loading]'&&this.innerHTML.includes('data-zones-loading'))return{remove:()=>{this.innerHTML=this.innerHTML.replace(/<div data-zones-loading[^>]*>[^<]*<\/div>/,'');}};
 if(sel==='[data-zones-error]'&&this.innerHTML.includes('data-zones-error'))return{querySelector:()=>({set textContent(v){box.innerHTML=box.innerHTML.replace(/<span>[^<]*<\/span>/,'<span>'+v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')+'</span>');}})};
 return null;
}};
const turn=()=>new Promise(r=>setImmediate(r));
(async()=>{
 const data={params:{buf:2,tp:4},stats:{},deps:{ok:true},learned:{risk:.5,risk_tab:{best:.5}},posts:[],zones:[{id:'zm1',symbol:'TEST_USDT',status:'watch',side:'short',levels:[12.34],zm:true,oc:true}],zm:{on:true,auto:true,active:1},field_errors:{}};
 const details={src:{own:{model_pending:true,pos:12},own_exams:{last:[]},oc:{},field_errors:{}},rules:{learned:{},stopx_live:null,stopx_txt:'',conc:null,field_errors:{}},anal:{learned:{},stats:{},approach:{},pb:{},pb_variant:null,pb_tg:false,field_errors:{}}};
 const requests=[],errors=[];let mode='success',renderCount=0,overlay=false,releaseDetails;
 const response=(data,status=200)=>({status,json:async()=>data});
 const sb={activeTab:'zones',document:{visibilityState:'visible',getElementById:()=>box,querySelectorAll:()=>[]},window:{},localStorage:{getItem:()=>null,setItem:()=>{}},AbortController,Map,Promise,
 setTimeout:(fn,ms)=>setTimeout(fn,[3000,8000,20000].includes(ms)?20:ms),clearTimeout,anyOverlayOpen:()=>overlay,
 setPanelHtml:(p,h)=>{if(p._vpHtml===h)return;p.innerHTML=h;p._vpHtml=h;},fxNew:()=>'',fxCountUp:()=>renderCount++,zonesRSpark:()=>'',fxSgR:v=>String(v)+'R',console:{error:(...e)=>errors.push(e)},
 fetch:async(url,{signal}={})=>{
 requests.push({url,signal});
 if(url==='/api/zones/status?view=core'){
  if(mode==='badSchema')return response({...data,zones:[{id:'bad',symbol:'BAD_USDT',status:'watch',side:'short'},...data.zones]});
  if(mode==='badPrimary')return response({},500);
  if(mode==='recovery')return response({error:'Не удалось прочитать сохранённые зоны и резервную копию; файлы оставлены без изменений. <script>mock</script>'},503);
  if(mode==='timeoutPrimary')return new Promise(()=>{});
  if(mode==='badRender')return response({...data,posts:[null]});
  if(mode==='partial')return response({...data,zm:null,posts:null,field_errors:{zm:{error:'ValueError'},posts:{error:'TypeError'},learned:{error:'ValueError'}},learned:null});
  return response(data);
 }
 if(url.startsWith('/api/zones/details?view=')){
  const k=url.split('=').at(-1);
  if(mode==='pendingDetails')return new Promise(r=>{releaseDetails=()=>r(response(details[k]));});
  if(mode==='timeoutDetails')return new Promise(()=>{});
  if(mode==='badDetails')return response({},500);
  if(mode==='badOptional'&&k==='src')return response({...details[k],own_exams:{last:[{}]}});
  return response(details[k]);
 }
 assert.equal(url,'/api/zones/ut/status');
 if(mode==='timeoutAux')return new Promise(()=>{});
 if(mode==='badAux')return{status:500,json:async()=>{throw Error('bad JSON');}};
 if(mode==='remote')return response({},403);
 return response({deps:false});
 }};
 vm.createContext(sb);vm.runInContext(code,sb);const run=s=>vm.runInContext(s,sb);
 await run('refreshZones(_uiPoll)');assert.equal(requests.length,1);assert(box.innerHTML.includes('TEST'));
 const healthy=box.innerHTML;
 data.act={now:1000,monitor_idle:true,monitor:{t:100,ok:false}};
 data.zm.last_scan={t:100,coins:1,expected:127,complete:false,new:0};
 await run('refreshZones(_uiPoll)');
 assert(box.innerHTML.includes('нет активных зон для сопровождения')&&!box.innerHTML.includes('мониторинг: ошибка'));
 assert(box.innerHTML.includes('Неполный скан: проверено 1 из 127'));
 assert(!run('_scanCoverageHtml({complete:true,coins:127,expected:127})')&&!run('_scanCoverageHtml({coins:3})'));
 delete data.act;delete data.zm.last_scan;
 await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,healthy);
 mode='partial';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Сильные зоны: статистика'));assert(box.innerHTML.includes('Некоторые данные зон'));
 mode='success';await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,healthy);
 mode='recovery';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('резервную копию; файлы оставлены без изменений'));assert(box.innerHTML.includes('&lt;script&gt;mock&lt;/script&gt;')&&!box.innerHTML.includes('<script>mock</script>'));
 mode='success';await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,healthy);
 mode='badPrimary';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('data-zones-error'));
 mode='success';await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,healthy);
 box.innerHTML='';box._vpHtml=undefined;mode='timeoutPrimary';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('Не удалось загрузить зоны'));assert(!box.innerHTML.includes('Загружаю зоны'));
 mode='success';await run('refreshZones(_uiPoll)');assert.equal(box.innerHTML,healthy);
 mode='pendingDetails';run("zonesSub('rules')");await turn();assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Загружаю подробности'));assert(requests.at(-1).url.endsWith('view=rules'));
 const pending=requests.at(-1);mode='success';run("zonesSub('now')");await turn();releaseDetails();await turn();
 assert(pending.signal.aborted);assert(box.innerHTML.includes('TEST'));assert(!box.innerHTML.includes('Загружаю подробности'));assert(box._zonesRenderedSub==='now');
 mode='timeoutDetails';run("zonesSub('anal')");await turn();assert(box.innerHTML.includes('TEST'));await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('Подробности зон'));assert(!box.innerHTML.includes('пока пусто'));
 mode='success';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('Справка: откуда такие итоги'));
 mode='timeoutAux';run("zonesSub('src')");await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('статус Telegram временно недоступен'));assert(box.innerHTML.includes('ожидает расчёта'));
 mode='badAux';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));
 mode='remote';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('только на телефоне с ботом'));let n=requests.length;await run('refreshZones(_uiPoll)');assert.equal(requests.length,n+2);delete sb.window._zutRemote;
 mode='badOptional';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Карточка временно недоступна'));
 mode='badRender';await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Не удалось отобразить данные зон'));
 mode='success';await run('refreshZones(_uiPoll)');assert(!box.innerHTML.includes('data-zones-error'));
 mode='pendingDetails';const p=run('refreshZones(_uiPoll)');await turn();const before=box.innerHTML;const count=renderCount;run("_uiInvalidate(true); activeTab='neuro'");await p;releaseDetails();await turn();assert.equal(box.innerHTML,before);assert.equal(renderCount,count);
 run("activeTab='zones'");mode='success';await run('refreshZones(_uiPoll)');assert(renderCount>count);
 box.innerHTML='';box._vpHtml=undefined;mode='badSchema';run("zonesSub('now')");await run('refreshZones(_uiPoll)');assert(box.innerHTML.includes('TEST'));assert(box.innerHTML.includes('Повреждена запись зоны'));assert(!box.innerHTML.includes('data-zones-error'));
 overlay=true;n=requests.length;await run('refreshZones(_uiPoll)');assert.equal(requests.length,n);
 console.log('PASS live core only, partial errors preserve strong rows, current/old status failure, stablePanels, lazy subtabs, independent timeout/cancel, source 403/cache, malformed card and resume');
})().catch(e=>{console.error(e);process.exit(1)});
