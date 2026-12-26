"""Offline actual-function close visibility, dedupe, save failure, stats tests."""
import ast,sys,time,threading
from pathlib import Path
from unittest.mock import patch
p=Path(sys.argv[1]);tree=ast.parse(p.read_text())
names={'_model_close_notice','_model_unverified_close','_model_exit_record_allowed','_nx_finish','_prx_finish','_model_closed_unverified','nx_stats','prx_stats'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
with patch('socket.socket',side_effect=AssertionError("network forbidden")):
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(p),'exec'),globals())
 _nx_lock=threading.RLock();_prx_lock=threading.RLock()
 TELEGRAM_ENABLED=TELEGRAM_ALERTS_TRADE_RESULTS=TELEGRAM_ALERTS_NEURO=TELEGRAM_ALERTS_PRV=True
 events=[];can_close=[False];fail_at=[None];save_count=[0]
 def save():
  save_count[0]+=1;events.append('save');return save_count[0]!=fail_at[0]
 nx_save=prx_save=save
 bno_trade_pending=lambda *a:False;bno_has_trade=lambda *a:False;trade_exchange=lambda m,t:t.get('ex','binance');log_error=lambda *a:None
 def close(*args,**kwargs):
  events.append('close');return {'ok':can_close[0]}
 close_position_for_mode=close
 tg_outbox_push=lambda msg,**kw:events.append(('notice',msg,kw))
 notify_trade_result=lambda *a,**kw:events.append('profit')
 def count_notice():return sum(1 for v in events if isinstance(v,tuple) and v[0]=='notice')
 record={'status':'CLOSED','result':'TIME_EXIT','r':None,'exit':None,'t_out':1000,'r_basis':'actual_entry_strategy_exit'}
 for mode,finish in [('neuro',_nx_finish),('prv',_prx_finish)]:
  t={'id':'trade','tf':1,'hour':500,'status':'OPEN','entry':100,'real':True,'ex':'binance','symbol':'TEST_USDT','direction':'LONG','side':1}
  events.clear();save_count[0]=0;can_close[0]=False;fail_at[0]=None
  finish(t,record);assert count_notice()==0 and t['status']=='OPEN'
  can_close[0]=True;events.clear();save_count[0]=0;fail_at[0]=2
  finish(t,record);assert count_notice()==0 and t['status']=='OPEN' and 'unverified_close_notice' not in t
  fail_at[0]=None;events.clear()
  finish(t,record);assert t['status']=='CLOSED' and count_notice()==1 and 'profit' not in events and t['r'] is None
  finish(t,record);assert count_notice()==1 and events.count('close')==1
  assert 'R не подтверждён' in next(x[1] for x in events if isinstance(x,tuple))
  # Settings switch: no alert for disabled category; closure still persisted.
  t=dict(t,id='next',status='OPEN');t.pop('unverified_close_notice');events.clear()
  if mode=='neuro':TELEGRAM_ALERTS_NEURO=False
  else:TELEGRAM_ALERTS_PRV=False
  finish(t,record);assert t['status']=='CLOSED' and count_notice()==0
  TELEGRAM_ALERTS_NEURO=TELEGRAM_ALERTS_PRV=True
  # Global mute also takes precedence and no queue item is created.
  t=dict(t,id='mute',status='OPEN');t.pop('unverified_close_notice');events.clear()
  TELEGRAM_ENABLED=False
  finish(t,record);assert t['status']=='CLOSED' and count_notice()==0
  TELEGRAM_ENABLED=True
  # Proved absence already closes; no redundant MARKET.
  t=dict(t,id='absence',status='OPEN');t.pop('unverified_close_notice');events.clear()
  finish(t,dict(record,result='EXCHANGE_EXIT',r_basis='exchange_confirmed_absence'))
  assert 'close' not in events and count_notice()==1 and t['status']=='CLOSED'
  print(mode,'notice PASS: proof, durable state before outbox, retry, dedup, category, absence')
 tr=[t,dict(t,id='known',r=2.0),dict(t,id='paper',real=False,r=-1.0),dict(t,id='open',status='OPEN',r=None)]
 _NX={'trades':tr};_PRX={'trades':tr}
 NEURO_ENABLED=PRV_ENABLED=AUTOTRADE_ENABLED_NEURO=AUTOTRADE_ENABLED_PRV=True
 MODULE_RISK_PCT={};NX_RISK_DEFAULT=PRX_RISK_DEFAULT=.5;NX_NAMES=[];PRX_TOP=1;PRX_MODEL_VER=1
 BN_OTHERS_RISK={'prv':.5};bn_routed=lambda *a:True;live_vs_bt=lambda *a:{};mod_why_virtual=lambda *a:None
 for stats in (nx_stats,prx_stats):
  data=stats()
  assert data['n']==2 and data['wr']==50.0 and data['sum']==1.0
  assert data['closed_unverified']==1 and len(data['closed_unverified_last'])==1 and len(data['last'])==2
 print('status PASS: unknown close visible, does not alter R/WR/known count')

