"""Strong-only mode with fake state, requests and clocks. No bot import, no credentials."""
import ast,copy,sys,time,threading,types,contextlib,asyncio,itertools
from pathlib import Path
source=Path(sys.argv[1]);nodes={n.name:n for n in ast.parse(source.read_text()).body if isinstance(n,ast.FunctionDef) or isinstance(n,ast.AsyncFunctionDef)}
checks=0
def ck(v,msg):
 global checks
 assert v,msg
 checks+=1
def load(g,*names):
 for n in names:
  nodes[n].decorator_list=[]
 exec(compile(ast.Module([nodes[n] for n in names],[]),str(source),'exec'),g)
def bomb(*a,**kw):raise AssertionError("unexpected resource/operation")
def noop(*a,**kw):pass
def zone(i,**k):
 z={"id":str(i),"post_id":str(i),"symbol":"X_USDT","side":"long","status":"watch","levels":[100],"post_time":1000,"touched":[None]}
 z.update(k);return z
g={"AUTOTRADE_ENABLED_ZONES_ZM":True,"AUTOTRADE_ENABLED_ZONES":False,"AUTOTRADE_ENABLED_ZONES_OWN":False,"AUTOTRADE_ENABLED_ZONES_APPROACH":False}
load(g,"_zones_strong_only","_zones_legacy_claim","_zones_monitor_active","zones_group_key")
flags=list(g)[:4]
for bits in itertools.product((False,True),repeat=4):
 g.update(zip(flags,bits));ck(g["_zones_strong_only"]()==(bits[0] and not any(bits[1:])),"mode matrix "+str(bits))
g.update(zip(flags,(True,False,False,False)))
real=zone(1,trade={"legs":[{}],"real":{"ex":"gate","legs":[{"id":"abc"}]}})
child=zone(2,post_id="1",lead="1")
strong=zone(3,zm=True,oc=True,trade={"legs":[{}],"zm":True})
uncertain=zone(4,trade={"status":"OPEN","autotrade":{"status":"ERROR"}})
legacy=zone(5,trade={"status":"OPEN","autotrade_fired":True})
paper=[zone(i,own=i%2==0,trade={"status":"OPEN","legs":[{}]}) for i in range(100,300)]
allz=[real,child,strong,uncertain,legacy]+paper
kept,n=g["_zones_monitor_active"](allz,True,12345)
ck([z["id"] for z in kept]==["1","2","3","4","5"],"strong and exact group preserved")
ck(n==200 and all(z.get("legacy_paused_at")==12345 and z["trade"]["no_auto"] for z in paper),"all old paper paused")
ck(not any(z.get("legacy_paused_at") for z in kept),"no marker on real/pending/strong")
ck(g["_zones_monitor_active"](allz,True,12355)[1]==0,"no repeated write")
ck(g["_zones_monitor_active"](allz,False,12360)==(allz,0),"re-enable legacy without deleting any record")
ck(g["_zones_legacy_claim"]({"real":{"done":True}})==False,"finished exchange side not retained")
ck(g["_zones_legacy_claim"]({"real":True}),"nonstandard unknown real marker retained")
# Actual monitor: no Gate quote, old P/B or approach candle request, no old scan for 200 paper rows.
g.update(_zones_lock=threading.RLock(),time=types.SimpleNamespace(time=lambda:12345),ZONES={"zones":[strong]+paper,"posts":[{"appr_trade":{"status":"OPEN"}},{"pb_trade":{"status":"PENDING"}}]},_ZMON={},ZONES_OBS_BUDGET_SEC=20,
         zones_act=noop,_zmon=noop,_zm_bn_snapshot=lambda syms:{"_px":{"X_USDT":110},"_raw_pos":{}},_zones_symbols_and_prices=bomb,
         zones_params=lambda:{"buf":2.5,"tp":4},zones_ladder_check=lambda *a:None,zones_ladder_plan=lambda *a:{},zones_author_exits=lambda:{},
         zones_conc_live_note=lambda *a:False,zones_znotify=noop,zones_save=lambda:True,log_error=bomb,_zones_track_approach=bomb,_zones_track_pb=bomb)
