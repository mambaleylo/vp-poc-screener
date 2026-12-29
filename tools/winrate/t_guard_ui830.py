"""Actual guard UI, mobile light/dark, read-only synthetic API."""
import ast,json,os,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
now=time.time()
g=dict(status="ok",checked=1,missing=0,pending=0,unknown=0,untracked=1,untracked_changed=1,t=now,stale=False)
checks=0
def ck(v,why):
    global checks
    assert v,why;checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        data={"errors":[],"execution_guard":g};errors=[];calls=[]
        pg=b.new_page(viewport={"width":320,"height":780},is_mobile=True,has_touch=True)
        pg.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0];calls.append(r.request.method)
            assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/errors":v=data
            elif path=="/api/watch":v={"enabled":True,"mods":{},"execution_guard":data["execution_guard"]}
            elif path=="/api/boot":v={"version":"0.99.830","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.830","stats":{},"errors":[]}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        pg.route("**/*",route);pg.add_init_script(f"localStorage.setItem('vp_theme','{theme}')")
        pg.goto("http://fixture.local/")
        chip=pg.locator("#executionGuardSum");detail=pg.locator("#executionGuardDetails")
        pg.wait_for_function("document.querySelector('#executionGuardSum').textContent.includes('вне учёта 1')")
        cls=lambda:chip.evaluate("e=>e.className")
        ref=lambda:pg.evaluate("refreshGlobalErrors()")
        ck("проверено 1" in chip.text_content() and cls()=="dim","known coverage separate")
        chip.click()
        ck("Вне учёта бота: 1" in detail.text_content(),"outside scope")
        ck("между чтениями: 1" in detail.text_content() and "защита не оценивалась" in detail.text_content(),"transient not assessed")
        pg.evaluate("loadWatch()")
        ck("из них изменились между чтениями 1" in pg.locator("#watchStatus").text_content(),"watch settings matches header")
        data["execution_guard"]=dict(g,checked=0);ref()
        ck("нет сопоставленных" in chip.text_content() and "вне учёта 1" in chip.text_content(),"does not suggest empty account")
        data["execution_guard"]=dict(g,status="warning",missing=1);ref()
        ck(cls()=="loss" and "вне учёта 1" in chip.text_content(),"known missing stop red, other scope visible")
        data["execution_guard"]=dict(g,status="checking",pending=1);ref()
        ck(cls()=="warnTxt" and "вне учёта 1" in chip.text_content(),"checking scope")
        data["execution_guard"]=dict(g,status="unknown",checked=0,untracked=0,untracked_changed=0);ref()
        ck(cls()=="warnTxt" and "проверка неполная" in chip.text_content(),"incomplete not green")
        ck("количество и защита позиций неизвестны" in detail.text_content(),"does not invent zero account")
        data["execution_guard"]=dict(g,stale=True);ref()
        ck("нет актуальной" in chip.text_content() and "вне учёта" not in chip.text_content(),"stale not current")
        data["execution_guard"]=dict(g,status="disabled",stale=True);ref()
        ck("выкл" in chip.text_content() and cls()=="dim","disabled")
        data["execution_guard"]=dict(g,untracked_changed=0);ref()
        ck("между чтениями" not in detail.text_content(),"stable untracked distinct")
        ck(not errors,errors);ck(all(m=="GET" for m in calls),"no writes")
        pg.close()
    b.close()
print("PASS",checks,"guard completeness UI checks")
