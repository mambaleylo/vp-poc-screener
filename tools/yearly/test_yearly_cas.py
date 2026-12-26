#!/usr/bin/env python3
"""Fast synthetic/offline unit checks; no LightGBM fit, API or real trades."""
import importlib.util
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest
import threading
import numpy as np

P=Path(__file__).resolve().with_name("yearly_cas.py")
spec=importlib.util.spec_from_file_location("candidate",P)
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)

class TestCAS(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(c.next_month(c.stamp("2026-09-28T22:00:00Z")),c.stamp("2026-10-01"))
        self.assertEqual(c.next_month(c.stamp("2026-12-28")),c.stamp("2027-01-01"))

    def test_replay(self):
        T=np.array([100,100,100,101,100+2*c.HOUR])
        SY=np.array([1,2,1,3,1])
        SD=np.array([1,1,1,-1,1])
        R=np.array([1.,2.,9.,-1.,3.]);K=np.array([2,2,2,1,1])
        S=np.array([.8,.9,.1,.7,.6])
        tr=c.replay(T,SY,SD,R,K,S,np.ones(5,bool),cap=2)
        self.assertEqual([x[-1] for x in tr],[1,0,3,4])
        m=c.metrics(tr)
        self.assertEqual(m["n"],4); self.assertEqual(m["total"],5.)
        self.assertEqual(m["dd"],1.);self.assertEqual(m["streak"],1)

    def test_quality(self):
        old={"n":20,"avg":.2,"total":4.,"dd":3.,"streak":3}
        self.assertFalse(c.holdout_gate(old,dict(old,avg=.3,total=6.),.995))
        self.assertTrue(c.holdout_gate(old,dict(old,n=5),.995))
        self.assertTrue(c.holdout_gate(old,dict(old,avg=-.1,total=-2.),.995))
        self.assertTrue(c.holdout_gate(old,dict(old,dd=9.),.995))

    def test_strict_data(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"A.csv"
            t=c.stamp("2026-01-01")
            path.write_text("\n".join(f"{t+i*c.HOUR},1,2,.5,1.5,1" for i in range(310)))
            x=c.load_candles(path,t+305*c.HOUR)
            self.assertEqual(len(x),305)
            path.write_text(path.read_text()+f"\n{t},1,2,.5,1.5,1")
            with self.assertRaises(RuntimeError): c.load_candles(path,t+315*c.HOUR)

    def test_ast_no_import(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"x.py"
            path.write_text('raise Exception("must never execute top-level")\ndef foo(x):\n    return x + 2\n')
            self.assertEqual(c.only_functions(path,["foo"],{})["foo"](3),5)

    def test_parity_fixture_walks_current_bot_without_exchange(self):
        bot=P.parents[2]/"vp_poc_screener.py"
        env=c.cascade_runtime(bot,(5,10,14,20,28))
        t=c.HOUR
        tr=dict(symbol="TEST",side=1,direction="LONG",entry=None,hour=t,
                until=t+48*c.HOUR,hold=48,sl=95.,take_r=2.5,
                part_r=.7,part_f=.33,real=False,status="OPEN")
        bars=[dict(time=t+i*c.HOUR,open=100.,high=101.,low=99.,close=100.) for i in range(48)]
        env.update(_CAS={"trades":[tr]},_cas_lock=threading.Lock(),PRX_FEE=.001,PRX_FUND=.0003,
                   _cas_trade_candles=lambda *a:bars,trade_exchange=lambda *a:"binance",
                   _cas_close_confirmed=lambda trade,why:not trade["real"],log_error=self.fail,
                   cas_save=lambda:None,notify_trade_result=lambda *a,**kw:None)
        env["cas_settle"](tr["until"])
        self.assertEqual((tr["status"],tr["result"],tr["r"],tr["t_out"]),
                         ("CLOSED","TIME_EXIT",-.032,tr["until"]))

    def test_missing_model_reports_and_no_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            repo=Path(td)/"repo"; repo.mkdir(); out=Path(td)/"out"
            m=subprocess.run([sys.executable,str(P),"--repo",str(repo),"--data",str(repo),"--out",str(out),"--cut-at","2027-01-01"],capture_output=True,text=True)
            self.assertEqual(m.returncode,3)
            self.assertFalse((out/"vp_cas_model.json").exists())
            self.assertFalse(json.loads((out/"cas_report.json").read_text())["ok"])

if __name__=="__main__":
    unittest.main(verbosity=2)
