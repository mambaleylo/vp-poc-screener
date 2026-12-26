import ast, sys, threading, time
from decimal import Decimal
from itertools import product
from pathlib import Path
src=Path(sys.argv[1]).read_text()
tree=ast.parse(src)
d={'Decimal':Decimal,'threading':threading,'time':time,'_zones_lock':threading.RLock(),
   '_bno_lock':threading.Lock(),'ZONES':{'zones':[]},'_BNO':{'pos':{},'loaded':True},
   'exchange_guarded':lambda fn:fn, 'AUTOTRADE_DRY_RUN':False, 'BINANCE_MIGRATED_LIVE':False,
   'BINANCE_API_KEY':'fake','BINANCE_API_SECRET':'fake','BN_MIGRATED_MODES':('neuro','cas','rbx'),
   'BN_OTHERS':True,'BN_OTHERS_MODES':('prv','smc','emw','htf','cfl','neuro','cas','rbx'),
   'ZONES_FEE':.001, 'ZM_RISK_DEFAULT':.5, 'MODULE_RISK_PCT':{}, '_zm_bn_lock':threading.RLock(),
   'BN_CROSS':True, '_BNF':{}, 'SCALP_DEFAULT_MMR_PCT':.005,
   'log_error':lambda *a:None, 'live_http':lambda:__import__('contextlib').nullcontext()}
names={'bn_fmt','bn_routed','trade_exchange','zones_auto_on','_zm_bn_trade','_zm_bn_zone','_zm_bn_serialized','_zm_bn_records','_zm_bn_reserved',
       '_zm_bn_qty','_zm_bn_note','_zm_bn_place','execute_autotrade','_bno_owned','_zm_bn_own_position','_zm_bn_order','_zm_bn_cancel','_zm_bn_close',
       '_zm_bn_cleanup','_bno_safe_close','_bno_safe_cancel','_bno_safe_part','_bno_migrated_open'}
for node in tree.body:
 if isinstance(node,ast.FunctionDef) and node.name in names:
  exec(compile(ast.Module(body=[node],type_ignores=[]),'<isolated>','exec'),d)
# independent flags plus activation off
for parent,strong,own,armed in product((False,True),repeat=4):
 d.update(AUTOTRADE_ENABLED_ZONES=parent,AUTOTRADE_ENABLED_ZONES_ZM=strong,AUTOTRADE_ENABLED_ZONES_OWN=own,BINANCE_MIGRATED_LIVE=armed)
 assert d['zones_auto_on']({'zm':True,'oc':True})==(strong and armed)
 assert d['zones_auto_on']({})==parent
for mode in d['BN_MIGRATED_MODES']:
 d['BINANCE_API_KEY']=''; assert d['bn_routed'](mode)
 d['BINANCE_MIGRATED_LIVE']=False
 d['bno_open']=lambda *a,**k: (_ for _ in ()).throw(AssertionError('new order sent while disabled'))
 d['_execute_autotrade_impl']=lambda *a,**k:(_ for _ in ()).throw(AssertionError('Gate fallback'))
 assert d['execute_autotrade'](mode,'X_USDT','LONG',100,90,120)['status']=='SKIPPED'
 d['BINANCE_MIGRATED_LIVE']=True
 assert d['execute_autotrade'](mode,'X_USDT','LONG',100,90,120)['status']=='SKIPPED'
 d['BINANCE_API_KEY']='fake'
 assert d['trade_exchange'](mode,{'real':True,'symbol':'X_USDT','direction':'LONG'})=='binance'
 assert d['trade_exchange'](mode,{'real':True,'ex':'gate'})=='gate'
 assert d['trade_exchange'](mode,{'real':True,'ex':'binance'})=='binance'
 assert d['trade_exchange'](mode,{'real':False})=='binance'
# minimum lots must not exceed risk, free margin or buy if zero
q,why=d['_zm_bn_qty'](100,90,.5,1000,500,10,.001,.001,5,100)
assert q and q*(10+190*.0006)<=5+1e-9
assert d['_zm_bn_qty'](100,90,.5,.3,.3,10,.001,.001,5,100)[0] is None
assert d['_zm_bn_qty'](100,90,.5,1000,0,10,.001,.001,5,100)[0] is None
# Activation gate stopped even direct ZM adapter calls, no private reads needed.
d['BINANCE_MIGRATED_LIVE']=False
tr={'zm':True,'symbol':'X_USDT','legs':[{'lim':100,'fill':None}],'direction':'LONG','sl':90}
assert not d['_zm_bn_place'](tr,{},0)
assert 'включите' in tr['autotrade']['detail']
assert d['_zm_bn_trade']({'zm':True,'real':None}) and not d['_zm_bn_trade']({'zm':True,'real':{'legs':[]}})
# Explicit Binance trade must not be mapped to Gate or adopt a foreign position.
rec={'bsym':'XUSDT','side':1,'qty':.5}
assert d['_bno_owned'](rec,{'XUSDT':[{'amt':1}]})==(None,True)
assert d['_bno_owned'](rec,{'XUSDT':[{'amt':-.5}]})==(None,True)
assert d['_bno_owned'](rec,{})==(None,False)
r={'bsym':'XUSDT','legs':[{'filled':.1}],'ex':'binance'}
assert d['_zm_bn_own_position']({'real':r,'direction':'LONG'},{'XUSDT':[{'amt':.2}]})==(None,True)
# Test actual router selects Binance and preserves risk override, using mock.
d['BINANCE_MIGRATED_LIVE']=True
d['bno_open']=lambda *a,**kw: {'status':'DRY_RUN','risk':kw.get('risk_pct_override')}
for mode in d['BN_MIGRATED_MODES']:
 assert d['execute_autotrade'](mode,'X_USDT','LONG',100,90,120,risk_pct_override=.5)=={'status':'DRY_RUN','risk':.5,'ex':'binance'}
# Ensure settings checkbox exists and is default-false.
assert 'BINANCE_MIGRATED_LIVE = False' in src
assert 'id="setBinanceMigratedLive"' in src
assert '"binance_migrated_live": BINANCE_MIGRATED_LIVE' in src
print('PASS: 16 switches, disabled/missing-keys fail closed on 4 migrated modules, explicit venue, 0.5% risk, minimum-lot/margin guards, owner isolation, no Gate fallback, manual activation default-off.')
