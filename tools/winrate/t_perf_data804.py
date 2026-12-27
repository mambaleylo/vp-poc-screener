#!/usr/bin/env python3
"""Offline regression for shared public Binance candles/tickers. No real API."""
import array
import ast
import bisect
import math
import threading
import time
from pathlib import Path
import sys
from types import SimpleNamespace
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
tree=ast.parse(src.read_text())
f={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
def pick(*names, **ctx):
    code=ast.Module(body=[f[name] for name in names],type_ignores=[])
    for nd in code.body:nd.decorator_list=[]
    exec(compile(code,"<isolated>","exec"),ctx)
    return ctx

S=3600
now=5000*S
calls=[]
lock=threading.Lock()
started=threading.Event(); release=threading.Event()
block={"enabled":True}
def mkrow(t): return [t*1000,str(t+1),str(t+2),"0.5",str(t+1.5),"0","0","123"]
def rows(symbol,interval,start,end,limit):
    with lock:
        calls.append((symbol,start,end))
    if block["enabled"] and symbol=="AAAUSDT":
        started.set()
        assert release.wait(4)
    return [mkrow(i*S) for i in range(max(1,(start+S-1)//S),min(7000,end//S+1))][:limit]
tl=threading.local()
g=pick('_bnc_miss_active','_bnc_slice','_bnc_window','_bnc_add','_bnc_gap_due','_bnc_repair','_bnc_read','bn_closed',
       _BNC={},_bnc_lock=threading.Lock(),_bnc_key_locks={},_bnc_history={},_bnc_get=rows,
       _http_is_live=lambda:getattr(tl,'is_live',False),
       array=array,bisect=bisect,math=math,threading=threading,time=SimpleNamespace(time=lambda:now),log_error=lambda s:None)
answers=[]
workers=[threading.Thread(target=lambda:answers.append(g['bn_closed']('AAA_USDT','1h',S,100,now))) for _ in range(2)]
for t in workers:t.start()
assert started.wait(3)
# Different key doesn't wait behind the blocked first refresh.
assert g['bn_closed']('BBB_USDT','1h',S,100,now)[-1]['time']==now-S
release.set()
for t in workers:t.join(3)
assert len(answers)==2 and answers[0]==answers[1]
assert [x[0] for x in calls].count('AAAUSDT')==1, calls
assert len(answers[0])==100 and answers[0][-1]['time']==now-S
print("PASS candle same-key single-flight and different-key concurrency")
block["enabled"]=False
orig=g['_BNC'][('AAA_USDT','1h')]
before=len(calls)
old=g['bn_closed']('AAA_USDT','1h',S,100,now-200*S)
assert len(old)==100 and old[-1]['time']==now-201*S
assert g['_BNC'][('AAA_USDT','1h')] is orig
assert g['bn_closed']('AAA_USDT','1h',S,100,now)==answers[0]
assert g['bn_closed']('AAA_USDT','1h',S,100,now-200*S)==old
assert len(calls)==before+1
# New current bar refreshes rather than being mistaken for a historical hit.
new=g['bn_closed']('AAA_USDT','1h',S,100,now+S)
assert new[-1]['time']==now
assert len(new)==100
assert orig['cols'][0][-1]==now-S    # previous immutable cache not modified
assert all(len(col)==len(g['_BNC'][('AAA_USDT','1h')]['cols'][0]) for col in g['_BNC'][('AAA_USDT','1h')]['cols'])
print("PASS historical window is isolated, cached independently; latest refresh and immutable prior columns")
# Longer request with same key doesn't evict the newest snapshot or produce future bars.
longer=g['bn_closed']('AAA_USDT','1h',S,2000,now+S)
assert len(longer)==2000 and longer[-1]['time']==now
assert all(b['time']-a['time']==S for a,b in zip(longer,longer[1:]))
# A malformed response must not mutate columns in a published cache.
bad_prev=g['_BNC'][('AAA_USDT','1h')]
cols_before=[list(col) for col in bad_prev['cols']]
g['_bnc_get']=lambda *args:[[ (now+S)*1000,'bad','2','0.5','1.5','0','0','123' ]]
assert g['bn_closed']('AAA_USDT','1h',S,2000,now+2*S) is None
assert g['_BNC'][('AAA_USDT','1h')] is bad_prev and [list(col) for col in bad_prev['cols']]==cols_before
empty_calls=[]
g['_bnc_get']=lambda *args:empty_calls.append(args) or []
for _ in range(2):assert g['bn_closed']('AAA_USDT','1h',S,2000,now+2*S)[-1]['time']==now
assert len(empty_calls)==2  # old closed history still available to settle, but not a fresh cache hit
assert g['_BNC'][('AAA_USDT','1h')] is bad_prev
g['_bnc_get']=rows
print("PASS long pagination; malformed row leaves no partial columns; delayed newest bar never treated as fresh")
# A pre-listing historical query returning [] must not poison the live cache.
assert g['bn_closed']('NEW_USDT','1h',S,100,0) is None
assert ('NEW_USDT','1h') not in g['_BNC']
assert g['bn_closed']('NEW_USDT','1h',S,100,now)[-1]['time']==now-S
# Even explicit unknown on a historical request cannot prevent a later current lookup.
g['_bnc_get']=lambda *args:False
assert g['bn_closed']('OLD_USDT','1h',S,100,0) is None
assert ('OLD_USDT','1h') not in g['_BNC']
g['_bnc_get']=rows
assert g['bn_closed']('OLD_USDT','1h',S,100,now)[-1]['time']==now-S
# Only a near-current explicit unknown is negative-cached; historical still bypasses it.
g['_bnc_get']=lambda *args:False
assert g['bn_closed']('MISSING_USDT','1h',S,100,now) is None
assert g['_BNC'][('MISSING_USDT','1h')]['miss']>now
g['_bnc_get']=rows
assert g['bn_closed']('MISSING_USDT','1h',S,100,now-10*S)[-1]['time']==now-11*S
print("PASS failed old pre-listing requests do not suppress current symbol lookup")
# Live lane must not wait for another module's slow history request (private fallback).
blocked=threading.Event(); unblocked=threading.Event()
def slowhist(symbol,interval,start,end,limit):
    if not getattr(tl,'is_live',False) and symbol=="CCCUSDT":
        blocked.set()
        assert unblocked.wait(4)
    return rows(symbol,interval,start,end,limit)
g['_bnc_get']=slowhist
bg=[]
t=threading.Thread(target=lambda:bg.append(g['bn_closed']('CCC_USDT','1h',S,100,now)))
t.start(); assert blocked.wait(2)
tl.is_live=True
t0=time.monotonic()
live=g['bn_closed']('CCC_USDT','1h',S,100,now)
assert time.monotonic()-t0<0.8 and live[-1]['time']==now-S
assert ('CCC_USDT','1h') not in g['_BNC'] # private fetch never overwrites
unblocked.set();t.join(3);tl.is_live=False
assert bg and bg[0]==live
print("PASS live checks bypass busy historical key, without a shared overwrite")

# Public-only short, successful cache.
clock=[5.0]; requests=[]
prices=[{"symbol":"AAAUSDT","price":"10.5"}]
def req(method,path,signed=True):
    assert (method,path,signed)==("GET","/fapi/v1/ticker/price",False)
    requests.append((method,path,signed))
    if prices and prices[0].get('error'):raise TimeoutError("offline")
    return prices
g=pick('_bnf_prices_fetch','bnf_prices',_BNF_PRICE_TTL=.5,_bnf_price_cache={"at":0.0,"data":{}},_bnf_price_lock=threading.Lock(),
       _http_is_live=lambda:False,time=SimpleNamespace(monotonic=lambda:clock[0]),bnf_req=req,math=math,log_error=lambda s:None)
first=g['bnf_prices']()
assert first=={'AAAUSDT':10.5}
first['AAAUSDT']=100
for _ in range(5):assert g['bnf_prices']()=={'AAAUSDT':10.5}
assert len(requests)==1
prices[0]['price']='11'
assert g['bnf_prices'](fresh=True)=={'AAAUSDT':11.0} and len(requests)==2
clock[0]+=.51
assert g['bnf_prices']()=={'AAAUSDT':11.0} and len(requests)==3
clock[0]+=.51;prices[:]=[{"error":True}]
assert g['bnf_prices']()=={} and g['bnf_prices']()=={} and len(requests)==5
prices[:]=[{"symbol":"AAAUSDT","price":"12.5"}]
assert g['bnf_prices']()=={'AAAUSDT':12.5} and len(requests)==6
print("PASS six adjacent public consumers share one call; expiry, forced fresh, and failure never reuse stale data")
# Genuine concurrent public requests share a fresh in-flight answer.
clock[0]+=.51;requests.clear();entered=threading.Event();finish=threading.Event()
def delay(*a,**k):
    entered.set(); assert finish.wait(2)
    return req(*a,**k)
g['bnf_req']=delay
out=[]
ts=[threading.Thread(target=lambda:out.append(g['bnf_prices']())) for _ in range(6)]
for w in ts:w.start()
assert entered.wait(1);finish.set()
for w in ts:w.join(2)
assert len(out)==6 and len(requests)==1
print("PASS 6 overlapping ticker reads -> 1 public HTTP request")
