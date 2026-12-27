import ast,pathlib,threading,time,json,unittest,sys,contextlib,math,types
p=pathlib.Path(sys.argv.pop(1) if len(sys.argv)>1 else str(pathlib.Path(__file__).resolve().parents[2]/'vp_poc_screener.py'))
tree=ast.parse(p.read_text())
names={'_strategy_entry_ready','_strategy_close_confirmed','_strategy_trade_candles','_strategy_live_prices','_strategy_partial_ok','_cs_walk','emx_fire','emx_settle','smc_settle','htf_settle','cas_settle','_cas_close_confirmed','_cas_settle_binance','_confirmed_model_exit','_model_entry_facts','_model_real_data_warning','_bno_match_trade','smc_be_tick','emx_part_tick','_level_bn_bars','_level_bn_signal','_level_bn_settle','_level_bn_part_ready','bno_has_trade'}
ns=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[])
for n in ns.body:n.decorator_list=[]
def fixture():
    now=3600*100
    g=dict(math=math,_bno_lock=threading.RLock(),_BNO=dict(loaded=True,pos={}),time=time,threading=threading,json=json,log_error=lambda *_:None,send_telegram=lambda *_a,**_k:None,notify_trade_result=lambda *_a,**_k:None,EMX_FEE=0,EMX_FUND=0,SMC_FEE=0,SMC_FUND=0,PRX_FEE=0,PRX_FUND=0,SMC_BE_R=1.,SMC_NAME={},HTF_NAME={},EMX_TF_NAME={'h':'h'},EMX_MODEL_VER=1,TELEGRAM_ALERTS_EMW=False,TELEGRAM_ALERTS_SMC=False,TELEGRAM_ALERTS_HTF=False,AUTOTRADE_ENABLED_EMW=False,AUTOTRADE_ENABLED_SMC=False,AUTOTRADE_ENABLED_HTF=False,EMX_RISK_DEFAULT=1.,MODULE_RISK_PCT={},_close_stop_rule=lambda m:(0,1.),bn_routed=lambda m:True,trade_exchange=lambda m,t:'binance',bno_trade_pending=lambda m,t:False)
    for mod,st in [('emx','_EMX'),('smc','_SMC'),('htf','_HTF'),('cas','_CAS')]:
        g[st]=dict(trades=[],armed=[],armed_at=None,model={});g['_'+mod+'_lock']=threading.Lock();g[mod+'_save']=lambda:True
    exec(compile(ns,'<offline extracted>','exec'),g)
    g['_strategy_trade_candles']=lambda *a:[]
    g['_cas_trade_candles']=lambda *a:[]
    g['_cfl_get']=lambda *a:[]
    g['bnf_prices']=lambda:{'XUSDT':102.}
    g['time']=types.SimpleNamespace(time=lambda:now)
    g['bnf_order']=lambda bsym,oid:{'orderId':oid,'symbol':bsym,'side':'BUY','executedQty':'1','avgPrice':'100','updateTime':(now-23*3600-3540)*1000}
    return g,now
def tr(now,**kw):return dict(id='x',symbol='X_USDT',side=1,direction='LONG',status='OPEN',real=True,hour=now-24*3600,hold=1,until=now-23*3600,entry=100,px=100,sl=99,tp=102,risk=1,part_r=1,part_f=.3,rv=4,tf='h',n=1,fam=1,**kw)
class Tests(unittest.TestCase):
    def test_all_time_exit_confirmed(self):
        for mod,st in [('emx','_EMX'),('smc','_SMC'),('htf','_HTF'),('cas','_CAS')]:
            g,now=fixture(); t=tr(now);g[st]['trades']=[t]
            mode='emw' if mod=='emx' else mod
            g['_BNO']['pos'][t['symbol']]=dict(mode=mode,trade_id=t['id'],side=t['side'],scl=1,
                bsym='XUSDT',entry=100,entry_id='1',entry_t=t['hour']+60,entry_time_verified=True,entry_t_source="updateTime",
                entry_px_verified=True,sl_px=t['sl'],tp_px=t['tp'])
            calls=[];g['close_position_for_mode']=lambda *a,**kw:(calls.append(kw['trade']) or {'ok':False})
            g[mod+'_settle'](now);self.assertEqual(t['status'],'OPEN',mod);self.assertIn('close_pending',t);self.assertEqual(calls,[t])
            g['close_position_for_mode']=lambda *a,**kw:{'ok':True};g[mod+'_settle'](now)
            self.assertEqual(t['status'],'CLOSED',mod)
    def test_pending_no_virtual_settlement(self):
        g,now=fixture();t=tr(now,entry_pending=True);t['real']=False;g['_EMX']['trades']=[t]
        g['bno_trade_pending']=lambda *a:True;g['emx_settle'](now);self.assertTrue(t['entry_pending']);self.assertEqual(t['status'],'OPEN')
    def test_ema_durable_before_execute(self):
        g,now=fixture();g.update(AUTOTRADE_ENABLED_EMW=True,_emx_can_open=lambda *a:True,emx_coin_ok=lambda *a:True)
        saved=[]
        g['emx_save']=lambda:saved.append(dict(g['_EMX']['trades'][0])) or True
        def execute(*a,**kw):
            self.assertTrue(saved and saved[0]['entry_pending']);self.assertEqual(kw['extra']['trade_id'],saved[0]['id'])
            return {'status':'PENDING'}
        g['execute_autotrade']=execute
        a=dict(symbol='X_USDT',side=1,tf='h',n=1,hour=now,lv=100,sl=99,tp=102,score=1)
        g['emx_fire'](a,now,100);self.assertTrue(g['_EMX']['trades'][0]['entry_pending'])
        g['_EMX']['trades']=[];g['emx_save']=lambda:False;g['execute_autotrade']=lambda *a,**k:self.fail('order without save')
        g['emx_fire'](a,now,100);self.assertEqual(g['_EMX']['trades'],[])
    def test_partial_not_marked_on_failure(self):
        g,now=fixture();t=tr(now);t.update(hold=48);g['_EMX']['trades']=[t];g['_strategy_live_prices']=lambda *a:{'X_USDT':102};g['part_take_on_exchange']=lambda *a:{'ok':False}
        g['_BNO']['pos'][t['symbol']]=dict(mode='emw',trade_id=t['id'],side=1,scl=1,bsym='XUSDT',entry=100,entry_id='1',entry_t=t['hour']+60,entry_time_verified=True,entry_t_source="updateTime",entry_px_verified=True,sl_px=99,tp_px=102)
        g['emx_part_tick']();self.assertFalse(t.get('part_done'))
        g['part_take_on_exchange']=lambda *a:{'ok':True};g['emx_part_tick']();self.assertTrue(t['part_done'])
        t=tr(now);t.update(hold=48);g['_SMC']['trades']=[t];g['_BNO']['pos'][t['symbol']]['mode']='smc';g['_strategy_trade_candles']=lambda *a:[dict(time=now-3600,high=102,low=100)]
        g['_cfl_get']=lambda *_:[[(t['hour']+3600)*1000,100,102,100,101]]
        g['part_take_on_exchange']=lambda *a:'no position';g['smc_be_tick']();self.assertFalse(t.get('be_done'));self.assertFalse(t.get('be_chk'))
if __name__=='__main__':unittest.main()
