"""Offline DLM state recovery, admission reports and CAS status. No real exchange operations."""
import ast,json,os,shutil,sys,tempfile,threading,time
from pathlib import Path
from types import SimpleNamespace as NS
from contextlib import nullcontext
from unittest.mock import patch
source=Path(sys.argv[1]);tree=ast.parse(source.read_text())
nodes={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
checks=0
def ck(x,label):
    global checks
    assert x,label
    checks+=1
def load(g,*names):
    selected=[nodes[n] for n in names]
    for n in selected:n.decorator_list=[]
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(source),"exec"),g)
def bomb(*a,**kw):raise AssertionError("unexpected external or real operation")
def noop(*a,**kw):pass
with tempfile.TemporaryDirectory() as d,patch("socket.socket",side_effect=AssertionError("network forbidden")):
    path=Path(d)/"dlm.json";bak=Path(str(path)+".bak")
    notes=[];g=dict(os=os,json=json,shutil=shutil,threading=threading,time=time,_STATE_IO={"locks":{},"guard":threading.Lock()},
                    _DLM={"orders":[],"trades":[],"scan":None,"loaded":False},_dlm_lock=threading.RLock(),DLM_STATE_FILE=str(path),
                    DLM_BOOST=False,_boost_blocked=lambda:False,_state_note=notes.append,log_error=noop,heartbeat=noop,
                    _BNO={},ZONES={},bnf_req=bomb,bnf_positions=bomb,_dlm_arm=bomb,dlm_model=bomb,
                    DLM_ENABLED=True,AUTOTRADE_ENABLED_DLM=True,DLM_POLL_SEC=10)
    load(g,"_state_lock","state_write","_state_read_strict","_dlm_state_valid","dlm_load","dlm_save","_bno_dlm_reserved",
         "dlm_real_tick","dlm_bn_adopt","dlm_catch_up","dlm_loop","api_dlm_adopt")
    ck(g["dlm_load"]() is True and g["_DLM"]["loaded"],"true first installation")
    rows={"orders":[{"id":"a","symbol":"A_USDT","status":"OPEN","real":None},
                    {"id":"b","symbol":"B_USDT","status":"OPEN","real":{"id":"on-exchange","ex":"binance","bsym":"BUSDT"}}],
          "trades":[{"id":"c","symbol":"C_USDT","status":"OPEN","real":False}],"boost":{"off":{"t":1}}}
    path.write_text(json.dumps(rows))
    ck(g["dlm_load"]() is True and g["_DLM"]["loaded"],"healthy historical file")
    o=g["_DLM"]["orders"]
    ck(o[0]["cu"] and o[0]["history_guard"] and not o[1].get("cu"),"existing historical replay preserved")
    ck(g["_DLM"]["trades"][0]["real"] is False,"legacy false real accepted")
    ck(g["_bno_dlm_reserved"]("BUSDT","B_USDT") and not g["_bno_dlm_reserved"]("ZUSDT","Z_USDT"),"healthy reservations unchanged")
    # Syntactically valid but structurally invalid primary must not overwrite
    # valid backup. Keep the damaged bytes aside and restore healthy records.
    damaged='{"orders":{},"trades":[]}'
    path.write_text(damaged);bak.write_text(json.dumps(rows))
    ck(g["dlm_load"]() is True and g["_DLM"]["orders"][0]["id"]=="a","semantic backup recovery")
    ck(not path.exists() and any(f.read_text()==damaged for f in path.parent.glob("dlm.json.bad-*")),"corrupt file preserved")
    ck(g["dlm_save"]() is True and json.loads(bak.read_text())==rows,"good backup intact after save")
    # Two corrupted inputs must not silently initiate a new account.
    path.write_text(damaged);bak.write_text("{broken")
    notes.clear();g["_DLM"]={"orders":[],"trades":[],"scan":None,"loaded":False}
    ck(g["dlm_load"]() is False and not g["_DLM"]["loaded"] and g["_DLM"]["load_error"],"fail closed")
    ck(g["dlm_save"]() is False and path.read_text()==damaged and bak.read_text()=="{broken","both damaged copies retained")
    ck(g["dlm_load"]() is False and len(notes)==1,"one alert, repeated load no spam")
    ck(g["_bno_dlm_reserved"]("ZUSDT","Z_USDT"),"new Binance entries fail closed on unknown DLM owner")
    g["AUTOTRADE_DRY_RUN"]=False
    ck(g["dlm_real_tick"]() is None and g["dlm_bn_adopt"]()==[] and g["dlm_catch_up"]() is None,"no live operations/catchup")
    g["jsonify"]=lambda x:x
    ck(g["api_dlm_adopt"]()["ok"] is False and "недоступны" in g["api_dlm_adopt"]()["err"],"manual takeover honest block")
    class Stop(BaseException):pass
    count=[0]
    def sleep(n):
        count[0]+=1
        if count[0]>1:raise Stop()
    g["time"]=NS(sleep=sleep,time=time.time)
    try:g["dlm_loop"]()
    except Stop:ck(count[0]==2,"failed load heartbeat, no activation")
    else:raise AssertionError("loop not stopped")
    g["time"]=time;path.write_text(json.dumps(rows));ck(g["dlm_load"]() is True and not g["_DLM"].get("load_error"),"user restores valid file")
    ck(not g["_bno_dlm_reserved"]("ZUSDT","Z_USDT"),"healthy admission resumes")
    # Readiness based on actual local prerequisites, not exchange positions.
    sg=dict(_hdg_lock=nullcontext(),_HDG={"cfg":{"on":False}},MODULE_CREDENTIALS={},MODULE_ACCOUNT_MODES=("neuro","snr","prv","zones","emw"),
       BINANCE_API_KEY="dummy",BINANCE_API_SECRET="dummy",GATE_API_KEY="dummy",GATE_API_SECRET="dummy",
       AUTOTRADE_DRY_RUN=False,BINANCE_MIGRATED_LIVE=True,BN_MIGRATED_MODES=("neuro","cas","rbx"),
       DLM_BINANCE=True,bn_routed=lambda m:m in ("neuro","cas","rbx"),_zones_ready=True,
       ZONES={"zones":[dict(status="watch"),dict(status="in_trade",own=True),dict(status="watch",zm=True,oc=True)]},
       _DLM={"loaded":True},_BNO={"loaded":True},_BNO_TRADE_STORES={"neuro":("_NX",),"rbx":("_RBX",)},_NX={"loaded":True},_RBX={"loaded":True},
       state_lock=nullcontext(),STATE={"autotrade_log":[]},jsonify=lambda x:x,APP_VERSION="fixture",
       _PROC_START=time.time()-100,time=time,_zones_lock=nullcontext(),_zones_outbox_lock=nullcontext(),
       _zones_outbox=[{"target":"now"},{"target":"old"}],_outbox_dest=lambda *a:"now",TELEGRAM_BOT_TOKEN="dummy",TELEGRAM_CHAT_ID="now",
       trade_guard_status=lambda:{"status":"warning","missing":2,"checked":4,"untracked":1},
       restart_history_status_text=lambda:"Причина: обновление",ZONES_OWN_SCAN=False)
    for m in ("NEURO","SNR","PRV","EMW","CAS","RBX","SMC","HTF","CFL","DLM","ZM"):
        sg[m+"_ENABLED"]=m in ("NEURO","RBX","DLM")
    for m in ("NEURO","SNR","PRV","ZONES","ZONES_APPROACH","ZONES_OWN","EMW","CAS","RBX","SMC","HTF","CFL","DLM","ZONES_ZM"):
        sg["AUTOTRADE_ENABLED_"+m]=m in ("NEURO","DLM","ZONES_ZM","ZONES_OWN","RBX")
    load(sg,"_entry_mode_status","api_autotrade_status","bot_status_text")
    cfg,ready,reasons=sg["_entry_mode_status"](details=True)
    ck(cfg["zones_zm"] and ready["zones_zm"] and not cfg["zones"] and not cfg["zones_own"],"strong independent, own parent required")
    ck(ready["neuro"] and ready["dlm"] and ready["rbx"],"healthy Binance readiness")
    sg["BINANCE_MIGRATED_LIVE"]=False;r=sg["api_autotrade_status"]()
    ck(r["entry_modes"]["zones_zm"] and not r["entry_ready"]["zones_zm"] and "запрещены" in r["entry_blocked"]["zones_zm"],"migration flag distinctly blocked")
    ck(r["entry_ready"]["dlm"],"DLM not migration-gated")
    sg["BINANCE_MIGRATED_LIVE"]=True;sg["AUTOTRADE_ENABLED_ZONES"]=True
    cfg,ready,reasons=sg["_entry_mode_status"](details=True)
    ck(cfg["zones_own"] and ready["zones_own"],"own pending zone entry independent scan")
    sg["_RBX"]["loaded"]=False
    ck(not sg["api_autotrade_status"]()["entry_ready"]["rbx"],"unloaded breakout reported blocked")
    sg["_DLM"].update(loaded=False,load_error="damaged")
    cfg,ready,reasons=sg["_entry_mode_status"](details=True)
    ck(not ready["zones_zm"] and not ready["neuro"] and not ready["dlm"] and ready["zones"],"unknown DLM blocks only Binance path")
    msg=sg["bot_status_text"]()
    ck("Сильные зоны (состояние лимиток недоступно)" in msg and "Свои зоны" in msg and "не число позиций биржи" in msg,"Telegram block and local counts")
    ck("подтверждено без полного стопа 2" in msg and "/orders" in msg and "Причина: обновление" in msg,"cached guard and restart")
    ck("в очереди на отправку: 1" in msg and "удержано сообщений" in msg,"outbox preserved")
    sg["trade_guard_status"]=lambda:{"status":"unknown","missing":88};msg=sg["bot_status_text"]()
    ck("актуальное состояние неизвестно" in msg and "88" not in msg,"prior stale guard not shown as verified")
    sg["AUTOTRADE_DRY_RUN"]=True;r=sg["api_autotrade_status"]();msg=sg["bot_status_text"]()
    ck(not any(r["entry_ready"].values()) and "Dry-run" in msg and "Новые входы локально разрешены" not in msg,"dry-run no real")
    # Cascade unknown R is excluded and visible in the API.
    cg=dict(_CAS={"model":{},"scan":None,"trades":[dict(hour=1,status="CLOSED",r=2.,real=False,rv=4,symbol="A",side=1),
                  dict(hour=2,status="CLOSED",r=None,real=True,result="LEVEL_EXIT",r_basis="actual_entry_strategy_exit",symbol="B",side=1)]},
            _cas_lock=nullcontext(),time=time,CAS_ENABLED=True,AUTOTRADE_ENABLED_CAS=True,TELEGRAM_ALERTS_CAS=False,
            CAS_RISK_DEFAULT=.5,MODULE_RISK_PCT={},bn_routed=lambda *a:True,CAS_MODEL_VER=4,live_vs_bt=lambda m,x:x)
    load(cg,"cas_stats","_model_closed_unverified")
    out=cg["cas_stats"]()
    ck(out["n"]==1 and out["sum"]==2. and out["closed_unverified"]==1 and out["closed_unverified_last"][0]["symbol"]=="B","CAS unknown R visible, not 0R")
print("PASS",checks,"DLM recovery and truthful status tests")
