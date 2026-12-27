"""Four real-settlement status panels must not turn unknown R into no trade or zero."""
import ast,sys,time,threading,types
from pathlib import Path
src=Path(sys.argv[1]);tree=ast.parse(src.read_text())
wanted={'_model_closed_unverified','emx_stats','smc_stats','htf_stats','cfl_stats'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in wanted]
now=1700000000
rows=[dict(symbol='WIN_USDT',status='CLOSED',r=2.,real=True,t_in=now-5000,rv=1,side=1),
      dict(symbol='UNKNOWN_USDT',status='CLOSED',r=None,real=True,t_in=now-5000,t_out=now-5,result='LEVEL_EXIT',r_basis='actual_entry_strategy_exit',side=1),
      dict(symbol='LEGACY_USDT',status='CLOSED',r=None,real=True,t_in=now-4000,t_out=now-100,result='NO_DATA',side=-1),
      dict(symbol='PAPER_USDT',status='CLOSED',r=None,real=False,t_in=now-3000,result='NO_DATA',side=1),
      dict(symbol='OPEN_USDT',status='OPEN',r=None,real=True,t_in=now-100,rv=1,side=1)]
g={'time':types.SimpleNamespace(time=lambda:now),'BN_OTHERS_RISK':{'emw':.5,'smc':.25,'htf':.25,'cfl':.25},'MODULE_RISK_PCT':{},
   'bn_routed':lambda *_:True,'mod_why_virtual':lambda *_:'','live_vs_bt':lambda mod,seq:list(seq),
   'CFL_FAMS':[],'cfl_fam_ru':lambda x:x,'SMC_NAME':{},'HTF_NAME':{}}
for mod,pre,flag in [('emx','EMX','EMW'),('smc','SMC','SMC'),('htf','HTF','HTF'),('cfl','CFL','CFL')]:
 g['_'+pre]={'model':{},'trades':rows,'armed':[]}
 g['_'+mod+'_lock']=threading.RLock()
 g.update({flag+'_ENABLED':True,'AUTOTRADE_ENABLED_'+flag:True,'TELEGRAM_ALERTS_'+flag:False,pre+'_MODEL_VER':1,pre+'_RISK_DEFAULT':.5})
exec(compile(ast.Module(nodes,[]),str(src),'exec'),g)
checks=0
for mod in ('emx','smc','htf','cfl'):
 st=g[mod+'_stats']()
 assert (st['n'],st['sum'],st['avg'],st['wr'])==(1,2.,2.,100.),(mod,st);checks+=1
 assert st['live_check']==[2.],(mod,st);checks+=1
 assert st['closed_unverified']==2,(mod,st);checks+=1
 assert [x['symbol'] for x in st['closed_unverified_last']]==['UNKNOWN_USDT','LEGACY_USDT'],(mod,st);checks+=1
 assert len(st['last'])==1 and st['open'][0]['symbol']=='OPEN_USDT',(mod,st);checks+=1
 if mod=='cfl':
  assert st['closed_no_data']==1,(mod,st);checks+=1
print('PASS',checks,'real close visibility checks')
