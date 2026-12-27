"""Real INDEX_HTML through the normal entry point; all responses are synthetic.
No bot import, credentials, remote I/O or trade calls.
VP_CHROMIUM_PATH=/path/to/chromium python tools/winrate/t_quiet_ui823.py vp_poc_screener.py
Optional BASELINE=1 for measuring the original version instead of asserting fixes.
Optional VP_UI_SCREENSHOTS=/directory for 320/390px light/dark header captures.
"""
import ast, json, os, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
baseline=os.environ.get("BASELINE")=="1"
capture=os.environ.get("VP_UI_SCREENSHOTS")
now=int(time.time())
errors=[dict(t=now,lvl=l,msg="fixture-"+l+str(i),ru="Синтетическая "+l+str(i))
        for l,n in (("error",1),("warn",9),("info",2)) for i in range(n)]
boot={"boot":"mock","version":"0.99.822","expect":{"kind":"bundle_cfl_htf","p10":32000,"p50":110000,"p90":514000,"dd":77,"last12":603000}}
trade={"symbol":"TEST_USDT","direction":"LONG","legs":[{"lim":100,"fill":100}],"status":"OPEN","entry":100,"sl":90,"tp":140,"time":now-3000,"real":None}
zones=[
 {"id":"fixture-open","post_id":"p-open","symbol":"TEST_USDT","side":"long","status":"in_trade","levels":[100],"touched":[now],"post_time":now-3000,"zm":True,"oc":True,"trade":trade},
 {"id":"fixture-watch","post_id":"p-watch","symbol":"EXAMPLE_USDT","side":"short","status":"watch","levels":[120],"touched":[None],"post_time":now-2000,"zm":True,"oc":True,
  "trade":{"symbol":"EXAMPLE_USDT","direction":"SHORT","legs":[{"lim":120,"fill":None}],"status":"PENDING","sl":130,"tp":80}},
]
core={"zones":zones,"posts":[],"params":{"buf":2.5,"tp":4},"deps":{"ok":True},"strong_only":False,
      "act":{"monitor_idle":False,"monitor_ok":now,"learn":{"running":True,"stage":"проверка fixture","total":4,"done":2}},
      "autotrade":False,"learned":{"risk":0.5,"res":{"n":5,"avg_r":-1,"wr":40,"per_week":4}},
      "zm":{"on":True,"auto":True,"n":50,"avg":.606,"wr":44,"sum":30.29,"active":2,"confirmed_bn_entries":2,"other_outcomes":48,"last":[]}}
health={"exchange_load":{"total_per_min":51,"cap_per_min":500,"modules":[],"avg_queue_sec":0},"bt":{"running":[],"next":[],"journal":[],"now":now},"stalled":[]}
checks=0
def ck(condition,msg):
    global checks
    assert condition,msg
    checks+=1

