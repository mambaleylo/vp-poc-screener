"""Offline network-journal regression: actual read entry points, API and log.
No bot startup, credentials, network, orders or state files."""
import ast, sys, math, re, threading, unittest, copy
from collections import deque
from pathlib import Path
from types import SimpleNamespace

src=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
tree=ast.parse(src)
names={"_NETWORK_ERROR_MARKERS","_ERR_MODULES","_ERR_PROCESS","_ERR_CAUSES","_ERR_MODE_LABELS",
       "_LVL_INFO","_LVL_WARN","_journal_known_outcome","log_level","error_to_russian","_errors_with_ru","log_error",
       "_journal_network_recovered","_journal_positions_recovered","_journal_candles_recovered",
       "binance_recent","bnf_positions","dlm_bn_tick","api_errors"}
nodes=[]
for n in tree.body:
    if isinstance(n, ast.FunctionDef) and n.name in names:
        n=copy.deepcopy(n); n.decorator_list=[]; nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):
        nodes.append(n)
CODE=compile(ast.Module(body=nodes,type_ignores=[]),"<offline journal>","exec")
P="dlm binance positions: Binance 0: нет связи: Connection reset by peer"
C="binance 1m TESTUSDT: Connection aborted"
O="dlm binance order TEST_USDT: Binance 0: нет связи: Connection reset"
H="binance 1m TESTUSDT: emergency SL placement ALSO failed: Read timed out"

class Res:
    def __init__(self,rows,status=200):self.rows=rows;self.status_code=status
    def json(self):return self.rows
