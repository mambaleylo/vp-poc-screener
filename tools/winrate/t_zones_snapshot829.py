"""Strong zones: real snapshot/arming diagnostic lifecycle, offline only."""
import ast,math,re,sys,threading,unittest,copy
from collections import deque
from pathlib import Path
from types import SimpleNamespace
src=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
tree=ast.parse(src)
names={"_zm_bn_snapshot","_zm_bn_arm","_zm_bn_note","_tg_order_list",
       "_journal_network_recovered","_journal_known_outcome","log_level","error_to_russian",
       "_errors_with_ru","log_error","_NETWORK_ERROR_MARKERS","_ERR_MODULES","_ERR_PROCESS","_ERR_CAUSES",
       "_ERR_MODE_LABELS","_LVL_INFO","_LVL_WARN"}
code=compile(ast.Module(body=[n for n in tree.body if
    isinstance(n,ast.FunctionDef) and n.name in names or
    isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id in names for x in n.targets)],type_ignores=[]),"<strong zones fixture>","exec")
WAIT="Binance: не удалось проверить позиции и ордера: Binance 0: нет связи: Read timed out"
ACTUAL="strong zones Binance monitor DEMO_USDT: emergency SL placement ALSO failed: Read timed out"
SYM="DEMO_USDT"
class Checks(unittest.TestCase):
    def setUp(self):
        self.now=1800000000.
        self.rows=deque(maxlen=30); self.calls=[];self.orders=[];self.algos=[];self.pos={}
        self.g=dict(math=math,re=re,time=SimpleNamespace(time=lambda:self.now),state_lock=threading.Lock(),
                    STATE={"errors":self.rows},_BN_ERRORS=deque(maxlen=400),_network_note=lambda _:None,
                    BINANCE_API_KEY="fixture",BINANCE_API_SECRET="none",
                    _zm_bn_prices=lambda syms:{s:100. for s in syms},bn_map_any=lambda s:("DEMOUSDT",1.),
                    bnf_positions=self.positions,bnf_req=self.req,zones_arm_dist=lambda *a,**kw:2.,
                    _zm_bn_place=self.place,_zm_bn_cancel=self.cancel,_zm_bn_cleanup=self.cleanup,
                    zones_save=self.save)
        exec(code,self.g)
    def positions(self):
        self.calls.append("positions")
        if isinstance(self.pos,Exception):raise self.pos
        return self.pos
    def req(self,m,p):
        self.assertEqual(m,"GET");self.calls.append(p)
        v=self.orders if p.endswith("/openOrders") else self.algos
        if isinstance(v,Exception):raise v
        return v
    def place(self,*a):self.calls.append("place");return True
    def cancel(self,*a,**k):self.calls.append("cancel");return True
    def cleanup(self,*a):self.calls.append("cleanup");return True
    def save(self):self.calls.append("save");return True
    def check(self):
        v=self.g["_zm_bn_snapshot"]([SYM]); self.now+=10;return v
    def old_trade(self):
        return dict(symbol=SYM,direction="SHORT",zm=True,real=None,
                    status="PENDING",legs=[dict(lim=110,fill=None)],autotrade=dict(status="WAIT",detail=WAIT,leverage=None))
    def arm(self,tr,snap,want=True,px=100.,nxt=110.):
        return self.g["_zm_bn_arm"](tr,snap,self.now,want,px,nxt)
    def test_timeout_shared_then_far_price_recovers_all_cards(self):
        self.orders=TimeoutError("Read timed out")
        snap=self.check()
        self.assertNotIn("_open",snap);self.assertNotIn("_raw_pos",snap)
        a,b=self.old_trade(),self.old_trade()
        self.arm(a,snap);self.arm(b,snap)
        self.assertEqual(a["autotrade"]["detail"],b["autotrade"]["detail"])
        self.assertEqual(a["autotrade"]["checked_at"],self.now)
        row=self.rows[-1];self.assertEqual(row["lvl"],"warn")
        self.orders=[];snap=self.check()
        self.assertTrue(self.arm(a,snap));self.assertTrue(self.arm(b,snap,nxt=None))
        self.assertIsNone(a["autotrade"]);self.assertIsNone(b["autotrade"])
        self.assertNotIn("place",self.calls);self.assertEqual(row["resolution"],"zones")
    def test_price_near_existing_cadence_and_entry_unchanged(self):
        snap=self.check(); tr=self.old_trade()
        self.assertTrue(self.arm(tr,snap,px=109,nxt=110))
        self.assertEqual(self.calls.count("place"),1)
        self.assertEqual(tr["arm_skip_at"],self.now)
        self.assertFalse(self.arm(tr,snap,px=109,nxt=110))
        self.assertEqual(self.calls.count("place"),1)
    def test_snapshot_recovery_even_when_disabled_no_entry(self):
        snap=self.check(); tr=self.old_trade()
        self.assertTrue(self.arm(tr,snap,want=False,px=109,nxt=110))
        self.assertIsNone(tr["autotrade"]);self.assertNotIn("place",self.calls)
    def test_incomplete_snapshot_never_recovers(self):
        tr=self.old_trade()
        self.orders=TimeoutError("Read timed out");self.check();row=self.rows[-1]
        for orders,algos in [(None,[]),({},[]),([{}],[]),([],None),([],{}),([],{"orders":None}),
                            ([],{"orders":[],"rows":[{"algoId":1}]}),([],{"orders":[],"total":1}),([], [{}])]:
            with self.subTest(orders=orders,algos=algos):
                self.orders,self.algos=orders,algos
                snap=self.check()
                self.assertNotIn("_open",snap);self.assertNotIn("_raw_pos",snap)
                self.arm(tr,snap,px=109,nxt=110)
                self.assertIsNotNone(tr["autotrade"]);self.assertNotIn("resolved_t",row)
        self.assertNotIn("place",self.calls)
    def test_mapping_failure_not_partial_success(self):
        self.g["bn_map_any"]=lambda _:("DEMOUSDT",0)
        self.pos={"DEMOUSDT":[{"amt":1,"entry":100}]}
        snap=self.check();self.assertNotIn("_open",snap);self.assertNotIn("_raw_pos",snap)
        self.assertIn("_why",snap)
    def test_valid_nonempty_order_position_and_algo_data_preserved(self):
        self.pos={"DEMOUSDT":[{"amt":1,"entry":100}]}
        self.orders=[{"orderId":9,"symbol":"DEMOUSDT"}];self.algos={"orders":[{"algoId":11}],"total":1}
        snap=self.check()
        self.assertEqual(snap[SYM],[{"size":1,"entry_price":100.}])
        self.assertEqual(snap["_open"],{"9":self.orders[0]})
        self.assertEqual(snap["_algos"],self.algos["orders"])
        self.assertIs(snap["_raw_pos"],self.pos)
        self.assertEqual(len(self.calls),3)
    def test_never_clear_real_or_other_note(self):
        snap=self.check()
        for detail in ("Binance: ответ лимитки не подтверждён; проверяю по client ID",
                       "Binance: свободная маржа 0","Binance: позиция есть, заданные SL/TP проверяются"):
            tr=self.old_trade();tr["autotrade"]["detail"]=detail
            self.assertFalse(self.arm(tr,snap));self.assertEqual(tr["autotrade"]["detail"],detail)
        tr=self.old_trade();tr["real"]={"legs":[{"filled":1}],"seen":True,"done":False}
        self.assertFalse(self.arm(tr,snap));self.assertEqual(tr["autotrade"]["detail"],WAIT)
        self.assertNotIn("cancel",self.calls)
    def test_recent_order_protection_failure_not_resolved(self):
        self.orders=TimeoutError("Read timed out");self.check();row=self.rows[-1]
        self.g["log_error"](ACTUAL);other=self.rows[-1];self.now+=2
        self.orders=[];self.check()
        self.assertEqual(row["resolution"],"zones")
        self.assertEqual(other["lvl"],"error");self.assertNotIn("resolved_t",other)
    def test_missing_keys_do_not_prove_recovery(self):
        self.g["BINANCE_API_SECRET"]=""
        self.assertNotIn("_open",self.check());self.assertEqual(self.calls,[])
    def test_no_extra_reads_or_diagnostic_failure(self):
        self.g["_journal_network_recovered"]=lambda *a: (_ for _ in ()).throw(RuntimeError("fixture"))
        snap=self.check();self.assertIn("_open",snap);self.assertEqual(len(self.calls),3)
if __name__=="__main__":unittest.main()
