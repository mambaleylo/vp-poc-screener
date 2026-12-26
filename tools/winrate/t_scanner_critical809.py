"""S01/S02 safety regression (actual AST functions, sockets forbidden, no bot imports)."""
import pathlib,ast,sys,math
from unittest.mock import patch
src=pathlib.Path(sys.argv[1]).read_text()
tree=ast.parse(src)
def run(names,body):
    nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names.split()]
    # Baseline lacks helper(s); the safety assertion still exercises actual old scanner.
    env=globals().copy()
    with patch('socket.socket',side_effect=AssertionError("network forbidden")):
        exec(compile(ast.Module(body=nodes,type_ignores=[]),sys.argv[1],'exec'),env)
        exec(body,env)
run("_model_real_data_warning _model_entry_facts _confirmed_model_exit _model_exit_record_allowed _model_unverified_close _model_close_notice _nx_finish _nx_open_count nx_settle _prx_finish prx_settle",r"""
from types import SimpleNamespace
from contextlib import nullcontext
from unittest.mock import Mock
start=1900800000; _nx_lock=_prx_lock=_bno_lock=nullcontext()
nx_save=prx_save=lambda:True
TELEGRAM_ALERTS_TRADE_RESULTS=False
log_error=print
bno_trade_pending=lambda *a:False
trade_exchange=lambda *a:"binance"
_bno_match_trade=lambda rec,mode,t: bool(rec and rec["id"]==t["id"])
bn_map_any=lambda *a:("TESTUSDT",1)
bnf_positions=lambda:{"TESTUSDT":[{"amt":1}]}
NX_FEE=PRX_FEE=.001; NX_FUND=PRX_FUND=.0003
notify_trade_result=Mock()
close_position_for_mode=Mock(return_value={"ok":True})
def setup(mode,ft,hold=12,soft=0):
    t={"tf":1,"id":"test","real":True,"ex":"binance","status":"PENDING","symbol":"TEST_USDT","direction":"LONG","side":1,
       "hour":start,"entry":None,"entry_real":99.,"entry_real_t":ft,"entry_order_id":"verified-by-client-id","until":start+12*3600,
       "risk":4.0,"atr":2.0,"hold":hold,"take_r":2.,"lim_atr":0.5,"wait":3,"lv":99.0}
    if soft:t["soft"]=soft
    globals()["_NX" if mode=="neuro" else "_PRX"]={"trades":[t]}
    globals()["_BNO"]={"loaded":True,"pos":{"TEST_USDT":{"id":t["id"],"mode":mode,"entry_id":"verified-by-client-id","entry_t":ft,"entry_px_verified":True,"entry_time_verified":True,"entry":99.,"scl":1,"bsym":"TESTUSDT","side":1}}}
    close_position_for_mode.reset_mock()
    return t
def bar(h,lo,hi=101,cl=100):return dict(time=start+h*3600,open=100,high=hi,low=lo,close=cl)
for mode,settle in [("neuro",nx_settle),("prv",prx_settle)]:
    t=setup(mode,start+3900)
    history=[bar(0,99.5),bar(1,98.5),bar(2,99.5),bar(3,99.5)]
    _nx_trade_candles=_prx_trade_candles=lambda *a:[history[0],history[2],history[3]]
    settle(start+4*3600+60)
    assert close_position_for_mode.call_count==0 and t["status"]!="CLOSED",("missing fill hour",mode,t)
    t=setup(mode,start+45*60)
    _nx_trade_candles=_prx_trade_candles=lambda *a:[bar(0,99,108)]
    settle(start+3600+60)
    assert close_position_for_mode.call_count==0 and t["status"]!="CLOSED",("pre-fill wick",mode,t)
    # Existing hypothetical pending closure must NOT be replayed after the patch.
    pending="_nx_close_pending" if mode=="neuro" else "_prx_close_pending"
    t[pending]={"status":"CLOSED","result":"NO_FILL","r":None,"t_out":start+3*3600}
    settle(start+4*3600+60)
    assert close_position_for_mode.call_count==0 and pending not in t and t.get("paper_outcome",{}).get("result")=="NO_FILL"
    # A valid actual deadline is not delayed by missing candles.
    t=setup(mode,start+45*60,hold=1)
    _nx_trade_candles=_prx_trade_candles=lambda *a:[]
    settle(start+3600+60)
    assert close_position_for_mode.call_count==1 and t.get("result")=="TIME_EXIT" and t["r"] is None, ("actual deadline",mode,t)
    # Unknown/mismatched owner cannot close a position, even at the deadline.
    t=setup(mode,start+45*60,hold=1); _BNO["pos"]["TEST_USDT"]["id"]="another"
    settle(start+3600+60)
    assert close_position_for_mode.call_count==0
    # Exchange SL/TP or manual exit: two independent successful absence reads after BNO released owner; no market close.
    t=setup(mode,start+45*60);_BNO["pos"]={}; bnf_positions=lambda:{}
    settle(start+3600+60);settle(start+3600+61)
    assert t["status"]!="CLOSED"
    settle(start+3600+66)
    assert t.get("result")=="EXCHANGE_EXIT" and t["r"] is None and close_position_for_mode.call_count==0
print("S01: missing fill, pre-fill wick, pending replay, real time exit, ownership, exchange absence passed for Neuro/P/R")
# Real soft close belongs to the P/R strategy; only same-venue confirmed post-fill candle closes are eligible.
t=setup("prv",start+45*60,soft=1)
binance_klines=lambda *a:[bar(0,95,108,97)]
prx_settle(start+3600+60)
assert t.get("result")=="STOP_CLOSE" and close_position_for_mode.call_count==1 and t["r"] is None
# A hole in bar history cannot manufacture a closing signal on an unknown path.
t=setup("prv",start+45*60,soft=1)
binance_klines=lambda *a:[bar(0,99,108,101),bar(2,95,108,97)]
prx_settle(start+3*3600+60)
assert close_position_for_mode.call_count==0
print("S01: confirmed P/R soft close still works; gap does not invent a soft close")
# Legacy trade metadata repaired only from the exact BNO record that owns it.
t=setup("neuro",start+45*60,hold=1)
for k in ("entry_real","entry_real_t","entry_order_id"):t.pop(k,None)
_BNO["pos"]["TEST_USDT"].update(entry_px_verified=True,entry_id="verified",entry_t=start+45*60,entry=99.,scl=1,entry_time_verified=False)
bnf_order=lambda b,oid: {"symbol":b,"side":"BUY","orderId":oid,"executedQty":"1","avgPrice":"99","updateTime":(start+45*60)*1000}
nx_settle(start+3600+60)
assert close_position_for_mode.call_count==1 and t.get("result")=="TIME_EXIT" and t["entry_order_id"]=="verified"
t=setup("neuro",start+45*60,hold=1)
for k in ("entry_real","entry_real_t","entry_order_id"):t.pop(k,None)
_BNO["pos"]["TEST_USDT"].update(entry_time_verified=False,entry_t=start-3600)
bnf_order=lambda *a: None
nx_settle(start+3600+60)
assert close_position_for_mode.call_count==0 and t.get("real_data_err") and t["status"]!="CLOSED"
print("S01: exact BNO legacy recovery and visible unresolved legacy guard passed")
""")
run("_dlm_off _dlm_grid _dlm_hit _dlm_cu_check _dlm_arm",r"""
from types import SimpleNamespace
from contextlib import nullcontext
from unittest.mock import Mock
t=1900800000;now=t+1800;time=SimpleNamespace(time=lambda:now)
_dlm_lock=nullcontext();DLM_BINANCE=True
DLM_ARM_ATR=1;DLM_THROUGH_ATR=.5;DLM_PRIO=False
_dlm_prices=lambda *_:{"TEST_USDT":100.3}
dlm_real_place=Mock();_dlm_bump=lambda *a:[];log_error=print
bn_closed=lambda *a:[]
for label,rows,eligible in [("untouched",[dict(time=t,low=100.2,high=102)],True),("touched",[dict(time=t,low=99,high=102)],False),("unknown",[],False),("wrong hour",[dict(time=t-3600,low=101,high=102)],False),("malformed",[dict(time=t,low=float('nan'),high=102)],False)]:
    o=dict(id="test",symbol="TEST_USDT",bs=14400,t0=t,until=t+14400*4,lv=100,atr=1.,status="OPEN",real=None,side=1,cu=True,from_cu=True)
    _DLM={"orders":[o],"trades":[]}
    binance_klines=Mock(return_value=rows)
    dlm_real_place.reset_mock()
    _dlm_cu_check(); _dlm_arm(now)
    assert bool(dlm_real_place.call_count)==eligible,(label,o,dlm_real_place.call_count)
# A previously clear recovered order must still be checked immediately before arming:
o=dict(id="test",symbol="TEST_USDT",bs=14400,t0=t,until=t+14400*4,lv=100,atr=1.,status="OPEN",real=None,side=1,cu=True,from_cu=True)
_DLM={"orders":[o],"trades":[]}
binance_klines=Mock(side_effect=[[dict(time=t,low=100.2,high=102)],[dict(time=t,low=99,high=102)]])
dlm_real_place.reset_mock()
_dlm_cu_check();_dlm_arm(now)
assert dlm_real_place.call_count==0 and o.get("cu")
print("S02: untouched, touched, unknown, wrong hour, malformed, touched after replay passed")
""")

