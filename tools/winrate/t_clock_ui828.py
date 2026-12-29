"""Actual light/dark browser UI with intercepted synthetic GETs."""
import ast,json,os,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
now=time.time()
clock=dict(t=now-60,msg="binance time sync: неподтверждённое время сервера или ответ дольше 5 с",ru="Binance: измерение времени отклонено",lvl="warn")
actual=dict(t=now-50,msg="dlm binance adopt: Binance -1021: Timestamp rejected",ru="Binance отклонила метку времени",lvl="error")
rec=dict(clock,resolution="clock",resolved_t=now)
guard=dict(status="warning",checked=1,missing=1,pending=0,unknown=0,untracked=0,t=now,stale=False)
checks=0
def ck(v,why):
    global checks
    assert v,why
    checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        data={"errors":[clock],"execution_guard":guard};errors=[];calls=[]
        pg=b.new_page(viewport={"width":320,"height":780},is_mobile=True,has_touch=True)
        pg.on("pageerror",lambda e:errors.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0];calls.append(r.request.method)
            assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/errors":v=data
            elif path=="/api/boot":v={"version":"0.99.828","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.828","stats":{},"errors":data["errors"]}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        pg.route("**/*",route);pg.add_init_script(f"localStorage.setItem('vp_theme','{theme}')")
        pg.goto("http://fixture.local/")
        sum_=pg.locator("#globalErrorsSum");detail=pg.locator("#globalErrorsList");stop=pg.locator("#executionGuardSum")
        pg.wait_for_function("document.querySelector('#globalErrorsSum').textContent.includes('Предупреждения 1')")
        cls=lambda el:el.evaluate("e=>e.className")
        ref=lambda:pg.evaluate("refreshGlobalErrors()")
        ck(cls(sum_)=="warnTxt","slow time probe yellow")
        sum_.click()
        ck(clock["msg"] in detail.inner_text(),"technical text retained")
        data["errors"]=[rec];ref()
        ck("Восстановлено 1" in sum_.text_content() and cls(sum_)=="dim","fresh accepted sample neutral")
        ck("успешное исполнение ордеров этим не подтверждено" in detail.inner_text(),"not an execution assertion")
        ck(cls(stop)=="loss","confirmed missing SL independent")
        data["errors"]=[rec,dict(actual,resolution="clock",resolved_t=now)];ref()
        ck(cls(sum_)=="loss" and "Ошибки 1" in sum_.text_content(),"signed rejection stays red")
        ck("восстановлено 1" in sum_.text_content(),"only public probe resolved")
        data["errors"]=[dict(clock,resolution="clock",resolved_t=now-100),dict(clock,resolution="positions",resolved_t=now)]
        ref();ck(cls(sum_)=="warnTxt" and "Предупреждения 2" in sum_.text_content(),"invalid resolution ignored")
        ck(not errors,errors);ck(all(x=="GET" for x in calls),"no writes")
        pg.close()
    b.close()
print("PASS",checks,"clock journal UI checks")
