"""S03-S07 regression; extract actual functions, mock all external effects."""
import ast,pathlib,sys,math
from unittest.mock import patch
from types import SimpleNamespace
from contextlib import nullcontext
from collections import Counter
from unittest.mock import Mock
source=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
src=source.read_text()
tree=ast.parse(src)
names=set(["_scan_bar_fresh","_scan_work","_scan_due","_scan_merge","_ScanMissingData","nx_scan_once","nx_loop","nx_open","cas_scan_once","cas_loop","rbs_scan","rbs_loop","_rbs_closed","rbx_loop","rbx_open","binance_recent","_bnf_prices_fetch","zm_scan_once"])
nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names]
env=globals()
with patch("socket.socket",side_effect=AssertionError("Network forbidden")):
    exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),"exec"),env)
    # No dependency on app imports, state files, or network.
    def noop(*a,**k):pass
    class Stop(BaseException): pass
    base=1900800000;now=base+300
    time=SimpleNamespace(time=lambda:now,sleep=noop)
    log_error=heartbeat=noop
    universe=["ONE_USDT","TWO_USDT"];RESEARCH_COINS_127=universe
    _research_syms=lambda *a,**k:universe
    def series(sec=3600,n=400):return [{"time":base-i*sec,"close":100.} for i in range(n,0,-1)]
    # NX and CAS partial coverage, persistent summary, exact missed coin retry
    for prefix in ("nx","cas"):
        calls=Counter(); openings=[]; blocked={"TWO_USDT"}
        def nx_coin_row(sym,*a):
            calls[sym]+=1
            return (None,None) if sym in blocked else ([1.],series())
        def cas_coin_event(sym,*a):
            calls[sym]+=1
            if sym in blocked:raise TimeoutError()
            return 1,[1.],.1,95,100
        m={"thr":{"1":.5,"-1":.5},"models":{"1":[1],"-1":[1]},"side_cap":12}
        nx_model=cas_model=lambda:m
        _nx_closed=_cas_closed=lambda *a:series(a[2])
        NX_NAMES=["atr_pct"];nx_score=lambda *a:{1:.8,-1:0};nx_pass=lambda *a:True
        zm_tree_pred=lambda *a:.8
        _NX={"scan":{},"last":[],"trades":[]};_CAS={"scan":{},"last":[],"trades":[]}
        _nx_open_count=lambda:[]
        _nx_lock=_cas_lock=nullcontext();nx_save=cas_save=noop
        mod_live_prices=lambda *a:{sym:100 for sym in universe}
        nx_open=lambda m,c,h,p,late:openings.append((c["symbol"],p,late)) or True
        cas_open=lambda m,c,h,p:openings.append((c["symbol"],p)) or True
        scan=globals()[prefix+"_scan_once"]
        state=_NX if prefix=="nx" else _CAS
        now=base+300
        scan()
        assert state["scan"]["missed"]==["TWO_USDT"] and not state["scan"]["complete"] and state["scan"]["coins"]==1
        assert calls=={"ONE_USDT":1,"TWO_USDT":1}
        assert openings[0][1]==100
        original=dict(state["scan"]);assert not _scan_due(original,base,"hour",now+30)
        blocked.clear();now+=120
        scan()
        assert calls=={"ONE_USDT":1,"TWO_USDT":2},calls
        assert len(openings)==2 and openings[1][1] is None and state["scan"]["coins"]==2 and state["scan"]["complete"],(openings,state)
        # shared missing BTC means no coin falsely checked
        now=base+3600+300
        _nx_closed=_cas_closed=lambda sym,*a:[] if sym=="BTC_USDT" else [{"time":now//3600*3600-3600}]
        scan()
        assert state["scan"]["coins"]==0 and not state["scan"]["complete"] and set(state["scan"]["missed"])==set(universe)
    print("NX/CAS partial retry, complete count, no recheck of successful coin, late virtual-only, outage coverage passed")
    # RBS scan fails on one symbol, retains no completion checkpoint, retries only that symbol.
    now=base+300;calls=Counter();blocked={"TWOUSDT"}
    rbs_model=lambda:{"coins":["ONEUSDT","TWOUSDT"],"rule":{}}
    ticks=[base-14400*(301-j) for j in range(302)]
    bars=[ticks]+[[101.0]*len(ticks) for _ in range(5)]
    def cfl_klines(sym,*a):
        calls[sym]+=1
        if sym in blocked:raise TimeoutError()
        return bars
    _RBS={"last_bar":None,"trades":[]};_rbs_lock=nullcontext();RBS_W4=450
    rbs_ind=lambda *a:{"e200":[],"atr":[]};rbs_events_at=lambda *a:[];rbs_save=noop
    rbs_scan(base)
    assert _RBS["last_bar"] is None and _RBS["scan"]["missed"]==["TWOUSDT"]
    now+=120;blocked.clear();rbs_scan(base)
    assert calls=={"BTCUSDT":2,"ONEUSDT":1,"TWOUSDT":2}
    assert _RBS["scan"]["coins"]==2 and _RBS["scan"]["complete"] and _RBS["last_bar"]==base
    print("Rocket retry + durable coverage passed")
    saw=[];rbx_scan_once=saw.append;rbx_settle=lambda n:True;rbx_load=rbx_retry_exits=noop
    _RBX={"loaded":True,"trades":[],"scan":{"1d":{"bar":base},"12h":{"bar":base-43200},"t":base+120}}
    _rbx_lock=nullcontext();RBX_ENABLED=True;AUTOTRADE_ENABLED_RBX=False
    now=base+300;time.sleep=lambda s:(_ for _ in ()).throw(Stop()) if s==60 else None
    try:rbx_loop()
    except Stop:pass
    assert saw==["12h"],saw
    print("RBX restart only unprocessed chart passed")
    # A one-minute transient error misses no full hour.
    _BN_MISS={};_BN_REC={};calls=Counter();now=base+300
    def get(*a,**k):
        calls["get"]+=1
        if calls["get"]==1:raise TimeoutError()
        return SimpleNamespace(status_code=200,json=lambda:[[now//60*60*1000,"100","105","95"]])
    requests=SimpleNamespace(get=get)
    assert binance_recent("TEST_USDT",now-120) is None
    now+=30
    assert binance_recent("TEST_USDT",now-120)==(95,105) and calls["get"]==2
    # Explicitly unknown on both symbol aliases only then caches one hour.
    _BN_MISS={};_BN_REC={};calls.clear()
    requests.get=Mock(return_value=SimpleNamespace(status_code=400,json=lambda:{"code":-1121}))
    assert binance_recent("MISSING_USDT",now-120) is None
    assert requests.get.call_count==2 and _BN_MISS["MISSING_USDT"]-now==3600
    print("Wick transient short retry and proven missing-symbol cache passed")
    bnf_req=lambda *a,**k:[{"symbol":"BTCUSDT","price":"60000"},{"symbol":"BAD","price":0},{"symbol":"BROKEN","price":"oops"},None]
    assert _bnf_prices_fetch()=={"BTCUSDT":60000.0}
    print("Partial public ticker feed preserved valid prices")
    # ZM never registers from delayed reference or coin's own stale candle.
    now=base+300
    zm_model=lambda:{"rule":{"entry":"far"},"thr":1}
    _ZM={};_zm_lock=_zones_lock=nullcontext()
    ZONES_OWN_BARS=400;_oc_btc_series=lambda *a:{"v":[0.]}
    for bad in ("BTC_USDT","TWO_USDT"):
        seen=[]
        bn_closed=lambda sym,tf,sec,n,now_:([dict(time=base-2*sec,close=100)] if sym==bad else series(sec))
        oc_candidates_mtf=lambda bars:seen.append(bars) or []
        assert zm_scan_once()==0 and not _ZM["last_scan"]["complete"]
        assert set(_ZM["last_scan"]["missed"])==(set(universe) if bad=="BTC_USDT" else {bad})
        assert len(seen)==(0 if bad=="BTC_USDT" else 1)
    print("ZM stale reference/per-coin rejection + degraded coverage passed")

