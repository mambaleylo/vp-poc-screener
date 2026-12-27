"""Replay only selected source functions against offline records; no bot startup or exchange."""
import ast
import copy
import math
from pathlib import Path
import sys
import threading
import types
import unittest

tree=ast.parse(Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text())
defs=[]
for f in tree.body:
    if isinstance(f,(ast.FunctionDef,ast.ClassDef)) and f.name in ("dlm_bn_adopt","dlm_real_tick","BinanceError","_tg_order_rows","_tg_order_list","_tg_bool"):
        f.decorator_list=[];defs.append(f)
code=compile(ast.Module(body=defs,type_ignores=[]),"<offline adopt>","exec")
class Snapshot(unittest.TestCase):
    stop=dict(algoId=42,symbol="TESTUSDT",side="SELL",positionSide="BOTH",orderType="STOP_MARKET",algoStatus="NEW",triggerPrice="90",closePosition=True)
    def fixture(self,reply):
        g={"math":math,"time":types.SimpleNamespace(time=lambda:10000.),"_DLM":{"orders":[],"trades":[]},"_BNO":{"pos":{}},"ZONES":{},
           "_dlm_lock":threading.RLock(),"_bno_lock":threading.RLock(),"_zm_bn_records":lambda:[]}
        exec(code,g)
        calls=[]; protective=[]; saved=[]; logs=[]
        entry=dict(orderId=15,symbol="TESTUSDT",side="BUY",type="LIMIT",reduceOnly=False,price="100",origQty="1",clientOrderId="vpdlm1234")
        def req(method,path):
            calls.append((method,path))
            assert method=="GET"
            if path.endswith("/openOrders"): return [entry]
            assert path.endswith("/openAlgoOrders")
            if reply=="BINANCE-1021": raise g["BinanceError"](-1021,"invalid timestamp",400)
            return reply
        g.update(bnf_req=req,log_error=logs.append,bnf_positions=lambda:{},bnf_dual=lambda:False,bnf_symbols=lambda:{"TESTUSDT":{"tick":.1,"step":.01}},
                 _bn_gate_sym=lambda b:("TEST_USDT",1),_dlm_atr_at=lambda *a:2,
                 _dlm_bn_pre_exits=lambda order,px:protective.append((order["id"],px)),dlm_save=lambda:saved.append(1))
        return g,calls,protective,saved,logs
    def test_unknown_does_not_claim_or_send_stop(self):
        for payload in ("BINANCE-1021",None,{},{"code":0},{"orders":None},{"rows":"bad"},{"orders":[],"rows":[self.stop]},
                        {"total":1,"rows":[]},[{}],[self.stop,{}],[dict(self.stop,closePosition=None)],[dict(self.stop,triggerPrice="nan")],
                        [dict(self.stop,algoStatus="TRIGGERING")]):
            with self.subTest(payload=payload):
                g,calls,w,s,_=self.fixture(payload)
                with self.assertRaises((g["BinanceError"],ValueError)): g["dlm_bn_adopt"](10000)
                self.assertEqual(g["_DLM"]["orders"],[]);self.assertFalse(g["_BNO"]["pos"])
                self.assertEqual(w,[]);self.assertEqual(s,[]);self.assertEqual(len(calls),2)
    def test_complete_empty_preserves_preexisting_rearm(self):
        for payload in ([],{"orders":[]},{"rows":[]},{"rows":[],"total":0}):
            with self.subTest(payload=payload):
                g,_,w,s,_=self.fixture(payload)
                self.assertEqual(len(g["dlm_bn_adopt"](10000)),1)
                self.assertEqual(len(g["_DLM"]["orders"]),1);self.assertEqual(len(w),1);self.assertEqual(w[0][1],94)
                self.assertEqual(s,[1])
    def test_known_stop_reused_never_duplicated(self):
        for payload in ([self.stop],{"orders":[self.stop]},{"rows":[self.stop],"total":1}):
            with self.subTest(payload=payload):
                g,_,w,s,_=self.fixture(payload)
                g["dlm_bn_adopt"](10000)
                self.assertEqual(g["_DLM"]["orders"][0]["real"]["pre_sl"],["algo","42"])
                self.assertEqual(w,[]);self.assertEqual(s,[1])
    def test_failed_adopt_does_not_stop_other_known_trade_management(self):
        g,_,w,_,logs=self.fixture("BINANCE-1021")
        known={"id":"fixture-known","status":"OPEN","real":{"ex":"binance","id":"99","sl_id":"known-stop"}}
        managed=[]
        g["_DLM"]["trades"].append(copy.deepcopy(known))
        g.update(DLM_ENABLED=True,AUTOTRADE_DRY_RUN=False,AUTOTRADE_ENABLED_DLM=True,DLM_BINANCE=True,BINANCE_API_KEY="fixture",
                 BINANCE_API_SECRET="fixture",_ADOPT={"t":0},DLM_ADOPT_SEC=600,_dlm_arm=lambda *_:None,
                 dlm_bn_tick=lambda orders,trades:managed.extend(copy.deepcopy(trades)) or False,
                 dlm_boost_settle=lambda:False,dlm_recount_losses=lambda:None,send_telegram=lambda *_a,**_k:None)
        g["dlm_real_tick"]()
        self.assertEqual(managed,[known]);self.assertEqual(g["_DLM"]["orders"],[]);self.assertEqual(w,[])
        self.assertIn("-1021",g["_ADOPT"]["err"]);self.assertTrue(any("dlm binance adopt" in e for e in logs))

if __name__=="__main__": unittest.main()
