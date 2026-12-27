import pathlib, threading,time,ast,sys
from unittest import TestCase,main
from unittest.mock import Mock
def fixture():
    g={"time":time,"threading":threading,"BINANCE_API_KEY":"dummy","BINANCE_API_SECRET":"dummy","ZONES_MAX_DAYS":14,"_zones_strong_only":lambda:False}
    for st, lk in (("_BNO","_bno_lock"),("_DLM","_dlm_lock"),("_PRX","_prx_lock"),("_EMX","_emx_lock"),("_SMC","_smc_lock"),("_HTF","_htf_lock"),("_CFL","_cfl_lock"),("_NX","_nx_lock"),("_CAS","_cas_lock"),("_RBX","_rbx_lock"),("ZONES","_zones_lock")):
        g[st]={"loaded":True,"pos":{},"trades":[],"orders":[],"zones":[]};g[lk]=threading.Lock()
    p=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
    node=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=="bot_orders_text")
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),"exec"),g)
    return g
def pos(sym,qty):return {"symbol":sym,"positionAmt":str(qty),"positionSide":"BOTH"}
def order(sym,id,side="BUY",**kw):return dict(symbol=sym,orderId=id,type="LIMIT",side=side,**kw)
class Tests(TestCase):
    def test_exchange(self):
        g=fixture(); now=time.time()
        for mode,st,sym in [("neuro","_NX","N"),("cas","_CAS","C"),("rbx","_RBX","R")]:
            g["_BNO"]["pos"][sym]={"mode":mode,"bsym":sym,"side":1,"qty":2}
            g[st]["trades"]=[{"status":"OPEN","symbol":sym,"direction":"LONG","real":True,"ex":"binance"}]
        g["_PRX"]["trades"]=[{"status":"PENDING","hour":now,"lv":1,"side":1}]
        g["_DLM"]["orders"]=[{"id":"d1","symbol":"D","side":1,"status":"OPEN","real":{"id":"4","ex":"binance","bsym":"D"}}]
        g["ZONES"]["zones"]=[{"id":"1","zm":True,"trade":{"status":"PENDING","direction":"LONG","real":{"ex":"binance","bsym":"Z","legs":[{"id":"6","qty":2,"done":False}]}}}]
        g["bnf_req"]=Mock(side_effect=lambda method,path,**kw: {"/fapi/v3/positionRisk":[pos("N",1),pos("C",1),pos("R",1),pos("OTHER",-1)], "/fapi/v1/openOrders":[order("D",4),order("Z",6),order("N",7,side="SELL",reduceOnly=True),order("X",8,side="SELL",positionSide="LONG"),order("OTHER",9,side="BUY"),order("Y",10)], "/fapi/v1/openAlgoOrders":[{"symbol":"N","algoId":2,"orderType":"STOP_MARKET","closePosition":True}]}[path])
        s=g["bot_orders_text"](now)
        self.assertIn("открытых позиций 4",s); self.assertIn("Сопоставлены с записями бота: 3",s)
        self.assertIn("Не сопоставлены с ботом: 1",s);self.assertIn("Лимитки входа Binance, записи бота: 2",s)
        self.assertIn("Другие лимитки входа: 1; назначение неоднозначно: 1",s);self.assertIn("Стоп-ордера на закрытие Binance: 1",s)
        self.assertIn("Записи Binance без подтверждения: 0",s);self.assertIn("Ждут входа (бот, без биржевого ордера): 1",s)
        self.assertTrue(all(c.args[0]=="GET" for c in g["bnf_req"].call_args_list))
    def test_api_failure(self):
        g=fixture();g["_BNO"]["pos"]["N"]={"mode":"neuro","bsym":"N","side":1,"pending":"cid","qty":1}
        g["_NX"]["trades"]=[{"status":"OPEN","direction":"LONG","symbol":"N","real":False}]
        g["_CAS"]["trades"]=[{"status":"OPEN","direction":"SHORT","symbol":"C","real":True,"ex":"gate"}]
        g["bnf_req"]=Mock(side_effect=RuntimeError())
        s=g["bot_orders_text"]()
        self.assertIn("позиции не проверены",s);self.assertIn("лимитки не проверены",s)
        self.assertIn("Записи Binance без подтверждения: 1 (Neuro 1)",s)
        self.assertIn("Виртуальные открытые (бот): 0",s);self.assertIn("Gate/старые записи позиций (не проверены): 1",s)
    def test_lost_ack_dlm_entry(self):
        g=fixture();g["_DLM"]["orders"]=[{"status":"OPEN","id":"d","cid":"pendingcid","side":1,"until":time.time()+3600,"bs":14400}]
        g["bnf_req"]=Mock(side_effect=lambda method,path,**kw: [order("D",12,clientOrderId="pendingcid")] if path.endswith("/openOrders") else [])
        self.assertIn("Лимитки входа Binance, записи бота: 1",g["bot_orders_text"]())
        self.assertTrue(all(c.args[0]=="GET" for c in g["bnf_req"].call_args_list))
    def test_pending_zone_unconfirmed(self):
        g=fixture();g["ZONES"]["zones"]=[{"id":"1","zm":True,"trade":{"status":"OPEN","direction":"LONG","real":{"ex":"binance","bsym":"Z","legs":[{"cid":"x","qty":1,"done":False}]}}}];g["bnf_req"]=Mock(return_value=[])
        self.assertIn("Записи Binance без подтверждения: 1 (🎯 Сильные зоны 1)",g["bot_orders_text"]())
    def test_strong_only_does_not_count_paused_or_uncertain_as_virtual(self):
        g=fixture();g["_zones_strong_only"]=lambda:True
        p=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
        n=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=="_zones_legacy_claim")
        exec(compile(ast.Module(body=[n],type_ignores=[]),str(p),"exec"),g)
        g["bnf_req"]=Mock(side_effect=lambda *a,**kw:[])
        g["ZONES"]["zones"]=[
            {"id":"paper","trade":{"status":"OPEN","direction":"LONG"}},
            {"id":"unknown","trade":{"status":"OPEN","direction":"LONG","autotrade":{"status":"ERROR"}}},
            {"id":"strong","zm":True,"trade":{"status":"OPEN","direction":"LONG","zm":True}},
        ]
        result=g["bot_orders_text"]()
        self.assertIn("Виртуальные открытые (бот): 1 (🎯 Сильные зоны 1)",result)
        self.assertIn("Старые зоны на паузе: 1",result)
        self.assertIn("Старые записи зон с неясным состоянием: 1",result)
if __name__=="__main__":main(argv=[sys.argv[0]])
