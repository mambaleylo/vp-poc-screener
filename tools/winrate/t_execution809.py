import ast,time,threading,math,re,contextlib,sys
from decimal import Decimal
from types import SimpleNamespace
from pathlib import Path
s=Path(sys.argv[1]).read_text()
tree=ast.parse(s)
def loadf(*names):
 defs=[]
 for f in tree.body:
  if isinstance(f,(ast.FunctionDef,ast.ClassDef)) and f.name in names:
   f.decorator_list=[]; defs.append(f)
 assert len(names)==len(defs),(names,[f.name for f in defs])
 exec(compile(ast.Module(body=defs,type_ignores=[]),'v807','exec'),globals())
class BinanceError(Exception):
 def __init__(self,code=None,status=400):
  self.code,self.status=code,status;super().__init__(str(code))
def log_error(msg): print('log:',msg)
AUTOTRADE_DRY_RUN=False
log=[]

loadf('_dlm_numeric_id','_dlm_fill_remember','_dlm_remember_close_reply','_bnf_side_params','bn_fmt','_dlm_bn_owns','_dlm_bn_close_step','_dlm_bn_exits','dlm_bn_tick','_dlm_bn_protect_partial','dlm_real_tick','_bno_active_condition','_bn_protect','_bn_resolve_cancel','_tg_order_rows','_tg_order_list','_tg_bool','_bno_safe_close','_bno_owned','_bno_check_protection','_bno_match_trade','bno_tick','bnf_dual','binance_check','dlm_bn_adopt','bn_pos_by_bot','bn_pos_owner')
clock=[1000.0];time=SimpleNamespace(time=lambda:clock[0],time_ns=lambda:int(clock[0]*1e9)+len(calls))
_dlm_lock=threading.RLock();_bno_lock=threading.RLock();_zm_bn_lock=threading.RLock()
_dlm_bn_fills=lambda *a:False;_dlm_take_watch=lambda *a:False;_dlm_close_stop=lambda *a:None
dlm_save=lambda:True; bno_save=lambda:True;bnf_transient=lambda e:e.code is None
_bn_would_trigger=lambda e:e.code in (-2021,-4142)
_DLM={'orders':[],'trades':[],'model':{}}
_dlm_size_stop=lambda *a:(95.,1.)
_BNO={'pos':{},'loaded':True};ZONES={}
calls=[]; orders=[]; algos=[];positions={};replies={};fail_stop=[False];fail_reads=[False];reject_stop=[False]
bnf_positions=lambda:positions
bnf_order_by_cid=lambda b,c:replies.get(c)
bnf_order=lambda b,i:next((x for x in replies.values() if str(x.get('orderId'))==str(i)),None)
def req(m,path,params=None,**kw):
 calls.append((m,path,params))
 if m=='GET':
  if fail_reads[0]:raise TimeoutError()
  if path.endswith('openOrders'):return list(orders)
  if path.endswith('openAlgoOrders'):return list(algos)
  if path.endswith('algoOrder'):
   found=next((a for a in algos if a.get('clientAlgoId')==params.get('clientAlgoId') or str(a.get('algoId'))==str(params.get('algoId'))),None)
   if found:return found
   raise BinanceError(-2013)
 if m=='POST' and params.get('type')=='MARKET':return {'orderId':70,'status':'FILLED','executedQty':params['quantity']}
 if m=='POST' and params.get('type')=='LIMIT':
  cid=params['newClientOrderId'];x=dict(params,orderId=61,clientOrderId=cid,status='NEW',positionSide=params.get('positionSide','BOTH'),origQty=params['quantity'])
  replies[cid]=x;orders.append(x)
  return x
 raise AssertionError((m,path,params))
bnf_req=req
def stop(bs,side,k,trigger,dual,cid=None):
 calls.append(('PROTECT',k,trigger))
 if reject_stop[0] and k=='STOP_MARKET':raise BinanceError(-2021)
 oid=str(501+len(algos));algos.append(dict(symbol=bs,side='SELL' if side>0 else 'BUY',positionSide=('LONG' if side>0 else 'SHORT') if dual else 'BOTH',orderType=k,triggerPrice=trigger,workingType='CONTRACT_PRICE',algoId=oid,algoStatus='NEW',closePosition=True,clientAlgoId=cid))
 if fail_stop[0] and k=='STOP_MARKET':raise TimeoutError('ACK lost')
 return 'algo',oid
bnf_place_cond=stop
def tmake():
 return dict(side=1,symbol='X_USDT',entry=100,sl=95,tp=110,t_in=clock[0],until=999999,status='OPEN',real=dict(bsym='XUSDT',ex='binance',scl=1,tick=.01,step=.01,dual=False,filled=1))
def pmake(q=1,e=100):return {'XUSDT':[{'amt':q,'entry':e,'mark':100,'pside':'BOTH'}]}
def reset():
 calls.clear();orders.clear();algos.clear();replies.clear();positions.clear();positions.update(pmake());fail_stop[0]=fail_reads[0]=reject_stop[0]=False
