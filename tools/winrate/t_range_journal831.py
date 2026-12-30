"""Replay real range-read entry point with fake HTTP; no live bot or network."""
import ast, sys, math, re, threading, unittest, copy
from pathlib import Path
from collections import deque
from types import SimpleNamespace
src=Path(sys.argv.pop(1)).read_text()
names={"_NETWORK_ERROR_MARKERS","_ERR_MODULES","_ERR_PROCESS","_ERR_CAUSES","_ERR_MODE_LABELS",
       "_LVL_INFO","_LVL_WARN","_journal_known_outcome","log_level","error_to_russian","log_error",
       "_journal_network_recovered","_journal_range_recovered","binance_klines"}
nodes=[]
for n in ast.parse(src).body:
    if isinstance(n,ast.FunctionDef) and n.name in names:
        nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):
        nodes.append(n)
CODE=compile(ast.Module(body=nodes,type_ignores=[]),"<offline>", "exec")
class Res:
    def __init__(self,rows,status=200):self.rows=rows;self.status_code=status
    def json(self):return self.rows
class Cases(unittest.TestCase):
    def setUp(self):
        self.now=1800000000
        self.calls=[]; self.notes=[]
        self.g=dict(math=math,re=re,time=SimpleNamespace(time=lambda:self.now),
                    state_lock=threading.Lock(),STATE={"errors":deque(maxlen=30)},
                    _BN_ERRORS=deque(maxlen=400),_network_note=self.notes.append)
        exec(CODE,self.g)
    def log(self,msg):
        self.g["log_error"](msg);row=self.g["STATE"]["errors"][-1];self.now+=1;return row
    def read(self,rows=None,sym="TEST_USDT",interval="1h",status=200,start=1799992800,end=1800000000, during=None):
        def get(url,params,timeout):
            self.calls.append((url,params,timeout))
            if during:during()
            if isinstance(rows,Exception):raise rows
            return Res(rows,status)
        self.g["requests"]=SimpleNamespace(get=get)
        return self.g["binance_klines"](sym,interval,start,end)
    def candle(self,t=1799996400,op=100,hi=105,lo=95,close=101):
        return [t*1000,op,hi,lo,close]
    def test_timeout_followed_by_success(self):
        self.assertEqual(self.read(TimeoutError("Read timed out")),[])
        row=self.g["STATE"]["errors"][-1];self.now+=1
        self.assertIn("TESTUSDT 1h:",row["msg"])
        self.assertEqual(row["lvl"],"warn")
        self.assertEqual(self.read([self.candle()]),[dict(time=1799996400,open=100.,high=105.,low=95.,close=101.)])
        self.assertEqual(row.get("resolution"),"range_candles")
        self.assertEqual(len(self.calls),2);self.assertEqual(len(self.notes),1)
    def test_other_interval_symbol_or_real_error_untouched(self):
        rows=[self.log(x) for x in ("binance klines TESTUSDT 4h: Read timed out",
          "binance klines OTHERUSDT 1h: Read timed out","binance 1m TESTUSDT: Read timed out",
          "binance klines TESTUSDT 1h: SL placement ALSO failed: Read timed out",
          "binance klines TESTUSDT 1h: invalid response")]
        self.read([self.candle()])
        self.assertTrue(all("resolved_t" not in x for x in rows))
    def test_legacy_only_same_symbol_with_explicit_uncertainty(self):
        old=self.log("binance klines TESTUSDT: Read timed out")
        other=self.log("binance klines OTHERUSDT: Read timed out")
        self.read([self.candle()])
        self.assertEqual(old.get("resolution"),"range_legacy")
        self.assertNotIn("resolved_t",other)
    def test_invalid_empty_outside_range_and_duplicate_not_recovered(self):
        for rows,status in (([],200),([self.candle(1799989200)],200),
                            ([self.candle(op=float("nan"))],200),([self.candle(lo=110)],200),
                            ([self.candle(),self.candle()],200),([self.candle()],503),({"code":-1000},200)):
            row=self.log("binance klines TESTUSDT 1h: Read timed out")
            self.read(rows,status=status)
            self.assertNotIn("resolved_t",row)
    def test_old_historical_window_valid(self):
        row=self.log("binance klines TESTUSDT 1h: Read timed out")
        self.read([self.candle(3600)],start=3600,end=7200)
        self.assertEqual(row.get("resolution"),"range_candles")
    def test_newer_failure_during_request_untouched(self):
        old=self.log("binance klines TESTUSDT 1h: Read timed out")
        def during():
            self.now+=1;self.log("binance klines TESTUSDT 1h: Read timed out")
        self.read([self.candle()],during=during)
        self.assertEqual(old.get("resolution"),"range_candles")
        self.assertNotIn("resolved_t",self.g["STATE"]["errors"][-1])
    def test_busy_or_broken_diagnostics_keep_candles(self):
        row=self.log("binance klines TESTUSDT 1h: Read timed out")
        self.g["state_lock"].acquire()
        try:self.assertEqual(len(self.read([self.candle()])),1)
        finally:self.g["state_lock"].release()
        self.assertNotIn("resolved_t",row)
        def fail(*a):raise RuntimeError()
        self.g["_journal_range_recovered"]=fail
        self.assertEqual(len(self.read([self.candle()])),1)
        self.assertEqual(len(self.notes),1)
if __name__=="__main__":unittest.main()