with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
    for theme in ("light","dark"):
        page=browser.new_page(viewport={"width":390,"height":844},device_scale_factor=1,is_mobile=True,has_touch=True)
        pe=[];page.on("pageerror",lambda e:pe.append(str(e)))
        def route(r):
            path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0]
            assert r.request.method=="GET",(path,r.request.method)
            if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
            if path=="/api/boot":v=boot
            elif path=="/api/status":v={"version":"0.99.822","errors":[],"stats":{}}
            elif path=="/api/errors":v={"errors":errors}
            elif path=="/api/health":v=health
            elif path=="/api/autotrade/status":v={"dry_run":False,"entry_modes":{"dlm":True},"entry_ready":{"dlm":True},"positions":[],"balances":{},"trades":[]}
            elif path=="/api/zones/status":v=core
            else:v={}
            r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
        page.route("**/*",route)
        page.add_init_script(f"localStorage.setItem('vp_theme','{theme}');localStorage.setItem('vp_glass','1');localStorage.setItem('zSub','now')")
        page.goto("http://fixture.local/")
        page.wait_for_function("document.querySelector('#hdrVer').textContent.includes('822')")
        page.wait_for_function("document.querySelector('#autotradeBanner').textContent.includes('Реальные ордера')")
        page.wait_for_function("document.querySelector('#healthPill').textContent.includes('API 51/500')")
        page.wait_for_function("document.querySelector('#globalErrorsSum').textContent.includes('Ошибки')")
        page.wait_for_function("document.querySelector('#hdrExpect').textContent.includes('77%')")
        for width in [320,390]:
            page.set_viewport_size({"width":width,"height":844})
            d=page.evaluate("""()=>{const h=document.querySelector('header'),h1=h.querySelector('h1'),exp=h.querySelector('#hdrExpect'),chip=h.querySelector('#globalErrorsSum');return {
                 height:h.offsetHeight,expectHeight:exp.offsetHeight,titleClip:h1.scrollWidth-h1.clientWidth,overflow:h.scrollWidth-h.clientWidth,
                 chipOverflow:chip.scrollWidth-chip.clientWidth,legend:chip.innerText}}""")
            print(("BEFORE" if baseline else "AFTER"),theme,width,d,flush=True)
            if capture:page.locator("header").screenshot(path=str(Path(capture)/f"{'before' if baseline else 'after'}-{theme}-{width}.png"))
            if not baseline:
                ck(d["titleClip"]<=1,(theme,width,"full title incl version"))
                ck(d["overflow"]<=1 and d["chipOverflow"]<=1,(theme,width,"horizontal clipping"))
                ck(d["expectHeight"]<=48,(theme,width,"compact legend"))
                ck("предупреждения 9" in d["legend"] and "события 2" in d["legend"] and "не ошибки" not in d["legend"],d)
                for sel in ("#hdrBtns","#settingsBtn","#screensaverBtn","#hdrActionsToggle","#autotradeBanner","#healthPill","#globalErrorsSum","#btPill"):
                    ck(page.locator(sel).is_visible(),(theme,width,sel))
        if not baseline:
            detail=page.locator("#hdrExpect details")
            ck(not detail.evaluate("e=>e.open"),"collapsed by default")
            ck("Бэктест, не прогноз" in detail.locator("summary").inner_text() and "новые модули не учтены" in detail.locator("summary").inner_text(),"scope disclaimer")
            page.evaluate("window.fixtureHistory=document.querySelector('#hdrExpect details')")
            detail.locator("summary").click()
            body=detail.locator(".hdrHistoryBody").inner_text()
            for word in ("$100","$32k","$110k","$514k","$603k","77%","P/R","SMC","EMA","Классика","HTF","не гарантирован"):
                ck(word in body,word)
            page.evaluate("Promise.all([refreshStatus(),refreshHealth(),refreshGlobalErrors()])")
            ck(page.evaluate("document.querySelector('#hdrExpect details')===window.fixtureHistory && window.fixtureHistory.open"),"open node retained across real polls")
            detail.locator("summary").click()
            page.locator("#globalErrorsSum").click()
            rows=page.locator("#globalErrorsList").inner_text()
            ck(all(w in rows for w in ["fixture-error0","fixture-warn8","fixture-info1"]),"full detailed log")
            page.locator("#globalErrorsSum").click()
        page.locator('.tab[data-tab="zones"]').click()
        page.locator(".fx-dot.trade:visible").wait_for()
        page.locator(".fx-dot.watch:visible").wait_for()
        page.locator(".fx-zpost.fx-intrade:visible").wait_for()
        panel=page.locator("#zonesPanel")
        if baseline:
            anim=page.locator(".fx-dot.trade:visible").first.evaluate("e=>getComputedStyle(e).animationName")
            value=page.evaluate("""()=>{let el=document.createElement('div');el.className='fx-new';el.innerHTML='<span data-count="123">123</span>';document.body.append(el);
              let calls=0,old=window.requestAnimationFrame;window.requestAnimationFrame=()=>++calls;
              fxCountUp(el);window.requestAnimationFrame=old;el.remove();return calls}""")
            print("BEFORE",theme,"trade dot",anim,"count frames scheduled",value)
        else:
            ck("в сделке только у бота" in panel.inner_text() or "в сделке" in panel.inner_text(),"open status text")
            ck("слежу" in panel.inner_text(),"watch status text")
            ck(panel.locator(".fx-zpost.fx-intrade").first.evaluate("e=>getComputedStyle(e).borderColor===getComputedStyle(e).getPropertyValue('--pos').trim() || (function(){const p=document.createElement('span');p.style.color='var(--pos)';e.append(p);let same=getComputedStyle(e).borderColor===getComputedStyle(p).color;p.remove();return same})()"),"static open border incl glass")
            for sel in [".fx-zpost.fx-intrade:visible",".fx-dot.trade:visible",".fx-dot.watch:visible",".fx-ladder > i.on:visible"]:
                ck(page.locator(sel).first.evaluate("e=>getComputedStyle(e).animationName==='none'"),sel)
            count=page.evaluate("""()=>{const el=document.createElement('div');el.className='fx-new';el.innerHTML='<span data-count="123" data-suf="%">123%</span>';document.body.append(el);
              let calls=0,old=window.requestAnimationFrame;window.requestAnimationFrame=()=>++calls;
              fxCountUp(el);window.requestAnimationFrame=old;let r=[calls,el.innerText,fxNew('fixture'),typeof _fxSeen];el.remove();return r}""")
            ck(count==[0,"123%","","undefined"],("no intermediate numbers or unbounded key set",count))
            # Both the warning and the actual ongoing learning control remain in
            # the DOM; reduced motion suppresses only rotation/transition.
            spin=panel.locator(".zspin:visible").first
            spin.wait_for()
            ck(spin.evaluate("e=>getComputedStyle(e).animationName==='zspin'"),"normal loading feedback")
            page.emulate_media(reduced_motion="reduce")
            ck(spin.is_visible() and spin.evaluate("e=>getComputedStyle(e).animationName==='none'"),"reduced motion loading label visible")
            ck("идёт пересчёт истории" in panel.inner_text(),"progress still conveyed")
            page.locator("#settingsBtn").click()
            ck(page.locator("#settingsModal").evaluate("e=>e.classList.contains('open')"),"settings opens")
            ck(page.locator("#settingsCloseBtn").is_visible(),"settings close visible")
            page.locator("#settingsCloseBtn").click()
            ck(not page.locator("#settingsModal").evaluate("e=>e.classList.contains('open')"),"settings closes")
            ck(not pe,pe)
        page.close()
    browser.close()
print("PASS",checks,"quiet UI checks" if not baseline else "baseline measurements")
