"""W05/W06/W07 offline diagnostics regression. AST functions only; no external traffic."""
import ast, json, math, pathlib, re, sys, threading, types, unittest
P=pathlib.Path(sys.argv.pop(1)) if len(sys.argv)>1 else pathlib.Path(__file__).parents[2]/"vp_poc_screener.py"
tree=ast.parse(P.read_text())
def setup(names,assignments=(),**g):
 nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in assignments for t in n.targets)]
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(P),"exec"),g)
 return g
class End(BaseException):pass
class Test(unittest.TestCase):
 def test_unfilled_manual_is_not_claimed(self):
  r={"status":"LIMIT","ex":"binance","id":"123","bsym":"SYNTHUSDT","qty":1,"dual":False}
  order={"status":"OPEN","side":1,"real":r};dlm={"orders":[order],"trades":[]}
  o=dict(symbol="SYNTHUSDT",positionSide="BOTH",side="BUY",orderId=123,status="NEW",type="LIMIT",origQty="1",executedQty="0",avgPrice="0")
  def req(m,path,timeout=None):
   assert m=="GET"
   if "positionRisk" in path:return [{"symbol":"SYNTHUSDT","positionSide":"BOTH","positionAmt":"1","entryPrice":"100"}]
   if "openOrders" in path:return [o]
   if "openAlgoOrders" in path:return []
   raise AssertionError
  names={"_tg_order_list","_tg_pos_list","_tg_order_rows","_tg_positions_raw","_tg_known_positions","_tg_bool","_tg_stop_coverage","_tg_snapshot","_tg_evaluate","_tg_owned_match"}
  ns=setup(names,math=math,re=re,threading=threading,_bno_lock=threading.Lock(),_dlm_lock=threading.Lock(),
       _zones_lock=threading.Lock(),_BNO={"pos":{}},_DLM=dlm,ZONES={"zones":[]},TRADE_GUARD_SEC=120,
       bnf_req=req,BinanceError=RuntimeError)
  s={}
  a=ns["_tg_evaluate"](s,ns["_tg_snapshot"](),1000)
  b=ns["_tg_evaluate"](s,ns["_tg_snapshot"](),1120)
  self.assertFalse(b[1]); self.assertEqual(b[0]["untracked"],1)
  # Authoritative partial fill, right price/side, entire remaining position is owned.
  o.update(status="PARTIALLY_FILLED",executedQty="1",avgPrice="100")
  self.assertEqual(ns["_tg_evaluate"](s,ns["_tg_snapshot"](),1240)[0]["status"],"checking")
  self.assertEqual(ns["_tg_evaluate"](s,ns["_tg_snapshot"](),1360)[0]["status"],"warning")
  # Same side but replaced at a different price receives no new confident diagnosis.
  o["avgPrice"]="90";x,notices=ns["_tg_evaluate"](s,ns["_tg_snapshot"](),1480)
  self.assertEqual(x["status"],"unknown");self.assertFalse(notices)
if __name__=="__main__":unittest.main()
