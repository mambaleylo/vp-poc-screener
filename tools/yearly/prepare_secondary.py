"""Prepare an isolated copy of the 127-coin Binance research archives.
The lab-store snapshot provides history; public archives extend it. Network
errors are not 404, never silently converted to missing market data.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import gzip
import io
import json
import math
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request
import zipfile

COINS = "BTCUSDT ETHUSDT BNBUSDT SOLUSDT XRPUSDT DOGEUSDT ADAUSDT AVAXUSDT LINKUSDT DOTUSDT TRXUSDT LTCUSDT BCHUSDT ATOMUSDT NEARUSDT UNIUSDT ETCUSDT FILUSDT APTUSDT ARBUSDT OPUSDT INJUSDT SUIUSDT SEIUSDT TIAUSDT AAVEUSDT MKRUSDT LDOUSDT CRVUSDT SNXUSDT COMPUSDT RUNEUSDT SANDUSDT MANAUSDT AXSUSDT GALAUSDT APEUSDT CHZUSDT ENJUSDT IMXUSDT FTMUSDT GRTUSDT ALGOUSDT XLMUSDT VETUSDT EOSUSDT XTZUSDT THETAUSDT EGLDUSDT FLOWUSDT KAVAUSDT ZECUSDT DASHUSDT NEOUSDT QTUMUSDT ICPUSDT STXUSDT HBARUSDT WLDUSDT 1000PEPEUSDT 1000SHIBUSDT 1000FLOKIUSDT 1000BONKUSDT WIFUSDT ORDIUSDT TONUSDT JUPUSDT PYTHUSDT ENAUSDT ONDOUSDT RNDRUSDT RENDERUSDT FETUSDT ARUSDT TAOUSDT NOTUSDT PENDLEUSDT DYDXUSDT GMXUSDT BLURUSDT JASMYUSDT ROSEUSDT ZILUSDT 1INCHUSDT SUSHIUSDT YFIUSDT LRCUSDT ZRXUSDT KSMUSDT ANKRUSDT CELOUSDT RSRUSDT TRBUSDT ENSUSDT MASKUSDT ARPAUSDT STORJUSDT WOOUSDT C98USDT PEOPLEUSDT GMTUSDT IDUSDT MAGICUSDT CFXUSDT ACHUSDT SSVUSDT XAIUSDT ALTUSDT MANTAUSDT STRKUSDT DYMUSDT BOMEUSDT ETHFIUSDT KASUSDT AEVOUSDT WUSDT BBUSDT IOUSDT ZKUSDT POPCATUSDT NEIROUSDT EIGENUSDT HMSTRUSDT CATIUSDT TURBOUSDT MEWUSDT BRETTUSDT".split()
B = "https://data.binance.vision/data/futures/um"
UTC = dt.timezone.utc
HOUR = 3600

def date_epoch(d):
    return int(dt.datetime.fromisoformat(d).replace(tzinfo=UTC).timestamp())

def day(t):
    return dt.datetime.fromtimestamp(t,UTC).date()

def month(t):
    return dt.datetime.fromtimestamp(t,UTC).strftime("%Y-%m")

def months(a,b):
    y,m=map(int,month(a).split("-"))
    while f"{y:04d}-{m:02d}" <= month(b-1):
        yield f"{y:04d}-{m:02d}"
        y,m=y+(m==12),m%12+1

def days(a,b):
    d=day(a)
    while d<=day(b-1):
        yield d.isoformat()
        d+=dt.timedelta(days=1)

def get(url):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url,timeout=90) as r:
                with zipfile.ZipFile(io.BytesIO(r.read())) as z:
                    return z.read(z.namelist()[0]).decode().splitlines()
        except urllib.error.HTTPError as e:
            if e.code==404:return []
            err=e
        except Exception as e:
            err=e
        time.sleep(min(16,2**attempt))
    raise RuntimeError(f"archive unavailable: {url}: {type(err).__name__}")

def read_map(path,cut):
    read=gzip.open if path.suffix==".gz" else open
    out={}
    with read(path,"rt") as p:
        for ln in p:
            if not ln.strip():continue
            a=ln.strip().split(",")
            if not a[0].isdigit():continue
            t=int(a[0])
            if t>=cut:continue
            if t in out and out[t]!=ln.strip():raise ValueError(f"conflicting rows {path} {t}")
            out[t]=ln.strip()
    return out

def candle_lines(lines,cut):
    out={}
    for ln in lines:
        p=ln.split(",")
        if not p[0].isdigit():continue
        t=int(p[0])//1000
        if t>=cut:continue
        if t%HOUR or len(p)<8:raise ValueError("invalid kline")
        o,h,l,c,v=map(float,p[1:5]+[p[7]])
        if not all(math.isfinite(x) for x in (o,h,l,c,v)) or not (0<l<=min(o,c)<=max(o,c)<=h and v>=0):raise ValueError("invalid OHLCV")
        out[t]=",".join([str(t),*p[1:5],p[7]])
    return out

def write_map(path,rows,header=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+".tmp")
    with temp.open("w") as f:
        if header:f.write(header+"\n")
        for t in sorted(rows):f.write(rows[t]+"\n")
    temp.replace(path)

def candles(src,out,sym,cut):
    cache=read_map(src/"1h"/(sym+".csv.gz"),cut)
    if not cache:raise ValueError("empty base candles "+sym)
    last=max(cache)
    # Revisit the last partial month, then all subsequent months; recover
    # missing days from daily archives, only 404 is a legitimate absence.
    for mo in months(last,cut):
        cache.update(candle_lines(get(f"{B}/monthly/klines/{sym}/1h/{sym}-1h-{mo}.zip"),cut))
    # Fill holes within available history and the recent tail of a still-active contract.
    first,max_t=min(cache),max(cache)
    missing={day(t).isoformat() for t in range(first,max_t,HOUR) if t not in cache}
    if max_t>=cut-90*86400:
        missing.update(days(max_t+HOUR,cut) if max_t+HOUR<cut else [])
    for d in sorted(missing):
        cache.update(candle_lines(get(f"{B}/daily/klines/{sym}/1h/{sym}-1h-{d}.zip"),cut))
    first,end=min(cache),max(cache)
    holes=sum(t not in cache for t in range(first,end,HOUR))
    write_map(out/"1h"/(sym+".csv"),cache)
    return {"first":first,"last":end,"rows":len(cache),"internal_missing_hours":holes,
            "tail_missing_hours":max(0,(cut-end)//HOUR-1)}

def funding(src,out,sym,cut):
    cache=read_map(src/"funding"/(sym+".csv"),cut)
    start=max(cache,default=date_epoch("2020-01-01"))
    for mo in months(start,cut):
        for ln in get(f"{B}/monthly/fundingRate/{sym}/{sym}-fundingRate-{mo}.zip"):
            p=ln.split(",")
            if not p[0].isdigit():continue
            t=int(p[0])//1000
            v=float(p[-1])
            if t<cut and math.isfinite(v):cache[t]=f"{t},{v}"
    write_map(out/"funding"/(sym+".csv"),cache)
    return {"rows":len(cache),"last":max(cache,default=0)}

def metrics(src,out,sym,cut,last_candle):
    cache=read_map(src/"metrics"/(sym+".csv"),cut)
    start=max(cache,default=date_epoch("2020-09-01"))
    end=min(cut,last_candle+HOUR)
    for d in days(start,end) if start<end else []:
        hourly={}
        for ln in get(f"{B}/daily/metrics/{sym}/{sym}-metrics-{d}.zip"):
            p=ln.split(",")
            if len(p)<8 or not p[0][:1].isdigit():continue
            t=int(dt.datetime.strptime(p[0][:19],"%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC).timestamp())
            if t>=end:continue
            vals=[float(v) if v not in ("","nan") else float("nan") for v in p[2:8]]
            h=t//HOUR*HOUR
            rec=hourly.setdefault(h,{"last":(-1,[]),"taker":[]})
            if t>=rec["last"][0]:rec["last"]=(t,vals[:5])
            if math.isfinite(vals[5]):rec["taker"].append(vals[5])
        for h,rec in hourly.items():
            vals=rec["last"][1]
            taker=rec["taker"]
            cache[h]=",".join([str(h),*(f"{v:.8g}" for v in vals),str(sum(taker)/len(taker) if taker else float("nan"))])
    write_map(out/"metrics"/(sym+".csv"),cache,"t,oi,oiv,top_acc,top_pos,ls_acc,taker")
    return {"rows":len(cache),"last":max(cache,default=0)}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--labstore",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--cut-at")
    p.add_argument("--needs",choices=("candles","funding","metrics"),default="candles")
    p.add_argument("--patterns",action="store_true")
    a=p.parse_args()
    if a.patterns:
        for c in COINS:
            print("data/1h/"+c+".csv.gz")
            if a.needs=="funding":print("data/funding/"+c+".csv")
            if a.needs=="metrics":print("data/metrics/"+c+".csv")
        return 0
    if not a.labstore or not a.out or not a.cut_at:p.error("labstore, out, cut-at required")
    cut=date_epoch(a.cut_at)
    if cut>time.time():p.error("cutoff in future")
    src=a.labstore/"data"; out=a.out/"data"; a.out.mkdir(parents=True,exist_ok=True)
    manifest={"cut_at":a.cut_at,"needs":a.needs,"coins":{},"errors":[]}
    def run(sym):
        result={"candles":candles(src,out,sym,cut)}
        if a.needs=="funding":result["funding"]=funding(src,out,sym,cut)
        if a.needs=="metrics":result["metrics"]=metrics(src,out,sym,cut,result["candles"]["last"])
        return result
    with cf.ThreadPoolExecutor(12) as ex:
        jobs={ex.submit(run,sym):sym for sym in COINS}
        for f in cf.as_completed(jobs):
            sym=jobs[f]
            try:
                r=f.result();manifest["coins"][sym]=r;print(sym,r,flush=True)
            except Exception as e:
                manifest["errors"].append(f"{sym}: {e}");print(sym,"ERROR",e,flush=True)
    for sym in ("BTCUSDT","ETHUSDT"):
        data=manifest["coins"].get(sym,{}).get("candles",{})
        if data.get("tail_missing_hours",1)>0 or data.get("internal_missing_hours",1)>0:
            manifest["errors"].append(f"{sym}: reference history incomplete")
    # A missing tail for a recently trading coin must not look like a
    # successful data refresh. A longer absent tail is reported, not silently
    # declared delisted; the module's own reproduction/data gates decide.
    for sym,record in manifest["coins"].items():
        c=record["candles"]
        if 0<c["tail_missing_hours"]<=7*24:
            manifest["errors"].append(f"{sym}: recent candle tail missing")
        if a.needs=="funding" and c["tail_missing_hours"]==0 and cut-record["funding"]["last"]>24*3600:
            manifest["errors"].append(f"{sym}: recent funding history missing")
    (a.out/"data-manifest.json").write_text(json.dumps(manifest,indent=2,allow_nan=False))
    return 1 if manifest["errors"] else 0

if __name__=="__main__":
    raise SystemExit(main())
