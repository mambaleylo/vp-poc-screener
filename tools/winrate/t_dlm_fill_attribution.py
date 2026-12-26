"""Offline W01/W02 regression, AST-loaded real code, fake exchange only."""
import ast, math, pathlib, re, sys, threading, time, unittest
P=pathlib.Path(sys.argv.pop(1)) if len(sys.argv)>1 else pathlib.Path(__file__).parents[2]/"vp_poc_screener.py"
names={"_boost_st","_boost_blocked","_msk_day","dlm_boost_open","dlm_boost_settle","dlm_boost_status","_dlm_numeric_id","_dlm_fill_remember",
       "_dlm_remember_close_reply","_dlm_verified_r","_dlm_fill_attribution","_dlm_bn_fills","_watch_number"}
tree=ast.parse(P.read_text())
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
code=compile(ast.Module(body=nodes,type_ignores=[]),str(P),"exec")
class Test(unittest.TestCase):
 def setUp(self):
  self.now=1000
  self.r=dict(ex="binance",bsym="SYNTHUSDT",filled=1,dual=True,order="101",tp_kind="limit",exit_ids_history={"tp":"102"},boost=10)
  self.t=dict(status="CLOSED",side=1,symbol="SYNTH_USDT",entry=100,sl=90,exit=110,t_in=800,t_out=950,real=self.r)
  self.rows={"101":[self.fill(1,101,"BUY","LONG",1,100)],"102":[self.fill(2,102,"SELL","LONG",1,110)]}
  self.calls=[]; self.notes=[]
  self.ns=dict(math=math,re=re,time=time,MSK=10800,_DLM={"trades":[self.t],"orders":[],"loaded":True},
       _dlm_lock=threading.Lock(),DLM_BOOST=True,DLM_BOOST_USD=10,DLM_BOOST_CAP=4,
       _DLM_FILL_RETRY_SEC=180,_DLM_FILL_MAX_ORDERS=16,bnf_req=self.get,bnf_order_by_cid=lambda *a:None,send_telegram=lambda x,**k:self.notes.append(x),
       log_error=lambda x:None,dlm_save=lambda:True,save_settings=lambda:True)
  exec(code,self.ns);self.ns["_boost_st"]().update(net=-33)
 def fill(self,id,oid,side,ps,q,p):
  return dict(symbol="SYNTHUSDT",id=id,orderId=oid,side=side,positionSide=ps,qty=str(q),price=str(p),commission="0.05",commissionAsset="USDT")
 def get(self,method,path,params,**kwargs):
  assert method=="GET"
  self.calls.append((path,params.copy()))
  assert path=="/fapi/v1/userTrades"
  return self.rows.get(str(params.get("orderId")),[])
 def fn(self,n,*a):
  return self.ns[n](*a)
 def test_exact_owned_cap_stays(self):
  self.rows["999"]=[self.fill(3,999,"SELL","SHORT",9,50)]
  assert self.fn("_dlm_bn_fills",self.now)
  self.assertTrue(self.r["fills_verified"]);self.assertAlmostEqual(self.r["r_real"],.99)
  self.assertEqual({c[1]["orderId"] for c in self.calls},{"101","102"})
  assert self.fn("dlm_boost_settle");self.assertTrue(self.ns["DLM_BOOST"])
  self.assertAlmostEqual(self.fn("_boost_st")["net"],-23.1)
  self.assertFalse(self.fn("dlm_boost_settle"));self.assertEqual(self.fn("_boost_st")["net"],-23.1)
 def test_empty_eventual_retry_and_legacy(self):
  rows=self.rows.copy(); self.rows.clear()
  self.r.update(fills=0,r_real=-4.4,x_real=56)
  assert self.fn("_dlm_bn_fills",self.now)
  self.assertIsNone(self.fn("_dlm_verified_r",self.r));self.assertFalse(self.fn("dlm_boost_settle"))
  self.assertEqual(self.fn("_boost_st")["net"],-33);self.assertFalse(self.fn("dlm_boost_open",self.now))
  self.rows=rows
  self.assertFalse(self.fn("_dlm_bn_fills",self.now+60))
  self.assertTrue(self.fn("_dlm_bn_fills",self.now+181));self.assertTrue(self.r["fills_verified"])
 def test_incomplete_and_unrelated_fill_rejected(self):
  self.rows["102"]=[self.fill(2,102,"SELL","LONG",.8,110)]
  self.assertIsNone(self.fn("_dlm_fill_attribution",self.t))
  self.rows["102"]=[self.fill(2,999,"SELL","LONG",1,110)]
  self.assertIsNone(self.fn("_dlm_verified_r",self.r));self.fn("_dlm_bn_fills",self.now)
  self.assertFalse(self.r.get("fills_verified"))
 def test_algo_id_not_trade_order_id(self):
  self.r.update(tp_kind="algo",exit_ids_history={"tp":"501"})
  def algo_get(m,p,params,**kw):
   if p.endswith("/algoOrder"):
    self.assertEqual(params["algoId"],"501")
    return dict(algoId=501,symbol="SYNTHUSDT",side="SELL",positionSide="LONG",algoStatus="FINISHED",actualOrderId="102")
   return self.get(m,p,params,**kw)
  self.ns["bnf_req"]=algo_get
  self.assertTrue(self.fn("_dlm_fill_attribution",self.t)["fills_verified"])
 def test_lost_guard_ack_cid_verified(self):
  self.r.pop("exit_ids_history")
  self.r["tp_limit_cid"]="tp-unique"
  self.ns["bnf_order_by_cid"]=lambda *args: dict(clientOrderId="tp-unique",symbol="SYNTHUSDT",positionSide="LONG",side="SELL",orderId=102)
  self.assertTrue(self.fn("_dlm_fill_attribution",self.t)["fills_verified"])
  self.ns["bnf_order_by_cid"]=lambda *args: dict(clientOrderId="different",symbol="SYNTHUSDT",positionSide="LONG",side="SELL",orderId=102)
  self.assertIsNone(self.fn("_dlm_fill_attribution",self.t))
 def test_partial_market_close_lineage(self):
  cp={"cid":"owned-1"}
  self.assertTrue(self.fn("_dlm_remember_close_reply",self.r,cp,dict(clientOrderId="owned-1",symbol="SYNTHUSDT",side="SELL",positionSide="LONG",orderId=201),1))
  self.assertEqual(cp["order_id"],"201")
  self.assertFalse(self.fn("_dlm_remember_close_reply",self.r,cp,dict(clientOrderId="alien",symbol="SYNTHUSDT",side="SELL",positionSide="LONG",orderId=999),1))
  self.r.update(close_done={"cid":"owned-2","order_id":"202"})
  self.r.pop("exit_ids_history")
  self.rows["201"]=[self.fill(3,201,"SELL","LONG",.4,110)]
  self.rows["202"]=[self.fill(4,202,"SELL","LONG",.6,105)]
  self.assertAlmostEqual(self.fn("_dlm_fill_attribution",self.t)["r_real"],.685)
 def test_legacy_ledgers_remain_unchanged(self):
  self.r.update(boost_done=True,boost_pnl=-3,r_real=-3)
  self.assertFalse(self.fn("dlm_boost_settle"));self.assertEqual(self.fn("_boost_st")["net"],-33)
  self.assertEqual(self.fn("dlm_boost_status",self.now)["legacy_accounting"],1)
if __name__=="__main__": unittest.main()
