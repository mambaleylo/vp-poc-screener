#!/usr/bin/env node
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const full=fs.readFileSync(process.argv[2]||path.resolve(__dirname,'../../vp_poc_screener.py'),'utf8');
function cut(a,b){const i=full.indexOf(a),j=full.indexOf(b,i+1);assert(i>=0&&j>i,a);return full.slice(i,j);}
const common=cut('// v0.99.804 — UI reads only.',"document.querySelectorAll('.tab').forEach(el => {");
const ledger=cut('function btSection(mod, title)','function btListHtml(mod)') 
const auto=cut('function refreshAutotrade(mode)','function refreshSimulator(mode)');
const chartTheme=cut('const _vpChartRedraw =','window.addEventListener(\'vp-theme-change\'');
const chart=cut("const vgiModal = document.getElementById('vgiModal');","async function openVgiChart(")+cut("async function btChart(o)","function btGateFillNote(");
const badge=cut('function refreshAutotradeBanner(mode)','function refreshEmaBull(mode)');
const boost=cut('async function loadBoost()', 'async function loadWd()');
const ss=cut("let _ssPosTimer = null,","// v0.99.406 — per user: red outline around the clock");
const turn=()=>new Promise(r=>setImmediate(r));
(async()=>{
 let now=0, mode='archiveError', polls=[], draws=[], waits=[], boostData={on:true,stake:5,today:false,n:1,wins:1,losses:0,net:3,left:18};
 const timers=new Map(), el={btBox_cas:{innerHTML:''},autotradePanel:{innerHTML:'',querySelectorAll:()=>[]},autotradeBanner:{innerHTML:''},screensaverClock:{style:{}},boostStatus:{innerHTML:''},
   vgiModalTitle:{},vgiModalParams:{},vgiChartCanvas:{width:100},vgiCloseBtn:{},vgiModal:{classList:{isOpen:false,add(){this.isOpen=true},remove(){this.isOpen=false},contains(){return this.isOpen}}}};
 const r=(data,status=200)=>({status,json:async()=>data});
 const ctx=vm.createContext({activeTab:'cas',window:{_btData:{},_btMeta:{}},document:{visibilityState:'visible',getElementById:id=>el[id]},
 anyOverlayOpen:()=>false,AbortController,Date:{now:()=>now},setTimeout:(f,delay)=>{const k={};timers.set(k,{f,at:now+delay});return k;},clearTimeout:k=>timers.delete(k),
 setPanelHtml:(p,h)=>p.innerHTML=h,btListHtml:mod=>'ROWS',
 BT_KIND:{},BT_CH:{},btLabel:()=>'',fmtDateTime:String,fmtNum:String,btGateFillNote:()=>'',btDraw:(_,o)=>draws.push(o.s),_ssActive:true,
 fetch:url=>{
   polls.push(url);
   if(url==='/api/dlm/boost')return Promise.resolve(r(boostData));
   if(url.startsWith('/api/bt/trades')) return Promise.resolve(mode==='archiveError'?r({err:'failed'},503):url.includes('made=')?r({unchanged:true,made:12,stale:true}):r({trades:[{t:1}],made:12}));
   if(url==='/api/autotrade/status')return Promise.resolve(r({dry_run:false, enabled:{}, entry_modes:{dlm:true},entry_ready:{dlm:true},binance_api_configured:true,total:0,opened:0,skipped:0,errors:0,dry_run_count:0}));
   if(url==='/api/autotrade/log')return mode==='logTimeout'?new Promise(()=>{}):Promise.resolve(r([]));
   if(url==='/api/positions/summary')return Promise.resolve(r({ok:true,complete:false,open:0}));
   if(url.startsWith('/api/btchart/'))return new Promise(resolve=>waits.push(resolve));
   throw Error(url);
 }});
 vm.runInContext(common+ledger+auto+chartTheme+chart+badge+ss+boost,ctx);
 const run=s=>vm.runInContext(s,ctx);
 const tick=async delta=>{now+=delta;for(const [k,v] of [...timers])if(v.at<=now){timers.delete(k);v.f();}await turn();};
 await run("btLoad({open:true},'cas')");
 assert(el.btBox_cas.innerHTML.includes('Архив сделок недоступен'));
 assert(!Array.isArray(ctx.window._btData.cas));
 mode='archiveSuccess';await tick(15000);await run("btLoad({open:true},'cas')");
 assert.equal(el.btBox_cas.innerHTML,'ROWS');
 await tick(60000);await run("btLoad({open:true},'cas')");
 assert(polls.at(-1).includes('made=12'));assert(el.btBox_cas.innerHTML.includes('последний доступный архив')&&el.btBox_cas.innerHTML.includes('ROWS'));
 await run("refreshAutotradeBanner()");
 assert(el.autotradeBanner.innerHTML.includes('Реальные ордера'));
 run("activeTab='autotrade'");mode='logTimeout';const ap=run("refreshAutotrade()");await tick(0);
 assert(el.autotradePanel.innerHTML.includes('РЕАЛЬНЫЕ ОРДЕРА')&&el.autotradePanel.innerHTML.includes('Обновляю журнал'));
 await tick(8000);await ap;
 assert(el.autotradePanel.innerHTML.includes('Журнал временно недоступен')&&el.autotradePanel.innerHTML.includes('РЕАЛЬНЫЕ ОРДЕРА'));
 await run("_ssCheckOpenPositions()");
 assert(el.screensaverClock.title.includes('не все счета проверены')&&el.screensaverClock.style.color==='#ffca68');
 const a=run("btChart({s:'A_USDT',d:1,c:'1h',t:11,e:11,sl:10,live:true})");await turn();
 el.vgiCloseBtn.onclick();const b=run("btChart({s:'B_USDT',d:-1,c:'1h',t:22,e:22,sl:23,live:true})");await turn();
 waits[1](r({bars:[]}));await b;waits[0](r({bars:[]}));await a;await turn();
 assert(el.vgiModalTitle.textContent.startsWith('B ')&&el.vgiModalParams.innerHTML.includes('вход 22'));
 assert.deepEqual(draws,['B_USDT']);
 await run("loadBoost()");
 assert(el.boostStatus.innerHTML.includes('ждёт первой лимитки дня')&&!el.boostStatus.innerHTML.includes('неподтверждённые'));
 boostData.pending_accounting=2;boostData.legacy_accounting=3;await run("loadBoost()");
 assert(el.boostStatus.innerHTML.includes('подтверждения исполнений: 2')&&el.boostStatus.innerHTML.includes('неподтверждённые расчёты: 3')&&el.boostStatus.innerHTML.includes('пауза до проверки расчёта'));
 console.log("PASS shared backtest retries and refresh, Binance badge, status before timed-out log, partial positions and stale chart rejection");
})().catch(e=>{console.error(e);process.exit(1)});
