import sys, importlib.util, types, socket, tempfile, os, time
class Flask:
 def __init__(self,*a,**k): pass
 def route(self,*a,**k): return lambda f:f
 def __getattr__(self,k): return lambda f:f
m=types.ModuleType('flask');m.Flask=Flask;m.jsonify=lambda *a,**k:a;m.request=types.SimpleNamespace();m.Response=object;sys.modules['flask']=m
try:
 import requests
except ImportError:
 r=types.ModuleType("requests")
 r.exceptions=types.SimpleNamespace(ConnectionError=type("ConnectionError",(Exception,),{}),Timeout=type("Timeout",(Exception,),{}),ChunkedEncodingError=type("ChunkedEncodingError",(Exception,),{}),HTTPError=type("HTTPError",(Exception,),{}))
 sys.modules["requests"]=r
socket.socket.connect=lambda *a,**k:(_ for _ in ()).throw(AssertionError('real network'))
with tempfile.TemporaryDirectory() as tmp:
 os.chdir(tmp)
 spec=importlib.util.spec_from_file_location('vp',sys.argv[1]); v=importlib.util.module_from_spec(spec);sys.modules[spec.name]=v;spec.loader.exec_module(v)
 v.AUTOTRADE_DRY_RUN=False;v.BINANCE_MIGRATED_LIVE=True;v.BINANCE_API_KEY='mock';v.BINANCE_API_SECRET='mock'
 v.BN_CROSS=True;v.MODULE_RISK_PCT={};v._BNF={};v._BNO={'loaded':True,'pos':{}};v.ZONES={'zones':[]}
 v.log_error=lambda *a:None
 v.zones_save=lambda:True;v.bno_save=lambda:True
 v.bn_map_any=lambda sym:('XUSDT',1);v.bnf_symbols=lambda:{'XUSDT':{'tick':.01,'step':.001,'min_qty':.001,'min_notional':5,'ok':True}}
 v.bnf_account=lambda:{'wallet':1000,'equity':1000,'free':500}
 v.bnf_tiers=lambda *a:[(100000,.005,20)]
 v.bn_heat_cap=lambda risk,eq:(risk,None)
 v.bn_size=lambda *a:(50,10,None)
 v._bn_set_margin=lambda b,mt:mt
 v.bnf_prices=lambda fresh=False:{'XUSDT':101}
 v.bnf_positions=lambda:state['positions']
 v.bnf_order_by_cid=lambda b,c:state['order'] if state['order'] and state['order']['clientOrderId']==c else None
 v.bnf_order=lambda b,i:state['order']
 def cond(b,s,kind,px,dual,cid=None):
    calls.append(('COND',kind,px));state['algos'].append(dict(symbol=b,side="SELL" if s>0 else "BUY",positionSide="BOTH",algoId=kind,clientAlgoId=cid,algoStatus="NEW",orderType=kind,closePosition=True,triggerPrice=px,workingType="CONTRACT_PRICE"));return 'algo',kind
 v.bnf_place_cond=cond
 v.bnf_cond_done=lambda *a:False
 def cancel(b,k,i):
    calls.append(('CANCEL',k,i))
    if k=='order':state['order']['status']='CANCELED'
    if k=='algo':state['algos']=[x for x in state['algos'] if x['algoId']!=i]
    return True
 v.bnf_cancel=cancel
 state={'positions':{},'order':None,'algos':[]};calls=[]
 def req(method,path,params=None,*a,**k):
    calls.append((method,path,params))
    if method=='GET':
      if path.endswith('dual'):return {'dualSidePosition':False}
      if path.endswith('openAlgoOrders'):return state['algos'][:]
      if 'open' in path:return []
    if method=='POST' and path.endswith('/order'):
      if params['type']=='LIMIT':
        state['order']={'orderId':1,'clientOrderId':params['newClientOrderId'],'origQty':params['quantity'],'executedQty':'0','avgPrice':'0','status':'NEW'}
        return state['order']
      if params['type']=='MARKET' and params.get('reduceOnly')=='true':
        state['positions']={}; return {'orderId':2,'status':'FILLED'}
      if params['type']=='MARKET':
        q=float(params['quantity']);state['positions']={'XUSDT':[{'amt':q,'entry':100,'mark':100,'pside':'BOTH'}]}
        state['order']={'orderId':3,'clientOrderId':params['newClientOrderId'],'executedQty':str(q),'avgPrice':'100','status':'FILLED'}
        return state['order']
    return {}
 v.bnf_req=req
 tr={'zm':True,'symbol':'X_USDT','direction':'LONG','legs':[{'lim':100,'fill':None}],'sl':90,'tp_pct':40,'tp_r':4,'status':'PENDING'}
 ctx={'_binance':True,'_px':{'X_USDT':101},'_open':{},'_raw_pos':{},'_orders':[],'_algos':[]}
 assert v._zm_bn_place(tr,ctx,time.time())
 real=tr['real'];q=real['legs'][0]['qty']
 assert real['ex']=='binance' and q*(100-90+190*.0006)<=5
 assert sum(x[:2]==('POST','/fapi/v1/order') for x in calls)==1
 # a confirmed fill then SL/TP, using actual Binance entry; no Gate.
 state['order'].update(status='FILLED',executedQty=str(q),avgPrice='100')
 state['positions']={'XUSDT':[{'amt':q,'entry':100,'mark':100,'pside':'BOTH'}]}
 assert v._zm_bn_step(tr,ctx)
 assert real['sl_id']=='STOP_MARKET' and real['tp_id']=='TAKE_PROFIT_MARKET' and tr['autotrade_fired']
 assert ('COND','STOP_MARKET','90') in calls and ('COND','TAKE_PROFIT_MARKET','140') in calls
 assert not v._zm_bn_close(tr,'test') and not real['done'] and not state['positions']
 real['missing_pos_t']=time.time()-6
 assert v._zm_bn_close(tr,'test') and real['done']
 # failed intent save must not create another entry order.
 old=sum(x[:2]==('POST','/fapi/v1/order') for x in calls)
 v.zones_save=lambda:False
 tr2={'zm':True,'symbol':'X_USDT','direction':'LONG','legs':[{'lim':100,'fill':None}],'sl':90,'tp_pct':40,'tp_r':4,'status':'PENDING'}
 assert not v._zm_bn_place(tr2,ctx,time.time()) and tr2.get('real') is None
 assert sum(x[:2]==('POST','/fapi/v1/order') for x in calls)==old
 # Market adapter path with same 0.5% loss cap and exchange-specific protection.
 v.zones_save=lambda:True
 res=v._bno_migrated_open('neuro','X_USDT','LONG',100,90,130,1,v.bnf_symbols()['XUSDT'],v.bnf_tiers(),20,.005,v.bnf_account(),False,.5)
 assert res['status']=='OPENED' and res['ex']=='binance'
 r=v._BNO['pos']['X_USDT']; assert r['qty']*(100-90+190*.0006)<=5
 assert not v._bno_safe_close('neuro','X_USDT','LONG')['ok']
 r['close_missing_t']=time.time()-6
 assert v._bno_safe_close('neuro','X_USDT','LONG')['ok']
 assert not state['positions']
 print('PASS: mocked Binance limit entry, fill, SL/TP, reduce-only confirmed close, failed durable save blocks entry; market route same risk cap and close. Zero external requests.')

