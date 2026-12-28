"""Offline regression: no bot import, exchange/HTTP/order stubs only. Set VP_SOURCE to replay a baseline."""
import ast, math, os, sys, unittest, threading
from pathlib import Path
from types import SimpleNamespace
SRC = Path(os.environ.get("VP_SOURCE",Path(__file__).resolve().parents[2]/"vp_poc_screener.py"))
NAMES = set("""
emx_settle smc_settle htf_settle cfl_settle emx_part_tick smc_be_tick _cs_walk _cfl_finish
_level_bn_bars _level_bn_signal _level_bn_settle _level_bn_part_ready
_bno_safe_part _bno_safe_close _bno_order_reply _strategy_entry_ready _strategy_close_confirmed _strategy_partial_ok
_confirmed_model_exit _model_entry_facts _model_real_data_warning _journal_partial_failure _bno_match_trade bno_trade_pending bno_has_trade
""".split())
tree = ast.parse(SRC.read_text())
nodes = [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in NAMES]
for n in nodes:
    n.decorator_list = []
CODE = compile(ast.Module(body=nodes,type_ignores=[]),str(SRC),"exec")
H=3600; B=480000*H; MODS=("emw","smc","htf","cfl")
def bar(i,lo=99,hi=101,cl=100,op=100):
    return {"time":B+i*H,"open":op,"high":hi,"low":lo,"close":cl}

