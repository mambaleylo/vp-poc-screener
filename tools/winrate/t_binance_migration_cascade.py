#!/usr/bin/env python3
"""Isolated CAS migration checks: AST-extract only functions, mock exchange calls.
Does not import/execute bot, read credentials or contact an exchange."""
import ast
import sys
from pathlib import Path
from threading import Lock

src = Path(sys.argv[1]).read_text(encoding='utf-8')
tree = ast.parse(src)
names = {'_cas_closed','_cas_trade_candles','_cas_close_confirmed','cas_coin_event',
         '_cas_settle_binance','_confirmed_model_exit','_model_entry_facts','_model_real_data_warning','_bno_match_trade','cas_scan_once','cas_open','cas_settle','cas_part_tick','_strategy_entry_ready','_strategy_close_confirmed','_strategy_trade_candles','_strategy_live_prices','_strategy_partial_ok','_scan_work','_scan_merge','_scan_bar_fresh'}
nodes = [x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name in names]
assert len(nodes) == len(names)
log, saved, calls = [], [], []
state = {'trades': [], 'scan': None, 'last': []}
g = dict(_CAS=state, _cas_lock=Lock(), CAS_MODEL_VER=2, CAS_RISK_DEFAULT=.5, PRX_FEE=.001,
         PRX_FUND=.0003, AUTOTRADE_ENABLED_CAS=True, TELEGRAM_ALERTS_CAS=False, MODULE_RISK_PCT={},
         mod_live_prices=lambda mode: {'A_USDT': 115}, trade_exchange=lambda mode,t:t.get('ex','gate'),
         cas_save=lambda: saved.append(True) or True,bno_trade_pending=lambda *a:False,bno_has_trade=lambda *a:False, bn_routed=lambda mode: mode=='cas',
         log_error=lambda s: log.append(s), notify_trade_result=lambda *a,**k: calls.append(('notify',a)),
         math=__import__('math'), _bno_lock=Lock(), _BNO={'loaded':True,'pos':{}}, time=__import__('time'))
exec(compile(ast.Module(body=nodes,type_ignores=[]),'<test>','exec'),g)

# Strict data fallback: Binance unavailable must never call Gate.
def fail_gate(*a, **k):
    raise AssertionError('Gate reached on Binance-only route')
g['_zm_closed'] = fail_gate
g['bn_closed'] = lambda *a: None
assert g['_cas_closed']('A_USDT','1h',3600,10,36000) == []
g['bn_closed'] = lambda *a: [{'time':36000-3*3600}]
assert g['_cas_closed']('A_USDT','1h',3600,10,36000) == []
g['bn_closed'] = lambda *a: [{'time':36000-3600}]
assert g['_cas_closed']('A_USDT','1h',3600,10,36000)

# New trade keeps risk override .5%, records exec venue and uses same model rule.
def open_mock(*a,**k):
    calls.append(('open',a,k)); return {'status':'OPENED','ex':'binance'}
g['execute_autotrade'] = open_mock
m = {'rule':{'min_risk_pct':.2,'take_r':2.5,'hold_bars':48,'part_r':.7,'part_f':1/3}}
c = {'side':1,'symbol':'A_USDT','stop':90,'px':100,'score':.55}
assert g['cas_open'](m,c,36000,100)
t=state['trades'][0]
assert t['real'] and t['ex']=='binance' and t['tp']==125 and t['part_r']==.7
assert calls[-1][2]['risk_pct_override']==.5
assert not g['cas_open'](m,c,36000,100)  # id duplicate can't call executor
assert len([k for k in calls if k[0]=='open'])==1

# Confirmed Binance fill has a fill time and actual exchange levels. The first
# hour's wick might predate the fill; its CLOSE can justify fallback. No Gate.
def ledger(t, when=36060):
    t.update(entry_real=100,entry_order_id='1',entry_real_t=when)
    t.setdefault('id','legacy_test')
    g['_BNO']['pos']={t['symbol']:dict(trade_id=t['id'],mode='cas',side=1,
         entry_px_verified=True,entry_time_verified=True,entry_id='1',entry_t=when,entry=100,
         bsym='AUSDT',scl=1,sl_px=90,tp_px=125)}
