"""Chromium against actual HTML and synthetic intercepted GETs only."""
import ast, json, os, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
now=int(time.time());t=now-9000
p={"t":t,"msg":"dlm binance positions: Connection reset","ru":"Чтение позиций","lvl":"warn"}
c={"t":t+60,"msg":"binance 1m TESTUSDT: Read timed out","ru":"Свечи Binance","lvl":"warn"}
order={"t":t+120,"msg":"order unknown acknowledgement","ru":"Состояние ордера неизвестно","lvl":"warn"}
critical={"t":t+180,"msg":"missing SL: Connection reset","ru":"СРОЧНО ПРОВЕРЬ СТОП","lvl":"error"}
def rec(e,kind):return dict(e,resolved_t=now-20,resolution=kind)
checks=0
def ck(x,why):
    global checks
    assert x,why;checks+=1
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        rows=[p,c];errs=[];calls=[]
        page=b.new_page(viewport={"width":320,"height":780},device_scale_factor=1,is_mobile=True,has_touch=True)
        page.on("pageerror",lambda e:errs.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0]
            calls.append((path,r.request.method));assert r.request.method=="GET"
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/errors":v={"errors":rows}
            elif path=="/api/boot":v={"version":"0.99.824","boot":"fixture"}
            elif path=="/api/status":v={"version":"0.99.824","stats":{},"errors":rows}
            elif path=="/api/health":v={"exchange_load":{"total_per_min":3,"cap_per_min":500,"modules":[]},"stalled":[]}
            elif path=="/api/autotrade/status":v={"dry_run":False,"positions":[],"balances":{},"trades":[],"enabled":{}}
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        page.route("**/*",route)
        page.add_init_script(f"localStorage.setItem('vp_theme','{theme}');localStorage.setItem('vp_glass','1')")
        page.goto("http://fixture.local/")
        sum_=page.locator("#globalErrorsSum");box=page.locator("#globalErrorsBox");detail=page.locator("#globalErrorsList")
        page.wait_for_function("document.querySelector('#globalErrorsSum').textContent.includes('Предупреждения')")
        def txt():return " ".join(sum_.inner_text().split())
        def refresh():
            page.evaluate("refreshGlobalErrors()")
        ck("Предупреждения 2" in txt() and sum_.evaluate("e=>e.className")=="warnTxt","unresolved old warnings remain")
        sum_.click()
        ck(box.evaluate("e=>e.open"),"opened")
        rows=[rec(p,"positions"),c];refresh()
        ck("Предупреждения 1" in txt() and "восстановлено 1" in txt(),"split")
        ck(box.evaluate("e=>e.open"),"details stay open")
        ck("Повторное чтение позиций прошло успешно" in detail.inner_text() and "защиты проверяется отдельно" in detail.inner_text(),"position disclaimer")
        ck("dlm binance positions: Connection reset" in detail.inner_text(),"raw diagnostic retained")
        rows=[rec(p,"positions"),rec(c,"candles")];refresh()
        ck("Восстановлено 2" in txt() and sum_.evaluate("e=>e.className")=="dim","only recovered grey")
        ck("пропущенный сигнал этим не подтверждён" in detail.inner_text(),"no missing candle claim")
        ck(detail.inner_text().count("✓ восстановлено")==2,"rows")
        rows += [order,dict(critical,resolution="positions",resolved_t=now)]
        refresh();ck("Ошибки 1" in txt() and "предупреждения 1" in txt() and "восстановлено 2" in txt(),"critical stays red")
        ck(sum_.evaluate("e=>e.className")=="loss","severity")
        ck("СРОЧНО ПРОВЕРЬ СТОП" in detail.inner_text(),"critical not masked")
        rows=[dict(p,resolved_t=t-1,resolution="positions"),dict(c,resolved_t=str(now),resolution="candles"),dict(order,resolved_t=now,resolution="positions")]
        refresh();ck("Предупреждения 3" in txt(),"invalid or unrelated recovery data not trusted")
        rows=[];refresh();ck(not box.is_visible(),"empty")
        ck(not errs,errs)
        ck(all(m=="GET" for _,m in calls),"no writes")
        page.close()
    b.close()
print("PASS",checks,"network journal UI checks")
