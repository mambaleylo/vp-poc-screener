"""Actual app HTML; scan alerts, spacing and safe detail text on mobile. No external I/O."""
import ast,json,sys,os,time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets)))
now=int(time.time()); hour=now//3600*3600
scan=dict(t=now,hour=hour,bar=hour,coins=120,expected=127,missed=['STORJ_USDT','EOS_USDT','<img src=x onerror=alert(1)>'],
          missed_reasons={'STORJ_USDT':'1h_history','EOS_USDT':'funding'},complete=False,attempts=2,signals=0,opened=0,events=0,cands=0,levels=0)
model=dict(rule={'entry_lim_atr':.3,'entry_wait':3,'hold_h':12,'stop_atr':1,'take_r':3},research={},q=.995)
data=dict(on=True,auto=True,scan=scan,last_scan=scan,near=[],open=[],trades=[],last=[],orders=[],risk=.5,model=model,research={},stats={},enabled={},lim_atr=.3,closed_no_data=2,closed_unverified=1,closed_unverified_last=[{'symbol':'CAS_TEST_USDT','side':1,'r_basis':'actual_entry_strategy_exit','t_out':now}])
checks=0
def ck(x,msg):
 global checks
 assert x,msg
 checks+=1
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ['VP_CHROMIUM_PATH'],headless=True,args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 def route(r):
  path=r.request.url.split('fixture.local',1)[-1].split('?',1)[0]
  assert r.request.method=='GET',f"unexpected write {path}"
  if path=='/':return r.fulfill(content_type='text/html; charset=utf-8',body=html)
  if path=='/api/boot':v={'boot':'mock','version':'0.99.820'}
  elif path=='/api/errors':v={'errors':[]}
  elif path=='/api/autotrade/status':v={'dry_run':False,'enabled':{'neuro':True},'entry_modes':{'neuro':True,'zones_own':True},'entry_ready':{'neuro':False,'zones_own':False},'entry_blocked':{'neuro':'состояние лимиток недоступно','zones_own':'нет ключей Gate'},'positions':[],'balances':{},'trades':[]}
  elif path=='/api/autotrade/log':v=[]
  elif path=='/api/status':v={'version':'0.99.820','stats':{},'errors':[]}
  elif path=='/api/rbx/status':v={**data,'scan':{'1d':scan,'12h':scan,'t':now},'charts':{'1d':{'cap':6},'12h':{'cap':6}},'watch':[]}
  elif path.startswith('/api/'):v=data
  else:return r.fulfill(status=404,body='not found')
  return r.fulfill(content_type='application/json; charset=utf-8',body=json.dumps(v,ensure_ascii=False))
 page.route('**/*',route)
 page.add_init_script("localStorage.setItem('vp_theme','light'); localStorage.setItem('vp_glass','1');")
 page.goto('http://fixture.local/')
 page.wait_for_function("typeof _scanCoverageHtml === 'function'")
 for width in [320,360,390]:
  page.set_viewport_size({'width':width,'height':844})
  for theme in ['light','dark']:
   page.evaluate(f"setTheme('{theme}');setGlassTheme(true)")
   for tab in ['neuro','cas','prv','smc','htf','rbs','cfl','rbx']:
    page.locator(f'.tab[data-tab="{tab}"]').click()
    print(width,theme,tab,flush=True)
    warning=page.locator('.panel .scan-coverage:visible').first
    warning.wait_for(state='visible',timeout=3500)
    ck('120 из 127' in warning.inner_text(),(tab,theme,width))
    ck(warning.evaluate("""e=>{let n=e.nextElementSibling;return n && n.getBoundingClientRect().top-e.getBoundingClientRect().bottom >= 8}"""),(tab,theme,width,'vertical spacing'))
    ck(warning.evaluate('e=>e.scrollWidth<=e.clientWidth+1'),(tab,width,'overflow'))
    ck('Попытка 2 из 5' in warning.inner_text(),'retry')
    if tab in ('rbs','cfl'):
     ck(page.locator('.zsub:visible').filter(has_text='Закрыто без данных: 2 · не входят в WR и итоговый R.').count()==1,(tab,theme,width,'unknown R'))
    if tab in ('cas','smc','htf','cfl'):
     ck(page.get_by_text('💰 Закрытые без подтверждённого R: 1',exact=True).filter(visible=True).count()==1,(tab,theme,width,'unverified R'))
    if tab=='neuro':
     if not warning.locator('details').evaluate('e=>e.open'):
      warning.locator('summary').click()
     warning.locator('details[open]').wait_for(state='visible')
     ck('STORJ — нет/мало свечей 1ч' in warning.inner_text(),warning.inner_text())
     ck('EOS — нет фандинга' in warning.inner_text(),'funding')
     ck(warning.locator('img').count()==0,'escaped coin')
     ck('сделка на Gate по рынку' not in page.locator('.panel').inner_text(),'old venue')
     if width==390 and theme=='light' and os.environ.get('VP_SCAN_SCREENSHOT'):
      page.screenshot(path=os.environ['VP_SCAN_SCREENSHOT'])
   page.locator('.tab[data-tab="emw"]').click()
   page.get_by_text('💰 Закрытые без подтверждённого R: 1',exact=True).filter(visible=True).wait_for(state='visible',timeout=3500)
   ck(page.get_by_text('💰 Закрытые без подтверждённого R: 1',exact=True).filter(visible=True).count()==1,('EMA',theme,width,'unverified R'))
   ck(not page.evaluate("!!_scanCoverageHtml({complete:true,coins:127,expected:127})"),'no false warning')
 page.locator('.tab[data-tab=autotrade]').click()
 page.get_by_text('Neuro: вкл (состояние лимиток недоступно)',exact=True).wait_for(state='visible')
 ck(page.get_by_text('Свои зоны: вкл (нет ключей Gate)',exact=True).count()==1,'exact readiness reason')
 ck(not errors,errors)
 browser.close()
print("PASS",checks,"mobile scan card checks")
