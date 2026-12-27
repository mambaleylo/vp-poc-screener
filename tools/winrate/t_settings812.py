"""Browser regression for the settings UI. All HTTP is intercepted; POSTs only update a fake settings dictionary."""
import ast,json,os,re,sys
from pathlib import Path
from playwright.sync_api import sync_playwright

def source(p):
    s=Path(p).read_text(); t=ast.parse(s)
    h=ast.literal_eval(next(n.value for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='INDEX_HTML' for x in n.targets)))
    return s,h
s,html=source(sys.argv[1] if len(sys.argv)>1 else 'vp_poc_screener.py')
# Mapping uses the exact existing server-side keys; read every control's mapping.
maps={}
for name in ('setInputs','setValueInputs'):
    body=re.search(r'const '+name+r' = \{(.*?)\n\};',html,re.S).group(1)
    maps[name]=dict(re.findall(r"(\w+): document.getElementById\('([^']+)'\)",body))
settings={k:False for k in maps['setInputs']};settings.update({k:None for k in maps['setValueInputs']});settings.update(autotrade_dry_run=True,telegram_configured=True,settings_persisted=True,telegram_queue_ready=True,neuro_enabled=True,zones_zm_enabled=True,autotrade_zones_zm=True,bn_others=True,autotrade_risk_pct=5,risk_pct_zm=.5)
if len(sys.argv)>2:
    old_s,old_html=source(sys.argv[2]);
    for name,m in maps.items():
        body=re.search(r'const '+name+r' = \{(.*?)\n\};',old_html,re.S).group(1)
        assert dict(re.findall(r"(\w+): document.getElementById\('([^']+)'\)",body))==m
