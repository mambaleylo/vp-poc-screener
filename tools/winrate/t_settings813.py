"""Offline settings/legacy workload audit: no server, credentials, or orders."""
import ast, json, os, re, sys, threading
from pathlib import Path
from types import SimpleNamespace
from flask import Flask, jsonify, request
from playwright.sync_api import sync_playwright
p=Path(sys.argv[1] if len(sys.argv)>1 else 'vp_poc_screener.py')
source=p.read_text(); tree=ast.parse(source)
defs={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets)))
count=0
def check(x,msg):
    global count
    assert x,msg
    count+=1
# All modern entry and exit routines must remain byte-for-byte unchanged.
if len(sys.argv)>2:
    old=ast.parse(Path(sys.argv[2]).read_text())
    olddefs={n.name:n for n in old.body if isinstance(n,ast.FunctionDef)}
    prefixes=('nx_','prx_','smc_','emx_','htf_','cfl_','dlm_','rbx_','rbs_','cas_','zm_','bno_','_bno_','_zones_ladder','zones_auto_on','zones_monitor','execute_autotrade')
    protected=[n for n in olddefs if n.startswith(prefixes)]
    check(len(protected)>100,'protected functions exist')
    for n in protected:check(ast.dump(olddefs[n])==ast.dump(defs[n]),n)
# Exercise actual Flask endpoints isolated from bot bootstrap.
app=Flask(__name__); events=[]; writes=[]; state={}
g=dict(app=app,jsonify=jsonify,request=request,threading=threading,_zones_lock=threading.RLock(),_zones_settings_request_lock=threading.Lock(),_zones_ready=True,ZONES=state,zones_save=lambda:writes.append(1) or True,zones_act=lambda *a,**k:events.append('progress'),_zones_learn_event=SimpleNamespace(set=lambda:events.append('learn')))
def load(names,g):
    exec(compile(ast.Module(body=[defs[n] for n in names],type_ignores=[]),str(p),'exec'),g)
load(['zones_settings_snapshot','api_zones_settings','_zones_setting_update','api_zones_fine_only','api_zones_pb_tg'],g)
client=app.test_client()
check(client.get('/api/zones/settings').json==dict(ready=True,fine_only=False,pb_tg=True),'defaults')
check(writes==[] and events==[],'read-only')
r=client.post('/api/zones/pb_tg',json={'on':False})
check(r.status_code==200 and r.json['settings']['pb_tg'] is False and len(writes)==1 and not events,'notification only')
r=client.post('/api/zones/fine_only',json={'on':True})
check(r.status_code==200 and r.json['settings']['fine_only'] and events==['progress','learn'],'training explicit')
check(client.post('/api/zones/fine_only',json={'on':'false'}).status_code==400 and len(writes)==2,'reject nonbool')
g['_zones_ready']=False
check(client.get('/api/zones/settings').status_code==503,'unavailable')
check(client.post('/api/zones/pb_tg',json={'on':True}).status_code==503 and state['pb_tg'] is False,'no write to failed state')
g['_zones_ready']=True;g['zones_save']=lambda:False
r=client.post('/api/zones/pb_tg',json={'on':True})
check(r.status_code==503 and r.json['applied'] and not r.json['persisted'] and r.json['settings']['pb_tg'],'honest save failure')
# Actual code of legacy worker loops, stop at first sleep, no network.
class Stop(BaseException): pass
def stop(*a):raise Stop()
def fail(*a,**k):raise AssertionError('retired work executed')
def one(fn,g):
    try:g[fn]()
    except Stop:pass
    else:raise AssertionError('loop failed to sleep')
state={}; calls=[]
g=dict(time=SimpleNamespace(time=lambda:1,sleep=stop),state_lock=threading.Lock(),STATE=state,SCALP_ENABLED=True,SCALP_SIGNALS_ENABLED=False,SCALP_REFRESH_SEC=21600,build_scalp_universe=fail,get_futures_risk_limit_tiers=lambda:({ 'X': .1},{'X':10},{'X':[(100,.1,10)]}),log_error=fail)
load(['scalp_loop'],g);one('scalp_loop',g)
check(state['scalp_risk_tiers']['X']==[(100,.1,10)],'retained shared safety tiers without scan')
g['get_futures_risk_limit_tiers']=lambda:({},{},{})
one('scalp_loop',g);check('X' in state['scalp_risk_tiers'],'failed bulk response retains prior tiers')
g.update(HOURLY_STATS_ENABLED=True,TELEGRAM_ALERTS_HOURLY=True,VOLUME_PROFILE_ENABLED=False,HOURLY_STATS_INTERVAL_SEC=3600,send_telegram=fail,build_hourly_stats_report=fail)
load(['hourly_stats_loop'],g);one('hourly_stats_loop',g);check(True,'no obsolete notification')
g.update(FT5_ENABLED=False,RISK_AUTOTUNE_ENABLED=True,RISK_AUTOTUNE_INTERVAL_SEC=3600,_scalp_closed_rr_stats=fail,compute_ft5_signal_stats=fail,risk_autotune_pass=fail)
load(['risk_autotune_loop'],g);one('risk_autotune_loop',g);check(True,'no inactive tune pass')
load(['_InactiveLegacyTuner','risk_autotune_pass'],g);g['risk_autotune_pass']();check(True,'no direct stale tuning')
# Browser: mock every request; confirm old controls hidden and all visible normal
# settings are backed by get_settings, apply_settings keys, and DOM mappings.
maps={}
for name in ('setInputs','setValueInputs'):
    maps.update(dict(re.findall(r"(\w+): document.getElementById\('([^']+)'\)",re.search(r'const '+name+r' = \{(.*?)\n\};',html,re.S).group(1))))
