"""Offline exact close protocol diagnostic replay. No account, orders, or network."""
import ast, copy, math, re, sys, threading, unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
source=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
tree=ast.parse(source)
names=set("""_NETWORK_ERROR_MARKERS _ERR_MODULES _ERR_PROCESS _ERR_CAUSES _ERR_MODE_LABELS
_LVL_INFO _LVL_WARN _journal_known_outcome log_level error_to_russian _errors_with_ru log_error
_journal_confirmed_close api_errors trade_guard_status _cas_close_confirmed _cas_settle_binance _confirmed_model_exit""".split())
nodes=[]
for n in tree.body:
    if isinstance(n,ast.FunctionDef) and n.name in names:
        n=copy.deepcopy(n);n.decorator_list=[];nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in names for t in n.targets):nodes.append(n)
CODE=compile(ast.Module(nodes,[]),"<close diagnostic>", "exec")
REASONS=("Binance: отсутствие позиции проверяется повторно","Binance: жду второе подтверждение",
         "Binance: повторно проверяю отсутствие позиции","Binance: жду вторую проверку")
PREFIXES=("cascade TIME_EXIT TEST_USDT: закрытие не подтверждено — ","emw TIME_EXIT TEST_USDT: закрытие не подтверждено — ",
          "smc TIME_EXIT TEST_USDT: закрытие не подтверждено — ","htf TIME_EXIT TEST_USDT: закрытие не подтверждено — ",
          "cfl TIME_EXIT TEST_USDT: закрытие не подтверждено — ","neuro time_exit TEST_USDT: close not confirmed: ",
          "p/r time_exit TEST_USDT: close not confirmed: ","rbx exit waits TEST_USDT: ")
def raw(prefix,reason):return prefix+str({"ok":False,"reason":reason})
class Cases(unittest.TestCase):
    def setUp(self):
        self.now=1800000000;self.net=[];self.notices=[]
        self.g=dict(re=re,math=math,time=SimpleNamespace(time=lambda:self.now),state_lock=threading.RLock(),
                    STATE={"errors":deque(maxlen=30)},_BN_ERRORS=deque(maxlen=400),_network_note=self.net.append,jsonify=lambda x:x,
                    WATCH_ENABLED=True,TRADE_GUARD_SEC=120,_TRADE_GUARD_LOCK=threading.RLock(),
                    _TRADE_GUARD={"status":{"status":"warning","checked":1,"missing":1,"pending":0,"unknown":0,"untracked":2,"t":self.now}})
        exec(CODE,self.g)
    def test_exact_wait_all_modules(self):
        for p in PREFIXES:
            for reason in REASONS:
                x=raw(p,reason);self.assertEqual(self.g["log_level"](x),"info",x)
                self.assertIn("закрытие пока не подтверждено",self.g["error_to_russian"](x))
    def test_failure_is_not_wait(self):
        for p in PREFIXES:
            for r in ("Binance: позиция принадлежит другому модулю или вход не подтверждён",
                      "Binance: снятие защитных ордеров не подтверждено","не сохранено намерение закрытия",
                      "Binance: закрытие ещё не подтверждено",REASONS[0]+"; стоп отсутствует"):
                self.assertEqual(self.g["log_level"](raw(p,r)),"error")
            self.assertEqual(self.g["log_level"](p+str({"ok":False,"reason":REASONS[0],"extra":"error"})),"error")
    def test_old_row_api(self):
        old=dict(t=self.now-300,msg=raw(PREFIXES[0],REASONS[0]),ru="необычная ошибка",lvl="error")
        self.g["STATE"]["errors"].append(old)
        result=self.g["api_errors"]()
        self.assertEqual(result["errors"][0]["lvl"],"info");self.assertEqual(result["errors"][0]["msg"],old["msg"])
        self.assertEqual(old["lvl"],"error");self.assertEqual(result["execution_guard"]["status"],"warning")
    def test_guard_independent_of_rollover_clear_stale(self):
        g=self.g;g["log_error"](raw(PREFIXES[0],"не сохранено намерение закрытия"))
        for _ in range(30):g["log_error"](raw(PREFIXES[0],REASONS[0]))
        self.assertEqual(len(g["api_errors"]()["errors"]),30)
        self.assertTrue(all(r["lvl"]=="info" for r in g["api_errors"]()["errors"]))
        self.assertEqual(g["api_errors"]()["execution_guard"]["missing"],1)
        g["STATE"]["errors"].clear();self.assertEqual(g["api_errors"]()["execution_guard"]["status"],"warning")
        self.now+=361;self.assertEqual(g["api_errors"]()["execution_guard"]["status"],"unknown")
        self.assertTrue(g["api_errors"]()["execution_guard"]["stale"])
        g["WATCH_ENABLED"]=False;self.assertEqual(g["api_errors"]()["execution_guard"]["status"],"disabled")
    def test_cas_wait_then_confirmed_absence(self):
        g=self.g;g.update(trade_exchange=lambda *_:"binance",_cas_lock=threading.RLock(),_bno_lock=threading.RLock(),
             _BNO={"loaded":True,"pos":{}},_bno_match_trade=lambda *a:False,bn_map_any=lambda s:("TESTUSDT",1),
             bnf_positions=lambda:{},cas_save=lambda:True,notify_trade_result=lambda *a,**k:self.notices.append((a,k)),
             close_position_for_mode=lambda *a,**k:{"ok":False,"reason":REASONS[0]})
        t=dict(id="T1",symbol="TEST_USDT",direction="LONG",side=1,status="OPEN",real=True,sl=90,hold=48,entry_facts_oid="id",entry_real=100)
        self.assertFalse(g["_cas_close_confirmed"](t,"TIME_EXIT"))
        self.assertEqual(t["status"],"OPEN");self.assertEqual(g["STATE"]["errors"][-1]["lvl"],"info")
        g["_cas_settle_binance"](t,self.now);self.assertEqual(t["status"],"OPEN");self.assertFalse(self.notices)
        self.now+=30;g["_cas_settle_binance"](t,self.now)
        self.assertEqual(t["status"],"CLOSED");self.assertEqual(t["result"],"EXCHANGE_EXIT");self.assertIsNone(t["r"])
        self.assertEqual(g["STATE"]["errors"][-1]["lvl"],"info");self.assertIn("позиция отсутствует",g["STATE"]["errors"][-1]["ru"])
        self.assertEqual(len(self.notices),1)
    def test_no_event_virtual_or_open(self):
        g=self.g;g["trade_exchange"]=lambda *_:"binance"
        for t in (dict(real=False,status="CLOSED",symbol="TEST"),dict(real=True,status="OPEN",symbol="TEST")):
            g["_journal_confirmed_close"]("cas",t)
        self.assertEqual(len(g["STATE"]["errors"]),0)
if __name__=="__main__":unittest.main()
