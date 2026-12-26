import ast, pathlib, threading, copy, sys
p=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
src=ast.parse(p.read_text())
names={"_model_unverified_close","_model_close_notice","_model_exit_record_allowed","_nx_finish","_prx_finish","_nx_real_outcome","_prx_real_outcome","prx_settle","prx_watch_tick","_prx_trade_candles","_prx_live_prices","nx_open","prx_open","prx_entry_open"}
nodes=[n for n in src.body if isinstance(n,ast.FunctionDef) and n.name in names]
for n in nodes: n.decorator_list=[]
events=[]; pending=False; owns=False; close_ok=False; save_ok=True
def save(): events.append("save"); return save_ok
def close(mode,sym,d,trade=None):
    events.append(("close",mode,trade["id"])); return {"ok":close_ok}
def notify(*a,**k): events.append("notify")
ns=dict(TELEGRAM_ALERTS_TRADE_RESULTS=False,_nx_lock=threading.Lock(),_prx_lock=threading.Lock(),nx_save=save,prx_save=save,
        trade_exchange=lambda m,t:t.get("ex","gate"),bno_trade_pending=lambda m,t:pending,bno_has_trade=lambda m,t:owns,
        close_position_for_mode=close,notify_trade_result=notify,log_error=lambda *a:None)
exec(compile(ast.Module(body=nodes,type_ignores=[]),"offline","exec"),ns)
for prefix in ("nx","prx"):
    fn=ns[f"_{prefix}_finish"]; outcome=ns[f"_{prefix}_real_outcome"]
    t={"id":"T1","status":"OPEN","ex":"binance","symbol":"TEST_USDT","direction":"LONG","real":False,"entry_pending":True}
    record={"status":"CLOSED","result":"NO_DATA","r":None}
    pending=True;owns=True;events.clear()
    assert fn(t,record) and t["status"]=="OPEN" and events==["save"]
    pending=False;owns=True;events.clear()
    assert fn(t,record) and t["status"]=="OPEN" and events==["save"]
    t["real"]=True;t["autotrade"]={"status":"OPENED"}
    outcome(t,{"status":"PENDING","ex":"binance"})
    assert t["real"] and t["ex"]=="binance" and t["autotrade"]["status"]=="OPENED"
    # A stale paper result cannot close a confirmed real Binance position.
    events.clear(); assert fn(t,record) and t["status"]=="OPEN" and events==["save"]
    record={"status":"CLOSED","result":"TIME_EXIT","r":None,"r_basis":"actual_entry_strategy_exit"}
    close_ok=False;events.clear()
    assert fn(t,record) and t["status"]=="OPEN" and events[0]=="save" and events[1][0]=="close"
    save_ok=False;events.clear()
    assert fn(t,record) and t["status"]=="OPEN" and events==["save"]
    save_ok=True;close_ok=True;events.clear()
    assert fn(t,record) and t["status"]=="CLOSED" and not t.get("entry_pending")
# Strict routing: Binance price outage cannot cause Gate ticker/candle calls.
ns.update(bn_routed=lambda m:True,bnf_prices=lambda:{},mod_px_map=lambda m: (_ for _ in ()).throw(AssertionError("Gate px")),
          binance_klines=lambda *a:[],get_candles_range=lambda *a: (_ for _ in ()).throw(AssertionError("Gate candles")))
assert ns["_prx_live_prices"]()=={}
assert ns["_prx_trade_candles"]({"ex":"binance","symbol":"T","hour":0},"1h",3600)==[]
print("PASS: pending/adopted acknowledgement, failed save/close, durable retry, strict Binance routing")