def market_calls():return [x for x in calls if x[0]=='POST' and isinstance(x[2],dict) and x[2].get('type')=='MARKET']
# E01: accepted SL/lost reply; repeated outage leaves protection intact; recovery links exact CID.
reset();t=tmake();fail_stop[0]=True
_dlm_bn_exits(t)
assert len(algos)==1 and t['real']['sl_state']=='UNKNOWN' and t['real']['sl_cid'] and not t['real'].get('sl_id')
clock[0]+=32;fail_reads[0]=True
dlm_bn_tick([], [t]);assert not market_calls() and t['real']['sl_state']=='UNKNOWN'
clock[0]+=32;fail_reads[0]=False
dlm_bn_tick([], [t]);assert t['real']['sl_id']==algos[0]['algoId'] and len(algos)==1 and not market_calls()
print('E01 PASS lost ACK & readings unavailable do not close; same CID recovered')
# E01: STOP explicitly rejected because crossed: preservation of emergency exit.
reset();t=tmake();reject_stop[0]=True;clock[0]+=35
dlm_bn_tick([], [t]);assert t['real']['sl_state']=='PASSED' and len(market_calls())==1
print('E01 PASS confirmed missing/trigger refusal keeps emergency close')
# E02: clearly different replacement position is foreign, no market or protect.
reset();positions.update(pmake(1,190));t=tmake();t['until']=clock[0]-1
dlm_bn_tick([], [t]);assert not market_calls() and not algos
print('E02 PASS replaced position not touched')
# E03: partial fill with failed cancel; protection independent of remainder.
reset();o=dict(symbol='X_USDT',side=1,until=clock[0]+1000,status='OPEN',real=dict(id='5',bsym='XUSDT',scl=1,step=.01,tick=.01,dual=False))
bnf_order=lambda *a:dict(executedQty='1',status='PARTIALLY_FILLED',avgPrice='100',origQty='3')
bnf_cancel=lambda *a:False
dlm_bn_tick([o],[]);assert len(algos)==1 and o['real']['sl_id']==algos[0]['algoId'] and o['status']=='OPEN'
clock[0]+=30;dlm_bn_tick([o],[]);assert len(algos)==1 and o['real']['partial_filled']==1
print('E03 PASS partial fill protected while cancellation pending')
# E04: foreign/wrong-price stop isn't adopted or changed.
reset();algos.append(dict(symbol='XUSDT',side='SELL',positionSide='BOTH',algoId=501,orderType='STOP_MARKET',algoStatus='NEW',closePosition=True,triggerPrice='50',workingType='CONTRACT_PRICE'))
rec={'bsym':'XUSDT','side':1,'sl_px':95,'mode':'neuro','tick':.01,'dual':False}
_bno_check_protection('X_USDT',rec,positions['XUSDT'][0]);assert not rec.get('sl_id') and rec['sl_state']=='CONFLICT' and len(algos)==1
print('E04 PASS unrelated wrong trigger not adopted')
# E05: known unsent CID removed on failed save, next attempt can close.
reset();t=tmake();t.update(id='n1',real=True,ex='binance',direction='LONG')
rec=dict(bsym='XUSDT',mode='neuro',side=1,qty=1,entry=100,entry_px_verified=True,trade_id='n1',tick=.01,step=.01,dual=False,t=1)
_BNO['pos']={'X_USDT':rec}
def bno_save():
 bno_save.n+=1
 return bno_save.n!=2
bno_save.n=0
out=_bno_safe_close('neuro','X_USDT','LONG',t);assert not out['ok'] and not rec.get('close_cid') and not market_calls()
_bno_safe_close('neuro','X_USDT','LONG',t);assert rec.get('close_cid') and len(market_calls())==1
print('E05 PASS failed before-send save safe to retry')
# E06: full DLM tick no trading calls, retain previously active protective orders.
reset();t=tmake();_DLM['trades']=[t];AUTOTRADE_DRY_RUN=True
dlm_real_tick();dlm_bn_tick([], [t]);assert not calls and not t['real'].get('sl_id')
AUTOTRADE_DRY_RUN=False
print('E06 PASS dry-run does not write')
# E07 and E08: same filled history CID identifies Neuro; diagnostic mode GET only.
reset();_ADOPT={'who':{},'owner':{}};_DLM={'orders':[],'trades':[]};_BNO={'pos':{},'loaded':True};ZONES={};_zm_bn_records=lambda:[]
_bn_gate_sym=lambda b:('X_USDT',1.); bnf_symbols=lambda:{'XUSDT':{'tick':.01,'step':.001,'min_qty':.001}};_BNO_TRADE_STORES={'neuro':None};_MOD_RU={}
_BNF={'offset':0};_bnf_lock=threading.RLock();BINANCE_API_KEY='mock';BINANCE_API_SECRET='mock';bnf_time_sync=lambda:None;bnf_account=lambda:{'wallet':100}
def req(m,path,params=None,**kw):
 calls.append((m,path,params))
 if path.endswith('dual'):return {'dualSidePosition':True}
 if path.endswith('apiRestrictions'):return {}
 if path.endswith('openOrders'):return []
 if path.endswith('openAlgoOrders'):return [dict(algoId=i,orderType=t,triggerPrice=str(px),symbol='XUSDT',closePosition=True,side='SELL',positionSide='BOTH',algoStatus='NEW') for i,t,px in [(21,'STOP_MARKET',95),(22,'TAKE_PROFIT_MARKET',115)]]
 if path.endswith('allOrders'):return [dict(orderId=12,clientOrderId='vpneuro12345',side='BUY',executedQty='1',avgPrice='100',reduceOnly=False,time=42)]
 raise AssertionError(path)
bnf_req=req;bno_save=lambda:True
lines=dlm_bn_adopt(now=clock[0])
assert _BNO['pos']['X_USDT']['mode']=='neuro'
assert binance_check()['dual'] is True and not any(c[0]=='POST' for c in calls)
print('E07/E08 PASS exact Neuro owner recovery and read-only Binance mode check')

