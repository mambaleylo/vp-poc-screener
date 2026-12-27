"""Offline scanner and durable Neuro regression. Never imports the running bot."""
import ast, pathlib, sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch
source=pathlib.Path(sys.argv[1])
tree=ast.parse(source.read_text())
nodes={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
checks=0
def ck(x,msg):
    global checks
    assert x,msg
    checks+=1
def load(g,*names):
    exec(compile(ast.Module(body=[nodes[n] for n in names],type_ignores=[]),str(source),"exec"),g)
def bomb(*a,**kw):raise AssertionError("real operation forbidden")
def noop(*a,**kw):pass
base=1900800000; now=[base+300]
def series(sec=3600,n=400):
    t=now[0]//sec*sec
    return [{"time":t-i*sec,"close":100.} for i in range(n,0,-1)]
with patch("socket.socket",side_effect=AssertionError("network forbidden")):
    g=dict(time=SimpleNamespace(time=lambda:now[0],sleep=noop),_nx_lock=nullcontext(),_cas_lock=nullcontext(),
           _prx_lock=nullcontext(),_rbx_lock=nullcontext(),_rbs_lock=nullcontext(),log_error=noop,heartbeat=noop)
    load(g,"_ScanMissingData","_scan_bar_fresh","_scan_work","_scan_merge","_scan_due","nx_coin_row","nx_scan_once",
         "nx_open","nx_watch_tick","cas_coin_event","cas_scan_once","prx_coin_events","prx_scan_once","rbx_scan_once","rbs_scan","_rbs_closed")
    # Inputs are classified at the actual first failing stage; successful
    # input vector is identical to the model's row, no default substitution.
    for kind in ("1h_history","1h_gap","4h_gap","1d_gap","funding","features","ok"):
        got=[]
        def closed(sym,tf,sec,n,clock):
            got.append(tf)
            bars=series(sec)
            if kind=="1h_history" and tf=="1h":return bars[:399]
            if kind==tf+"_gap":return series(sec,401)[:-1]
            return bars
        g.update(_nx_closed=closed,_nx_funding=lambda *a:None if kind=="funding" else [(1,.1)],
                 emw_bars=lambda *a:[],nx_series=lambda *a,**k:[None if kind=="features" else [1.]])
        try:
            row,h1=g["nx_coin_row"]("A",now[0],{"btc":series(),"eth":series()})
            ck(kind=="ok" and row==[1.] and len(h1)==400,kind)
        except g["_ScanMissingData"] as e:
            ck(str(e)==kind,(kind,e))
        if kind in ("1h_history","1h_gap"):ck(got==["1h"],got)
        if kind=="4h_gap":ck(got==["1h","4h"],got)
    # Exact union/identity and bounded retry even after membership rotates.
    prev=dict(hour=base,expected=2,missed=["B"],coins=1,universe=["A","B"],attempts=3,t=now[0])
    work,part=g["_scan_work"](prev,base,"hour",["A","B"])
    ck(work==["B"] and part,"same-universe partial")
    work,part=g["_scan_work"](prev,base,"hour",["A","C"])
    ck(work==["A","C"] and not part,"rotated universe")
    merged=g["_scan_merge"](prev,dict(hour=base,coins=99),part,["C"],["A","C"],["coins"])
    ck(merged["coins"]==1 and merged["attempts"]==4 and not merged["complete"],merged)
    merged=g["_scan_merge"](merged,dict(hour=base,coins=99),True,[],["A","C"],["coins"])
    ck(merged["coins"]==2 and merged["attempts"]==5 and merged["complete"],merged)
    ck(not g["_scan_due"](merged,base,"hour",now[0]+9999),"no more retries")
    m={"models":{"1":[1],"-1":[1]},"thr":{"1":.5,"-1":.5},"side_cap":12}
    coins=["A","B"]; orders=[]; prices=Mock(return_value={"A":100,"B":101,"C":102})
    blocked=[True]; seen=[]
    def row(sym,*a):
        seen.append(sym)
        return [1.],series()
    # A long candidate succeeds, then short-side scoring/final filter errors.
    def nx_pass(m,s,x):
        if s==-1 and seen[-1]=="B" and blocked[0]:raise ValueError("bad second side")
        return True
    g.update(_NX={"scan":{},"trades":[],"last":[]},nx_model=lambda:m,RESEARCH_COINS_127=coins,
             _research_syms=lambda *a,**k:coins,_nx_closed=lambda *a:series(a[2]),
             NX_NAMES=["atr_pct"],nx_coin_row=row,nx_score=lambda *a:{1:.9,-1:.8},nx_pass=nx_pass,
             _nx_open_count=lambda:[],nx_open=lambda m,c,h,p,late:orders.append((c["symbol"],c["side"],p,late)) or True,
             mod_live_prices=prices,nx_save=lambda:True)
    g["nx_scan_once"]()
    sc=g["_NX"]["scan"]
    ck(sc["coins"]==1 and sc["signals"]==2 and sc["opened"]==2 and sc["missed"]==["B"],sc)
    ck(sc["missed_reasons"]=={"B":"calculation"} and all(o[0]=="A" for o in orders),orders)
    ck(len(g["_NX"]["last"])==2,"partial near removed")
    blocked[0]=False; now[0]+=120; prices.reset_mock();seen.clear()
    g["nx_scan_once"]()
    sc=g["_NX"]["scan"]
    ck(seen==["B"] and sc["coins"]==2 and sc["signals"]==4 and sc["complete"] and not sc["missed_reasons"],sc)
    ck(all(o[2] is None and o[3] for o in orders[-2:]) and not prices.called,orders)
    # Model prerequisites are lost for all remaining coins, not labelled 'no signal'.
    now[0]+=3600; g["_nx_closed"]=lambda sym,*a:[] if sym=="ETH_USDT" else series(a[1])
    g["nx_scan_once"]()
    sc=g["_NX"]["scan"]
    ck(sc["coins"]==0 and sc["reference_missing"]==["eth"] and set(sc["missed_reasons"].values())=={"reference"},sc)
    # Count failure without inventing an opened entry or reactivating it.
    load(g,"nx_open","nx_watch_tick")
    g.update(_NX={"trades":[],"model":{"rule":{"entry_lim_atr":.3}}},bn_routed=lambda *a:True,
             NX_MODEL_VER=5,AUTOTRADE_ENABLED_NEURO=True,TELEGRAM_ALERTS_NEURO=False,
             MODULE_RISK_PCT={},NX_RISK_DEFAULT=.5,binance_klines=lambda *a:[{"time":base,"open":100}],
             execute_autotrade=bomb,nx_save=lambda:False,mod_live_prices=bomb)
    c={"symbol":"A","side":1,"score":.9,"atr":2,"px":100}
    rule={"stop_atr":1,"hold_h":12,"take_r":3,"entry_lim_atr":.3}
    ck(g["nx_open"]({"rule":rule},c,base,100) is False,"unsaved limit")
    t=g["_NX"]["trades"][-1]
    ck(t["rt"] and not t["real"] and t["autotrade"]["status"]=="SKIPPED",t)
    g["nx_watch_tick"]() # skipped before market data or execution
    g["_NX"]["trades"].clear();rule["entry_lim_atr"]=0
    g["nx_save"]=Mock(side_effect=[True,False])
    ck(g["nx_open"]({"rule":rule},c,base,100) is True,"durable signal, failed entry intent")
    t=g["_NX"]["trades"][-1]
    ck(t["rt"] and t["entry_pending"] is False and not t["real"],t)
    ck(g["nx_open"]({"rule":rule},c,base,100) is False,"duplicate")
    # Pending touch intent failing to persist is not reported as an unknown exchange order.
    now[0]=base+600
    g["_NX"]["trades"]=[dict(id="limit",symbol="A",side=1,hour=base,status="PENDING",lv=99,wait=3,risk=2,scan_ex="binance")]
    g.update(mod_live_prices=lambda *a:{"A":98},_nx_limit_touched=lambda *a:"binance",nx_save=lambda:False)
    g["nx_watch_tick"]();t=g["_NX"]["trades"][0]
    ck(t["rt"] and t["entry_pending"] is False and t["autotrade"]["status"]=="SKIPPED",t)
    # RBX insufficient indicator history and preservation of successful watch rows.
    now[0]=base+300
    g.update(RBX_CHARTS={"1d":{"hrs":24,"cap":6}},RBX_COINS=["A","B"],RBX_TOP=127,_rbx_venue=lambda:"binance",
             _RBX={"scan":{},"watch":[],"trades":[]},RBX_MIN_BRK=.5,RBX_STOP_ATR=1.5,RBX_LS_MAX=0,
             rbx_bars=lambda sym,*a,**k:[{"time":base//86400*86400-86400,"sym":sym}],
             _rbx_prices=bomb,rbx_open=bomb,rbx_save=noop)
    missing=[True]
    def rbx_state(bars,cfg):
        if bars[0]["sym"]=="B" and missing[0]:return 0,None
        return 0,{"rg":1,"close":100,"e200":99,"hh":101,"ll":99}
    g["rbx_state"]=rbx_state; g["RBX_CHARTS"]["1d"]["k"]=2
    g["rbx_scan_once"]("1d")
    ck(g["_RBX"]["scan"]["1d"]["coins"]==1 and g["_RBX"]["scan"]["1d"]["missed"]==["B"],g["_RBX"])
    missing[0]=False;now[0]+=120;g["rbx_scan_once"]("1d")
    ck(g["_RBX"]["scan"]["1d"]["complete"] and {w["symbol"] for w in g["_RBX"]["watch"]}=={"A","B"},g["_RBX"])
    # CAS/P/R actual feature absence must be marked as unscorable not as a clean event/no event.
    g.update(_cas_closed=lambda *a:series(a[2]),_zm_closed=lambda *a:series(a[2]),cas_event=lambda *a:(1,[1.],1.,95.),
             prx_series=lambda *a:{"atr":[1.]},prx_event=lambda *a:(1,[1.]),_nx_funding=lambda *a:[(1,.1)],
             nx_series=lambda *a,**k:[None],emw_bars=lambda *a:[])
    for f in ("cas_coin_event","prx_coin_events"):
        try:g[f]("A",now[0],{"btc":series(),"eth":series()},base)
        except g["_ScanMissingData"] as e:ck(str(e)=="features",f)
        else:raise AssertionError(f)
    # No BTC reference for rocket must update current bar coverage and bound retries.
    now[0]=base+300
    g.update(_RBS={"scan":{},"last_bar":None},rbs_model=lambda:{"coins":["A","B"],"rule":{}},
             RBS_W4=450,cfl_klines=lambda *a:[[] for _ in range(6)],rbs_save=noop,rbs_ind=bomb)
    for i in range(5):
        g["rbs_scan"](base)
        sc=g["_RBS"]["scan"]
        ck(sc["bar"]==base and sc["coins"]==0 and sc["attempts"]==i+1 and not sc["complete"],sc)
        ck(sc["missed_reasons"]=={"A":"reference_btc","B":"reference_btc"},sc)
        now[0]+=1200
    ck(not g["_scan_due"](sc,base,"bar",now[0]+9999),"bounded BTC reference retries")
    # SMC/HTF drop partial levels for a failed coin, without affecting others.
    load(g,"smc_arm","htf_arm","zm_scan_once")
    g.update(_smc_lock=nullcontext(),_htf_lock=nullcontext(),_zm_lock=nullcontext(),_zones_lock=nullcontext(),
             _SMC={},_HTF={},_ZM={},RESEARCH_COINS_127=["A","B"],
             _research_syms=lambda *a,**k:["A","B"],_zm_closed=lambda sym,tf,sec,*a:[dict(b,sym=sym) for b in series(sec)],
             smc_model=lambda:{"rule":{},"thr":.5},htf_model=lambda:{"rule":{},"thr_o":.5,"thr_n":.5},
             smc_save=noop,htf_save=noop,limit_touched_since=bomb)
    def cand(h1,*a,**k):
        sym=h1[-1]["sym"]
        return [dict(lv=100,datr=1,f=(sym,i),side=1,fam=0) for i in (0,1)]
    def score(m,f):
        if f==("B",1):raise ValueError("broken second level")
        return .9
    g.update(smc_candidates=cand,smc_score=score,htf_scores=lambda m,f:(score(m,f),.9),htf_pick=lambda *a:"old")
    for mod in ("smc","htf"):
        g[mod+"_arm"]()
        st=g["_"+mod.upper()]
        ck(st["scan"]["coins"]==1 and st["scan"]["levels"]==2 and st["scan"]["missed_reasons"]=={"B":"calculation"},st)
        ck(len(st["armed"])==2 and all(a["symbol"]=="A" for a in st["armed"]),st)
    # Strong Zones: one broken model computation must not abort the rest of a scan.
    seen=[]
    def zones_candidates(bars):
        sym=bars[0][1][-1]["sym"];seen.append(sym)
        if sym=="A":raise ValueError("bad zone calculation")
        return []
    g.update(zm_model=lambda:{"rule":{"entry":"far"},"thr":1},bn_closed=g["_zm_closed"],
             _oc_btc_series=lambda *a:{"v":[0.]},ZONES_OWN_BARS=400,oc_candidates_mtf=zones_candidates)
    ck(g["zm_scan_once"]()==0 and seen==["A","B"],seen)
    ck(g["_ZM"]["last_scan"]["coins"]==1 and g["_ZM"]["last_scan"]["missed_reasons"]=={"A":"calculation"},g["_ZM"])
print("PASS", checks, "scan diagnostics and durable-entry checks")
