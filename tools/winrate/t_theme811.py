"""Offline browser regression. Run with source argument; all requests are intercepted.
Requires Python playwright and Chromium. No application startup, keys, network or order calls.
"""
import ast, json, re, sys, time, os
from pathlib import Path
from playwright.sync_api import sync_playwright
src=Path(sys.argv[1] if len(sys.argv)>1 else 'vp_poc_screener.py')
s=src.read_text(); tree=ast.parse(s); node=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets))
html=ast.literal_eval(node.value)
now=1760000000
bars=[dict(time=now+i*3600,open=100+i*.07,high=102+i*.07,low=98+i*.07,close=100+i*.07+(1 if i%2 else -1),volume=100) for i in range(65)]
zone={'ok':True,'symbol':'BTC_USDT','side':'long','levels':[100,101],'tf':'1h','source':'TEST','post_time':bars[16]['time'],'candles':[[b[k] for k in ['time','open','high','low','close']] for b in bars],'trade':dict(t_in=bars[25]['time'],t_out=bars[52]['time'],fill=100.8,exit=104.5,sl=98,tp=104.5,r=2,result='WIN')}
scan=dict(t=now,coins=120,expected=127,missed=['A'],complete=False,signals=0,opened=0,events=0)
stats={'n':2,'avg':.3,'wr':50,'sum':.6,'wk':1,'dd':1}
data=dict(on=True,auto=True,scan=scan,last_scan=scan,near=[],open=[],closed=[],recent=[],trades=[],orders=[],risk=.5,model=None,research={},stats=stats,enabled={})
checks=0
def check(b,msg):
 global checks
 assert b,msg
 checks+=1