load(g,"_zones_real_live","_zones_side","_zm_bn_trade","_zm_bn_zone","zones_monitor_tick","_zones_status_zones")
calls=[];g["_zones_ladder_tick"]=lambda group,*a:calls.append([z["id"] for z in group]) or False
g["zones_monitor_tick"](12345)
ck(calls==[["3"]],"only strong group through heavy monitor")
ck(not any(z["trade"].get("result") for z in paper),"no fabricated outcome")
ck(len(g["_zones_status_zones"](True))==1 and len(g["_zones_status_zones"]())==201,"core compact, archive preserved")
dup=zone(9,status="skipped",skip="dup")
g["ZONES"]["zones"].append(dup)
g["zones_monitor_tick"](12345)
ck(dup.get("legacy_paused_at")==12345,"skipped duplicate marked before resumption")
# When another auto switch is enabled, a previously paused/restored setup cannot
# become a new exchange order even if its trade record has no no_auto field.
load(g,"_zones_ladder_tick")
dup.update(status="watch",own=True,trade={"status":"PENDING","legs":[{"lim":100,"fill":None}],"symbol":"X_USDT","direction":"LONG","chk_at":12345,"chk_t":12345,"sl":90,"tp_pct":4,"real":None})
g.update(zones_auto_on=lambda z:True,_zones_foreign_pos=lambda *a:None,zones_arm_dist=bomb,_zones_real_place=bomb,_zones_real_step=bomb,
         ZONES_MAX_DAYS=14)
g["_zones_ladder_tick"]([dup],12345,{},{"_px":{"X_USDT":100},"_open":{}})
ck(dup["trade"]["real"] is None,"paused legacy setup cannot rearm after resume")

# Loop-level checks: no legacy work starts in paused mode; model/strong scan continues.
class Done(BaseException):pass
def stop(*a):raise Done
g.update(time=types.SimpleNamespace(time=lambda:12345,sleep=stop),heartbeat=noop,_zones_learn_event=types.SimpleNamespace(clear=noop,wait=stop),zones_learn=bomb,zones_approach_learn=bomb,zones_unrevive=bomb,zones_dedup_migrate=bomb,zones_live_sanity=bomb,
         own_scan_once=bomb,own_compare_loop_step=bomb,oc_build=bomb,oc_train=bomb,oc_scan_once=bomb,ZONES_OWN_SCAN=True,oc_load=noop,_OC_LOADED=[False],ZONES_OWN_SCAN_SEC=3600,ZM_ENABLED=True,_zm_lock=threading.RLock(),_ZM={},ZM_SCAN_SEC=3600)
load(g,"zones_learn_loop","zones_slow_loop","own_scan_loop","oc_loop","zm_loop")
for name in ("zones_learn_loop","zones_slow_loop"):
 try:g[name]()
 except Done:pass
 ck(True,name+" paused")
# Startup sleep is allowed; next sleep ends test.
for name in ("own_scan_loop","oc_loop","zm_loop"):
 sleep_count=[0];strong_calls=[]
 def sl(_):
  sleep_count[0]+=1
  if sleep_count[0]>1:raise Done
 g["time"]=types.SimpleNamespace(time=lambda:12345,sleep=sl);g["zm_scan_once"]=lambda:strong_calls.append(1)
 try:g[name]()
 except Done:pass
 ck(strong_calls==([1] if name=="zm_loop" else []),name+" correct workload")
# Telegram group/media bypass, but explicit historical import remains usable: only skip train=False here.
load(g,"_zut_handle","zones_approach_on_new_post","zones_pb_on_new_post")
ck(asyncio.run(g["_zut_handle"](object(),False,False)) is None,"auto media ignored without download")
ck(g["zones_approach_on_new_post"]({})=="" and g["zones_pb_on_new_post"]({}) is None,"no unused approach/PB signal")
# Outcome accounting retains all R (including paper trades), proof of Binance fill is separate.
g.update(time=types.SimpleNamespace(time=lambda:1000000),_ZM={"model":{}},AUTOTRADE_DRY_RUN=False,BINANCE_MIGRATED_LIVE=True,TELEGRAM_ALERTS_ZONES_ZM=True,ZM_TOP=127,ZM_EXPECT={})
def fin(i,r,tr):return zone(i,zm=True,oc=True,status="closed",result={"r":r,"result":"WIN" if r>0 else "LOSS"},trade=tr)
g["ZONES"]["zones"]=[fin(1,4,{"real":{"ex":"binance","legs":[{"id":"123","filled":1}]}}),fin(2,-1,None),fin(3,2,{"real":{"ex":"binance","legs":[{"id":"999","filled":0}]}})]
load(g,"zm_stats")
st=g["zm_stats"]()
ck(st["n"]==3 and st["sum"]==5 and st["confirmed_bn_entries"]==1 and st["other_outcomes"]==2,"all strategy outcomes counted+exchange split")
ck(sum(x["binance_fill"] for x in st["last"])==1,"no virtual fill claimed")
print("PASS",checks,"strong-only mode, no extra Gate/OCR, retained real groups and outcomes")
