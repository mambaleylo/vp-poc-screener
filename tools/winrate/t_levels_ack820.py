"""No bot import / credentials / network. Interleave verified Binance adoption with delayed placement ACK."""
import ast,os,unittest,threading
from pathlib import Path
SRC=Path(os.environ.get("VP_SOURCE",Path(__file__).resolve().parents[2]/"vp_poc_screener.py"))
nodes=[n for n in ast.parse(SRC.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in ("emx_fire","smc_fire","htf_fire","_close_stop_rule")]
CODE=compile(ast.Module(body=nodes,type_ignores=[]),str(SRC),"exec")
class Test(unittest.TestCase):
    def check(self,p,m,answer,adopt):
        state={"trades":[],"model":{}}
        def exec_order(mode,*a,**kw):
            self.assertEqual(mode,m)
            t=state["trades"][0]
            self.assertEqual(kw["extra"]["trade_id"],t["id"])
            if adopt:
                t.update(real=True,ex="binance",entry_order_id="owned",entry_pending=False,autotrade={"status":"OPENED","detail":"adopted"})
            return {"status":answer,"ex":"binance"}
        g={"_"+p+"_lock":threading.RLock(),"_"+p.upper():state,"_"+p+"_can_open":lambda *a:True,
           p+"_save":lambda:True,p.upper()+"_MODEL_VER":5,p.upper()+"_RISK_DEFAULT":.5,
           "TELEGRAM_ALERTS_"+m.upper():False,"AUTOTRADE_ENABLED_"+m.upper():True,"bn_routed":lambda m:True,
           "execute_autotrade":exec_order,"emx_coin_ok":lambda s:True,"SMC_NAME":{},"HTF_NAME":{},"MODULE_RISK_PCT":{},
           "log_error":lambda s:self.fail(s)}
        exec(CODE,g)
        a=dict(symbol="X_USDT",side=1,tf="4h",n=2,hour=14400,fam="A",score=.9,lv=100,sl=95,tp=120)
        g[p+"_fire"](a,14405,live_px=100)
        t=state["trades"][0]
        if adopt:
            self.assertTrue(t["real"]);self.assertEqual(t["entry_order_id"],"owned")
            self.assertEqual(t["autotrade"]["status"],"OPENED");self.assertFalse(t.get("entry_pending"))
        else:
            self.assertEqual(t["real"],answer=="OPENED")
            self.assertEqual(bool(t.get("entry_pending")),answer=="PENDING")
    def test_order_response_interleaving(self):
        for p,m in [("emx","emw"),("smc","smc"),("htf","htf")]:
            for answer,adopt in [("PENDING",True),("SKIPPED",True),("UNKNOWN",True),("OPENED",False),("PENDING",False),("SKIPPED",False)]:
                with self.subTest(m=m,answer=answer,adopt=adopt):
                    self.check(p,m,answer,adopt)
if __name__=="__main__":unittest.main()