def mode(v):
 return "rgb(251, 249, 245)" if v=='light' else "rgb(26, 27, 29)"
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ.get('VP_CHROMIUM_PATH'),headless=True,args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':390,'height':844},device_scale_factor=1,has_touch=True,is_mobile=True)
 errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
 def route(r):
  path=r.request.url.split('fixture.local',1)[-1].split('?',1)[0]
  assert r.request.method=='GET',f"unexpected write {path}"
  if path=='/':return r.fulfill(content_type='text/html; charset=utf-8',body=html)
  if path.startswith('/api/zones/chart/'):v=zone
  elif path.startswith('/api/zones/img/'):return r.fulfill(status=404,body='not found')
  elif path=='/api/zones/status':v={**data,'zones':[],'posts':[],'active':[],'own':[],'learned':{},'zm':{},'oc':{}}
  elif path=='/api/boot':v={'boot':'mock','version':'0.99.811'}
  elif path=='/api/errors':v={'errors':[{'t':now,'lvl':'warn','msg':'timeout','ru':'Тестовое предупреждение'}]}
  elif path=='/api/autotrade/status':v={'dry_run':True,'enabled':{'neuro':True,'hdg':False},'entry_modes':{'neuro':True,'hdg':False},'positions':[],'balances':{},'trades':[]}
  elif path=='/api/simulator/status':v={'balance':100,'pnl_total':0,'pnl_pct':0,'start_balance':100,'margin_in_open':0,'fee_pct':.0005,'modes':{},'pending':0}
  elif path in ['/api/simulator/trades','/api/signals']:v=[]
  elif path=='/api/hdg/status':v={'cfg':{'on':False},'accounts':[],'open':[],'done':[],'log':[]}
  elif path=='/api/status':v={'version':'0.99.811','stats':{},'errors':[],'volume_profile_enabled':True}
  elif path.startswith('/api/'):v=data
  else:return r.fulfill(status=404,body='not found')
  return r.fulfill(content_type='application/json; charset=utf-8',body=json.dumps(v,ensure_ascii=False))
 page.route('**/*',route)
 page.add_init_script("localStorage.setItem('vp_theme','light'); localStorage.setItem('vp_glass','1');")
 page.goto('http://fixture.local/');page.wait_for_timeout(450)
 check(page.evaluate("typeof vpChartColor==='function'"),'app script parsed')
 # actual tab refresh code; mocked data only. Diagnostic counts expose incomplete mock payloads.
 tabs=page.locator('.tab').evaluate_all("(es)=>es.map(e=>e.dataset.tab)")
 for tab in tabs:
  page.locator(f'.tab[data-tab="{tab}"]').click();page.wait_for_timeout(100)
  print('TAB',tab,page.locator('.panel').inner_text()[:90].replace('\n',' '),flush=True)
  check(len(page.locator('.panel').inner_text().strip())>5,('empty panel',tab))
  check(page.locator(f'.tab[data-tab="{tab}"]').evaluate("(e)=>e.classList.contains('active')"),tab)
 # Test the real settings overlay on a narrow screen in each theme.
 page.set_viewport_size({'width':360,'height':780})
 for theme in ['light','dark']:
  page.evaluate(f"setTheme('{theme}');setGlassTheme(true)")
  page.locator('#settingsBtn').click();page.wait_for_timeout(150)
  check(page.locator('#settingsModal').evaluate("(e)=>e.classList.contains('open')"),'settings open')
  check(page.locator('#settingsSearchWrap').evaluate("(e)=>getComputedStyle(e).backgroundColor") == ('rgb(239, 234, 224)' if theme=='light' else 'rgba(14, 15, 16, 0.88)'),'settings search surface')
  page.locator('#settingsSearch').fill('Neuro');page.wait_for_timeout(60)
  check(page.locator('#settingsSearch').evaluate("(e)=>e.value")=='Neuro','settings search')
  check(page.locator('#settingsModal').evaluate("(e)=>e.scrollWidth<=e.clientWidth+1"),'no horizontal overflow in settings')
  page.locator('#settingsCloseBtn').click()
 page.set_viewport_size({'width':390,'height':844})
 # Use actual canvas draw entry points, representative trades, all semantic colors.
 page.evaluate("window._testBars=" + json.dumps(bars))
 def evaljs(code):return page.evaluate(code)
 for glass in [True,False]:
  for theme in ['light','dark']:
   evaljs(f"setTheme('{theme}');setGlassTheme({str(glass).lower()});")
   page.wait_for_timeout(60)
   # direct graph renderers with images and chart data
   evaljs("document.getElementById('vgiModal').classList.add('open');const b=window._testBars;btDraw(b,{mod:'rbs',s:'BTC_USDT',c:'4h',d:1,t:b[35].time,x:b[50].time,e:101,sl:99,tp:105,r:2,xp:105,n:20});")
   bg=evaljs("getComputedStyle(document.getElementById('vgiChartCanvas')).backgroundColor")
   check(bg==mode(theme),('chart background',theme,glass,bg))
   check(evaljs("document.getElementById('vgiChartCanvas').width>100"),'rendered width')
   data_url=evaljs("document.getElementById('vgiChartCanvas').toDataURL()")
   check(len(data_url)>1000,'nonempty chart')
   if glass and os.environ.get('VP_THEME_SCREENSHOT_DIR'):page.screenshot(path=str(Path(os.environ['VP_THEME_SCREENSHOT_DIR'])/f'{theme}-rbs.png'))
   # Labels must have sufficient contrast from their fill in either palette.
   check(evaljs("vpChartTagInk(vpChartColor('#ffffff'))") == ('#ffffff' if theme=='light' else '#000000'),'entry tag ink')
   check(evaljs("vpChartColor('#3ddc97')") == ('#1c7f52' if theme=='light' else '#3ddc97'),'positive semantic color')
   # switch theme while graph is open -- expect different rendered pixels, no re-fetch
   other='dark' if theme=='light' else 'light'
   evaljs(f"setTheme('{other}')")
   # The redraw is scheduled by requestAnimationFrame. Check its actual
   # pixels, not a fixed 80ms under parallel CI load.
   page.wait_for_function("(before)=>document.getElementById('vgiChartCanvas').toDataURL()!==before",arg=data_url,timeout=2000)
   check(evaljs("document.getElementById('vgiChartCanvas').toDataURL()") != data_url,'repaint on theme change')
   # repeated switch restores exact pixels for cascade: no double cropping/re-warming
   evaljs("btDraw(window._testBars,{mod:'cas',s:'BTC_USDT',c:'1h',d:1,t:window._testBars[35].time,e:101,sl:99,tp:105})")
   before=evaljs("document.getElementById('vgiChartCanvas').toDataURL()")
   evaljs(f"setTheme('{theme}')")
   page.wait_for_function("(old)=>document.getElementById('vgiChartCanvas').toDataURL()!==old",arg=before,timeout=2000)
   evaljs(f"setTheme('{other}')")
   page.wait_for_function("(old)=>document.getElementById('vgiChartCanvas').toDataURL()===old",arg=before,timeout=2000)
   check(evaljs("document.getElementById('vgiChartCanvas').toDataURL()")==before,'cascade redraw idempotent')
   evaljs("document.getElementById('vgiModal').classList.remove('open')")
   evaljs(f"setTheme('{theme}')");page.wait_for_timeout(60)
   # actual zones overlay (fetch is mocked)
   page.evaluate("zoneChart('fixture')")
   page.wait_for_timeout(100)
   canvas=page.locator('#zoneChartCanvas')
   check(canvas.evaluate('(e)=>getComputedStyle(e).backgroundColor')==mode(theme),'zone canvas')
   check(canvas.evaluate('(e)=>e.clientHeight')>400,'zone canvas height')
   check(page.locator('#zoneChartBox').evaluate("(e)=>getComputedStyle(e).backgroundColor") == ('rgb(239, 234, 224)' if theme=='light' else 'rgb(21, 22, 23)'),'zone overlay theme')
   if glass and os.environ.get('VP_THEME_SCREENSHOT_DIR'):page.screenshot(path=str(Path(os.environ['VP_THEME_SCREENSHOT_DIR'])/f'{theme}-zone.png'))
   evaljs("zoneChartClose(true);zoneShot('fixture');")
   page.wait_for_timeout(80)
   check(page.locator('#zoneShotBox').evaluate("(e)=>getComputedStyle(e).backgroundColor") == ('rgb(239, 234, 224)' if theme=='light' else 'rgb(21, 22, 23)'),'shot overlay theme')
   check(page.locator('#zoneShotMsg').evaluate("(e)=>getComputedStyle(e).color") == ('rgb(36, 33, 28)' if theme=='light' else 'rgb(230, 231, 232)'),'shot message readable')
   evaljs("zoneShotClose(true)")
   # legacy chart draw actual function and test every one
   for modal,fun,cid,args in [('msnrModal','drawMsnrChart','msnrChartCanvas',"{candles:window._testBars,signal:{entry:101,sl:99,tp:105,time:window._testBars[30].time},pivots:[]}"),('ft5Modal','drawFt5Chart','ft5ChartCanvas',"{candles:window._testBars,entry:101,sl:99,entry_time:window._testBars[30].time}"),('modal','drawChart','chartCanvas',"{candles:window._testBars,zones:[],borders:[],bin_vols:[]},{entry:101,sl:99,tp:105,time:window._testBars[30].time}"),('vgiModal','drawVgiChart','vgiChartCanvas',"{candles:window._testBars,entry:101,sl:99,tp:105,time:window._testBars[30].time,direction:'LONG'}")]:
    evaljs(f"document.getElementById('{modal}').classList.add('open');{fun}({args})")
    check(page.locator('#'+cid).evaluate("(e)=>e.toDataURL().length>1000 && getComputedStyle(e).backgroundColor==="+json.dumps(mode(theme))),fun)
    evaljs(f"document.getElementById('{modal}').classList.remove('open')")
   # visible toast, status pill and selected table cell remain themed
   result=evaljs("""() => {
     const root=document.createElement('div');root.id='themeFixture';root.innerHTML='<div id="vpReloadNote">Обновление</div><span class="pill neg">Стоп</span><table class="ztbl"><tbody><tr class="zbest"><td>Лучшая</td><td>1R</td></tr></tbody></table>';document.body.append(root);
     const r=[getComputedStyle(root.querySelector('#vpReloadNote')).backgroundColor, getComputedStyle(root.querySelector('.pill')).backgroundImage,getComputedStyle(root.querySelector('td')).backgroundColor];root.remove();return r;
   }""")
   check(result[0]==('rgb(251, 249, 245)' if theme=='light' else 'rgb(37, 39, 42)'),('toast',result))
   check(result[1]=='none','semantic pill not washed out')
   check(result[2]==('rgb(217, 233, 220)' if theme=='light' else 'rgb(36, 55, 43)'),('sticky highlight',result))
   check(evaljs("getComputedStyle(document.getElementById('screensaverOverlay')).backgroundColor")=='rgb(0, 0, 0)','AMOLED screensaver stays black')
 page.emulate_media(color_scheme='light')
 evaljs("setTheme('auto');document.getElementById('vgiModal').classList.add('open');btDraw(window._testBars,{mod:'rbs',c:'4h',d:1,t:window._testBars[35].time,e:101,sl:99,tp:105})")
 page.wait_for_timeout(80)
 light_data=evaljs("document.getElementById('vgiChartCanvas').toDataURL()")
 page.emulate_media(color_scheme='dark');page.wait_for_timeout(130)
 check(evaljs("document.documentElement.getAttribute('data-theme')")=='dark','system theme switch')
 check(evaljs("document.getElementById('vgiChartCanvas').toDataURL()")!=light_data,'system switch repaints')
 print('PAGE ERRORS',errors[:30],flush=True)
 # Missing mock fields in unrelated refreshers are reported but not confused with rendering regressions.
 check(not errors,errors)
 browser.close()
print('PASS',checks,'checks')
