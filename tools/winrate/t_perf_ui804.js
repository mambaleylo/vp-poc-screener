#!/usr/bin/env node
// Offline regression: actual source functions + optional real Chromium with all URLs intercepted.
const fs=require('fs'), vm=require('vm'), assert=require('assert'), path=require('path'), cp=require('child_process');
const sourcePath=process.argv[2]||path.resolve(__dirname,'../../vp_poc_screener.py');
const src=fs.readFileSync(sourcePath,'utf8');
function between(a,b){let i=src.indexOf(a),j=src.indexOf(b,i+1);assert(i>=0&&j>i,a);return src.slice(i,j);}
const helper=between('// v0.99.804 — UI reads only.','document.querySelectorAll(\'.tab\').forEach(el => {');
const all=between('function refreshAll(mode) {','// v0.99.327');
const ledger=between('const _btTradesCache = new Map();','// v0.99.337 — candidate-filter');
const sig=between('function refreshSignals(mode) {','function fmtMfeMae(');
const turn=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 let requests=[],renders=[],deferred=[],overlay=false,delay=false;
 const box={style:{},innerHTML:'',appendChild:()=>{renders.push('row');}};
 const sandbox={activeTab:'neuro',document:{visibilityState:'visible',getElementById:()=>box,querySelector:()=>box,querySelectorAll:()=>[]},
  window:{},AbortController,Map,Promise,setTimeout,clearTimeout,anyOverlayOpen:()=>overlay,
  snrTradeRowHtml:()=>'',prvTradeRowHtml:()=>'',fetch:async(url,{signal}={})=>{
    requests.push(url);
    if(delay) await new Promise(resolve=>deferred.push(resolve)); // ignore abort deliberately
    return {status:200,json:async()=>url.includes('/trades/')?{trades:[]} : []};
  }
 };
 const names=['Status','Overview','AutotradeBanner','GlobalErrors','Health','Tuning','Scalp','Ft5','Mirror','Neuro','Rbx','Cas','Smc','Htf','Cfl','Rbs','Dlm','Hdg','Snr','Prv','Emw','Zones','Autotrade','Simulator','EmaBull','Amd','Nq'];
 vm.createContext(sandbox);vm.runInContext(helper+all+ledger+sig,sandbox);
 for(const name of names){
  const tab=name==='Tuning'?'signals':name==='EmaBull'?'emabull':name.toLowerCase();
  const global=['Status','Overview','AutotradeBanner','GlobalErrors','Health'].includes(name);
  sandbox['refresh'+name]=mode=>vm.runInContext('_uiRunRefresh',sandbox)(name,global?null:tab,async ctx=>{
   await vm.runInContext('_uiGet',sandbox)(ctx,'/'+name);
   renders.push(name);
  },mode===vm.runInContext('_uiPoll',sandbox));
 }
 const run=(s)=>vm.runInContext(s,sandbox);
 // A slow concurrent global poll does not overlap itself, nor ask for inactive Signals.
 delay=true;
 const p1=run('refreshAll(_uiPoll)'),p2=run('refreshAll(_uiPoll)'),p3=run('refreshAll(_uiPoll)');
 assert.strictEqual(p1,p2);assert.strictEqual(p1,p3);
 await turn();
 assert.equal(requests.filter(x=>x==='/Neuro').length,1);
 assert(!requests.includes('/api/signals'));
 // Switch away while delayed: a response that arrives after cancellation cannot render.
 run("_uiInvalidate(true); activeTab='cas'; _uiRefreshTab()"); await turn();
 assert(requests.includes('/Cas'));
 delay=false; deferred.splice(0).forEach(f=>f()); await p1; await turn();
 assert(!renders.includes('Neuro'));assert(renders.includes('Cas'));
 // Hidden or saver can't fetch; immediate resume fetches the newly selected active tab.
 let n=requests.length;
 sandbox.document.visibilityState='hidden';run('_uiInvalidate(); refreshAll(_uiPoll)');await turn();assert.equal(requests.length,n);
 sandbox.document.visibilityState='visible';run('_uiScreenSaver=true; refreshAll(_uiPoll)');await turn();assert.equal(requests.length,n);
 run('_uiScreenSaver=false; _uiResume()');await turn();await run('refreshAll(_uiPoll)');assert(requests.length>n);
 // Opening overlay aborts and freezes the page; explicit refresh after a manual action
 // while another refresh is in-flight is queued once.
 overlay=true;n=requests.length;await run('refreshAll(_uiPoll)');assert.equal(requests.length,n);
 overlay=false;delay=true;n=requests.length;
 const first=run('refreshCas(_uiPoll)'),second=run('refreshCas()'),third=run('refreshCas()');
 assert.strictEqual(second,third);await turn();assert.equal(requests.length,n+1);
 delay=false;deferred.splice(0).forEach(f=>f());await Promise.all([first,second]);assert.equal(requests.length,n+2);
 // Ledger: same coin, changing revision => old version replaced; cache count bounded.
 sandbox.activeTab='prv';const det={open:true,querySelector:()=>({innerHTML:'',isConnected:true})};
 for(let i=0;i<100;i++)await sandbox.loadBtTrades(det,'prv','A',i);
 assert.equal(run('_btTradesCache.size'),1);
 for(let i=0;i<130;i++)await sandbox.loadBtTrades(det,'prv','COIN'+i,1);
 assert.equal(run('_btTradesCache.size'),64);
 n=requests.length;delay=true;
 const ledger1=sandbox.loadBtTrades(det,'prv','SAME',1),ledger2=sandbox.loadBtTrades(det,'prv','SAME',1);
 await turn();assert.equal(requests.length,n+1);
 delay=false;deferred.splice(0).forEach(f=>f());await Promise.all([ledger1,ledger2]);
 assert.equal(run('_btTradesInflight.size'),0);
 // A never-completing browser fetch must release the UI job at the deadline.
 sandbox.setTimeout=(f,ms)=>setTimeout(f,ms===20000?1:ms);
 delay=true;
 const deadline=run("_uiReadJson('/never', new AbortController())");
 await assert.rejects(deadline,/cancelled/);
 delay=false;deferred.splice(0).forEach(f=>f());
 console.log('PASS UI single-flight, stale cancellation, visibility/saver/modal, explicit refresh, bounded ledger and deduplicated reads');
 // The actual interpreted Python string, not a manually reconstructed HTML.
 const html=cp.execFileSync('python',['-c',`import ast,sys
t=ast.parse(open(sys.argv[1]).read())
n=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='INDEX_HTML' for x in n.targets))
sys.stdout.write(ast.literal_eval(n.value))`,sourcePath],{maxBuffer:8*1024*1024,encoding:'utf8'});
 const scripts=[...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
 scripts.forEach((script,i)=>new vm.Script(script,{filename:'index-'+i+'.js'}));
 console.log('PASS complete interpreted browser scripts parse');
 // The DOM smoke is enabled explicitly to let users run the VM test on devices
 // without Chromium. Parent requested it on the isolated cloud computer.
 if(!process.env.VP_TEST_CHROMIUM)return;
 const {chromium}=require('playwright');
 const browser=await chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage'],headless:true});
 try {
  const page=await browser.newPage({viewport:{width:390,height:844}});
  const log=[], errors=[];
  page.on('pageerror',e=>errors.push(String(e)));
  const response={
   '/api/boot':{boot:'same',version:'0.99.804'},'/api/status':{version:'0.99.804',stats:{},auto_tune:{}},
   '/api/overview':{volume:{enabled:false},scalp:{enabled:false}},'/api/autotrade/status':{enabled:{}},
   '/api/errors':{errors:[]},'/api/health':{stalled:[]},'/api/dlm/status':{on:false,orders:[],open:[],last:[]},
   '/api/nx/status':{on:false},'/api/signals':[],'/api/tuning':{},'/api/battery':{ok:true},'/api/positions/summary':{}
  };
  await page.route('**/*', async route=>{
   const url=new URL(route.request().url());log.push(url.pathname);
   if(url.pathname==='/'){await route.fulfill({contentType:'text/html',body:html});return;}
   await route.fulfill({contentType:'application/json',body:JSON.stringify(response[url.pathname]??{})});
  });
  await page.goto('http://vp-test.invalid/');
  await page.waitForFunction(()=>_uiJobs.size===0 && !_uiAllJob);
  assert(log.includes('/api/dlm/status'));assert(!log.includes('/api/signals'));assert(!log.includes('/api/nx/status'));
  // Browser user selects actual Neuro tab (not merely the scheduling helper).
  await page.locator('.tab[data-tab="neuro"]').click({force:true});
  await page.waitForFunction(()=>_uiJobs.size===0);
  assert(log.includes('/api/nx/status'));assert(!log.includes('/api/signals'));
  let count=log.filter(x=>x==='/api/nx/status').length;
  await page.evaluate(()=>toggleScreensaver());
  await page.evaluate(()=>refreshAll(_uiPoll));
  assert.equal(log.filter(x=>x==='/api/nx/status').length,count);
  assert(log.includes('/api/positions/summary'));assert(log.includes('/api/battery'));
  await page.evaluate(()=>toggleScreensaver());
  await page.waitForFunction(()=>_uiJobs.size===0 && !_uiAllJob);
  assert(log.filter(x=>x==='/api/nx/status').length>count);
  // Dynamic modal observer: zone image/chart nodes are added after startup.
  await page.evaluate(()=>{let el=document.createElement('div');el.id='zoneChartBox';el.style.display='block';document.body.appendChild(el);});
  await page.waitForFunction(()=>_ovLocked);
  count=log.filter(x=>x==='/api/nx/status').length;
  await page.evaluate(()=>refreshAll(_uiPoll));assert.equal(log.filter(x=>x==='/api/nx/status').length,count);
  await page.evaluate(()=>document.querySelector('#zoneChartBox').style.display='none');
  await page.waitForFunction(()=>!_ovLocked);
  await page.waitForTimeout(150);await page.waitForFunction(()=>_uiJobs.size===0 && !_uiAllJob);
  assert(log.filter(x=>x==='/api/nx/status').length>count);
  // Hidden browser state (via overridden visibilityState; Chromium headless
  // cannot reliably mark a tab hidden by bringToFront).
  count=log.filter(x=>x==='/api/nx/status').length;
  await page.evaluate(()=>{Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'));});
  await page.evaluate(()=>refreshAll(_uiPoll));assert.equal(log.filter(x=>x==='/api/nx/status').length,count);
  await page.evaluate(()=>{Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});document.dispatchEvent(new Event('visibilitychange'));});
  await page.waitForFunction(()=>_uiJobs.size===0 && !_uiAllJob);assert(log.filter(x=>x==='/api/nx/status').length>count);
  assert.deepEqual(errors,[]);
  console.log('PASS Chromium actual HTML: initial tab, real tab click, saver position/battery, modal and hidden resume; zero page errors; all requests mocked');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});
