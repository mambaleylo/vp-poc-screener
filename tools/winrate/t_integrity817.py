"""Offline source extraction: real helpers, mocked exchange, temporary files."""
import ast,array,bisect,math,threading,time,os,json,shutil,sys,tempfile
from pathlib import Path
from types import SimpleNamespace as NS
from contextlib import nullcontext
from unittest.mock import Mock,patch
source=Path(sys.argv[1]);tree=ast.parse(source.read_text())
nodes={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
checks=0
def ck(x,msg):
    global checks
    assert x,msg
    checks+=1
def load(g,*names):
    exec(compile(ast.Module(body=[nodes[n] for n in names],type_ignores=[]),str(source),"exec"),g)
def bomb(*a,**k):raise AssertionError("unexpected real operation")
def noop(*a,**k):pass
S=3600;now=5000*S;clock=[now+30];hole=now-3*S
calls=[];phase=["offline"]
def row(t):return [t*1000,"100","103","97","101","0","0","123"]
def get(sym,iv,a,b,n):
    calls.append((a,b,n))
    if a==b==hole:
        if phase[0]=="offline":return []
        if phase[0]=="malformed":return [[hole*1000,"NaN","103","97","101","0","0","123"]]
        return [row(hole)]
    return [row(t) for t in range((a+S-1)//S*S,b+1,S) if t!=hole][:n]
g=dict(array=array,bisect=bisect,math=math,threading=threading,time=NS(time=lambda:clock[0]),
       _BNC={},_bnc_history={},_bnc_key_locks={},_bnc_lock=threading.Lock(),_bnc_get=get,
       _http_is_live=lambda:False,log_error=noop)
with patch('socket.socket',side_effect=AssertionError('network forbidden')):
    load(g,"_bnc_miss_active","_bnc_slice","_bnc_window","_bnc_add","_bnc_gap_due","_bnc_repair","_bnc_read","bn_closed")
    f=g["bn_closed"];key=("TEST_USDT","1h")
    got=f(*key,S,5,now)
    ck(hole not in [b["time"] for b in got] and calls[-1]==(hole,hole,1),"exact targeted initial repair")
    old=g["_BNC"][key];prev=[list(c) for c in old["cols"]];nc=len(calls)
    ck(f(*key,S,5,now)==got and len(calls)==nc,"cooldown, no repeated API")
    clock[0]+=901;phase[0]="good";g["_http_is_live"]=lambda:True
    ck(f(*key,S,5,now)==got and len(calls)==nc,"live cache read never waits for repair")
    g["_http_is_live"]=lambda:False
    out=[];threads=[threading.Thread(target=lambda:out.append(f(*key,S,5,now))) for _ in range(6)]
    for t in threads:t.start()
    for t in threads:t.join()
    ck(len(out)==6 and all(x==out[0] for x in out),"shared repair result")
    ck(len(calls)==nc+1 and calls[-1]==(hole,hole,1),"single-flight exact hole repair")
    ck([b["time"] for b in out[0]]==list(range(now-5*S,now,S)),"restored complete closed window")
    ck([list(c) for c in old["cols"]]==prev,"old immutable snapshot untouched")
    ck(not g["_BNC"][key]["gaps"] and not g["_bnc_gap_due"](g["_BNC"][key],S,5,now),"no redundant repair")
    # Old corrupted values or malformed new rows must never mutate existing data.
    snap=g["_BNC"][key]
    for off in ("NaN","inf","-1","bad"):
        r=row(now);r[1]=off
        try:g["_bnc_add"](snap,[r],S,now+S,5)
        except (ValueError,OverflowError):ck(True,off)
        else:raise AssertionError(off)
    corrupt=row(now);corrupt[2]="90"
    try:g["_bnc_add"](snap,[corrupt],S,now+S,5)
    except ValueError:ck(True,"impossible OHLC")
    else:raise AssertionError("bad high")
    ck([b["time"] for b in f(*key,S,5,now)]==list(range(now-5*S,now,S)),"valid cache unchanged")
    # Malformed repair keeps the old snapshot + retry cooldown; no fabricated bars.
    phase[0]="malformed";key2=("BAD_USDT","1h");calls.clear()
    x=f(*key2,S,5,now)
    ck(hole not in [b["time"] for b in x] and len(calls)==2,"malformed repair rejected")
    ck(f(*key2,S,5,now)==x and len(calls)==2,"malformed repair bounded")
    # Huge gap repair is bounded to 128 exact rows, not full repeated history.
    cols=[array.array("q",[now-1000*S,now-S])]+[array.array("d",[100.,100.]) for _ in range(5)]
    c=dict(cols=cols,gaps=[(now-999*S,now-2*S)])
    span=g["_bnc_gap_due"](c,S,1000,now)
    ck(span==(now-129*S,now-2*S),"128-row upper bound")
    # A gap outside this consumer's lookback is ignored.
    ck(g["_bnc_gap_due"](dict(cols=cols,gaps=c["gaps"]),S,1,now) is None,"outside window")
    # Durable generic backup with valid predecessor and invalid JSON ending in }.
    with tempfile.TemporaryDirectory() as d:
        sg=dict(os=os,json=json,time=time,shutil=shutil,threading=threading,
                _STATE_IO={"guard":threading.Lock(),"locks":{}})
        load(sg,"_state_lock","state_write")
        f=Path(d)/"state.json";bak=Path(str(f)+".bak")
        write=sg["state_write"]
        write(str(f),{"v":1});write(str(f),'{"v":2}')
        ck(json.loads(f.read_text())=={"v":2} and json.loads(bak.read_text())=={"v":1},"initial backup")
        f.write_text('{"v": broken}')
        original_replace=os.replace
        def fail_primary(a,b):
            if os.fspath(b)==str(f):raise OSError("simulated interrupted primary rename")
            return original_replace(a,b)
        with patch("os.replace",side_effect=fail_primary):
            try:write(str(f),{"v":3})
            except OSError:ck(True,"interrupted primary")
            else:raise AssertionError("expected failure")
        ck(json.loads(bak.read_text())=={"v":1},"good backup survives corrupt predecessor")
        ck(f.read_text()=='{"v": broken}' and any(x.read_text()=='{"v": broken}' for x in f.parent.glob("state.json.bad-*")),"corrupt bytes retained")
        write(str(f),{"v":3})
        ck(json.loads(f.read_text())=={"v":3} and json.loads(bak.read_text())=={"v":1},"recovery write retains backup")
        ck(len(list(f.parent.glob("state.json.bad-*")))==1,"repeated save of same damaged predecessor does not accumulate copies")
        try:write(str(f),'{"bad":}')
        except ValueError:ck(True,"invalid new snapshot refused")
        else:raise AssertionError("invalid new write")
        ck(json.loads(f.read_text())=={"v":3},"old valid primary retained")
        f.write_text('[]')
        write(str(f),{"v":4})
        ck(json.loads(bak.read_text())=={"v":1},"valid JSON array is not a usable state object")
        f.write_text('{"v":4}')
        write(str(f),{"v":5})
        ck(json.loads(bak.read_text())=={"v":4},"externally changed valid predecessor verified")
        # Concurrent writers produce whole objects; no orphaned tmp.
        workers=[threading.Thread(target=lambda i=i:[write(str(f),{"writer":i,"seq":j}) for j in range(10)]) for i in range(5)]
        for t in workers:t.start()
        for t in workers:t.join()
        ck("writer" in json.loads(f.read_text()) and "seq" in json.loads(bak.read_text()),"concurrent full snapshots")
        ck(not list(f.parent.glob("*.tmp*")),"temporary cleanup")
    # Classic's scan uses the actual closed timestamp, not a forming candle.
    base=1900800000;mid=base+4*3600;clock[0]=mid+120
    def kl(sec,end=mid,n=8,forming=False):
        t=end//sec*sec
        T=list(range(t-n*sec,t,sec))
        if forming:T.append(t)
        return [T]+[[100.]*len(T) for _ in range(5)]
    cg=dict(time=NS(time=lambda:clock[0],sleep=noop),_cfl_lock=nullcontext(),
            _CFL={"trades":[],"days":{},"first":{"A":0,"B":0},"scan":None,"last_bar":None},
            cfl_model=lambda:{"coins":["A","B"],"thr_coins":["A","B"],"rule":{}},
            cfl_threshold=lambda *a,**k:.5,CFL_W1=20,CFL_WD=20,CFL_W4=20,CFL_FAMS=["f"],
            heartbeat=noop,log_error=noop,_bn_gate_sym=lambda s:(s,1),cfl_save=lambda:True)
    load(cg,"_cfl_closed_ok","_scan_merge","_scan_due","cfl_scan","cfl_open","cfl_settle","_cfl_finish","_cs_walk","_level_bn_bars","_level_bn_signal","_level_bn_settle","_confirmed_model_exit","_model_entry_facts","_model_real_data_warning","_bno_match_trade","_strategy_close_confirmed","_strategy_entry_ready")
    ok=cg["_cfl_closed_ok"]
    ck(ok(kl(86400),86400,mid),"midday daily bar valid without forming daily")
    k=kl(14400,forming=True);k=[col[:-2]+col[-1:] for col in k]
    ck(not ok(k,14400,mid),"forming bar cannot hide missing closed bar")
    k=kl(14400);k=[col[:2]+col[3:] for col in k]
    ck(not ok(k,14400,mid),"internal gap rejected")
    ref_bad=[True];opened=[];added=[];seen=[]
    def candles(sym,iv,n):
        sec={"1h":3600,"4h":14400,"1d":86400}[iv]
        if sym=="BTCUSDT" and ref_bad[0]:return [[] for _ in range(6)]
        return kl(sec,end=mid,forming=True)
    def events(sym,*a):
        seen.append(sym)
        return [(0,-1,[sym,0,4.]),(0,-1,[sym,1,4.])] if sym=="B" else [(0,-1,[sym,0,4.])]
    def score(m,f):
        if f[0]=="B" and f[1]==1:raise ValueError("bad second event")
        return .9
    cg.update(cfl_klines=candles,cfl_tf_events_at=lambda *a:[1],cfl_oi=lambda *a:{},cfl_funding=lambda *a:[],
              cfl_coin_events=events,cfl_score=score,cfl_add_score=lambda d,sc:added.append(sc),cfl_flt_ok=lambda *a:True,
              cfl_open=lambda c,*a:opened.append(c) or True)
    cg["cfl_scan"](mid);sc=cg["_CFL"]["scan"]
    ck(sc["reference_failed"] and sc["coins"]==0 and sc["attempts"]==1 and cg["_CFL"]["last_bar"] is None,"reference failure checkpoint")
    ck(not opened and not added and not seen,"no scores/orders on missing reference")
    ref_bad[0]=False;clock[0]+=120;cg["cfl_scan"](mid);sc=cg["_CFL"]["scan"]
    ck(sc["coins"]==1 and sc["missed"]==["B"] and sc["events"]==1,"partial scoring rollback")
    ck(len(added)==1 and len(opened)==1 and opened[0]["bsym"]=="A" and opened[0]["live"] is None and opened[0]["retry"],"only virtual retry, one good score")
    # Normal healthy scan retains the original drought threshold and learned
    # score set; only one drought-only event and no new coin in the sample.
    mid+=4*S;clock[0]=mid+120;opened.clear();added.clear()
    cg["_CFL"].update(trades=[{"t_in":mid-20*86400,"status":"CLOSED"}],first={"A":0,"B":0,"X":0},scan=None)
    cg.update(cfl_model=lambda:{"coins":["A","B","X"],"thr_coins":["A","B"],"rule":{"drought_d":14,"drought_q":.99}},
              cfl_threshold=lambda m,t,q=None:.6 if q is not None else .9,
              cfl_coin_events=lambda sym,*a:[(0,-1,[sym,0,4.])],cfl_score=lambda m,f:{"A":.8,"B":.7,"X":.75}[f[0]])
    cg["cfl_scan"](mid)
    ck([c["bsym"] for c in opened]==["A"] and opened[0]["live"]==100. and not opened[0]["retry"],"healthy drought and real eligibility unchanged")
    ck(sorted(added)==[.7,.8] and cg["_CFL"]["scan"]["complete"],"only trained universe contributes threshold samples")
    # Direct real-entry save failure must not leave a phantom pending order.
    load(cg,"cfl_open")
    cg.update(_CFL={"trades":[]},cfl_save=lambda:False,execute_autotrade=bomb,bn_routed=lambda *a:True,
              CFL_MODEL_VER=1,AUTOTRADE_ENABLED_CFL=True,TELEGRAM_ALERTS_CFL=False,cfl_set_fill=lambda tr,fill,r:tr.update(entry=fill,sl=95.,tp=115.))
    c=dict(bsym="A",fam="f",S=-1,score=.9,datr=4.,fill=100.,live=101.)
    ck(cg["cfl_open"](c,mid,{"rule":{}}) is False,"failed save refuses order")
    t=cg["_CFL"]["trades"][0]
    ck(t["rt"] and not t.get("entry_pending") and not t["real"],"no phantom entry")
    # A hole before a later stop can't manufacture an exit before the due time.
    closes=[];accepted=[False]
    def close(*a,**k):
        closes.append(a)
        return {"ok":accepted[0]}
    t=dict(id="T",symbol="A",bsym="A",scl=1,status="OPEN",real=True,ex="binance",side=1,direction="LONG",
           t_in=mid,entry=100.,sl=95.,tp=115.,hold=3,fam="f")
    cg.update(_CFL={"trades":[t],"model":{"rule":{}}},bno_has_trade=lambda *a:False,bno_trade_pending=lambda *a:False,
              cfl_save=lambda:True,close_position_for_mode=close,notify_trade_result=noop,SMC_FEE=.001,SMC_FUND=.0003,
              trade_exchange=lambda *a:"binance",math=__import__("math"),_bno_lock=nullcontext(),
              _BNO={"loaded":True,"pos":{"A":dict(mode="cfl",trade_id="T",side=1,scl=1,bsym="A",entry=100.,entry_id="1",entry_t=mid+60,entry_time_verified=True,entry_t_source="updateTime",entry_px_verified=True,sl_px=95.,tp_px=115.)}},
              bnf_order=lambda bsym,oid:{"orderId":oid,"symbol":bsym,"side":"BUY","executedQty":"1","avgPrice":"100","updateTime":(mid+60)*1000},
              _cfl_get=lambda *_:[[mid*1000,100.,101.,99.,100.],[int(mid+2*S)*1000,100.,101.,90.,91.]],
              cfl_klines=lambda *a:[[mid,mid+2*S],[100.,100.],[101.,101.],[99.,90.],[100.,91.],[1.,1.]])
    cg["cfl_settle"](mid+2*S+60)
    ck(not closes and t["status"]=="OPEN","gap cannot invent early real close")
    cg["cfl_settle"](mid+3*S+60)
    ck(len(closes)==1 and t["status"]=="OPEN" and t["close_pending"]=="TIME_EXIT","time exit waits for exchange confirmation")
    accepted[0]=True;cg["cfl_settle"](mid+3*S+61)
    ck(len(closes)==2 and t["status"]=="CLOSED" and t["r"] is None and t["result"]=="TIME_EXIT","confirmed time exit no fake R")
print("PASS",checks,"cache/state/Classic integrity checks")