settings={k:False for k in maps};settings.update(settings_persisted=True,telegram_configured=True,autotrade_dry_run=True,telegram_queue_ready=True,neuro_enabled=True,prv_enabled=True)
zone=dict(ready=True,fine_only=False,pb_tg=True); reads=[]; posts=[]; errors=[]
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ.get('VP_CHROMIUM_PATH'),headless=True,args=['--no-sandbox'])
    page=b.new_page(viewport={'width':360,'height':800},is_mobile=True,has_touch=True)
    page.on('pageerror',lambda e:errors.append(str(e)))
    def route(r):
        path=r.request.url.split('fixture.local',1)[-1]
        if path=='/':return r.fulfill(content_type='text/html; charset=utf-8',body=html)
        if r.request.method=='POST':
            body=r.request.post_data_json;posts.append((path,body))
            if path in ('/api/zones/fine_only','/api/zones/pb_tg'):
                zone[path.rsplit('/',1)[1]]=body['on'];v={'ok':True,'applied':True,'persisted':True,'settings':zone}
            else:raise AssertionError(path)
        else:
            reads.append(path)
            v=settings if path=='/api/settings' else zone if path=='/api/zones/settings' else {}
        r.fulfill(content_type='application/json; charset=utf-8',body=json.dumps(v))
    page.route('**/*',route);page.goto('http://fixture.local/');page.locator('#settingsBtn').click();page.wait_for_timeout(300)
    check(not posts,'settings open read-only')
    check(not any(x.startswith('/api/report?') or x.startswith('/api/wd?') for x in reads),'no heavy unopened report')
    page.locator('#settingsNav [data-settings-nav="all"]').click()
    page.evaluate("document.querySelectorAll('#settingsBody details').forEach(d=>d.open=true)")
    page.wait_for_timeout(300)
    for id in ('setNeuroTradeFilter','setTelegramHourly','setHourlyStats','setCalcWorkers','setCalcWorkersBoost'):
        check(not page.locator('#'+id).is_visible(),id)
    for id in ('resetNeuroBtn','resetPrvBtn','resetSnrBtn','resetRiskAutotuneBtn'):
        page.evaluate("document.getElementById('hdrActions').style.display='block'")
        check(not page.locator('#'+id).is_visible(),id)
    check(any(x.startswith('/api/report?') for x in reads),'requested report loaded')
    check(not page.locator('.tab[data-tab="signals"]').is_visible(),'retired Volume hidden until explicitly enabled')
    visible_ids=page.evaluate("""()=>[...document.querySelectorAll('#settingsBody input,#settingsBody select')].filter(e=>e.closest('.settingRow,.riskField')?.getClientRects().length).map(e=>e.id)""")
    reader=defs['get_settings'].body[0].value
    read_keys={k.value for k in reader.keys if isinstance(k,ast.Constant)}
    write_keys={x.value for x in ast.walk(defs['apply_settings']) if isinstance(x,ast.Constant) and isinstance(x.value,str)}
    reverse={v:k for k,v in maps.items()}
    local={'setTheme','setGlassTheme','setAutoSs','setGateApiKey','setGateApiSecret','setZonesFineOnly','setZonesPbTg'}
    # Every visible input must have an explicit connection to persistent/readable state.
    for id in visible_ids:
        if id in local:continue
        check(id in reverse and reverse[id] in read_keys and (reverse[id] in write_keys or reverse[id].startswith('risk_pct_')),('binding',id))
    print('Visible settings inputs audited:',len(visible_ids))

    check(page.locator('#setZonesFineOnly').is_enabled() and not page.locator('#setZonesFineOnly').is_checked(),'fine confirmed')
    check(page.locator('#setZonesPbTg').is_checked(),'pb confirmed')
    check('zonesFineOnly(' not in html and 'zonesPbTg(' not in html,'no duplicated zone controls')
    for id,path,value in [('setZonesFineOnly','/api/zones/fine_only',True),('setZonesPbTg','/api/zones/pb_tg',False)]:
        page.locator('#'+id+' + .switchSlider').click();page.wait_for_timeout(200)
        check(posts[-1]==(path,{'on':value}),'only one targeted setting')
        check(page.locator('#'+id).is_checked()==value,'confirmed UI')
    for id in ('setZonesFineOnly','setZonesPbTg'):
        check(page.locator('#'+id).count()==1,'single canonical control')
    check(not errors,errors)
    b.close()
print('PASS',count,'checks')
