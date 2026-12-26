"""Read-only Binance protection guard; synthetic positions and orders only."""
import ast, json, math, os, re, sys, threading, time
from pathlib import Path
from types import SimpleNamespace
p=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
src=p.read_text();tree=ast.parse(src)
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and (n.name.startswith("_tg_") or n.name.startswith("trade_guard_"))) or
       (isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id.startswith(("TRADE_GUARD_","_TRADE_GUARD")) for x in n.targets))]
ns=dict(math=math,os=os,re=re,time=time,threading=threading,__file__=str(p),
        WATCH_ENABLED=True,BINANCE_API_KEY="mock",BINANCE_API_SECRET="mock")
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),"exec"),ns)
p1={"symbol":"BTCUSDT","side":"LONG","ps":"BOTH","qty":2.,"entry":100.}
guard=ns["_tg_stop_coverage"]; rows=ns["_tg_order_rows"]
stop={"symbol":"BTCUSDT","side":"SELL","positionSide":"BOTH","algoId":1,"orderType":"STOP_MARKET",
      "algoStatus":"NEW","closePosition":True,"triggerPrice":"90","quantity":"0"}
assert guard(p1,[],[stop])=="full"
assert guard(p1,[],[dict(stop,orderType="TAKE_PROFIT_MARKET")])=="missing"
assert guard(p1,[],[dict(stop,side="BUY")])=="missing"
assert guard(p1,[],[dict(stop,positionSide="SHORT")])=="missing"
assert guard(p1,[],[dict(stop,closePosition=False,reduceOnly=True,quantity="1")])=="missing"
assert guard(p1,[],[dict(stop,closePosition=False,reduceOnly=True,quantity="2")])=="full"
assert guard(p1,[],[dict(stop,closePosition=False,reduceOnly=True,quantity="1"),
                     dict(stop,algoId=2,closePosition=False,reduceOnly=True,quantity="1")])=="missing"
assert guard(p1,[],[dict(stop,algoStatus="TRIGGERING")])=="unknown"
assert guard(p1,[],[dict(stop,triggerPrice=None)])=="unknown"
assert guard(p1,[],[dict(stop,orderType="TRAILING_STOP_MARKET")])=="unknown"
assert guard(dict(p1,ps="LONG"),[],[dict(stop,positionSide="LONG",closePosition=False,quantity="2")])=="full"
assert rows({"orders":[]},True)==[]
try:rows({"orders":[{"symbol":"BTCUSDT"}]},True)
except ValueError:pass
else:raise AssertionError("malformed order response accepted")
state={};ev=ns["_tg_evaluate"];key="BTCUSDT|LONG|BOTH"
def snapshot(v):
    return {"positions":{key},"checked":{key:v},"uncertain":set(),"untracked":0}
info,alerts=ev(state,snapshot("missing"),100);assert info["status"]=="checking" and not alerts
info,alerts=ev(state,snapshot("full"),160);assert info["status"]=="ok" and not alerts
info,alerts=ev(state,snapshot("missing"),200);assert not alerts
info,alerts=ev(state,None,260);assert info["status"]=="unknown" and not alerts
info,alerts=ev(state,snapshot("missing"),300);assert not alerts
info,alerts=ev(state,snapshot("missing"),420);assert alerts==[("missing",key)] and info["status"]=="warning"
info,alerts=ev(state,snapshot("missing"),540);assert not alerts
info,alerts=ev(state,None,660);assert not alerts and key in state["alerted"]
info,alerts=ev(state,snapshot("full"),780);assert alerts==[("protected",key)]
info,alerts=ev(state,snapshot("missing"),900);assert not alerts
info,alerts=ev(state,snapshot("missing"),1020);assert alerts==[("missing",key)]
info,alerts=ev(state,{"positions":set(),"checked":{},"uncertain":set(),"untracked":0},1140)
assert alerts==[("closed",key)]
# Snapshot is read-only. A position created/changed while reading is inconclusive.
calls=[];pos={"symbol":"BTCUSDT","positionSide":"BOTH","positionAmt":"2","entryPrice":"100"}
positions=[[pos],[dict(pos,positionAmt="1")]]
def req(method,path,**kw):
    calls.append((method,path))
    if "positionRisk" in path:return positions.pop(0)
    if path.endswith("/openAlgoOrders"):return [stop]
    if path.endswith("/openOrders"):return []
    raise AssertionError(path)
ns["bnf_req"]=req;ns["_tg_known_positions"]=lambda *args:{("BTCUSDT","LONG"):[(2.,100.,.01,"BOTH")]}
assert ns["_tg_snapshot"]()["uncertain"]=={key}
assert all(m=="GET" for m,_ in calls)
positions[:]=[[pos],[pos]]
assert ns["_tg_snapshot"]()["checked"]=={key:"full"}
assert "execution_guard" in src and "target=trade_guard_loop" in src
print("PASS: read-only double snapshot, hedge/full stop, TP excluded, malformed/failed read, confirmation/recovery/dedup")
