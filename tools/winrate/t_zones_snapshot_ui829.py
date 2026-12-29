"""Actual website with synthetic zone cards and read-only journal API."""
import ast,copy,json,os,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
now=time.time()
detail="Binance: не удалось проверить позиции и ордера: Binance 0: нет связи: Read timed out"
def zone(i,opened=False,real=False,stamp=False):
    tr={"status":"OPEN" if opened else "PENDING","zm":True,"legs":[{"lim":110,"fill":110 if opened else None}],"sl":120,
        "autotrade":{"status":"WAIT","detail":detail,"leverage":None},"real":None}
    if stamp:tr["autotrade"]["checked_at"]=now-10
    if real:
        tr["real"]={"legs":[{"filled":1,"done":False}],"lev":5,"done":False}
        tr["autotrade"]={"status":"OPENED","detail":"position confirmed","leverage":5}
    return {"id":f"z{i}","symbol":f"TEST{i}_USDT","side":"short","levels":[111],"post_time":now-100,
            "zm":True,"oc":True,"status":"in_trade" if opened else "watch","touched":[None],"trade":tr}
core={"zones":[zone(1),zone(2,True,stamp=True),zone(3,True,True)],
      "posts":[],"params":{"buf":2.5,"tp":4},"deps":{"ok":False},"strong_only":True,"act":{"monitor_idle":True},
      "autotrade":False,"learned":{"res":{"n":5,"avg_r":-1}},
      "zm":{"on":True,"auto":True,"n":50,"avg":.606,"wr":44,"sum":30.29,"active":3,"confirmed_bn_entries":2,"other_outcomes":48,"last":[]}}
checks=0
def ck(v,label):
    global checks
    assert v,label
    checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        d=copy.deepcopy(core);errors=[];calls=[]
        jr={"t":now-60,"msg":"strong zones Binance snapshot: Read timed out","ru":"Сбой чтения","lvl":"warn"}
        guard={"status":"warning","checked":1,"missing":1,"pending":0,"unknown":0,"untracked":0,"t":now,"stale":False}
        data={"errors":[jr],"execution_guard":guard}
        pg=b.new_page(viewport={"width":360,"height":800},is_mobile=True,has_touch=True)
        pg.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0];calls.append(r.request.method)
            assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/zones/status":v=d
            elif path=="/api/errors":v=data
            elif path=="/api/boot":v={"version":"0.99.829","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.829","stats":{},"errors":data["errors"]}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        pg.route("**/*",route);pg.add_init_script(f"localStorage.setItem('vp_theme','{theme}');localStorage.setItem('zSub','now')")
        pg.goto("http://fixture.local/")
        pg.locator('.tab[data-tab="zones"]').click()
        p=pg.locator("#zonesPanel .zpane[data-zp='now']")
        p.get_by_text("TEST1",exact=True).wait_for()
        one=p.locator(".fx-zpost").filter(has_text="TEST1");two=p.locator(".fx-zpost").filter(has_text="TEST2");three=p.locator(".fx-zpost").filter(has_text="TEST3")
        ck("таймаут сверки (прошлая сверка)" in one.inner_text(),"old note not current claim")
        ck("биржевой статус неизвестен" in two.inner_text(),"unknown")
        ck("биржевой вход не подтверждён" in two.inner_text(),"paper/actual distinction")
        ck("на бирже позиции нет" not in two.inner_text(),"no false absence")
        ck(two.locator("span[title]").filter(has_text="таймаут сверки").get_attribute("title")==detail,"raw retained")
        ck("Read timed out" not in one.inner_text(),"compact diagnostic")
        ck("в сделке на бирже" in three.inner_text(),"actual entry remains distinct")
        for z in d["zones"][:2]:z["trade"]["autotrade"]=None
        pg.evaluate("refreshZones()")
        pg.wait_for_function("!document.querySelector('#zonesPanel').textContent.includes('таймаут сверки')")
        ck("биржевой вход не подтверждён" in two.inner_text(),"virtual still honest")
        ck("в сделке на бирже" in three.inner_text(),"real still shown")
        data["errors"]=[dict(jr,resolution="zones",resolved_t=now)]
        pg.evaluate("refreshGlobalErrors()")
        journal=pg.locator("#globalErrorsSum")
        ck("Восстановлено 1" in journal.text_content(),"journal recovered")
        journal.click()
        ck("факт исполнения и защиту проверяем отдельно" in pg.locator("#globalErrorsList").inner_text(),"limited proof")
        ck(pg.locator("#executionGuardSum").evaluate("e=>e.className")=="loss","stop warning preserved")
        ck(not errors,errors);ck(all(m=="GET" for m in calls),"no writes")
        pg.close()
    b.close()
print("PASS",checks,"zone snapshot UI checks")
