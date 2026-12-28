"""Browser checks against real UI and actual journal/API projection (offline fixture)."""
import ast,copy,json,math,os,re,sys,threading,time
from collections import deque
from pathlib import Path
from playwright.sync_api import sync_playwright
source=Path(sys.argv[1]).read_text();tree=ast.parse(source)
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
names=set("_NETWORK_ERROR_MARKERS _ERR_MODULES _ERR_PROCESS _ERR_CAUSES _ERR_MODE_LABELS _LVL_INFO _LVL_WARN _journal_known_outcome log_level error_to_russian _errors_with_ru log_error api_errors".split())
nodes=[]
for n in tree.body:
    if isinstance(n,ast.FunctionDef) and n.name in names:
        n=copy.deepcopy(n);n.decorator_list=[];nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):nodes.append(n)
g=dict(re=re,math=math,time=time,state_lock=threading.RLock(),STATE={"errors":deque(maxlen=30)},_BN_ERRORS=deque(maxlen=400),_network_note=lambda _:None,jsonify=lambda x:x)
exec(compile(ast.Module(nodes,[]),"<api fixture>","exec"),g)
now=time.time()
raw="cascade partial TEST: {'ok': True, 'note': 'Binance: частичный выход 12345, стоп на входе'} (at ~0.01234)"
old={"t":now-120,"msg":raw,"ru":"необычная ошибка","lvl":"error"}
g["STATE"]["errors"].append(old)
checks=0
def ck(cond,why):
    global checks
    assert cond,why;checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        g["STATE"]["errors"].clear();g["STATE"]["errors"].append(old)
        page=b.new_page(viewport={"width":320,"height":780},is_mobile=True,has_touch=True);errs=[];calls=[]
        page.on("pageerror",lambda e:errs.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0];calls.append((path,r.request.method));assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/errors":v=g["api_errors"]()
            elif path=="/api/boot":v={"version":"0.99.826","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.826","stats":{},"errors":g["api_errors"]()["errors"]}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        page.route("**/*",route);page.add_init_script(f"localStorage.setItem('vp_theme','{theme}')")
        page.goto("http://fixture.local/")
        page.wait_for_function("document.querySelector('#globalErrorsSum').textContent.includes('События')")
        sum_=page.locator("#globalErrorsSum");details=page.locator("#globalErrorsList")
        def text():return " ".join(sum_.inner_text().split())
        def ref():page.evaluate("refreshGlobalErrors()")
        ck("События 1" in text(),"old false alarm now event")
        ck(sum_.evaluate("e=>e.className")=="dim","not red")
        sum_.click()
        ck("частичный выход подтверждён" in details.inner_text(),"Russian event")
        ck(raw in details.inner_text(),"raw retained")
        ck("● ошибка" not in details.inner_text(),"no fake error")
        g["log_error"]("ema partial TEST: не подтверждено — {'ok': False, 'note': 'Binance: стоп в безубыток не подтверждён'}")
        ref();ck("Ошибки 1" in text(),"true failure visible")
        ck(sum_.evaluate("e=>e.className")=="loss","red")
        ck("● ошибка" in details.inner_text() and "● событие" in details.inner_text(),"distinct classification")
        g["log_error"]("binance 1m TESTUSDT: Read timed out")
        ref();ck("предупреждения 1" in text(),"network warning not masked")
        ck(not errs,errs);ck(all(m=="GET" for _,m in calls),"read only")
        page.close()
    b.close()
print("PASS",checks,"journal outcome UI checks")
