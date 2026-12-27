"""Production AST regression. No bot bootstrap, network, or orders."""
import ast, json, os, shutil, sys, tempfile, threading, time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

path=Path(sys.argv[1] if len(sys.argv)>1 else 'vp_poc_screener.py')
tree=ast.parse(path.read_text())
defs={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
checks=0
def ck(x,msg):
    global checks
    assert x,msg
    checks+=1
def load(names,g):
    exec(compile(ast.Module(body=[defs[n] for n in names],type_ignores=[]),str(path),'exec'),g)
stores=[('emx','EMX',600),('nx','NX',800),('prx','PRX',800),('cas','CAS',800),('smc','SMC',600),('htf','HTF',600),('cfl','CFL',600),('rbx','RBX',600),('rbs','RBS',600)]
def bomb(*args,**kw):raise AssertionError('unexpected call')
def fixtures(d):
    g=dict(os=os,json=json,shutil=shutil,time=time,threading=threading,_STATE_IO={'locks':{},'guard':threading.Lock()},
           log_error=lambda *_:None,_state_note=lambda *_:None)
    for fn,st,limit in stores:
        g['_'+st]=dict(loaded=True,trades=[],scan=None,last=[],watch=[],armed=[],armed_at=None,days={},cool={},first={},last_bar=None)
        g['_'+fn+'_lock']=threading.Lock()
        g[st+'_STATE_FILE']=str(Path(d)/f'{fn}.json')
    load(['_state_lock','state_saver','state_write','_strategy_trade_tail','_breakout_load']+
         [f+'_save' for f,_,_ in stores]+['rbx_load','rbs_load'],g)
    return g
with tempfile.TemporaryDirectory() as d, patch('socket.socket',side_effect=AssertionError('network forbidden')):
    g=fixtures(d)
    for fn,st,n in stores:
        tr=[{'id':'old-open','status':'OPEN'}, {'id':'old-pending','status':'PENDING'}, {'id':'close-ack','status':'CLOSED','close_pending':'STOP'},
            {'id':'old-closed','status':'CLOSED'}]+[{'id':str(i),'status':'CLOSED'} for i in range(n+10)]
        g['_'+st]['trades']=tr
        ck(g[fn+'_save']() is True,fn)
        rows=json.loads(Path(g[st+'_STATE_FILE']).read_text())['trades']
        ck([t['id'] for t in rows[:3]]==['old-open','old-pending','close-ack'],fn+' retains active')
        ck(len(rows)==n+3 and rows[-1]==tr[-1],fn+' bounded history')
        g['_'+st]['loaded']=False;g['_'+st]['trades']=[]
        ck(g[fn+'_save']() is False and json.loads(Path(g[st+'_STATE_FILE']).read_text())['trades']==rows,fn+' no save before load')
    for fn,st in [('rbx','RBX'),('rbs','RBS')]:
        p=Path(g[st+'_STATE_FILE']);bak=Path(str(p)+'.bak')
        rows=[{'status':'OPEN','id':'keeper'}]
        p.write_text(json.dumps({'trades':rows}));g['_'+st].update(loaded=True,trades=rows)
        ck(g[fn+'_save']() is True and bak.exists(),fn+' backup')
        p.write_text('{"malformed":true}')
        g['_'+st].update(loaded=False,trades=[])
        ck(g[fn+'_load']() is True and g['_'+st]['trades']==rows,fn+' fallback')
        ck(not p.exists() and list(p.parent.glob(p.name+'.bad-*')),fn+' bad primary preserved')
        ck(g[fn+'_save']() is True and json.loads(bak.read_text())['trades']==rows,fn+' good backup preserved')
        p.write_text('bad primary');bak.write_text('bad backup')
        g['_'+st].update(loaded=False,trades=[])
        ck(g[fn+'_load']() is False and g['_'+st]['load_error'],fn+' fail closed')
        ck(g[fn+'_save']() is False and p.read_text()=='bad primary' and bak.read_text()=='bad backup',fn+' no overwrite')
# Early load before starting workers, and delayed loops don't overwrite live RAM.
source=path.read_text()
start=source.rindex('    stop_previous_instances()')
workers=source.index('threading.Thread(target=_telegram_sender_worker',start)
early=source[start:workers]
for fn,st,_ in stores+[('dlm','DLM',0)]:
    ck(fn+'_load' in early,fn+' early load')
    loop=ast.get_source_segment(source,defs[fn+'_loop'])
    ck('if not _'+st+'.get("loaded")' in loop,fn+' no reload')
for fn,_,_ in stores:
    ck(fn+'_save' in ast.get_source_segment(source,defs['save_everything_before_exit']),fn+' shutdown flush')
# Real P/R retries missing symbols only, preserve previous counts, no delayed entry.
t0=36000; clock=[t0+60];seen=[];opened=[];miss=True
def ev(sym,*args):
    seen.append(sym)
    if sym=='B' and miss: raise RuntimeError('synthetic timeout')
    return [(1,1,[0.,0.],1.,100.)]
model={'tfs':[1],'models':{'1':[1]},'thr':{'1':.5},'rule':{'stop_atr':1,'take_r':2,'hold_bars':12}}
g=dict(_PRX={'scan':None,'last':[],'trades':[]},_prx_lock=threading.Lock(),time=SimpleNamespace(time=lambda:clock[0]),prx_model=lambda:model,
       _zm_closed=lambda *a:[{'time':t0-3600}],_research_syms=lambda *a,**k:['A','B'],RESEARCH_COINS_211=['A','B'],PRX_TOP=100,
       PRX_TFS=[1],PRX_BAND_NAMES=[],NX_NAMES=['b_r24','b_r1'],PRX_BTC_FILTER=6,PRX_BTC_FILTER_1H=3,prx_coin_events=ev,zm_tree_pred=lambda *a:.9,
       heartbeat=lambda *_:None,log_error=lambda *_:None,_prx_live_prices=lambda:{'A':101,'B':102},prx_save=lambda:True,
       prx_open=lambda m,c,h,px,late:opened.append((c['symbol'],px,late)) or True)
load(['_ScanMissingData','_scan_bar_fresh','_scan_work','_scan_merge','_scan_due','prx_scan_once'],g)
g['prx_scan_once']()
ck(seen==['A','B'] and opened==[('A',101,False)] and g['_PRX']['scan']['missed']==['B'],'first partial')
clock[0]+=120;miss=False;seen.clear()
g['prx_scan_once']()
ck(seen==['B'] and opened[-1]==('B',None,True),'only recovered coin, virtual')
ck(g['_PRX']['scan']['coins']==2 and g['_PRX']['scan']['complete'] and g['_PRX']['scan']['attempts']==2,'merged completeness')
ck(not g['_scan_due'](g['_PRX']['scan'],t0,'hour',clock[0]),'complete scan not retried')
# Even a direct late call cannot submit a market or waiting real order.
g.update(PRX_MODEL_VER=2,AUTOTRADE_ENABLED_PRV=True,TELEGRAM_ALERTS_PRV=False,bn_routed=lambda *a:True,
         _prx_scan_venue=lambda:'binance',prx_entry_open=lambda *a:100,
         execute_autotrade=bomb)
load(['prx_open'],g)
for lim in (0.,.3):
    m={'rule':{'stop_atr':1,'take_r':2,'hold_bars':12,'entry_lim_atr':lim,'entry_wait':3}}
    g['prx_open'](m,{'symbol':'L'+str(lim),'side':1,'tf':1,'atr':1.,'score':.9,'px':100.},t0,102.,True)
    t=g['_PRX']['trades'][-1]
    ck(t['late'] and t['rt'] and not t['real'],'late intent blocked')
    ck(g['prx_open'](m,{'symbol':'L'+str(lim),'side':1,'tf':1,'atr':1.,'score':.9,'px':100.},t0,102.,True) is False,'duplicate not counted')
print('PASS',checks,'lifecycle and scanner checks')