checks=0
def check(cond,msg):
    global checks
    assert cond,msg;checks+=1
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get('VP_CHROMIUM_PATH'),headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':360,'height':780},device_scale_factor=1,has_touch=True,is_mobile=True)
    errors=[];writes=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def route(r):
        path=r.request.url.split('fixture.local',1)[-1].split('?',1)[0]
        if path=='/':return r.fulfill(content_type='text/html; charset=utf-8',body=html)
        if r.request.method!='GET':
            assert path=='/api/settings' and r.request.method=='POST',path
            d=r.request.post_data_json;writes.append(d);settings.update(d)
            v={'ok':True,'persisted':True,'settings':settings}
        elif path=='/api/settings':v=settings
        elif path=='/api/credentials/modules':v={}
        elif path=='/api/credentials':v={'gate_api_configured':False}
        elif path=='/api/restarts':v={'ok':True,'current':{'t':1760000000,'label':'Причина неизвестна','version':'0.99.812','confirmed':False},'history':[{'t':1760000000,'label':'Причина неизвестна','version':'0.99.812','confirmed':False}], 'limit':30}
        elif path=='/api/boot':v={'boot':'mock','version':'0.99.812'}
        else:v={}
        return r.fulfill(content_type='application/json; charset=utf-8',body=json.dumps(v,ensure_ascii=False))
    page.route('**/*',route)
    page.add_init_script("localStorage.setItem('vp_theme','light');localStorage.setItem('vp_glass','1');")
    page.goto('http://fixture.local/');page.locator('#settingsBtn').click();page.wait_for_timeout(300)
    check(not writes,'opening settings is read-only')
    check(page.locator('#settingsBody input[data-mirror]').count()==0,'no duplicate switches')
    check(page.evaluate("""()=>Object.values({...setInputs,...setValueInputs}).every(e=>e && document.querySelectorAll('#'+e.id).length===1)"""),'all server-bound input IDs preserved once')
    check(page.locator('#settingsBody .settingGroupState').count()>=10,'scanner status summaries')
    check('Скан вкл' in page.locator('details[data-summary-inputs="setNeuro"] summary').inner_text(),'confirmed Neuro scanner on')
    for w in [320,360,390,768]:
      page.set_viewport_size({'width':w,'height':780})
      for theme in ['light','dark']:
        page.evaluate(f"setTheme('{theme}');")
        for cat in ['modules','trade','notifications','system','appearance','all']:
          page.locator(f'#settingsNav [data-settings-nav="{cat}"]').click()
          check(page.locator(f'#settingsNav [data-settings-nav="{cat}"]').get_attribute('aria-pressed')=='true',cat)
          check(page.evaluate("""cat=>[...document.querySelectorAll('#settingsBody > details.settingsGroup')].filter(g=>getComputedStyle(g).display!=='none').every(g=>cat==='all'||g.dataset.settingsSection===cat)""",cat),'category isolation')
          check(page.locator('#settingsBody').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'),('overflow',w,theme,cat))
        check(not writes,'navigation did not save settings')
    page.set_viewport_size({'width':360,'height':780})
    page.locator('#settingsNav [data-settings-nav="system"]').click()
    page.locator('#settingsRestartHistory').evaluate('(e)=>e.closest("details").open=true');page.wait_for_timeout(200)
    check('Причина неизвестна' in page.locator('#settingsRestartHistory').inner_text(),'restart journal rendered')
    check('не подтверждена' in page.locator('#settingsRestartHistory').inner_text(),'restart unknown explicit')
    check(not writes,'restart history GET only')
    page.locator('#settingsNav [data-settings-nav="modules"]').click()
    page.locator('#settingsSearch').fill('сильные зоны');page.wait_for_timeout(100)
    for id in ['setZonesZm','setAutotradeZonesZm','setTgZonesZm','setRiskPctZm']:
        check(page.locator('#'+id).evaluate('(e)=>e.closest("details").open && getComputedStyle(e.closest("details")).display!=="none" && !e.closest(".settingRow,.riskField").classList.contains("searchHidden")'),('global search',id))
    check(page.locator('#setNeuroSingleBest').evaluate('(e)=>e.closest(".settingRow").style.display==="none"'),'legacy hidden')
    page.locator('#settingsSearch').fill('zzzzzz-no-match');check(page.locator('#settingsEmpty').is_visible(),'empty search')
    page.locator('#settingsSearch').fill('');check(page.locator('#settingsNav [data-settings-nav="modules"]').get_attribute('aria-pressed')=='true','original category restored')
    # Check real handlers by clicking visible switch labels and editing numeric risk in fake server.
    for cat,id,k in [('trade','setAutotradeZonesZm','autotrade_zones_zm'),('notifications','setTgZonesZm','telegram_alerts_zones_zm'),('modules','setZonesZm','zones_zm_enabled')]:
        page.locator(f'#settingsNav [data-settings-nav="{cat}"]').click()
        page.locator('#'+id).evaluate('(e)=>e.closest("details").open=true')
        before=settings[k]
        page.locator('#'+id+' + .switchSlider').click();page.wait_for_timeout(120)
        check(writes[-1]=={k:not before},('exact one key',id,writes[-1]))
    page.locator('#settingsNav [data-settings-nav="trade"]').click()
    page.locator('#setRiskPctZm').evaluate('(e)=>e.closest("details").open=true')
    check(page.locator('label[for="setRiskPctZm"]').inner_text().startswith('🎯 Сильные зоны'),'risk label independent of input value')
    check(page.locator('#settingsZonesDefault').inner_text()=='По умолчанию: общий риск 5%','ordinary zones actual fallback')
    check(page.locator('#setRiskPctPrv').get_attribute('placeholder')=='3.75','route-aware default')
    page.locator('#setRiskPctZm').fill('0.6');page.locator('#setRiskPctZm').press('Tab');page.wait_for_timeout(120)
    check(writes[-1]=={'risk_pct_zm':'0.6'},('numeric exact key',writes[-1]))
    check(page.locator('#settingsBody').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'),'risk grid no overflow')
    if os.environ.get('VP_SETTINGS_SCREENSHOT_DIR'):
        page.evaluate("setTheme('light');")
        page.locator('#setRiskPctZm').scroll_into_view_if_needed();page.screenshot(path=str(Path(os.environ['VP_SETTINGS_SCREENSHOT_DIR'])/'risk.png'))
        page.locator('#settingsNav [data-settings-nav="modules"]').click();page.screenshot(path=str(Path(os.environ['VP_SETTINGS_SCREENSHOT_DIR'])/'modules.png'))
        page.locator('#settingsNav [data-settings-nav="trade"]').click();page.locator('#setAutotradeZonesZm').evaluate('(e)=>e.closest("details").open=true');page.locator('#setAutotradeZonesZm').scroll_into_view_if_needed();page.screenshot(path=str(Path(os.environ['VP_SETTINGS_SCREENSHOT_DIR'])/'trade.png'))
    check(not errors,errors)
    browser.close()
print('PASS',checks,'settings checks')