ledger(t)
g['get_candles_range']=fail_gate
g['mod_candles']=lambda *a: [{'time':36000,'open':100,'high':102,'low':89,'close':89}]
g['close_position_for_mode']=lambda *a,**k: calls.append(('close_error',a,k)) or {'ok':False}
g['cas_settle'](39600)
assert t['status']=='OPEN' and t.get('close_pending')
assert [x for x in calls if x[0]=='close_error'][-1][1][:3]==('cas','A_USDT','LONG') and [x for x in calls if x[0]=='close_error'][-1][2]['trade'] is t
g['close_position_for_mode']=lambda *a,**k: {'ok':True}
g['cas_settle'](39600)
assert t['status']=='CLOSED' and t['result']=='LEVEL_EXIT' and t['r'] is None and 'close_pending' not in t

# Legacy gate records remain on Gate; virtual records do not cause close.
g['get_candles_range']=lambda *a: [{'time':72000,'open':100,'high':126,'low':99,'close':125}]
g['mod_candles']=fail_gate
legacy={'symbol':'L_USDT','status':'OPEN','real':False,'direction':'LONG','side':1,
        'hour':72000,'until':108000,'entry':100,'sl':90,'tp':125,'risk':10,
        'hold':2,'part_r':.7,'part_f':1/3}
state['trades']=[legacy]
g['close_position_for_mode']=fail_gate
g['cas_settle'](75600)
assert legacy['status']=='CLOSED' and legacy['result']=='WIN'

# Partial-trigger price belongs to persisted venue. Unverified partial does not
# advance state; no Gate prices queried for exclusively Binance records.
g['get_tickers']=fail_gate
t = {'symbol':'A_USDT','status':'OPEN','real':True,'ex':'binance','direction':'LONG','side':1,
     'px':100,'sl':90,'entry_real':100,'entry_order_id':'1','risk_px':10,'risk':10,'part_r':.7,'part_f':1/3,'part_done':False}
state['trades']=[t]
g['part_take_on_exchange']=lambda *a,**k: {'ok':False,'note':'not confirmed'}
g['cas_part_tick'](); assert not t['part_done']
g['part_take_on_exchange']=lambda *a,**k: {'ok':True,'note':'confirmed'}
g['cas_part_tick'](); assert t['part_done']
t['part_done']=False; t['close_pending']='TIME_EXIT'
g['part_take_on_exchange']=fail_gate
g['cas_part_tick'](); assert not t['part_done']

# Real Binance deadline with unavailable candles: try reducing close at time
# exit; only record closure with confirmation.
t={'symbol':'A_USDT','status':'OPEN','real':True,'ex':'binance','direction':'LONG','side':1,
   'hour':36000,'until':43200,'entry':100,'sl':90,'tp':125,'risk':10,'hold':2}
state['trades']=[t]; ledger(t)
g['mod_candles']=lambda *a: []
g['close_position_for_mode']=lambda *a,**k: {'ok':False}
g['cas_settle'](43200); assert t['status']=='OPEN' and t.get('close_pending')
g['close_position_for_mode']=lambda *a,**k: {'ok':True}
g['cas_settle'](43200); assert t['status']=='CLOSED' and t['result']=='TIME_EXIT' and t['r'] is None

# CAS scanner uses strict Binance reference and traded universe, no live order
# without price. Model score selection and original per-side cap preserved.
state['trades']=[]
g['time']=type('T',(),{'time':staticmethod(lambda:36040)})()
g['cas_model']=lambda: {'models':{'1':[1]},'thr':{'1':.5},'side_cap':6,'rule':{'take_r':2.5,'hold_bars':48,'part_r':.7,'part_f':1/3}}
g['bn_closed']=lambda *a: [{'time':32400}]
g['RESEARCH_COINS_127']=['A_USDT']
g['_research_syms']=lambda coins,mode=None: coins if mode=='cas' else fail_gate()
g['cas_coin_event']=lambda *a: (1,[1],1,90,100)
g['zm_tree_pred']=lambda *a: .6
g['heartbeat']=lambda *a: None
g['mod_live_prices']=lambda mode: {}
g['execute_autotrade']=fail_gate
g['cas_scan_once']()
assert state['trades'] and not state['trades'][0]['real'] and state['trades'][0]['ex']=='binance'
print('PASS: CAS source AST; strict candles; risk/venue; duplicate guard; confirmed stop/close; legacy Gate; partial retry; deadline; missing-price scan.')
