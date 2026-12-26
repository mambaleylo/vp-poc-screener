"""Offline critical execution regression: no exchange calls, no trade orders."""
import ast, copy, hashlib, json, math, threading, time, sys
from pathlib import Path
from contextlib import nullcontext
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
tree=ast.parse(src.read_text())
names={"_bno_match_trade","bno_has_trade","bno_trade_pending","_bno_reserved","_bno_adopt","_bno_record_unfilled","_bno_owned","_bno_order_reply",
       "_bn_protect","_bn_resolve_cancel","_bno_active_condition","_bno_check_protection","_bno_market_submit","_bno_migrated_reconcile","_bno_safe_cancel","_bno_safe_close",
       "bnf_positions","trade_exchange","close_position_for_mode"}
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and n.name in names) or (isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="_BNO_TRADE_STORES" for x in n.targets))]
for n in nodes:
    if isinstance(n,ast.FunctionDef):n.decorator_list=[]
class BE(Exception):
    def __init__(self,code=None,net=False):super().__init__("mock exchange error");self.code=code;self.net=net
events=[];tm=[10000];saved=[];can_save=[True];positions={};response=[None];stop_orders=[];close_calls=[]
class Clock:
    @staticmethod
    def time():return tm[0]
    @staticmethod
    def time_ns():return int(tm[0]*1e9)+len(events)
ns=dict(math=math,time=Clock,threading=threading,BinanceError=BE,AUTOTRADE_DRY_RUN=False,_BNO={"pos":{},"loaded":True},_bno_lock=threading.RLock(),
        BN_MIGRATED_MODES=("neuro","cas","rbx"),BN_OTHERS_MODES=("prv","smc","emw","htf","cfl","neuro","cas","rbx"),
        bn_routed=lambda m:True,bn_map_any=lambda s:(s.replace("_",""),1.),bnf_transient=lambda e:getattr(e,"net",False),
        _bn_would_trigger=lambda e:getattr(e,"code",None)==-2021,_tg_bool=lambda v:v is True or str(v).lower()=="true",
        _tg_order_rows=lambda v,algo=False:v if isinstance(v,list) else (_ for _ in ()).throw(ValueError("malformed")),
        _bnf_side_params=lambda s,closing,dual:{"side":("SELL" if s>0 else "BUY") if closing else ("BUY" if s>0 else "SELL"),"reduceOnly":closing},
        bn_fmt=lambda x,step,up=False:str(x),live_http=nullcontext,log_error=lambda *_:None,tg_outbox_push=lambda *a,**kw:events.append(("notice",a)),
        bno_save=lambda:saved.append(copy.deepcopy(ns["_BNO"])) is None and can_save[0],
        bnf_positions=lambda:copy.deepcopy(positions),bnf_order_by_cid=lambda *a:response[0])
for mode,st,lk,sv in [("neuro","_NX","_nx_lock","nx_save"),("prv","_PRX","_prx_lock","prx_save")]:
    ns[st]={"loaded":True,"trades":[]};ns[lk]=threading.RLock();ns[sv]=lambda:True
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(src),"exec"),ns)
# Override extracted network-facing reader with deterministic fake.
raw_read=ns["bnf_positions"];ns["bnf_positions"]=lambda:copy.deepcopy(positions)
def req(method,path,params=None,**kw):
    events.append((method,path,copy.deepcopy(params)))
    if method=="POST":
        raise BE(net=True)
    if path.endswith("openOrders"):return []
    if path.endswith("openAlgoOrders"):return copy.deepcopy(stop_orders)
    raise AssertionError(path)
ns["bnf_req"]=req
def place(bs,s,kind,trig,dual,cid=None):
    events.append(("stop",kind))
    k="a"+str(len(stop_orders)+1)
    stop_orders.append({"symbol":bs,"side":"SELL","positionSide":"BOTH","orderType":kind,"closePosition":True,"algoStatus":"NEW","algoId":k,"clientAlgoId":cid,"triggerPrice":trig,"workingType":"CONTRACT_PRICE"})
    return "algo",k
