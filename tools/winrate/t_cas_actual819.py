"""Offline AST regression: replay CAS settle/partial and real-fill ownership without importing the bot."""
import ast,math,sys,time,threading,unittest,warnings
from pathlib import Path
p=Path(sys.argv.pop(1)) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
with warnings.catch_warnings():
    warnings.simplefilter("ignore",SyntaxWarning)
    tree=ast.parse(p.read_text())
names={"_bno_match_trade","bno_trade_pending","_confirmed_model_exit","_model_entry_facts","_model_real_data_warning","_cas_close_confirmed","_cas_settle_binance","_strategy_entry_ready","cas_settle","cas_part_tick","notify_trade_result","_journal_partial_failure"}
code=compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],[]),"<offline CAS>","exec")
H=36000;STEP=3600
def bar(t=H,o=100,h=106,l=94,c=100):return dict(time=t,open=o,high=h,low=l,close=c)
def fixture(side=1,**opts):
    close=[];part=[];logs=[];messages=[];symbol="X_USDT"
    stop=100-side*10;target=100+side*20
    t=dict(id="cas_1",symbol=symbol,side=side,direction="LONG" if side>0 else "SHORT",status="OPEN",real=True,
           ex="binance",hour=H,hold=4,until=H+4*STEP,entry=None,sl=stop,tp=target,risk=10,px=100,part_r=1,part_f=.5,
           risk_px=10,take_r=2,part_done=False,entry_real=100,entry_real_t=H+300,entry_order_id="1")
    t.update(opts)
    r=dict(mode="cas",side=side,trade_id=t["id"],bsym="XUSDT",scl=1,entry=100,entry_id="1",entry_t=H+300,
           entry_time_verified=True,entry_px_verified=True,qty=1,sl_px=stop,tp_px=target)
    rows=[]
    g=dict(_cas_lock=threading.RLock(),_bno_lock=threading.RLock(),_BNO=dict(loaded=True,pos={symbol:r}),
           _CAS={"trades":[t]},time=time,math=math,PRX_FEE=.001,PRX_FUND=0,cas_save=lambda:True,
           _cas_trade_candles=lambda t,now:rows,trade_exchange=lambda mode,t:t["ex"],bn_map_any=lambda sym:("XUSDT",1),
           bnf_positions=lambda:{},close_position_for_mode=lambda mode,s,d,trade:close.append((mode,s,d,trade["id"])) or {"ok":True},
           part_take_on_exchange=lambda mode,trade,frac:part.append((mode,trade["id"],frac)) or {"ok":True},
           TELEGRAM_ALERTS_CAS=False,TELEGRAM_ALERTS_TRADE_RESULTS=True,TELEGRAM_TRADE_RESULTS_REAL_ONLY=False,TELEGRAM_ENABLED=True,
           _TRADE_MOD_NAMES={"cas":"Каскад"},tg_outbox_push=lambda msg,**kw:messages.append(msg),log_error=logs.append,
           _PARTIAL_JOURNAL_LOCK=threading.Lock(),_PARTIAL_JOURNAL_SEEN={},mod_live_prices=lambda mode:{"X_USDT":109})
    exec(code,g)
    return g,t,r,rows,close,part,logs,messages