class World:
    def __init__(self,m,cs=None,sh=0,ft=H//2):
        self.m=m; self.now=B+H+5;self.closes=[];self.parts=[];self.errors=[];self.calls=[];self.p=100;self.rc=True;self.saves=True;self.notices=[]
        self.cs=cs if cs is not None else [bar(0)]
        self.sym="X_USDT";self.bsym="1000XUSDT";self.scale=1000
        self.t=t=dict(id=m+"1",symbol=self.sym,side=1,direction="LONG",entry=100,sl=95,tp=120,hs=90,ch=4,hx=2,hold=24,
                      hour=B+sh*H,t_in=B+sh*H,until=B+(sh+24)*H,status="OPEN",real=True,ex="binance",part_done=False,
                      r=None,tf="4h",n=5,rv=4,fam="SMC",sel=True,bsym=self.bsym,scl=self.scale)
        self.rec=r=dict(mode=m,bsym=self.bsym,scl=self.scale,side=1,entry=100*self.scale,entry_t=B+ft,trade_id=t["id"],
                        entry_id="oid",entry_t_source="updateTime",entry_time_verified=True,entry_px_verified=True,sl_px=90*self.scale,tp_px=120*self.scale)
        self.rows={self.bsym:dict(amt=1)}
        def read(path,params):
            assert path=="/fapi/v1/klines" and params["symbol"]==self.bsym and params["interval"]=="1h"
            self.calls.append(params)
            return [[q["time"]*1000]+[q[k]*self.scale for k in ("open","high","low","close")] for q in self.cs
                    if params["startTime"]<=q["time"]*1000<=params["endTime"]]
        def legacy(*_):
            return [[c["time"] for c in self.cs]]+[[c[k]*self.scale for c in self.cs] for k in ("open","high","low","close")]+[[]]
        def close(*a,**kw):
            self.closes.append((a,kw));return {"ok":self.rc}
        def part(*a,**kw):
            self.parts.append((a,kw));return {"ok":self.rc}
        self.g=g=dict(math=math,time=SimpleNamespace(time=lambda:self.now,monotonic=lambda:self.now),_PARTIAL_JOURNAL_LOCK=threading.Lock(),_PARTIAL_JOURNAL_SEEN={},
                      _bno_lock=threading.RLock(),_BNO=dict(loaded=True,pos={self.sym:r}),bnf_order=lambda *a:None,
                      bnf_positions=lambda:self.rows,bn_map_any=lambda s:(self.bsym,self.scale),_bn_gate_sym=lambda s:(self.sym,self.scale),
                      close_position_for_mode=close, part_take_on_exchange=part,
                      trade_exchange=lambda m,t:t.get("ex"),_strategy_live_prices=lambda *a:{self.sym:self.p},
                      _cfl_get=read,cfl_klines=legacy,bnf_prices=lambda:{self.bsym:self.p*self.scale},
                      _strategy_trade_candles=lambda m,t,start,end:[c for c in self.cs if c["time"]>=start],
                      log_error=lambda msg:self.errors.append(msg),notify_trade_result=lambda *a,**kw:self.notices.append((a,kw)),
                      EMX_FEE=0,EMX_FUND=0,SMC_FEE=0,SMC_FUND=0,SMC_BE_R=2,
                      EMX_TF_NAME={"4h":"4h"},SMC_NAME={},HTF_NAME={},cfl_fam_ru=str,
                      TELEGRAM_ALERTS_EMW=False,TELEGRAM_ALERTS_SMC=False)
        for mod in MODS:
            p="emx" if mod=="emw" else mod
            g["_"+p+"_lock"]=threading.RLock()
            g["_"+p.upper()]=dict(armed=[],armed_at=None,trades=[t] if mod==m else [],model={})
            g[p+"_save"]=lambda:self.saves
        exec(CODE,g)
    def settle(self):
        self.g[("emx" if self.m=="emw" else self.m)+"_settle"](self.now)
        assert not any("trade X_USDT:" in s for s in self.errors),self.errors

class Test(unittest.TestCase):
    def all(self,check,mods=MODS):
        for m in mods:
            with self.subTest(mode=m):
                check(World(m))
    def test_containing_wick(self):
        def check(w):
            w.cs=[bar(0,lo=85)];w.settle();self.assertEqual((w.closes,w.t["status"]),([],"OPEN"))
        self.all(check)
    def test_fill_price_and_deadline(self):
        def check(w):
            w.rec["entry"]=102*w.scale; w.t["hour"]=w.t["t_in"]=B-5*H;w.t["hold"]=3;w.cs=[];w.settle()
            self.assertFalse(w.closes);self.assertEqual((w.t["entry"],w.t["sl"],w.t["real_until"]),(102,95,B+3*H))
            w.now=B+3*H;w.settle();self.assertEqual((len(w.closes),w.t["result"],w.t["r"],w.t["exit"]),(1,"TIME_EXIT",None,None))
        self.all(check)
    def test_actual_deadline_without_candles(self):
        def check(w):
            w.cs=[];w.t["hold"]=1;w.settle()
            self.assertEqual((len(w.closes),w.t["result"],w.t.get("r_basis")),(1,"TIME_EXIT","actual_entry_strategy_exit"))
        self.all(check)
    def test_no_take_in_containing_hour(self):
        def check(w):
            w.cs=[bar(0,hi=131,cl=128)];w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_postfill_target(self):
        def check(w):
            w.cs=[bar(0),bar(1,hi=121)];w.now=B+2*H;w.settle();self.assertEqual(len(w.closes),1)
            self.assertEqual((w.t["r"],w.t["exit"],w.t.get("signal_exit_t")),(None,None,B+2*H));self.assertEqual(w.t["result"],"WIN")
            self.assertEqual(w.notices[0][0][4:7],(None,"Выход по уровню тейка",None))
        self.all(check)
    def test_utc_soft_close_not_emergency(self):
        def check(w):
            w.cs=[bar(0),bar(1,lo=91,cl=94),bar(2),bar(3,lo=91,cl=94)]
            w.now=B+2*H;w.settle();self.assertFalse(w.closes)
            w.now=B+4*H;w.settle();self.assertEqual((len(w.closes),w.t["result"],w.t["sl"]),(1,"STOP_CLOSE",95))
        self.all(check)
    def test_legacy_queued_paper_cannot_close(self):
        def check(w):
            w.t["close_pending"]=dict(status="CLOSED",result="LOSS",exit=90,r=-2,t_out=B);w.cs=[];w.settle()
            self.assertEqual((w.closes,w.t.get("close_pending"),w.t["status"]),([],None,"OPEN"))
        self.all(check)
    def test_fully_postfill_hard_stop(self):
        def check(w):
            w.now=B+2*H;w.cs=[bar(0),bar(1,lo=88)];w.settle()
            self.assertEqual((len(w.closes),w.t.get("result"),w.t["r"]),(1,"HARD_STOP",None))
        self.all(check)
    def test_close_must_be_confirmed(self):
        def check(w):
            w.now=B+2*H;w.cs=[bar(0),bar(1,lo=88)];w.rc=False;w.settle();self.assertEqual(w.t["status"],"OPEN")
            self.assertTrue(w.t.get("level_exit_signal"));w.cs=[];w.rc=True;w.settle();self.assertEqual(w.t["status"],"CLOSED")
        self.all(check)
    def test_failed_persist_no_post(self):
        def check(w):
            w.now=B+2*H;w.cs=[bar(0),bar(1,lo=88)];w.saves=False;w.settle()
            self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_missing_id(self):
        def check(w):
            w.rec["trade_id"]=None;w.rec["entry_id"]="different";w.t["entry_order_id"]="oid"
            w.now=B+26*H;w.settle();self.assertEqual((w.closes,w.t["status"]),([],"OPEN"))
        self.all(check)
    def test_legacy_exact_order_id(self):
        def check(w):
            w.rec["trade_id"]=None;w.t["entry_order_id"]="oid";w.now=B+26*H;w.settle()
            self.assertEqual((len(w.closes),w.t["status"]),(1,"CLOSED"))
        self.all(check)
    def test_exact_id_wrong_mode(self):
        def check(w):
            w.rec["mode"]="other";w.now=B+26*H;w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_pending(self):
        def check(w):
            w.rec["pending"]="unknown";w.now=B+26*H;w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_unknown_fill(self):
        def check(w):
            w.rec["entry_time_verified"]=False;w.now=B+26*H;w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_missing_then_reappears(self):
        def check(w):
            w.g["_BNO"]["pos"].clear();w.rows={};w.settle();w.now+=4;w.settle()
            self.assertEqual(w.t["status"],"OPEN");w.rows={w.bsym:{"amt":1}};w.now+=5;w.settle()
            w.rows={};w.now+=1;w.settle();self.assertEqual(w.t["status"],"OPEN")
            w.now+=6;w.settle();self.assertEqual((w.closes,w.t["result"],w.t["r"]),([],"EXCHANGE_EXIT",None))
        self.all(check)
    def test_durable_close_executor(self):
        def check(w):
            w.rec["close_requested"]=True;w.now=B+26*H;w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check)
    def test_short_scaled(self):
        def check(w):
            w.rec.update(side=-1,tp_px=80*w.scale,sl_px=110*w.scale)
            w.t.update(side=-1,direction="SHORT",sl=105,hs=110,tp=80)
            w.cs=[bar(0,hi=125),bar(1,lo=79)];w.now=B+2*H;w.settle();self.assertEqual(w.t["result"],"WIN")
            self.assertTrue(w.calls);self.assertIsNone(w.t["r"])
        self.all(check,("smc","emw","cfl"))
    def test_gap_forming_no_wick(self):
        def check(w):
            w.now=B+3*H-1;w.cs=[bar(0),bar(2,lo=80)];w.settle();self.assertFalse(w.closes)
            w.now=B+3*H+1;w.settle();self.assertFalse(w.closes)
        self.all(check)
    def test_virtual_and_gate_keep_walk(self):
        def check(w):
            w.t["real"]=False;w.g["_BNO"]["pos"].clear();w.cs=[bar(0,lo=88)];w.settle()
            self.assertEqual((w.t["result"],w.t["r"],w.closes),("LOSS",-2,[]))
        self.all(check)
        def gate(w):
            w.t["ex"]="gate";w.g["_BNO"]["pos"].clear();w.cs=[bar(0,lo=88)];w.settle()
            self.assertEqual((w.t["result"],w.t["r"],len(w.closes)),("LOSS",-2,1))
        self.all(gate)
    def test_no_hypothetical_be(self):
        def check(w):
            w.t.update(part_r=2,part_f=.5);w.now=B+3*H
            w.cs=[bar(0),bar(1,hi=119),bar(2,lo=96)];w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["status"],"OPEN")
        self.all(check,("emw","smc"))
    def test_confirmed_be_only_after_switch(self):
        def check(w):
            w.rec.update(partial={"qty":0},part_complete=True,sl_px=100*w.scale,part_complete_t=B+2*H+250)
            w.cs=[bar(0),bar(1,lo=96),bar(2,lo=96,cl=101),bar(3,lo=97)]
            w.now=B+3*H;w.settle();self.assertFalse(w.closes)
            w.now=B+4*H;w.settle();self.assertEqual((len(w.closes),w.t["result"],w.t["r"]),(1,"BREAKEVEN",None))
        self.all(check,("emw","smc"))
    def test_unconfirmed_be(self):
        def check(w):
            w.rec.update(partial={"qty":0},sl_px=100*w.scale);w.t["be_done"]=True
            w.now=B+2*H;w.cs=[bar(0),bar(1,lo=97)];w.settle();self.assertFalse(w.closes)
        self.all(check,("emw","smc"))
    def test_ema_part_actual_r_time_and_id(self):
        w=World("emw",sh=-2);w.rec.update(entry=102*w.scale);w.t.update(part_r=2,part_f=.5)
        w.now=B+H//2+5;w.p=119;w.g["emx_part_tick"]();self.assertFalse(w.parts)
        w.now=B+H+3;w.p=112;w.g["emx_part_tick"]();self.assertFalse(w.parts)
        w.p=116;w.g["emx_part_tick"]();self.assertEqual(len(w.parts),1);self.assertTrue(w.t["part_done"])
    def test_smc_be_actual_r_and_time(self):
        w=World("smc",sh=-2);w.rec.update(entry=102*w.scale);w.cs=[bar(-1,hi=135),bar(0,hi=128),bar(1,hi=113)]
        w.g["smc_be_tick"]();self.assertFalse(w.parts)
        w.now=B+2*H+3;w.g["smc_be_tick"]();self.assertFalse(w.parts)
        w.cs += [bar(2,hi=117)];w.now=B+3*H+3;w.g["smc_be_tick"]();self.assertEqual(len(w.parts),1)
    def test_owned_unadopted_never_becomes_virtual(self):
        def check(w):
            w.t["real"]=False;w.t.pop("ex");w.cs=[bar(0,lo=80)];w.now=B+26*H;w.settle()
            self.assertEqual((w.t["status"],w.closes),("OPEN",[]))
        self.all(check)
    def test_inflight_partial_deferred_to_executor(self):
        def check(w):
            w.rec["partial"]={"cid":"pending"};w.now=B+26*H;w.cs=[bar(0,lo=80)];w.settle()
            self.assertEqual((w.t["status"],w.closes),("OPEN",[]))
        self.all(check,("emw","smc"))
    def test_creation_is_not_fill_time(self):
        def check(w):
            w.rec.pop("entry_t_source")
            w.t.update(entry_facts_oid="oid",entry_real=100,entry_real_t=B-2*H)
            x={"symbol":w.bsym,"orderId":"oid","side":"BUY","executedQty":"1","avgPrice":100*w.scale,"time":(B-2*H)*1000}
            calls=[];w.g["bnf_order"]=lambda *args:(calls.append(args) or x)
            w.cs=[bar(0,lo=88)];w.settle();self.assertFalse(w.closes);self.assertFalse(w.t.get("level_entry_source"))
            x["updateTime"]=(B+1800)*1000;w.settle();self.assertFalse(w.closes);self.assertEqual(w.t["entry_real_t"],B+1800)
            w.settle();self.assertEqual(len(calls),2);self.assertEqual(w.t["level_entry_bsym"],w.bsym)
        self.all(check)
    def test_scoped_reply_timestamp(self):
        w=World("emw");r=w.rec
        for k in ("entry_t_source","entry_time_verified","entry_t"):
            r.pop(k)
        r["pending"]="CID";w.g["bno_save"]=lambda:True
        x=dict(clientOrderId="CID",symbol=w.bsym,orderId=1,avgPrice="100000",executedQty="1",status="PARTIALLY_FILLED",time=B*1000)
        self.assertTrue(w.g["_bno_order_reply"](w.sym,r,x));self.assertFalse(r.get("entry_time_verified"))
        x["updateTime"]=(B+200)*1000;w.g["_bno_order_reply"](w.sym,r,x);self.assertEqual(r["entry_t"],B+200)
        x.update(status="FILLED",updateTime=(B+500)*1000);w.g["_bno_order_reply"](w.sym,r,x)
        self.assertEqual((r["entry_t_source"],r["entry_t"]),("updateTime",B+500))
    def test_strong_identity_disagreement(self):
        def check(w):
            w.t["entry_order_id"]="other";w.now=B+26*H;w.settle();self.assertEqual((w.closes,w.t["status"]),([],"OPEN"))
        self.all(check)
    def test_nonmatching_queued_outcome_removed(self):
        def check(w):
            w.t.update(close_pending="LOSS",level_exit_signal={"trade_id":w.t["id"],"oid":"other","fill_t":B,"kind":"LOSS"})
            w.settle();self.assertFalse(w.closes);self.assertFalse(w.t.get("close_pending"));self.assertFalse(w.t.get("level_exit_signal"))
        self.all(check)
    def test_overdue_during_partial_then_resume(self):
        w=World("emw");w.rec["partial"]={"cid":"ours"};w.now=B+26*H
        w.settle();w.settle();self.assertEqual(w.closes,[]);self.assertEqual(w.t["close_pending"],"TIME_EXIT")
        self.assertEqual(sum("срок выхода наступил" in msg for msg in w.errors),1)
        w.rec.pop("partial");w.settle();self.assertEqual((len(w.closes),w.t["result"]),(1,"TIME_EXIT"))
    def partworld(self):
        w=World("emw");r=w.rec
        r.update(partial=dict(qty=2,before=5,cid="CID"),qty=5,sl_id="s")
        w.account={"amt":5,"entry":100000}
        w.answer=dict(orderId=2,clientOrderId="CID",symbol=w.bsym,side="SELL",executedQty="0",status="EXPIRED")
        w.g.update(_bno_owned=lambda r,rows:(w.account,False),AUTOTRADE_DRY_RUN=False,bno_save=lambda:w.saves,
                   bnf_order_by_cid=lambda *a:w.answer,_bno_safe_cancel=lambda *a:True,_bno_verify_stop_target=lambda r:True)
        return w
    def test_terminal_partial_zero(self):
        w=self.partworld();res=w.g["_bno_safe_part"]("emw",w.t,.5)
        self.assertFalse(res["ok"]);self.assertFalse(w.rec.get("partial"));self.assertEqual(w.rec["part_no_fill"],"CID")
        self.assertEqual(w.rec["sl_px"],90000)
        w.now=B+26*H;w.settle();self.assertEqual(w.t["result"],"TIME_EXIT")
    def test_terminal_partial_with_filled_remainder(self):
        w=self.partworld();w.answer["executedQty"]="1";w.account["amt"]=4
        self.assertTrue(w.g["_bno_safe_part"]("emw",w.t,.5)["ok"]);self.assertEqual(w.rec["qty"],4)
        self.assertEqual((w.rec["part_complete_t"],w.rec["sl_px"]),(int(w.now),100000))
        w.settle();self.assertTrue(w.t["part_done"])
    def test_terminal_partial_untrusted_never_released(self):
        for field,value in (("clientOrderId","other"),("symbol","other"),("side","BUY"),("orderId",None),
                            ("executedQty","nan"),("status","NEW")):
            with self.subTest(field=field):
                w=self.partworld();w.answer[field]=value
                self.assertFalse(w.g["_bno_safe_part"]("emw",w.t,.5)["ok"]);self.assertTrue(w.rec.get("partial"))
                self.assertFalse(w.rec.get("part_no_fill"));self.assertFalse(w.rec.get("part_complete"))
    def test_partial_remainder_mismatch_and_save_error(self):
        w=self.partworld();w.account["amt"]=4
        self.assertFalse(w.g["_bno_safe_part"]("emw",w.t,.5)["ok"]);self.assertTrue(w.rec.get("partial"))
        w.account["amt"]=5;w.saves=False
        self.assertFalse(w.g["_bno_safe_part"]("emw",w.t,.5)["ok"]);self.assertTrue(w.rec.get("partial"))
        self.assertFalse(w.rec.get("part_no_fill"))
    def test_new_full_close_cannot_overlap_partial(self):
        w=self.partworld();res=w.g["_bno_safe_close"]("emw",w.sym,"LONG",trade=w.t)
        self.assertFalse(res["ok"]);self.assertIn("частичный",res["reason"]);self.assertFalse(w.rec.get("close_requested"))
    def test_absence_uses_confirmed_symbol_not_remap(self):
        w=World("emw");w.settle();self.assertEqual(w.t["level_entry_bsym"],w.bsym)
        w.g["bn_map_any"]=lambda s:("XUSDT",1);w.g["_BNO"]["pos"].clear();w.settle();w.now+=10;w.settle()
        self.assertEqual(w.t["status"],"OPEN")
    def test_unowned_no_partial(self):
        for m,fn in [("emw","emx_part_tick"),("smc","smc_be_tick")]:
            w=World(m,[bar(0),bar(1,hi=118)],sh=-2);w.rec["trade_id"]="foreign";w.p=119;w.t.update(part_r=2,part_f=.5)
            w.now=B+2*H+3;w.g[fn]();self.assertFalse(w.parts)

if __name__=="__main__":
    unittest.main()

