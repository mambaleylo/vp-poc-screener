"""No exchange calls: exact DLM entry CID and protection-preserving close."""
import re,ast,sys,threading,copy,time,math
from pathlib import Path
p=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
tree=ast.parse(p.read_text()); names={"_dlm_numeric_id","_dlm_fill_remember","_dlm_remember_close_reply","_dlm_entry_answer","_dlm_entry_recover","dlm_bn_place","_dlm_bn_owns","_dlm_bn_close_step","_rbx_finish"}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
for n in nodes:n.decorator_list=[]
events=[];can_save=[True];reply=[None];closing=[False];now=time.time()
ns=dict(math=math,re=re,time=time,_DLM={"orders":[]},_dlm_lock=threading.RLock(),_rbx_lock=threading.RLock(),AUTOTRADE_DRY_RUN=False,
        dlm_save=lambda: events.append("save") is None and can_save[0],rbx_save=lambda:True,
        log_error=lambda *a:None,bnf_order_by_cid=lambda *a:reply[0],bnf_dual=lambda:False,bnf_positions=lambda:{"XUSDT":[{"amt":1,"mark":105,"entry":100,"pside":"BOTH"}]},
        bn_map=lambda *a:("XUSDT",1),bn_fmt=lambda q,step:str(q),_bnf_side_params=lambda *a:{"side":"SELL","reduceOnly":"true"},
        bno_trade_pending=lambda *a:closing[0],close_position_for_mode=lambda *a,**k:events.append("close") or {"ok":False})
def req(method,path,params=None,**kw):events.append((method,path,params));raise TimeoutError()
ns["bnf_req"]=req
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),"exec"),ns)
o={"symbol":"X_USDT","side":1,"status":"OPEN","until":now+3600,"cid":"cid1","cid_ctx":{"bsym":"XUSDT","scl":1,"qty":2,"price":100,"step":.1,"tick":.1,"dual":False}}
# An unknown exact client ID cannot cause a POST, even if the trading loop retries.
assert not ns["dlm_bn_place"](o) and o["cid"]=="cid1"
assert not any(isinstance(e,tuple) and e[0]=="POST" for e in events)
reply[0]={"symbol":"XUSDT","side":"BUY","orderId":5,"clientOrderId":"cid1","status":"EXPIRED","executedQty":"1","origQty":"2","price":"100"}
can_save[0]=False
assert not ns["_dlm_entry_recover"](o) and o["cid"]=="cid1"
can_save[0]=True
assert ns["_dlm_entry_recover"](o) and not o.get("cid") and o["real"]["entry_confirmed_fill"] and o["real"]["id"]=="5"
# Close intent is persisted, protection IDs stay, timeout doesn't repeat MARKET.
trade={"symbol":"X_USDT","side":1,"entry":100,"real":{"bsym":"XUSDT","scl":1,"step":.1,"filled":1,"sl_id":"sl","tp_id":"tp"}}
r=trade["real"];events.clear();reply[0]=None
can_save[0]=False
assert not ns["_dlm_bn_close_step"](trade,{"amt":1,"mark":105,"entry":100,"pside":"BOTH"},now,"TIME_EXIT")
assert not r.get("close_pending") and not any(isinstance(e,tuple) and e[0]=="POST" for e in events)
can_save[0]=True
ns["_dlm_bn_close_step"](trade,{"amt":1,"mark":105,"entry":100,"pside":"BOTH"},now,"TIME_EXIT")
assert r.get("close_pending") and r["sl_id"]=="sl" and r["tp_id"]=="tp"
n=sum(isinstance(e,tuple) and e[0]=="POST" for e in events)
ns["_dlm_bn_close_step"](trade,{"amt":1,"mark":105,"entry":100,"pside":"BOTH"},now+10,"TIME_EXIT")
assert sum(isinstance(e,tuple) and e[0]=="POST" for e in events)==n==1
# RBX cannot settle virtual NO_FILL while an exchange entry is pending.
t={"id":"rbx","symbol":"X_USDT","direction":"LONG","status":"OPEN","entry_pending":True,"real":False}
closing[0]=True
assert not ns["_rbx_finish"](t,{"status":"CLOSED","result":"NO_FILL"})
assert t["status"]=="OPEN" and t["close_pending"]["_waiting_entry"]
closing[0]=False;t.update(real=True,entry_pending=False,entry_real=100)
assert not ns["_rbx_finish"](t,t["close_pending"]) and t["rbx_recheck"] and "close_pending" not in t
assert "close" not in events
print("PASS: DLM unknown entry never resubmitted, partial fill adoption, durable close with protected position; RBX no retroactive NO_FILL")

