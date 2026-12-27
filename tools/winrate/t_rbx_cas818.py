"""Actual scanner/watch and CAS adoption response regressions. All exchange operations mocked."""
import ast, pathlib, sys, threading, types
src=pathlib.Path(sys.argv[1]).read_text()
nodes={n.name:n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef)}
checks=0; failures=[]
def ck(label, cond):
    global checks
    checks+=1
    if not cond: failures.append(label); print("FAIL",label)
def load(names,g):
    exec(compile(ast.Module([nodes[n] for n in names],type_ignores=[]),"<actual>","exec"),g)
def bomb(*a,**k):raise AssertionError("unexpected API/network operation")
BASE=1900800000//86400*86400
SYM="A_USDT"
def rbx_fixture(initial, *, lim=.3,venue="binance"):
    clock=[BASE+60]; quote=[initial]; calls=[]; saves=[]
    cfg={"hrs":24,"cap":6,"hold":20,"n":20,"k":4,"name":"1д"}
    g={"_RBX":{"trades":[],"scan":None,"watch":[],"loaded":True},"_rbx_lock":threading.RLock(),
       "_rbx_prices":lambda v:({SYM:quote[0]} if quote[0] is not None else {}),
       "bn_routed":lambda *a:venue=="binance","trade_exchange":lambda *a:venue,
       "time":types.SimpleNamespace(time=lambda:clock[0]),"RBX_CHARTS":{"1d":cfg},
       "RBX_COINS":[SYM],"RBX_TOP":10,"_own_top_syms":bomb,"heartbeat":lambda *a:None,
       "rbx_bars":lambda *a,**k:[{"time":BASE-86400}],"rbx_state":lambda *a:(1,{"rg":1.0,"brk":1.0,"close":100.,"atr":2.,"hh":99.,"ll":90.}),
       "RBX_MIN_BRK":0.1,"RBX_LS_MAX":0,"binance_ls_d24":bomb,"RBX_STOP_ATR":2.0,"RBX_PART":False,
       "RBX_PART_R":1.,"RBX_PART_F":.25,"RBX_FAIL_K":1,"RBX_LIM_ATR":lim,"RBX_LIM_WAIT":3,
       "RBX_RULE_VER":1,"AUTOTRADE_ENABLED_RBX":True,"TELEGRAM_ALERTS_RBX":False,"send_telegram":bomb,
       "bno_trade_pending":lambda *a:False,"MODULE_RISK_PCT":{},"RBX_RISK_DEFAULT":.5,
       "execute_autotrade":lambda *a,**k:calls.append((a,k)) or {"status":"OPENED","ex":venue,"entry":99.0,"entry_real_t":int(clock[0]),"entry_order_id":"o"},
       "rbx_save":lambda:saves.append(True) or True,"log_error":lambda *a:None,
       "binance_recent":bomb,"limit_touched":lambda *a:"gate"}
    load(["_rbx_venue","_scan_work","_scan_merge","rbx_scan_once","rbx_open","rbx_watch_tick","_rbx_execute"],g)
    return g,quote,clock,calls,saves
