"""Actual rendered HTML, no network or actual bot startup; strong-only signal stats stay visible."""
import ast,sys,os,json
from pathlib import Path
from playwright.sync_api import sync_playwright
tree=ast.parse(Path(sys.argv[1]).read_text())
html=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="INDEX_HTML" for t in n.targets)))
core={"zones":[],"posts":[],"params":{"buf":2.5,"tp":4},"deps":{"ok":False},"strong_only":True,"act":{"monitor_idle":True},"autotrade":False,
      "learned":{"res":{"n":5,"avg_r":-1}},"zm":{"on":True,"auto":True,"n":50,"avg":.606,"wr":44,"sum":30.29,"active":12,"confirmed_bn_entries":2,"other_outcomes":48,"last":[]}}
with sync_playwright() as pw:
 browser=pw.chromium.launch(executable_path=os.environ["VP_CHROMIUM_PATH"],headless=True,args=["--no-sandbox"])
 checks=0
 for theme in ("light","dark"):
  page=browser.new_page(viewport={"width":360,"height":800},is_mobile=True,has_touch=True,device_scale_factor=1)
  errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
  def route(r):
   path=r.request.url.split("fixture.local",1)[-1].split("?",1)[0]
   assert r.request.method=="GET",(path,r.request.method)
   if path=="/":return r.fulfill(content_type="text/html; charset=utf-8",body=html)
   v=core if path=="/api/zones/status" else {"errors":[]} if path=="/api/errors" else {"version":"0.99.821","stats":{},"errors":[]} if path=="/api/status" else {"boot":"mock","version":"0.99.821"} if path=="/api/boot" else {}
   return r.fulfill(content_type="application/json; charset=utf-8",body=json.dumps(v,ensure_ascii=False))
  page.route("**/*",route)
  page.add_init_script(f"localStorage.setItem('vp_theme','{theme}');localStorage.setItem('zSub','now');")
  page.goto("http://fixture.local/")
  page.locator('.tab[data-tab="zones"]').click()
  panel=page.locator("#zonesPanel")
  panel.get_by_text("🎯 Только сильные зоны",exact=True).wait_for(timeout=5000)
  pane=panel.locator('.zpane[data-zp="now"]');txt=pane.inner_text()
  for v in ("50","30.29R","44%","все отработки стратегии","Вход Binance подтверждён","48"):
   assert v in txt,(theme,v,txt);checks+=1
  assert "реальные сделки" not in txt and "Зоны — итог" not in txt;checks+=2
  assert panel.get_by_text("Распознавание скринов не установлено",exact=False).count()==0;checks+=1
  assert not errors,errors;checks+=1
  page.close()
 browser.close()
print("PASS",checks,"strong-only mobile UI/strategy result split checks")
