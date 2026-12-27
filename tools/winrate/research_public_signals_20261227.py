#!/usr/bin/env python3
"""PUBLIC VP-POC export replay only: fixed hypotheses, no bot import / API / keys.
Usage: python public_signal_research.py vp_bt_trades.json
Inputs pinned to main 0d957c3ce5531ba95c8847c4d94d60e6b7f97c1b.
No prices or data downloaded by this script. A report of selected rows, not a new signal generator/backtest.
"""
import argparse, collections, datetime as dt, hashlib, itertools, json, math
from dataclasses import dataclass
from pathlib import Path
UTC=dt.timezone.utc
def ts(d):return int(dt.datetime.fromisoformat(d).replace(tzinfo=UTC).timestamp())
def ym(t):return dt.datetime.fromtimestamp(t,UTC).strftime("%Y-%m")
PERIODS=[("2023–24",ts("2023-01-01"),ts("2025-01-01")),
         ("2025",ts("2025-01-01"),ts("2026-01-01")),
         ("2026 Jan–Sep",ts("2026-01-01"),ts("2026-10-01")),
         ("2025–26 held-back slice",ts("2025-01-01"),ts("2026-10-01"))]
MODULES=("dlm","prv","smc","emx","htf","cfl","cas","rbx")
@dataclass(frozen=True)
class Trade:
    m:str
    sym:str
    side:int
    entry:int
    exit:int
    r:float
    stopfrac:float
    hardratio:float
    score:float=0.0
    idx:int=0

def get_trades(raw,mods):
    rows=[];bad=[]
    for m in mods:
        for idx,t in enumerate(raw[m]):
            try:
                e=float(t["e"]);sl=float(t["sl"]);hard=float(t.get("hs") or t.get("sl2") or sl)
                start=int(t.get("f") or t["t"]);finish=int(t["x"]);r=float(t["r"]);d=int(t["d"]);s=str(t["s"])
                st=d*(e-sl)/e
                hr=abs(e-hard)/abs(e-sl)
                if not(0<st and 0<hr and d in (-1,1) and start<finish and all(map(math.isfinite,(r,st,hr)))):raise ValueError(t)
                rows.append(Trade(m,s,d,start,finish,r,st,hr,float(t.get("sc") or 0),idx))
            except (KeyError,ValueError,TypeError,ZeroDivisionError,OverflowError) as exc:bad.append((m,idx,str(exc)[:100]))
    # Explicit refusal to silently discard missing/invalid rows: report reasons/count.
    if bad: raise ValueError(f"Invalid rows: {len(bad)}; first few: {bad[:5]}")
    return rows

def select_portfolio(rows, reverse=False, minopen=4):
    """Chronological one symbol at a time; one common selected universe, not inferred actual fills.
    Only prior-hour entries count toward same-side crowding. At equal timestamp exits remain reserved.
    Never refer to trade R or to the exact future date of an event, except to process whether exit
    has already occurred by the current timestamp. Within timestamp ties module order is fixed ex ante.
    """
    # stable lexical priority (reverse probe tests arbitrary ties; no choice by results)
    pri={m:i for i,m in enumerate(sorted(MODULES,reverse=reverse))}
    data=sorted(rows,key=lambda a:(a.entry,pri.get(a.m,0),a.sym,a.idx))
    active=[]; chosen=[]; skip=0; peak={}
    for t in data:
        active=[(a,w) for a,w in active if a.exit>=t.entry]
        if any(a.sym==t.sym for a,w in active):
            skip+=1;continue
        count=sum(a.side==t.side and a.sym!=t.sym and a.entry<=t.entry-3600 for a,_ in active)
        w=.5 if count>=minopen else 1.
        chosen.append((t,w,count));active.append((t,w))
        hardbase=sum(a.hardratio for a,_ in active if a.side==t.side)
        hardcut=sum(a.hardratio*z for a,z in active if a.side==t.side)
        key=ym(t.entry)
        old=peak.get(key,(0.,0.));peak[key]=(max(old[0],hardbase),max(old[1],hardcut))
    return chosen,skip,peak

def value(t,bps):return t.r - bps/10000/t.stopfrac

def dd_and_sum(rows, bps):
    end=collections.defaultdict(float)
    for t,w in rows:end[t.exit]+=w*value(t,bps)
    r=peak=dd=0.
    for x in sorted(end):
        r+=end[x];peak=max(peak,r);dd=max(dd,peak-r)
    return dd,r

def metrics(rows,bps):
    dd,tot=dd_and_sum(rows,bps)
    units=sum(w for _,w in rows)
    n=len(rows);wr=sum(value(t,bps)>0 for t,w in rows)/n if n else 0
    return dict(n=n,units=round(units,3),net=round(tot,3),avg=round(tot/units,4) if units else None,
                wr=round(wr*100,2),dd=round(dd,3),net_per_dd=round(tot/dd,4) if dd else None)