class Cases(unittest.TestCase):
    def setUp(self):
        self.now=1800000000.
        self.calls=[];self.notes=[]
        self.g=dict(math=math,re=re,time=SimpleNamespace(time=lambda:self.now),state_lock=threading.Lock(),
                    STATE={"errors":deque(maxlen=30)},_BN_ERRORS=deque(maxlen=400),_network_note=self.notes.append,
                    _BN_REC={},_BN_MISS={},AUTOTRADE_DRY_RUN=False,
                    _dlm_bn_fills=lambda now:False,jsonify=lambda v:v)
        exec(CODE,self.g)
        self.g["bnf_any"]=lambda *a:[]
    def log(self,msg,advance=1):
        self.g["log_error"](msg);r=self.g["STATE"]["errors"][-1];self.now+=advance
        return r
    def get(self,rows,status=200):
        def request(url,params,timeout):
            self.calls.append((url,params.copy(),timeout))
            return Res(rows,status)
        self.g["requests"]=SimpleNamespace(get=request)
    def read(self,symbol="TEST_USDT"):
        return self.g["binance_recent"](symbol,self.now-180)
    def candle(self,t=None,lo=95,hi=105):
        return [int((self.now-60 if t is None else t)*1000),100,hi,lo]
    def recovered(self,r,kind=None):
        self.assertIn("resolved_t",r)
        if kind:self.assertEqual(r["resolution"],kind)
    def not_recovered(self,r):self.assertNotIn("resolved_t",r)

    def test_dlm_real_failed_then_confirmed_empty(self):
        def fail(*a):raise TimeoutError("Connection reset by peer")
        self.g["bnf_any"]=fail
        self.assertFalse(self.g["dlm_bn_tick"]([],[]))
        r=self.g["STATE"]["errors"][-1]
        self.assertEqual(r["lvl"],"warn");self.not_recovered(r);self.now+=5
        self.g["bnf_any"]=lambda *a:[]
        self.assertFalse(self.g["dlm_bn_tick"]([],[]))
        self.recovered(r,"positions")
        self.assertEqual(r["lvl"],"warn")
        self.assertIn("Connection reset",r["msg"])
        self.assertEqual(self.g["api_errors"]()["errors"][-1]["resolution"],"positions")
        self.assertEqual(len(self.notes),1)

    def test_independent_position_and_candle_and_order(self):
        p,c,o,h=(self.log(x) for x in (P,C,O,H))
        self.g["bnf_any"]=lambda *a:[{"symbol":"TESTUSDT","positionAmt":"1","entryPrice":"100","positionSide":"BOTH"}]
        self.g["dlm_bn_tick"]([],[])
        self.recovered(p,"positions")
        for x in (c,o,h):self.not_recovered(x)
        self.get([self.candle()])
        self.assertEqual(self.read(),(95.,105.))
        self.recovered(c,"candles")
        for x in (o,h):self.not_recovered(x)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(len(self.g["_BN_ERRORS"]),4)
        self.assertEqual(len(self.g["STATE"]["errors"]),4)
        self.assertEqual(len(self.notes),4)

    def test_concurrent_new_failure_not_removed(self):
        old=self.log(P);start=self.now
        def during(*a):
            self.now+=1;self.log(P)
            return []
        self.g["bnf_any"]=during
        self.g["dlm_bn_tick"]([],[])
        self.recovered(old,"positions")
        self.not_recovered(self.g["STATE"]["errors"][-1])
        self.now+=1;self.g["bnf_any"]=lambda *a:[]
        self.g["dlm_bn_tick"]([],[])
        self.recovered(self.g["STATE"]["errors"][-1],"positions")

    def test_bad_position_never_recovers(self):
        for rows in (None,{"error":1},[{"symbol":"TESTUSDT"}],[{"symbol":"TESTUSDT","positionAmt":"nan"}],
                     [{"symbol":"TESTUSDT","positionAmt":"1","entryPrice":"0"}],
                     [{"symbol":"TESTUSDT","positionAmt":"1","entryPrice":"nan"}],
                     [{"symbol":"TESTUSDT","positionAmt":"-1","entryPrice":"100","positionSide":"LONG"}]):
            with self.subTest(rows=rows):
                r=self.log(P);self.g["bnf_any"]=lambda *a:rows
                self.g["dlm_bn_tick"]([],[]);self.not_recovered(r)

    def test_public_fail_then_real_same_symbol_success(self):
        def fail(*a,**k):self.calls.append("fail");raise TimeoutError("Read timed out")
        self.g["requests"]=SimpleNamespace(get=fail)
        self.assertIsNone(self.read())
        r=self.g["STATE"]["errors"][-1];self.assertEqual(r["lvl"],"warn")
        self.now+=16
        self.get([self.candle()])
        self.assertEqual(self.read(),(95.,105.));self.recovered(r,"candles")
        self.assertEqual(len(self.calls),2)

    def test_cache_or_other_symbol_is_not_recovery(self):
        self.get([self.candle()]);self.assertEqual(self.read(),(95.,105.))
        r=self.log(C,0)
        self.assertEqual(self.read(),(95.,105.));self.assertEqual(len(self.calls),1)
        self.not_recovered(r)
        self.read("OTHER_USDT");self.not_recovered(r)
        self.assertEqual(len(self.calls),2)

    def test_empty_stale_invalid_candles_and_http_are_not_recovery(self):
        for rows,status in (([],200),([self.candle(t=self.now-500)],200),
                            ([self.candle(lo=110)],200),([self.candle(lo=float("nan"))],200),
                            ({"code":-1000},503),([["broken"]],200)):
            with self.subTest(rows=rows,status=status):
                self.now+=30;self.g["_BN_REC"].clear();self.g["_BN_MISS"].clear()
                r=self.log(C)
                self.get(rows,status);self.read();self.not_recovered(r)

    def test_1000_alias_not_same_request(self):
        r=self.log(C);alias=self.log("binance 1m 1000TESTUSDT: Read timed out")
        def req(url,params,timeout):
            return Res({"code":-1121},400) if params["symbol"]=="TESTUSDT" else Res([self.candle(lo=95000,hi=105000)])
        self.g["requests"]=SimpleNamespace(get=req)
        self.assertEqual(self.read(),(95.,105.))
        self.not_recovered(r);self.recovered(alias,"candles")

    def test_diagnostic_busy_lock_or_hook_failure_does_not_change_results(self):
        p=self.log(P);c=self.log(C)
        self.g["state_lock"].acquire()
        try:
            self.g["dlm_bn_tick"]([],[]);self.get([self.candle()]);self.assertEqual(self.read(),(95.,105.))
        finally:self.g["state_lock"].release()
        self.not_recovered(p);self.not_recovered(c)
        def bad(*args):raise RuntimeError("synthetic journal issue")
        self.g["_journal_candles_recovered"]=self.g["_journal_positions_recovered"]=bad
        self.now+=10;self.get([self.candle()]);self.assertEqual(self.read(),(95.,105.))
        self.assertFalse(self.g["dlm_bn_tick"]([],[]))
        self.assertEqual(len(self.g["STATE"]["errors"]),2)

    def test_time_dry_run_and_unknown_prefix_are_conservative(self):
        r=self.log(P);self.g["AUTOTRADE_DRY_RUN"]=True
        self.g["dlm_bn_tick"]([],[]);self.not_recovered(r)
        self.g["_journal_network_recovered"]("dlm binance positions: ",self.now+10,"positions");self.not_recovered(r)
        self.g["_journal_network_recovered"]("dlm binance order TEST_USDT: ",self.now,"positions");self.not_recovered(r)
        self.assertIn("Чтение позиций",r["ru"])
        c=self.log(C);self.assertIn("Свечи Binance 1м · TEST",c["ru"])
        self.assertIn("если повторяется",c["ru"])

if __name__=="__main__":unittest.main()
