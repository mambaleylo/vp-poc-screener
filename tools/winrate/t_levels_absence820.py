"""Exercise actual loop cadence and BNO absence cleanup; no live access."""
import ast, contextlib, threading, unittest
from types import SimpleNamespace
from t_levels_exit820 import SRC, World, MODS, B, H
nodes=[n for n in ast.parse(SRC.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in
       ("emx_loop","smc_loop","htf_loop","cfl_loop","bno_tick","_bno_owned","_level_bn_absence_tick","_level_bn_absence_retry")]
for n in nodes:n.decorator_list=[]
CODE=compile(ast.Module(body=nodes,type_ignores=[]),str(SRC),"exec")
class Finished(BaseException):pass
class Test(unittest.TestCase):
    def drive(self,w,loops=8):
        p="emx" if w.m=="emw" else w.m
        m=w.m; w.g["_"+p.upper()]["loaded"]=True
        w.now=B+H+120
        advances=[]; events=[]; fn=w.g.get("_level_bn_settle")
        def sleep(n):
            if len(advances)>=loops:raise Finished
            advances.append(n)
            if len(advances)>1:w.now+=30 if p=="cfl" else 10
        def wrapped(*args,**kw):
            events.append((w.now,kw.get("absence_only",False),args[1]["id"]))
            return fn(*args,**kw)
        if fn:w.g["_level_bn_settle"]=wrapped
        w.g.update({"time":SimpleNamespace(time=lambda:w.now,sleep=sleep),"heartbeat":lambda n:None,p+"_model":lambda:None,
                    m.upper()+"_ENABLED":False,p.upper()+"_POLL_SEC":10,"live_http":contextlib.nullcontext,
                    "emx_part_tick":lambda:None,"smc_be_tick":lambda:None})
        exec(CODE,w.g)
        try:w.g[p+"_loop"]()
        except Finished:pass
        return events
    def test_actual_loop_absence_retry_all_modules(self):
        for m in MODS:
            with self.subTest(m=m):
                w=World(m);w.g["_BNO"]["pos"].clear();w.rows={}
                events=self.drive(w)
                self.assertEqual(w.t["status"],"CLOSED")
                self.assertEqual(w.closes,[])
                self.assertEqual(w.t["result"],"EXCHANGE_EXIT")
                self.assertEqual(len(events),2)
                self.assertGreaterEqual(events[1][0]-events[0][0],30)
                self.assertTrue(events[1][1])
    def test_foreign_or_virtual_marker_not_polled(self):
        for m in MODS:
            for virtual in (False,True):
                with self.subTest(m=m,virtual=virtual):
                    w=World(m);w.t["model_absent_t"]=B+H+100
                    if virtual:
                        w.t["real"]=False;w.g["_BNO"]["pos"].clear()
                    else:w.rec["mode"]="foreign"
                    events=self.drive(w)
                    self.assertEqual(len(events),0 if virtual else 1)
                    self.assertEqual(w.t["status"],"OPEN")
                    self.assertEqual(w.closes,[])
                    if not virtual:self.assertFalse(w.t.get("model_absent_t"))
    def setup_bno(self,m):
        w=World(m);w.rec.update(qty=5,t=B,partial={"before":5,"qty":2,"cid":"CID"},sl_id="s")
        exec(CODE,w.g)
        w.cancel=[];w.protect=[];w.posts=[]
        w.g.update(_zm_bn_lock=threading.RLock(),AUTOTRADE_DRY_RUN=False,bno_save=lambda:True,
                   bnf_positions=lambda:w.rows,bnf_order_by_cid=lambda *a:None,
                   _bno_safe_cancel=lambda *a:(w.cancel.append(a) or True),
                   _bno_check_protection=lambda *a:w.protect.append(a),
                   bnf_req=lambda *a,**kw:w.posts.append(a))
        w.rows={}
        return w
    def test_partial_absent_retires_only_after_second_snapshot(self):
        for m in MODS:
            with self.subTest(m=m):
                w=self.setup_bno(m)
                w.g["bno_tick"]()
                self.assertIn(w.sym,w.g["_BNO"]["pos"]);self.assertTrue(w.rec.get("miss_t"))
                w.now+=49;w.g["bno_tick"]()
                self.assertFalse(w.cancel);self.assertIn(w.sym,w.g["_BNO"]["pos"])
                w.now+=1;w.g["bno_tick"]()
                self.assertNotIn(w.sym,w.g["_BNO"]["pos"]);self.assertEqual(len(w.cancel),1)
                self.assertEqual((w.protect,w.posts),([],[]))
    def test_partial_reappears_second_read(self):
        for foreign in (False,True):
            with self.subTest(foreign=foreign):
                w=self.setup_bno("emw")
                w.g["bno_tick"]();w.now+=51
                rows=iter(({}, {w.bsym:[{"amt":6 if foreign else 3,"entry":100*w.scale}]}))
                w.g["bnf_positions"]=lambda:next(rows)
                w.g["bno_tick"]()
                self.assertIn(w.sym,w.g["_BNO"]["pos"]);self.assertFalse(w.rec.get("miss_t"))
                self.assertEqual((w.cancel,w.protect,w.posts),([],[],[]))
                w.g["bnf_positions"]=lambda:{}
                w.g["bno_tick"]()
                self.assertTrue(w.rec.get("miss_t"));self.assertFalse(w.cancel)
                w.now+=50;w.g["bno_tick"]();self.assertEqual(len(w.cancel),1)
    def test_partial_reappears_first_read_or_unknown(self):
        w=self.setup_bno("smc");w.g["bno_tick"]();w.now+=51
        w.rows={w.bsym:[{"amt":3,"entry":100*w.scale}]};w.g["bno_tick"]()
        self.assertFalse(w.rec.get("miss_t"));self.assertFalse(w.cancel)
        self.assertEqual((w.protect,w.posts),([],[]))
        def fail():raise OSError("network")
        w.g["bnf_positions"]=fail;w.g["bno_tick"]()
        self.assertFalse(w.cancel);self.assertIn(w.sym,w.g["_BNO"]["pos"])
    def test_healthy_partial_reconciliation_unchanged(self):
        w=self.setup_bno("emw")
        w.rows={w.bsym:[{"amt":3,"entry":100*w.scale}]}
        w.g["bnf_order_by_cid"]=lambda *a:dict(orderId=2,clientOrderId="CID",symbol=w.bsym,side="SELL",executedQty="2",status="FILLED")
        w.g["_bno_verify_stop_target"]=lambda rec:True
        w.g["bno_tick"]();self.assertTrue(w.rec["part_complete"])
        self.assertEqual(len(w.cancel),1);self.assertEqual(w.cancel[0][1],("sl",))
        self.assertEqual((w.posts,w.protect),([],[]));self.assertIn(w.sym,w.g["_BNO"]["pos"])
if __name__=="__main__":unittest.main()