def split(rows,lo,hi):return [(t,w) for t,w in rows if lo<=t.entry and t.exit<hi]
def grouped_rbs(rows):
    rows.sort(key=lambda a:(a.entry,a.sym,a.idx))
    print("RBS first/last UTC",ym(rows[0].entry),ym(rows[-1].entry),"n",len(rows))
    print("RBS baseline (score > .8, export); candidate fixed score >= 1.0; no re-entry introduced")
    out=[]
    for label,lo,hi in PERIODS:
        base=split([(t,1.) for t in rows],lo,hi);cand=[(t,w) for t,w in base if t.score>=1.]
        rejected=len(base)-len(cand)
        for bps in (0,10,25):
            b=metrics(base,bps);c=metrics(cand,bps)
            d={"period":label,"stress_bps":bps,"baseline":b,"candidate":c,"dropped":rejected,
               "coverage_pct":round(c["n"]/b["n"]*100,2) if b["n"] else None}
            out.append(d)
            print(label,bps,"base",b,"candidate",c,"dropped",rejected)
    return out

def portfolio(rows, reverse):
    selected,skip,peaks=select_portfolio(rows,reverse)
    print("portfolio",("reverse ties" if reverse else "lexical ties"),"rows",len(rows),"retained",len(selected),"excluded busy",skip)
    out=[]
    for label,lo,hi in PERIODS:
        chosen=[(t,w,count) for t,w,count in selected if lo<=t.entry and t.exit<hi]
        base=[(t,1.) for t,_,_ in chosen];candidate=[(t,w) for t,w,_ in chosen]
        ncut=sum(w<1 for _,w in candidate)
        samebudget=sum(w for _,w in candidate)/len(base) if base else 1.
        months={ym(t.entry) for t,w in base}
        peak0=max((peaks[k][0] for k in months),default=0.)
        peak1=max((peaks[k][1] for k in months),default=0.)
        for bps in (0,10,25):
            a=metrics(base,bps);b=metrics(candidate,bps)
            norm=metrics([(t,samebudget) for t,w in base],bps)
            d={"period":label,"stress_bps":bps,"baseline":a,"candidate":b,"uniform_equal_weight_control":norm,
               "cut_n":ncut,"peak_same_side_hard_nominal_R_before":round(peak0,2),"after":round(peak1,2)}
            out.append(d)
            print(label,bps,"base",a,"candidate",b,"uniform same weight",norm,"cut",ncut,"max same-side nominal hard units",round(peak0,2),round(peak1,2))
    return out

def selftest():
    def a(i,sym,start,end,r=1.,side=1):return Trade("dlm",sym,side,start,end,r,.01,1.5,0,i)
    t0=10000
    r=[a(i,str(i),t0,t0+7200) for i in range(4)]
    r.append(a(4,"E",t0+3600,t0+10800))
    r.append(a(5,"F",t0+14400,t0+18000))
    got,skip,_=select_portfolio(r);assert [w for _,w,_ in got]==[1,1,1,1,.5,1]
    samehour=r[:4]+[a(4,"E",t0,t0+10800)];assert all(w==1 for _,w,_ in select_portfolio(samehour)[0])
    busy=r+[a(6,"E",t0+3600,t0+11000)];assert select_portfolio(busy)[1]==1
    # Future R/sign of eventual P&L cannot influence selection or weights.
    altered=[a(z.idx,z.sym,z.entry,z.exit,-100*z.r,z.side) for z in r]
    assert [(t.sym,w) for t,w,k in select_portfolio(altered)[0]]==[(t.sym,w) for t,w,k in got]
    r2=[a(1,"A",t0,t0+7200,-2.),a(2,"B",t0+3600,t0+7200,1.)]
    assert dd_and_sum([(z,1) for z in r2],0)==(1.,-1.) # simultaneous exits aggregated
    assert abs(value(r[0],25)-.75)<1e-12
    print("Selftest OK: chronology, same-bucket, same coin, no future-R input, exit batching and cost.")

def main():
    p=argparse.ArgumentParser();p.add_argument("export");p.add_argument("--out",default="");args=p.parse_args()
    selftest()
    rawbytes=Path(args.export).read_bytes();raw=json.loads(rawbytes)
    print("SHA256",hashlib.sha256(rawbytes).hexdigest())
    print("coverage",[(m,len(raw[m])) for m in ("rbs",)+MODULES])
    rb=get_trades(raw,("rbs",));pool=get_trades(raw,MODULES)
    # All reported periods independent, complete entries/exits; older records only initialize chronological reservoir.
    report={"rbs":grouped_rbs(rb),"portfolio":portfolio(pool,False),"portfolio_reverse_ties":portfolio(pool,True)}
    if args.out:Path(args.out).write_text(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__":main()

