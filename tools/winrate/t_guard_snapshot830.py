"""Read-only guard completeness and unmatched exposure regression, no network."""
import ast,math,os,re,sys,threading,unittest
from pathlib import Path
from types import SimpleNamespace
src=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
tree=ast.parse(src)
nodes=[n for n in tree.body if (isinstance(n,ast.FunctionDef) and (n.name.startswith("_tg_") or n.name.startswith("trade_guard_"))) or
       (isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id.startswith(("TRADE_GUARD_","_TRADE_GUARD")) for x in n.targets))]
code=compile(ast.Module(body=nodes,type_ignores=[]),"<guard fixture>","exec")
OWN={"symbol":"DEMOUSDT","positionSide":"BOTH","positionAmt":"2","entryPrice":"100"}
OTHER={"symbol":"OTHERUSDT","positionSide":"BOTH","positionAmt":"1","entryPrice":"50"}
STOP={"symbol":"DEMOUSDT","side":"SELL","positionSide":"BOTH","algoId":1,"orderType":"STOP_MARKET",
      "algoStatus":"NEW","closePosition":True,"triggerPrice":"90","quantity":"0"}
KEY="DEMOUSDT|LONG|BOTH"
class Tests(unittest.TestCase):
    def setUp(self):
        self.now=100.;self.algos=[];self.orders=[];self.positions=[];self.calls=[];self.messages=[];self.errors=[]
        self.saved={};self.g=dict(math=math,os=os,re=re,time=SimpleNamespace(time=lambda:self.now),threading=threading,
            __file__="/tmp/fixture.py",WATCH_ENABLED=True,BINANCE_API_KEY="mock",BINANCE_API_SECRET="mock",
            bnf_req=self.req,state_read=lambda *a:{},state_write=lambda *a:None,
            log_error=self.errors.append,tg_outbox_push=lambda msg,**kw:self.messages.append(msg))
        exec(code,self.g)
        self.g["_tg_known_positions"]=lambda *a:{("DEMOUSDT","LONG"):[(2.,100.,.01,"BOTH")]}
    def req(self,method,path,**kw):
        self.assertEqual(method,"GET");self.calls.append(path)
        if "positionRisk" in path:return self.positions.pop(0)
        if path.endswith("/openAlgoOrders"):return self.algos
        if path.endswith("/openOrders"):return self.orders
        raise AssertionError(path)
    def tick(self,first=None,second=None):
        self.positions=[ [OWN] if first is None else first, [OWN] if second is None else second ]
        self.g["trade_guard_once"]()
        self.now+=120
        return self.g["_TRADE_GUARD"]["status"]
    def test_incomplete_wrappers_not_missing_even_two_reads(self):
        self.algos={"orders":[],"total":1}
        for _ in range(2):
            info=self.tick()
            self.assertEqual(info["status"],"unknown")
            self.assertEqual(info["missing"],0)
        self.assertEqual(self.messages,[])
        self.assertEqual(self.errors,[])
        self.algos=[]
        self.assertEqual(self.tick()["status"],"checking")
        self.assertEqual(self.tick()["status"],"warning")
        self.assertEqual(len(self.messages),1)
        self.assertIn("без активного STOP_MARKET",self.messages[0])
        self.algos={"orders":[],"rows":[STOP]}
        self.assertEqual(self.tick()["status"],"unknown")
        self.assertEqual(len(self.messages),1)
        self.algos=[STOP]
        self.assertEqual(self.tick()["status"],"ok")
        self.assertEqual(len(self.messages),2)
        self.assertIn("снова подтверждён",self.messages[1])
    def test_conflicting_wrapper_and_invalid_total(self):
        for raw in ({"orders":[],"rows":[STOP]}, {"orders":[],"total":"nan"},
                    {"orders":[],"total":False}, {"orders":[],"total":0.5},
                    {"orders":[STOP],"total":0}, {"rows":None,"total":0},None):
            self.algos=raw
            with self.subTest(raw=raw):
                self.assertEqual(self.tick()["status"],"unknown")
        self.assertEqual(self.messages,[])
    def test_valid_wrapper_and_list_are_same(self):
        for raw in ([STOP],{"orders":[STOP],"total":"1"},{"rows":[STOP],"total":1},
                    {"orders":[STOP],"rows":[STOP],"total":1}):
            self.algos=raw
            self.assertEqual(self.tick()["status"],"ok")
        self.assertEqual(self.messages,[])
    def test_unmatched_changing_added_removed_and_stable(self):
        self.algos=[STOP]
        for first,second in (([OWN,OTHER],[OWN,dict(OTHER,positionAmt="3")]),
                             ([OWN],[OWN,OTHER]),([OWN,OTHER],[OWN])):
            info=self.tick(first,second)
            self.assertEqual(info["status"],"ok")
            self.assertEqual(info["checked"],1)
            self.assertEqual(info["untracked"],1)
            self.assertEqual(info["untracked_changed"],1)
        info=self.tick([OWN,OTHER],[OWN,OTHER])
        self.assertEqual((info["untracked"],info["untracked_changed"]),(1,0))
        self.assertEqual(self.messages,[])
    def test_unmatched_only_is_not_empty_account(self):
        info=self.tick([], [OTHER])
        self.assertEqual((info["checked"],info["untracked"],info["untracked_changed"]),(0,1,1))
        self.assertEqual(self.messages,[])
        info=self.tick([],[])
        self.assertEqual((info["checked"],info["untracked"],info["untracked_changed"]),(0,0,0))
    def test_owned_change_still_unknown_not_untracked(self):
        info=self.tick([OWN],[dict(OWN,positionAmt="3")])
        self.assertEqual(info["status"],"unknown")
        self.assertEqual(info["unknown"],1)
        self.assertEqual(info["untracked"],0)
        self.assertEqual(self.messages,[])
    def test_telegram_status_includes_changed_scope_and_stale_is_unknown(self):
        self.algos=[STOP]
        self.tick([OWN,OTHER],[OWN,dict(OTHER,positionAmt="3")])
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="bot_status_text")
        self.g.update(_PROC_START=0,_zones_lock=threading.Lock(),ZONES={"zones":[]},
                      _outbox_dest=lambda *a:None,TELEGRAM_BOT_TOKEN="",TELEGRAM_CHAT_ID="",
                      _zones_outbox_lock=threading.Lock(),_zones_outbox=[],_entry_mode_status=lambda **k:({},{},{}),
                      APP_VERSION="fixture",AUTOTRADE_DRY_RUN=False,restart_history_status_text=lambda:"")
        exec(compile(ast.Module(body=[node],type_ignores=[]),"<status>","exec"),self.g)
        text=self.g["bot_status_text"]()
        self.assertIn("без связи с ботом 1",text)
        self.assertIn("изменились между чтениями 1",text)
        self.now+=400
        text=self.g["bot_status_text"]()
        self.assertIn("актуальное состояние неизвестно",text)
        self.assertNotIn("изменились между чтениями",text)
    def test_no_extra_read_count_and_no_actions(self):
        self.algos=[STOP]
        self.tick()
        self.assertEqual(len(self.calls),4)
        self.assertEqual(self.calls.count("/fapi/v1/openAlgoOrders"),1)
        self.assertEqual(self.messages,[])
if __name__=="__main__":unittest.main()
