"""Offline real journal entrypoints + partial scheduler, no bot import/network."""
import ast, copy, math, re, sys, threading, unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
source=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
tree=ast.parse(source)
names=set("""_NETWORK_ERROR_MARKERS _ERR_MODULES _ERR_PROCESS _ERR_CAUSES _ERR_MODE_LABELS
_LVL_INFO _LVL_WARN _journal_known_outcome log_level error_to_russian _errors_with_ru log_error
_PARTIAL_JOURNAL_LOCK _PARTIAL_JOURNAL_SEEN _journal_partial_failure api_errors
emx_part_tick smc_be_tick cas_part_tick rbx_half_tick _strategy_partial_ok""".split())
nodes=[]
for n in tree.body:
    if isinstance(n,ast.FunctionDef) and n.name in names:
        n=copy.deepcopy(n);n.decorator_list=[];nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):
        nodes.append(n)
CODE=compile(ast.Module(nodes,[]),"<journal fixture>","exec")
S="cascade partial TEST: {'ok': True, 'note': 'Binance: частичный выход 12345, стоп на входе'} (at ~0.01234)"
E="cascade partial TEST: не подтверждено — {'ok': False, 'note': 'Binance: стоп в безубыток не подтверждён'}"
P="cascade partial TEST: не подтверждено — {'ok': False, 'note': 'Binance: жду подтверждения остатка'}"
class Cases(unittest.TestCase):
    def setUp(self):
        self.now=1800000
        self.notes=[]
        self.g=dict(re=re,math=math,threading=threading,time=SimpleNamespace(time=lambda:self.now,monotonic=lambda:self.now),
                    state_lock=threading.RLock(),STATE={"errors":deque(maxlen=30)},_BN_ERRORS=deque(maxlen=400),
                    _network_note=self.notes.append,jsonify=lambda x:x)
        exec(CODE,self.g)
    def pair(self,text,level,ru=None):
        self.assertEqual(self.g["log_level"](text),level,text)
        if ru:self.assertIn(ru,self.g["error_to_russian"](text))
    def test_confirmed_event_shapes(self):
        for text in (S,S.replace("cascade","ema"), S.replace("cascade","rbx").replace("{'ok': True, 'note': '","").replace("'}",""),
                     S.replace("12345","0"),S.replace("12345","1e-05"),S.replace("Binance: частичный выход 12345, стоп на входе","Binance: частичный выход уже подтверждён"),
                     "smc break-even TEST: {'ok': True, 'note': 'Binance: частичный выход 0, стоп на входе'} (+2R in the hour 12345)",
                     "ema partial TEST: 2 of 4.0 off, the stop at the entry 0.2 (at ~0.5)"):
            with self.subTest(text=text):self.pair(text,"info")
        self.pair(S,"info","частичный выход подтверждён")
        self.pair(S.replace("12345","0"),"info","объём не сокращался")
    def test_failed_or_ambiguous_not_downgraded(self):
        for s in (E,S.replace("True","False"),S.replace("12345","nan"),S.replace("12345","-1"),
                  S.replace("стоп на входе","стоп не подтверждён"),S+" ошибка",
                  "cascade partial TEST: это не подтверждено {'ok': True}",
                  "smc close stop TEST: {'ok': False, 'reason': 'позицией владеет другой модуль'}",
                  "cfl time exit TEST: emergency SL placement ALSO failed (Read timed out)",
                  "cfl time exit TEST: {'ok': False, 'reason': 'Read timed out'}",
                  "Binance: missing SL, auto-heal retry failed: Connection reset",
                  "reconcile_positions_and_orders: failed to cancel orphaned order 12 (TEST): ValueError",
                  "hdg: TEST: зеркало не открылось — ValueError"):
            with self.subTest(s=s): self.pair(s,"error")
        self.pair(P,"warn","не подтверждён")
        self.pair("binance 1m TESTUSDT: Read timed out","warn")
    def test_more_events(self):
        for s in ("cfl time exit SOL_USDT: {'ok': True}", "smc close stop ETH_USDT: {'ok': True, 'ex': 'binance'}",
                  "neuro early-exit TEST: real close attempt -> {'ok': True, 'reason': 'Binance: позиция отсутствует'}",
                  "reconcile_positions_and_orders: auto-healed missing SL for 1 contract(s): ['TEST_USDT']",
                  "reconcile_positions_and_orders: cancelled 1 orphaned trigger order(s): ['TEST_USDT']",
                  "binance: the account's leverage cap 20x (a new futures account) — the orders with it",
                  "⚡ binance limit touched but not filled TEST_USDT: the price 0.001% past the level 0.025",
                  "zones: 2 zones of old posts made live by the history recheck went back to the history",
                  "hdg: включено: уже открытые позиции первого счёта (2) не зеркалю — только новые",
                  "hdg: TEST: зеркало закрылось само (стоп / тейк / вручную), первый счёт ещё в позиции — заново не открываю",
                  "model refresh: CAS — the repo's model taken (trained to 2026-09-30)"):
            with self.subTest(s=s):self.pair(s,"info")
        self.pair("liquidity cut TEST: no hourly turnover (Binance) — the position not cut","warn")
    def test_old_and_new_rows_through_api(self):
        g=self.g;old={"t":1,"msg":S,"lvl":"error","ru":"необычная ошибка"}
        bad={"t":2,"msg":"cfl time exit TEST: {'ok': False, 'reason': 'timeout'}","lvl":"info","ru":"ok"}
        untouched={"t":3,"msg":"binance 1m TESTUSDT: Read timed out","lvl":"warn","ru":"network","resolution":"candles","resolved_t":9}
        g["STATE"]["errors"].extend([old,bad,untouched])
        g["log_error"](S)
        rows=g["api_errors"]()["errors"]
        self.assertEqual([r["lvl"] for r in rows],["info","error","warn","info"])
        self.assertEqual(rows[0]["msg"],S)
        self.assertEqual(old["lvl"],"error");self.assertEqual(bad["lvl"],"info")
        self.assertEqual(rows[2],untouched)
        self.assertEqual(g["_BN_ERRORS"][-1]["msg"],S)
    def test_throttle_does_not_modify_trade(self):
        g=self.g;f=g["_journal_partial_failure"]
        t={"id":"one","symbol":"TEST"};old=t.copy()
        for x in range(10):f("cascade partial",t,{"ok":False,"note":"stop failed"})
        self.assertEqual(len(g["STATE"]["errors"]),1)
        f("ema partial",t,{"ok":False,"note":"stop failed"})
        f("cascade partial",dict(t,id="two"),{"ok":False,"note":"stop failed"})
        f("cascade partial",t,{"ok":False,"note":"different failure"})
        self.assertEqual(len(g["STATE"]["errors"]),4)
        self.now+=300;f("cascade partial",t,{"ok":False,"note":"stop failed"})
        self.assertEqual(len(g["STATE"]["errors"]),5);self.assertEqual(t,old)
        for x in range(300):f("cascade partial",dict(t,id=str(x)),{"ok":False,"note":"stop failed"})
        self.assertLessEqual(len(g["_PARTIAL_JOURNAL_SEEN"]),256)
    def test_failed_scheduler_response_keeps_record_pending(self):
        for mode,fn,prefix in (("emw","emx_part_tick","ema partial"),("smc","smc_be_tick","smc break-even"),("cas","cas_part_tick","cascade partial"),("rbx","rbx_half_tick","rbx partial")):
            with self.subTest(mode=mode):
                g=self.g;name={"emw":"emx"}.get(mode,mode)
                t=dict(id=mode,symbol="TEST",side=1,status="OPEN",real=True,entry=100,px=100,sl=95,part_r=1,part_f=.5,
                       part=True,part_done=False,rv=4,hour=0,risk=5,hold=24,direction="LONG",entry_real=100,entry_order_id="oid")
                g["_"+name.upper()]={"trades":[t]};g["_"+name+"_lock"]=threading.RLock();g[name+"_save"]=lambda:True
                calls=[]
                g.update(trade_exchange=lambda *_:"gate",_strategy_live_prices=lambda *_:{"TEST":120},
                         get_tickers=lambda:[{"contract":"TEST","last":120}],_rbx_venue=lambda _:"gate",_rbx_prices=lambda _:{"TEST":120},
                         _strategy_trade_candles=lambda *a:[{"time":3600,"high":120,"low":100}],SMC_BE_R=1,RBX_HALF_R=2,RBX_PART_R=1,RBX_PART_F=.25,
                         part_take_on_exchange=lambda *a:calls.append(a) or {"ok":False,"note":"Binance: стоп в безубыток не подтверждён"})
                g[fn]();g[fn]()
                self.assertEqual(len(calls),2)
                self.assertFalse(t.get("part_done"));self.assertFalse(t.get("be_done"))
                self.assertEqual(g["STATE"]["errors"][-1]["lvl"],"error")
                self.assertTrue(g["STATE"]["errors"][-1]["msg"].startswith(prefix))
                g["STATE"]["errors"].clear()
if __name__=="__main__":unittest.main()