# Real scanner lacks the initial Binance quote. A later touch must NEVER
# convert the fallback previous candle close into a real entry level.
g,quote,clock,calls,saves=rbx_fixture(None)
g["rbx_scan_once"]("1d")
t=g["_RBX"]["trades"][0]
ck("RBX missing quote still keeps virtual signal",t["status"]=="PENDING" and t["real"] is False and g["_RBX"]["scan"]["1d"]["opened"]==1)
ck("RBX missing quote explicitly unarmed",t.get("rt") and (t.get("autotrade") or {}).get("status")=="SKIPPED")
quote[0]=99.;clock[0]+=10
g["rbx_watch_tick"]()
ck("RBX later touch cannot turn missing quote into real entry",not calls and t["real"] is False)
# A valid initial quote has exactly the old limit/risk and the touch executes.
g,quote,clock,calls,saves=rbx_fixture(101.)
g["rbx_scan_once"]("1d")
t=g["_RBX"]["trades"][0]
ck("RBX healthy limit armed",not t.get("rt") and t["lv"]==101.-.3*2. and not calls)
quote[0]=100.;clock[0]+=10;g["rbx_watch_tick"]()
ck("RBX healthy touch remains authorized market path",len(calls)==1 and t["real"] and calls[0][0][:4]==("rbx",SYM,"LONG",100.))
ck("RBX order risk formulas unchanged",calls[0][0][4:]==(96.,260.))
# Duplicate after a state reload / same-bar reconsideration is not a new open.
t["status"]="CLOSED";g["_RBX"]["scan"]=None
g["rbx_scan_once"]("1d")
ck("RBX duplicate record is rejected",len(g["_RBX"]["trades"])==1)
ck("RBX duplicate not counted as new open",g["_RBX"]["scan"]["1d"]["opened"]==0)
# Market-entry branch and legacy Gate branch unchanged.
g,quote,clock,calls,saves=rbx_fixture(101.,lim=0.)
g["rbx_scan_once"]("1d")
ck("RBX healthy market entry unchanged",len(calls)==1 and g["_RBX"]["trades"][0]["real"])
g,quote,clock,calls,saves=rbx_fixture(None,venue="gate")
g["rbx_scan_once"]("1d")
ck("RBX legacy Gate behavior untouched",not g["_RBX"]["trades"][0].get("rt"))
# Actual BNO adoption races with delayed response application in cas_open.
def cas_fixture(reply,*,adopt=False,partial=False):
    saves=[];calls=[];outbox=[]
    g={"_CAS":{"trades":[],"loaded":True},"_cas_lock":threading.RLock(),
       "_BNO":{"loaded":True,"pos":{}},"_bno_lock":threading.RLock(),
       "_BNO_TRADE_STORES":{"cas":("_CAS","_cas_lock","cas_save")},
       "cas_save":lambda:saves.append(True) or True,"bno_save":lambda:True,"bn_routed":lambda *a:True,
       "MODULE_RISK_PCT":{},"CAS_RISK_DEFAULT":.5,"CAS_MODEL_VER":2,"AUTOTRADE_ENABLED_CAS":True,
       "TELEGRAM_ALERTS_CAS":True,"send_telegram":lambda text,**kw:outbox.append(text),
       "log_error":lambda *a:None}
    def execute(*a,**kw):
        calls.append((a,kw))
        if adopt:
            rec={"mode":"cas","trade_id":kw["extra"]["trade_id"],"side":1,"entry":101.6,"entry_px_verified":True,
                 "entry_time_verified":True,"entry_t":BASE+30,"scl":1.0,"entry_id":"linked",
                 "sl_state":"ACTIVE","tp_state":"ACTIVE","entry_link_pending":True,"lost_ack":True}
            if partial:rec["pending"]="same-cid"
            g["_BNO"]["pos"][SYM]=rec
            assert g["_bno_adopt"](SYM,rec)
        return {"status":reply,"ex":"binance","detail":"delayed answer"}
    g["execute_autotrade"]=execute
    load(["cas_open","_bno_adopt","_bno_match_trade","bno_trade_pending","_strategy_entry_ready"],g)
    m={"rule":{"take_r":3.,"hold_bars":48,"part_r":1.,"part_f":.3}}
    c={"side":1,"symbol":SYM,"stop":95.,"px":100.,"score":1.0}
    return g,m,c,saves,calls,outbox
for reply,partial in (("PENDING",False),("SKIPPED",False),("PENDING",True),("OPENED",True)):
    g,m,c,s,calls,out=cas_fixture(reply,adopt=True,partial=partial)
    ck("CAS signal created "+reply+str(partial),g["cas_open"](m,c,BASE,101.) and len(calls)==1)
    t=g["_CAS"]["trades"][0]
    ck("CAS exact adoption cannot downgrade "+reply+str(partial),t["real"] is True and t["ex"]=="binance" and t["entry_order_id"]=="linked" and t["entry_real"]==101.6)
    ck("CAS adopted protection status retained "+reply+str(partial),t["autotrade"]["status"]=="OPENED" and "client ID" in t["autotrade"]["detail"])
    ck("CAS remaining partial intent preserved "+reply+str(partial),bool(t.get("entry_pending"))==partial)
    ck("CAS settlement wait follows pending ownership "+reply+str(partial),g["_strategy_entry_ready"]("cas",t,g["cas_save"]) is (not partial))
    ck("CAS Telegram says confirmed actual position "+reply+str(partial),"сделка на Binance" in out[-1])
for reply in ("SKIPPED","DRY_RUN","PENDING","OPENED","OPENED_TP_SL_FAILED"):
    g,m,c,s,calls,out=cas_fixture(reply)
    g["cas_open"](m,c,BASE,101.)
    t=g["_CAS"]["trades"][0]
    ck("CAS normal response unchanged "+reply,t["real"]==(reply in ("OPENED","OPENED_TP_SL_FAILED")) and t["autotrade"]["status"]==reply and bool(t.get("entry_pending"))==(reply=="PENDING"))
# Normal no-quote virtual path still present and does not execute.
g,m,c,s,calls,out=cas_fixture("OPENED")
g["cas_open"](m,c,BASE,None)
ck("CAS virtual signal unchanged",not calls and not g["_CAS"]["trades"][0]["real"])
print("PASS",checks-len(failures),"/",checks,"checks")
sys.exit(bool(failures))