class TestCAS(unittest.TestCase):
    def test_prefill_wicks_long_short_not_close(self):
        for side in (1,-1):
            g,t,r,b,cl,*_=fixture(side);b.append(bar(h=125,l=85));g["cas_settle"](H+STEP)
            self.assertEqual(cl,[]);self.assertEqual(t["status"],"OPEN")
    def test_prefill_paper_no_trade_not_close(self):
        g,t,r,b,cl,*_=fixture();b.append(bar(o=89,l=85));g["cas_settle"](H+STEP)
        self.assertEqual(cl,[]);self.assertEqual(t["entry"],100)
    def test_fill_hour_close_or_later_wick_valid(self):
        for side in (-1,1):
            for k in ("first_close","later_wick"):
                g,t,r,b,cl,pa,log,msg=fixture(side)
                b.append(bar(h=125,l=85,c=(100+side*21) if k=="first_close" else 100))
                if k=="later_wick":b.append(bar(t=H+STEP,h=125,l=85))
                g["cas_settle"](H+len(b)*STEP)
                self.assertEqual(cl,[("cas","X_USDT",t["direction"],"cas_1")]);self.assertIsNone(t["r"]);self.assertIsNone(t["exit"]);self.assertEqual(t["result"],"LEVEL_EXIT");self.assertIn("цена выхода не подтверждена",msg[0]);self.assertEqual(log,[])
    def test_no_virtual_move_to_be_on_real(self):
        g,t,r,b,cl,*_=fixture();b.extend([bar(h=115,c=105),bar(t=H+STEP,h=106,l=98,c=99)]);g["cas_settle"](H+2*STEP)
        self.assertFalse(cl);self.assertEqual(t["status"],"OPEN")
    def test_be_prechange_wick_not_a_signal_postchange_wick_is(self):
        g,t,r,b,cl,*_=fixture(part_done=True,part_done_t=H+STEP+200)
        r["sl_px"]=100;b.extend([bar(c=104),bar(t=H+STEP,l=95,c=104)])
        g["cas_settle"](H+2*STEP);self.assertFalse(cl)
        b.append(bar(t=H+2*STEP,l=97,c=104));g["cas_settle"](H+3*STEP);self.assertEqual(len(cl),1)
    def test_owner_mismatch_unknown_pending_never_close(self):
        for kind in ("wrong","pending","unverified","not_loaded"):
            g,t,r,b,cl,*_=fixture();b.append(bar(h=130,l=85,c=130))
            if kind=="wrong":r["trade_id"]="OTHER"
            if kind=="pending":r["pending"]="CID"
            if kind=="unverified":r["entry_time_verified"]=False;g["bnf_order"]=lambda *a:None
            if kind=="not_loaded":g["_BNO"]["loaded"]=False
            g["cas_settle"](H+STEP);self.assertFalse(cl);self.assertEqual(t["status"],"OPEN")
    def test_missing_bars_do_not_fill_but_time_uses_actual_hour(self):
        g,t,r,b,cl,*_=fixture();r["entry_t"]=H+STEP+100;b.append(bar(t=H+2*STEP,h=125,c=121))
        g["cas_settle"](H+4*STEP);self.assertFalse(cl)
        g["close_position_for_mode"]=lambda *a,**kw:{"ok":False};g["cas_settle"](H+5*STEP)
        self.assertEqual(t["status"],"OPEN");self.assertEqual(t["close_pending"],"TIME_EXIT")
        g["close_position_for_mode"]=lambda *a,**kw:{"ok":True};g["cas_settle"](H+5*STEP+30)
        self.assertEqual(t["result"],"TIME_EXIT");self.assertIsNone(t["r"])
    def test_flat_exact_receipt_requires_two_reads_no_live_request(self):
        g,t,r,b,cl,*_=fixture();g["_BNO"]["pos"]={};b.append(bar(l=80))
        g["cas_settle"](H+STEP);self.assertEqual(t["status"],"OPEN")
        g["cas_settle"](H+STEP+30);self.assertEqual(t["result"],"EXCHANGE_EXIT");self.assertFalse(cl)
    def test_virtual_walk_unchanged(self):
        g,t,r,b,cl,*_=fixture(real=False);b.append(bar(l=85));g["cas_settle"](H+STEP)
        self.assertFalse(cl);self.assertEqual(t["result"],"LOSS");self.assertAlmostEqual(t["r"],-1.01)
    def test_real_partial_uses_actual_fill(self):
        g,t,r,b,cl,pa,*_=fixture();t["entry_real"]=104;r["entry"]=104
        g["mod_live_prices"]=lambda m:{"X_USDT":113};g["cas_part_tick"]();self.assertFalse(pa)
        g["mod_live_prices"]=lambda m:{"X_USDT":118};g["cas_part_tick"]();self.assertEqual(pa,[("cas","cas_1",.5)]);self.assertTrue(t["part_done_t"])
    def test_partial_unknown_stays_pending(self):
        g,t,r,b,cl,pa,*_=fixture();r["pending"]="CID"
        g["mod_live_prices"]=lambda m:{"X_USDT":125};g["cas_part_tick"]();self.assertFalse(pa)
    def test_healthy_notice_bytes_unchanged(self):
        g,t,r,b,cl,pa,log,msg=fixture()
        g["notify_trade_result"]("cas","X_USDT","LONG",100,120,"WIN",2,real=False)
        self.assertEqual(msg,["✅ ТЕЙК · Каскад · X LONG\nвход 100 → выход 120 · +2.00R · +20.00% движения\n🧪 виртуальная (без биржи)"])
if __name__=="__main__":unittest.main()
