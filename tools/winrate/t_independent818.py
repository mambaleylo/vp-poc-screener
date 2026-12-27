"""Offline AST-extracted production entry-point regressions. No API/network/order side effects."""
import ast, copy, pathlib, sys, threading, types
src=pathlib.Path(sys.argv[1]).read_text()
tree=ast.parse(src)
nodes={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
checks=0
failures=[]
def ck(label, cond):
    global checks
    checks+=1
    if not cond:
        failures.append(label)
        print("FAIL",label)
def load(names,g):
    exec(compile(ast.Module([nodes[n] for n in names],type_ignores=[]),"<actual source>","exec"),g)
def bomb(*a,**k):
    raise AssertionError("unexpected exchange/network operation")
BASE=1900800000
H=3600
R=14400
def candles(times, lows=None, highs=None):
    lows=lows or [99.0]*len(times)
    highs=highs or [101.0]*len(times)
    return [list(times),[100.0]*len(times),highs,lows,[100.0]*len(times),[10.0]*len(times)]
def trade(mode, *, entry=100., real=False, pending=False):
    t={"id":"T","symbol":"TEST_USDT","bsym":"TESTUSDT","direction":"LONG","t_in":BASE,"scl":1.0,"side":1,
       "hold":3,"until":BASE+3*(H if mode=="cfl" else R),"status":"OPEN","real":real,
       "entry":entry,"sl":95. if entry else None,"tp":110. if entry else None,"r":None,"rv":17,
       "fam":"f","datr":1.0,"N":20,"atr_bn":3.0,"score":1.0}
    if pending:t["entry_pending"]=True;t["ex"]="binance"
    if real:t["ex"]="binance"
    return t

# Exact RBS scanner: a raw HTTP timeout is equivalent to common-reference
# outage, and must not reset already checked coins or the five-attempt budget.
def rbs_scan_fixture(previous, ref):
    snapshots=[]; scored=[]; clock=[BASE+600]
    g={"_RBS":{"scan":copy.deepcopy(previous),"last_bar":None,"trades":[]},"_rbs_lock":threading.RLock(),
       "RBS_W4":999,"rbs_model":lambda:{"coins":["AAAUSDT","BBBUSDT"],"rule":{"thr":.8}},
       "rbs_save":lambda:snapshots.append(copy.deepcopy(g["_RBS"]["scan"])) or True,
       "time":types.SimpleNamespace(time=lambda:clock[0],sleep=lambda _:None),"cfl_klines":ref,
       "rbs_ind":lambda *args:{"e200":[],"atr":[]},"heartbeat":lambda *a:None,
       "rbs_events_at":lambda *a:scored.append(True) or [],"rbs_features":bomb,"rbs_score":bomb,
       "rbs_open":bomb,"log_error":lambda *a:None,"_bn_gate_sym":lambda b:(b,1.)}
    load(["rbs_scan","_scan_work","_scan_merge","_scan_due","_rbs_closed"],g)
    return g,snapshots,scored,clock
def timeout(*a):raise TimeoutError("simulated public API")
previous={"bar":BASE,"t":BASE+180,"coins":1,"events":3,"cands":1,"opened":1,
          "missed":["BBBUSDT"],"missed_reasons":{"BBBUSDT":"4h_gap"},"expected":2,
          "universe":["AAAUSDT","BBBUSDT"],"complete":False,"attempts":1,
          "near":[{"symbol":"AAA_USDT","score":1.2}]}
for title,prior in (("first",None),("partial",previous)):
    g,ss,scored,clock=rbs_scan_fixture(prior,timeout)
    escaped=False
    try:g["rbs_scan"](BASE)
    except TimeoutError:escaped=True
    sc=g["_RBS"].get("scan") or {}
    ck("RBS HTTP error handled "+title,not escaped)
    ck("RBS attempted snapshot saved "+title,len(ss)==1 and sc.get("attempts")== (1 if prior is None else 2))
    ck("RBS complete false "+title,sc.get("complete") is False)
    expected=["AAAUSDT","BBBUSDT"] if prior is None else ["BBBUSDT"]
    ck("RBS failed symbols only "+title,sc.get("missed")==expected and sc.get("missed_reasons")==dict.fromkeys(expected,"reference_btc"))
    if prior:
        ck("RBS preserves previous counts", all(sc.get(k)==previous[k] for k in ("coins","events","cands","opened","near")))
        ck("RBS no further attempt before cooldown",not g["_scan_due"](sc,BASE,"bar",clock[0]+5))
    ck("RBS no false completion or scoring "+title,not scored and g["_RBS"]["last_bar"] is None)
g,ss,scored,clock=rbs_scan_fixture(None,timeout)
for i in range(8):
    clock[0]+=1300
    if g["_scan_due"](g["_RBS"].get("scan"),BASE,"bar",clock[0]):
        try:g["rbs_scan"](BASE)
        except TimeoutError:pass
ck("RBS exhausted retry budget after five requests",len(ss)==5 and not g["_scan_due"](g["_RBS"].get("scan"),BASE,"bar",clock[0]+1300))
healthy=candles(range(BASE-300*R,BASE,R))
g,ss,scored,clock=rbs_scan_fixture(None,lambda *_:healthy)
g["rbs_scan"](BASE)
ck("RBS healthy complete unchanged",g["_RBS"]["scan"]["complete"] and g["_RBS"]["scan"]["coins"]==2 and g["_RBS"]["last_bar"]==BASE)

def cfl_fixture(t, k, *, owner=False, pending=False, close_ok=True):
    closes=[]; notifications=[]; saves=[]; errors=[]
    def get(*a):
        if k is None:raise TimeoutError("simulated public API")
        return k
    g={"_CFL":{"model":{"rule":{}},"trades":[t]},"_cfl_lock":threading.RLock(),
       "cfl_klines":get,"time":types.SimpleNamespace(time=lambda:BASE+2*H),"SMC_FEE":.001,"SMC_FUND":.0003,
       "bno_trade_pending":lambda *a:pending,"bno_has_trade":lambda *a:owner,"trade_exchange":lambda m,t:t.get("ex") or "gate",
       "close_position_for_mode":lambda *a,**k:closes.append(a) or {"ok":close_ok},
       "cfl_save":lambda:saves.append(copy.deepcopy(t)) or True,
       "notify_trade_result":lambda *a,**k:notifications.append(a),"log_error":errors.append,
       "cfl_fam_ru":lambda f:f,"_close_stop_rule":lambda *a:(0,1.0)}
    load(["cfl_settle","_cfl_finish","cfl_set_fill","_cs_walk"],g)
    return g,closes,notifications,saves,errors

def cfl_no_data(title,t,k):
    g,c,n,s,e=cfl_fixture(t,k)
    g["cfl_settle"](BASE+2*H)
    ck("Classic before hold stays open "+title,t["status"]=="OPEN" and not c and not n)
    g["cfl_settle"](BASE+3*H+1)
    ck("Classic expired missing history "+title,t["status"]=="CLOSED" and t["result"]=="NO_DATA" and t["r"] is None and t["t_out"]==BASE+3*H)
    ck("Classic no market action or fabricated R "+title,not c and not n)
    ck("Classic unknown result durable "+title,any(x.get("result")=="NO_DATA" for x in s))
cfl_no_data("first candle absent",trade("cfl",entry=None),candles([BASE+H,BASE+2*H]))
cfl_no_data("intermediate candle absent",trade("cfl"),candles([BASE,BASE+2*H],lows=[99.,90.]))
cfl_no_data("network down",trade("cfl"),None)

t=trade("cfl")
g,c,n,s,e=cfl_fixture(t,candles([BASE,BASE+2*H],lows=[90.,99.]))
g["cfl_settle"](BASE+3*H+1)
ck("Classic known-prefix stop still scored",t["result"]=="LOSS" and t["r"]<0 and len(n)==1 and not c)
t=trade("cfl")
g,c,n,s,e=cfl_fixture(t,candles([BASE,BASE+H,BASE+2*H]))
g["cfl_settle"](BASE+3*H+1)
ck("Classic complete walk deadline unchanged",t["result"]=="TIME_EXIT" and t["r"] is not None and len(n)==1 and not c)
# Entry intent cannot be silently converted into virtual expiry.
for pending in (True, False):
    t=trade("cfl",pending=True)
    g,c,n,s,e=cfl_fixture(t,None,pending=pending)
    g["cfl_settle"](BASE+3*H+1)
    ck("Classic unresolved entry preserved "+str(pending),t["status"]=="OPEN" and t["entry_pending"] and not c and not n)
# The legacy Gate path still waits for a confirmed exit. Binance now has a
# separate factual-fill lifecycle; its corresponding deadline/failed-close
# regressions are exercised by t_levels_exit820.py.
t=trade("cfl",real=True);t["ex"]="gate"
g,c,n,s,e=cfl_fixture(t,None,close_ok=False)
g["cfl_settle"](BASE+3*H+1)
ck("Classic owned missing data waits for confirmed exit",t["status"]=="OPEN" and t["close_pending"]["result"]=="NO_DATA" and len(c)==1)
g["close_position_for_mode"]=lambda *a,**k:c.append(a) or {"ok":True}
g["cfl_settle"](BASE+3*H+2)
ck("Classic owned confirmed exit remains unknown R",t["status"]=="CLOSED" and t["r"] is None and len(c)==2 and not n)
# A known-but-not-adopted Binance trade must no longer be converted into a paper close.
t=trade("cfl");t["ex"]="binance"
g,c,n,s,e=cfl_fixture(t,None,owner=True)
g["cfl_settle"](BASE+3*H+1)
ck("Classic confirmed owner waits for adoption",t["status"]=="OPEN" and not c and not n)
ck("Classic unadopted owner not assigned fabricated R",t["r"] is None and not t.get("close_pending"))

def rbs_fixture(t,k):
    saves=[];notes=[];errors=[]
    def get(*a):
        if k is None:raise TimeoutError("simulated API timeout")
        return k
    g={"_RBS":{"model":{"rule":{}},"trades":[t]},"_rbs_lock":threading.RLock(),
       "cfl_klines":get,"time":types.SimpleNamespace(time=lambda:BASE+2*R),
       "rbs_save":lambda:saves.append(copy.deepcopy(t)) or True,"notify_trade_result":lambda *a,**k:notes.append(a),
       "log_error":errors.append,"execute_autotrade":bomb,"close_position_for_mode":bomb,
       "bno_has_trade":bomb,"_bn_gate_sym":lambda b:(b,1.0)}
    load(["rbs_settle","rbs_walk","rbs_set_fill"],g)
    return g,notes,saves,errors
for title,t,k in (("first",trade("rbs",entry=None),candles([BASE+R,BASE+2*R])),
                    ("intermediate",trade("rbs"),candles([BASE,BASE+2*R],highs=[101.,120.])),
                    ("network",trade("rbs"),None)):
    g,n,s,e=rbs_fixture(t,k)
    g["rbs_settle"](BASE+2*R+1)
    ck("Rocket no premature close "+title,t["status"]=="OPEN" and not n)
    g["rbs_settle"](BASE+3*R+1)
    ck("Rocket expired no-data "+title,t["status"]=="CLOSED" and t["result"]=="NO_DATA" and t["r"] is None and t["t_out"]==BASE+3*R)
    ck("Rocket no fabricated PnL "+title,not n and any(x.get("result")=="NO_DATA" for x in s))
# A proven prefix still has its original exit; healthy walk unaffected.
for title,k,kind in (("known prefix",candles([BASE,BASE+2*R],lows=[90.,99.]),"LOSS"),
                      ("healthy",candles([BASE,BASE+R,BASE+2*R]),"TIME_EXIT")):
    t=trade("rbs")
    g,n,s,e=rbs_fixture(t,k)
    g["rbs_settle"](BASE+3*R+1)
    ck("Rocket proven result "+title,t["status"]=="CLOSED" and t["result"]==kind and t["r"] is not None and len(n)==1)
# Opening rocket must remain purely virtual, even if generic auto flag true.
g={"_RBS":{"trades":[]},"_rbs_lock":threading.RLock(),"RBS_MODEL_VER":1,"TELEGRAM_ALERTS_RBS":False,
   "_bn_gate_sym":lambda bsym:("TEST_USDT",1.),"execute_autotrade":bomb,"close_position_for_mode":bomb,
   "AUTOTRADE_ENABLED_RBS":True,"send_telegram":bomb}
load(["rbs_open","rbs_set_fill"],g)
ck("Rocket virtual signal created",g["rbs_open"]({"bsym":"TESTUSDT","side":1,"N":20,"score":1.2,"atr":3.,"fill":100.,"close":100.},BASE,{"rule":{}}))
ck("Rocket remains virtual despite generic flag",g["_RBS"]["trades"][0]["real"] is False)
# Unknown R excluded from aggregate and exposed separately via status.
rows=[dict(trade("rbs"),status="CLOSED",r=2.0,result="WIN"),dict(trade("rbs"),status="CLOSED",r=None,result="NO_DATA")]
g={"_RBS":{"trades":rows,"model":{}},"_CFL":{"trades":rows,"model":{}},"_rbs_lock":threading.RLock(),"_cfl_lock":threading.RLock(),
   "RBS_MODEL_VER":17,"CFL_MODEL_VER":17,"RBS_ENABLED":True,"TELEGRAM_ALERTS_RBS":False,"CFL_ENABLED":True,"TELEGRAM_ALERTS_CFL":False,
   "AUTOTRADE_ENABLED_CFL":False,"CFL_RISK_DEFAULT":.5,"BN_OTHERS_RISK":{"cfl":.5},"MODULE_RISK_PCT":{},"bn_routed":lambda *a:True,
   "time":types.SimpleNamespace(time=lambda:BASE+604800),"CFL_FAMS":[],"cfl_fam_ru":lambda fam:fam,
   "mod_why_virtual":lambda *a:"", "live_vs_bt":lambda mod,scores:list(scores)}
load(["rbs_stats","cfl_stats","_model_closed_unverified"],g)
for mode in ("rbs","cfl"):
    st=g[mode+"_stats"]()
    ck(mode+" unknown R excluded",st["n"]==1 and st["sum"]==2. and st["avg"]==2. and st["wr"]==100. and st["live_check"]==[2.0])
    ck(mode+" unknown R visibly counted",st.get("closed_no_data")==1)
print("PASS",checks-len(failures),"/",checks,"checks")
sys.exit(bool(failures))
