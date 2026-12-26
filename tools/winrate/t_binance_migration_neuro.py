#!/usr/bin/env python3
"""AST-extract Neuro functions; no bot import, requests, or exchange actions."""
import ast
import threading
from pathlib import Path
from types import SimpleNamespace
import sys

src=Path(sys.argv[1] if len(sys.argv)>1 else "/tmp/neuro_test_candidate.py").read_text()
nodes={n.name:n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef)}
funcs=["_model_unverified_close","_model_close_notice","_model_exit_record_allowed","_nx_funding","_nx_closed","_nx_limit_touched","_nx_limit_touched_since","_nx_trade_candles","_nx_real_outcome","_nx_finish","nx_open","nx_watch_tick","nx_settle","_nx_open_count"]
mod=ast.Module(body=[nodes[x] for x in funcs],type_ignores=[])
calls=[]
clock=100000
G={
    "TELEGRAM_ALERTS_TRADE_RESULTS":False,"time":SimpleNamespace(time=lambda:clock),"_nx_lock":threading.Lock(),
    "_NX":{"trades":[],"model":{"rule":{"entry_lim_atr":0.3}}},
    "_nx_fund_cache":{}, "bn_routed":lambda mode:mode=="neuro",
    "bnf_req":lambda m,p,args,signed=True: calls.append((m,p,args,signed)) or [{"fundingTime":1000,"fundingRate":"0.01"}],
    "bn_map_any":lambda sym:(sym.replace("_",""),1),
    "requests":None, "bn_closed":lambda *args: [],
    "log_error":lambda msg: calls.append(("log",msg)),
    "_zm_closed":lambda *a: (_ for _ in ()).throw(AssertionError("Gate history fallback")),
    "get_candles_range":lambda *a: calls.append(("gate_bars",a)) or [],
    "mod_candles":lambda *a: calls.append(("binance_bars",a)) or [],
    "mod_live_prices":lambda mode: {"BTC_USDT":90.0},
    "binance_recent":lambda *a: (90,110),
    "binance_klines":lambda *a: [],
    "limit_touched":lambda *a: (_ for _ in ()).throw(AssertionError("Gate touch fallback")),
    "limit_touched_since":lambda *a: (_ for _ in ()).throw(AssertionError("Gate late fallback")),
    "trade_exchange":lambda mode,t:t.get("ex") or ("gate" if t.get("real") else "binance"),
    "close_position_for_mode":lambda *a,**kw:calls.append(("close",a,kw)) or {"ok":False},
    "notify_trade_result":lambda *a,**kw:calls.append(("notify",a,kw)),
    "nx_save":lambda:calls.append(("save",)) or True, "NX_MODEL_VER":5,"bno_trade_pending":lambda *a:False,"bno_has_trade":lambda *a:False,
    "AUTOTRADE_ENABLED_NEURO":True,"TELEGRAM_ALERTS_NEURO":False,
    "MODULE_RISK_PCT":{},"NX_RISK_DEFAULT":0.5,"NX_FEE":0.001,"NX_FUND":0.0003,
    "execute_autotrade":lambda *a,**kw:calls.append(("open",a,kw)) or {"status":"OPENED","ex":"binance"},
}
exec(compile(mod,"neuro-extract","exec"), G)
def f(n):return G[n]
assert f("_nx_funding")("BTC_USDT",100000)==[(1,0.01)]
assert calls[-1]==("GET","/fapi/v1/fundingRate",{"symbol":"BTCUSDT","limit":100},False)
assert f("_nx_closed")("X","1h",3600,1000,100000)==[]
assert f("_nx_limit_touched")("BTC_USDT",1,95,90,clock-100)=="binance"
assert f("_nx_limit_touched_since")("BTC_USDT",1,90,clock-100) is True
f("_nx_trade_candles")({"symbol":"BTC_USDT","hour":clock,"real":True},clock+10)
assert calls[-1][0]=="gate_bars"
f("_nx_trade_candles")({"symbol":"BTC_USDT","hour":clock,"real":True,"ex":"binance"},clock+10)
assert calls[-1][0]=="binance_bars"
m={"rule":{"entry_lim_atr":0,"stop_atr":1,"take_r":3,"hold_h":12}}
c={"side":1,"symbol":"BTC_USDT","atr":2,"px":100,"score":0.9}
f("nx_open")(m,c,clock,101)
t=G["_NX"]["trades"][-1]
assert (t["ex"],t["real"],t["sl"],t["tp"])==("binance",True,99,107)
opens=[x for x in calls if x[0]=="open"]
assert len(opens)==1 and opens[-1][2]["risk_pct_override"]==0.5
f("nx_open")(m,c,clock,101)
assert len([x for x in calls if x[0]=="open"])==1
# A historical virtual outcome cannot trigger a close of a live trade.
before=len([x for x in calls if x[0]=="close"])
f("_nx_finish")(t,{"status":"CLOSED","result":"NO_FILL","r":None})
assert t["status"]=="OPEN" and len([x for x in calls if x[0]=="close"])==before
# An unconfirmed terminal close stays open with pending marker; retry uses same trade identity.
record={"status":"CLOSED","result":"TIME_EXIT","r_basis":"actual_entry_strategy_exit","exit":102,"r":None,"t_out":clock+3600}
f("_nx_finish")(t,record)
assert t["status"]=="OPEN" and t["_nx_close_pending"]==record
assert [x for x in calls if x[0]=="close"][-1][2]["trade"] is t
G["close_position_for_mode"]=lambda *a,**kw:calls.append(("close",a,kw)) or {"ok":True}
f("nx_settle")(clock+3600)
assert t["status"]=="CLOSED" and "_nx_close_pending" not in t
# Do not act on legacy pending Gate price levels; live new limit uses Binance touch.
pending={"status":"PENDING","symbol":"BTC_USDT","side":1,"direction":"LONG","lv":95,"hour":clock,"risk":2,"take_r":3,"score":0.8}
t_old=dict(pending,id="old"); t_new=dict(pending,id="new"); t_new["scan_ex"]="binance"
G["_NX"]["trades"]=[t_old,t_new]
f("nx_watch_tick")()
assert t_old["rt"] and not t_old.get("real")
assert t_new["rt"] and t_new["real"] and t_new["ex"]=="binance"
assert [x for x in calls if x[0]=="open"][-1][2]["risk_pct_override"]==0.5
print("PASS: exchange funding and prices; strict no Gate fallback; venue-preserved candles; risk; duplicate prevention; close retry; pending migration guard")