ns["bnf_place_cond"]=place
ns["bnf_cancel"]=lambda *a:events.append(("cancel",a)) is None
mk=lambda mode,tid:{"mode":mode,"bsym":"XUSDT","scl":1.,"side":1,"qty":2.,"entry":100.,"tick":.1,"step":.1,"sl_px":90.,"tp_px":120.,"dual":False,
                    "t":tm[0],"pending":"cid-"+tid,"trade_id":tid}
for mode,store in [("neuro","_NX"),("prv","_PRX")]:
    ns["_BNO"]["pos"]={};positions.clear();stop_orders.clear();response[0]=None;events.clear();saved.clear()
    tr={"id":"t-"+mode,"symbol":"X_USDT","direction":"LONG","status":"OPEN","real":False,"ex":"binance","entry_pending":True}
    ns[store]["trades"]=[tr]
    rec=mk(mode,tr["id"])
    can_save[0]=False
    assert ns["_bno_market_submit"]("X_USDT",copy.deepcopy(rec))["status"]=="ERROR" and not events
    assert not ns["_BNO"]["pos"]
    can_save[0]=True
    status=ns["_bno_market_submit"]("X_USDT",rec)
    assert status["status"]=="PENDING" and saved[-1]["pos"]["X_USDT"]["pending"]==rec["pending"]
    assert ns["bno_trade_pending"](mode,tr)
    assert sum(e[0]=="POST" for e in events)==1
    # Lost acknowledgement did fill: confirm by exact CID and owned size.
    positions["XUSDT"]=[{"amt":2.,"entry":100.,"pside":"BOTH"}]
    response[0]={"status":"FILLED","executedQty":"2","avgPrice":"100","clientOrderId":rec["pending"],"symbol":"XUSDT","orderId":17,"updateTime":tm[0]*1000}
    ns["_bno_migrated_reconcile"]("X_USDT",rec)
    assert tr["real"] and tr["ex"]=="binance" and not ns["bno_trade_pending"](mode,tr)
    assert tr["entry_order_id"]=="17" and rec.get("sl_id") and rec.get("tp_id")
    assert sum(e[0]=="POST" for e in events)==1, "recovery sent a second market order"
    assert not ns["bno_has_trade"](mode,dict(tr,id="other"))
    # close timeout must leave protection and record, no duplicate or cancel.
    response[0]=None;before=len([e for e in events if e[0]=="cancel"])
    result=ns["_bno_safe_close"](mode,"X_USDT","LONG",trade=tr)
    assert not result["ok"] and rec.get("sl_id") and rec.get("tp_id") and rec.get("close_cid")
    npost=sum(e[0]=="POST" for e in events)
    result=ns["_bno_safe_close"](mode,"X_USDT","LONG",trade=tr)
    assert not result["ok"] and sum(e[0]=="POST" for e in events)==npost
    assert len([e for e in events if e[0]=="cancel"])==before
    positions.clear()
    result=ns["_bno_safe_close"](mode,"X_USDT","LONG",trade=tr)
    assert not result["ok"] and "X_USDT" in ns["_BNO"]["pos"]
    assert len([e for e in events if e[0]=="cancel"])==before
    tm[0]+=6
    assert ns["_bno_safe_close"](mode,"X_USDT","LONG",trade=tr)["ok"]
    assert "X_USDT" not in ns["_BNO"]["pos"]
# A confirmed old orphan is protected rather than closed just for lost ACK.
rec=mk("neuro",None) if False else mk("neuro","orphan")
rec.pop("trade_id");rec["lost_ack"]=True;ns["_BNO"]["pos"]={"X_USDT":rec};positions["XUSDT"]=[{"amt":2.,"entry":100.}]
response[0]={"status":"FILLED","executedQty":"2","avgPrice":"100","clientOrderId":rec["pending"],"orderId":1,"updateTime":tm[0]*1000};events.clear();stop_orders.clear()
ns["_bno_migrated_reconcile"]("X_USDT",rec)
assert not any(e[0]=="POST" for e in events) and rec.get("sl_id")
# Malformed API 200 must not be read as no positions.
ns["bnf_any"]=lambda *a:None
try:raw_read()
except RuntimeError:pass
else:raise AssertionError("malformed response represented as zero positions")
print("PASS: durable entry, exact lost-ACK adoption (Neuro and legacy P/R), no duplicate market order, no stop cancellation before confirmed close, old orphan protected, malformed response")

