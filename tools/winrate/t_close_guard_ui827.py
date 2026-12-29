"""Actual HTML, offline intercepted API. Stop guard survives ring rollover/clear."""
import ast,json,os,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
now=time.time();warn=dict(status="warning",checked=1,missing=1,pending=0,unknown=0,untracked=1,t=now,stale=False)
error=dict(t=now,msg="synthetic failure",ru="Не подтверждён стоп",lvl="error")
info=dict(t=now,msg="synthetic event",ru="Штатная сверка; закрытие пока не подтверждено",lvl="info")
checks=0
def ck(cond,why):
    global checks
    assert cond,why;checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        data={"errors":[error],"execution_guard":warn};errs=[];calls=[]
        pg=b.new_page(viewport={"width":320,"height":780},is_mobile=True,has_touch=True)
        pg.on("pageerror",lambda e:errs.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0];calls.append((path,r.request.method));assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/errors":v=data
            elif path=="/api/boot":v={"version":"0.99.827","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.827","stats":{},"errors":data["errors"]}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        pg.route("**/*",route);pg.add_init_script(f"localStorage.setItem('vp_theme','{theme}')")
        pg.goto("http://fixture.local/")
        good=pg.locator("#executionGuardSum");journal=pg.locator("#globalErrorsSum")
        pg.wait_for_function("document.querySelector('#executionGuardSum').textContent.includes('нет полного SL')")
        cls=lambda el:el.evaluate("e=>e.className")
        ref=lambda:pg.evaluate("refreshGlobalErrors()")
        ck(cls(good)=="loss","red confirmed missing");ck("Журнал" in journal.inner_text(),"history labelled")
        data["errors"]=[info]*30;ref()
        pg.wait_for_function("document.querySelector('#globalErrorsSum').textContent.includes('События 30')");ck(cls(journal)=="dim" and "События 30" in journal.text_content(),"history rollover")
        ck(cls(good)=="loss","guard not erased by neutral events")
        data["errors"]=[];ref();ck(not pg.locator("#globalErrorsBox").is_visible(),"clear journal")
        ck(cls(good)=="loss","guard remains")
        good.click();ck("Вне учёта бота: 1" in pg.locator("#executionGuardDetails").inner_text(),"scope visible")
        data["execution_guard"]=dict(warn,status="unknown",stale=True);ref()
        ck(cls(good)=="warnTxt" and "нет актуальной" in good.inner_text(),"stale cannot claim red or healthy")
        ck("неизвестно" in pg.locator("#executionGuardDetails").inner_text(),"stale scope")
        data["execution_guard"]=dict(warn,status="ok",missing=0,checked=0,untracked=2);ref()
        ck(cls(good)=="dim" and "вне учёта 2" in good.inner_text(),"untracked not verified")
        data["execution_guard"]=dict(warn,status="checking",missing=0,pending=1);ref()
        ck(cls(good)=="warnTxt" and "перепроверка 1" in good.inner_text(),"checking")
        data["execution_guard"]={"status":"disabled","stale":True};ref()
        ck(cls(good)=="dim" and "выкл" in good.inner_text(),"disabled")
        data.pop("execution_guard");ref();ck(cls(good)=="warnTxt","missing payload")
        ck(not errs,errs);ck(all(m=="GET" for _,m in calls),"no writes")
        pg.close()
    b.close()
print("PASS",checks,"guard UI checks")
