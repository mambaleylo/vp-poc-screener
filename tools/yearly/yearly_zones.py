"""Annual Strong Zones candidate builder. No deployed files are changed.

Original training label remains G_0.75_R4.0 (two-leg ladder); evaluation
uses the currently deployed far-edge entry, stop 1 daily ATR, take 4R.
Download/verify input data separately. Date is exclusive UTC.
"""
import argparse
import bisect
import datetime as dt
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import sys

HOLD = 336
LABEL = "G_0.75_R4.0"
PARAMS = dict(n_estimators=500, learning_rate=.02, num_leaves=15, min_child_samples=1000,
              subsample=.7, subsample_freq=1, colsample_bytree=.6, reg_lambda=5., verbosity=-1)
G = {}

def epoch(day):
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())

def read_candles(root, sym, cutoff):
    with (Path(root) / "1h" / (sym + ".csv")).open() as f:
        bars = []
        for ln in f:
            p = ln.strip().split(",")
            if not p[0].isdigit():
                continue
            t = int(p[0])
            if t >= cutoff:
                break
            v = list(map(float, p[1:6]))
            if len(v) != 5 or not all(math.isfinite(x) for x in v):
                raise ValueError(f"bad candle {sym} {t}")
            if bars and t <= bars[-1]["time"]:
                raise ValueError(f"duplicate/out of order candle {sym} {t}")
            bars.append(dict(zip(("time", "open", "high", "low", "close", "volume"), [t] + v)))
    if not bars:
        raise ValueError(f"no candles {sym}")
    return bars

def init_worker(repo, data, cutoff, feats):
    sys.path.insert(0, str(repo))
    sys.path.insert(0, str(Path(repo) / "tools/zones_model"))
    import numpy as np
    import vp_poc_screener as V
    import fastsim
    import zfeat
    btc = read_candles(data, "BTCUSDT", cutoff)
    bd = V._oc_agg(btc, 24)
    G.update(np=np, V=V, fastsim=fastsim, zfeat=zfeat, data=data, cutoff=cutoff, feats=feats,
             btc=btc, btc_t=[b["time"] for b in btc], bd=bd, bd_t=[b["time"] for b in bd],
             bv=V._oc_btc_series(btc))

def events(sym):
    np, V, fastsim, zfeat = (G[k] for k in ("np", "V", "fastsim", "zfeat"))
    cs = read_candles(G["data"], sym, G["cutoff"])
    if len(cs) < 24 * 140:
        return sym, []
    d1_all = V._oc_agg(cs, 24)
    d_t = [b["time"] for b in d1_all]
    O,H,L,C = (np.array([b[k] for b in cs]) for k in ("open","high","low","close"))
    names = list(V._OWN_FEATS) + list(V._OC_CTX_FEATS)
    rows = []
    for i in range(24 * 130, len(cs) - HOLD, 48):
        t = cs[i]["time"]
        # No fabricated label over a missing candle or incomplete future.
        if cs[i + HOLD - 1]["time"] != t + (HOLD - 1) * 3600:
            continue
        win = cs[max(0, i - V.ZONES_OWN_BARS):i]
        bv = V._oc_btc_ctx(G["bv"], t)
        by_tf = [(h, V._oc_agg(cs[max(0, i - h * (n + 1)):i], h)[-n:]) for h,n in V.OC_TF_BARS]
        cands = V.oc_candidates_mtf(by_tf)
        if not cands:
            continue
        h1 = cs[max(0, i - 480):i]
        kd = bisect.bisect_right(d_t, t - 86400)
        daily = d1_all[max(0,kd - 400):kd]
        if len(daily) < 30:
            continue
        kb = bisect.bisect_left(G["btc_t"], t)
        kbd = bisect.bisect_right(G["bd_t"], t - 86400)
        sf = zfeat.snap_feats(h1, daily, G["btc"][max(0,kb-480):kb], G["bd"][max(0,kbd-400):kbd])
        sl = slice(i,i+HOLD)
        of,hf,lf,cf = O[sl],H[sl],L[sl],C[sl]
        for c in cands:
            x = dict(zip(names, [round(v,5) for v in V._oc_vec(c,V.oc_ctx_feats(win,c,bv))]))
            x.update(zfeat.cand_feats(c,h1,daily,sf,cands))
            side = 1 if c["side"] == "long" else -1
            near,far = (c["hi"],c["lo"]) if side > 0 else (c["lo"],c["hi"])
            datr = round(sf["datr"],4)
            if datr <= 0:
                continue
            old = fastsim.ladder(of,hf,lf,cf,side,near,far,V.ZONES_LIMIT_OFF,.75*datr,"R",4.)
            live = fastsim.ladder(of,hf,lf,cf,side,far,far,V.ZONES_LIMIT_OFF,datr,"R",4.)
            # Identical far-edge legs have the same normalized R as one leg.
            ahead = V.zones_ahead_ok(float(O[i]),c["side"],c["lo"],c["hi"],far=True)
            rows.append((t,side,[float(x[k]) for k in G["feats"]],
                         0. if old is None else old[0],
                         float("nan") if live is None else live[0],
                         HOLD if live is None else live[1] + live[4], ahead))
    return sym,rows

def split_masks(t, train_to):
    full = t < train_to - HOLD * 3600
    ref = (t >= train_to - 365 * 86400) & (t <= train_to)
    return full, ref

def fit(x,y,t,train_to,threads):
    import numpy as np
    import lightgbm as lgb
    full,ref = split_masks(t,train_to)
    if full.sum() < 10000 or ref.sum() < 1000:
        raise ValueError("insufficient training/threshold calibration examples")
    ms = [lgb.LGBMRegressor(**PARAMS,n_jobs=threads,random_state=s).fit(x[full], y[full]) for s in range(3)]
    def pred(a):
        return sum(m.predict(a) for m in ms)/len(ms)
    thr = float(np.quantile(pred(x[ref]),.95))
    if not np.isfinite(thr) or thr <= 0:
        raise ValueError("invalid threshold")
    return ms,thr,pred

def compact_predict(model, x):
    from lgbpure import predict
    return sum(predict({"trees": trees},x) for trees in model["models"])/len(model["models"])

def metrics(rows, scores, threshold, start, end, cap=12):
    import numpy as np
    t,sym,side,_,r,h,ahead = rows
    idx = np.flatnonzero((t>=start) & (t<end) & (scores>=threshold))
    idx = idx[np.lexsort((-scores[idx], t[idx]))]
    busy = {}
    slots = []
    closed = []
    snapshot, best_seen = None, set()
    for k in idx:
        now = int(t[k])
        if now != snapshot:
            snapshot = now
            best_seen.clear()
        key = (sym[k], int(side[k]))
        # Like zm_scan_once: select the highest score per coin/side first.
        # A winner already behind price does not promote its runner-up.
        if key in best_seen:
            continue
        best_seen.add(key)
        if not ahead[k]:
            continue
        slots = [(e,d) for e,d in slots if e>now]
        if busy.get(key,0)>now or sum(d==key[1] for _,d in slots)>=cap:
            continue
        e = now + int(h[k])*3600
        busy[key] = e
        slots.append((e,key[1]))
        if np.isfinite(r[k]) and e <= end:
            closed.append((e,float(r[k])))
    closed.sort()
    rr = np.array([v for _,v in closed],dtype=float)
    c = np.r_[0., np.cumsum(rr)]
    return {"n":int(len(rr)), "sum_r":float(rr.sum()),"avg_r":float(rr.mean()) if len(rr) else 0.,
            "drawdown_r":float(np.max(np.maximum.accumulate(c)-c))}

def decision(old,new):
    # Annual extension has to be defensibly better on previously unseen
    # time, rather than just larger scores or a larger in-sample PnL.
    return (old["n"] >= 30 and new["n"] >= 30 and
            .5 * old["n"] <= new["n"] <= 2 * old["n"] and
            new["avg_r"] > 0 and new["sum_r"] > old["sum_r"] and
            new["drawdown_r"] <= old["drawdown_r"] + 1e-9)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo",type=Path,required=True)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--cut-at",required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--workers",type=int,default=4)
    args = parser.parse_args()
    cut = epoch(args.cut_at)
    if cut > dt.datetime.now(dt.timezone.utc).timestamp():
        raise SystemExit("cutoff is in the future")
    args.repo=args.repo.resolve(); args.out=args.out.resolve()
    if args.out==args.repo or args.repo in args.out.parents:
        raise SystemExit("output must be outside checkout")
    args.out.mkdir(parents=True,exist_ok=True)
    if (args.out/"vp_zones_model.candidate.json").exists() or (args.out/"zones-report.json").exists():
        raise SystemExit("choose fresh output directory")
    report={"module":"zones","cut_at":args.cut_at,"status":"rejected"}
    try:
        import numpy as np
        old=json.loads((args.repo/"vp_zones_model.json").read_text())
        if old.get("ver")!=4 or old.get("lab")!=LABEL or old.get("rule")!={"buf_datr":1., "tp_r":4., "entry":"far"}:
            raise ValueError("deployed recipe changed; review runner")
        if cut - int(old["trained_to"]) < 75*86400:
            raise ValueError("not enough post-model history")
        data_syms=sorted(p.stem for p in (args.data/"1h").glob("*.csv"))
        if len(data_syms)!=127 or "BTCUSDT" not in data_syms:
            raise ValueError("expected exact research universe (127 coins)")
        init_worker(args.repo,args.data,cut,old["feats"])
        rows=[]
        with mp.Pool(args.workers,initializer=init_worker,initargs=(args.repo,args.data,cut,old["feats"])) as pool:
            parts=list(pool.imap(events,data_syms))
        for sym,rs in parts:
            rows.extend((t,sym,side,x,y,r,h,a) for t,side,x,y,r,h,a in rs)
            print(sym,len(rs),flush=True)
        if not rows: raise ValueError("no zone events")
        t,sym,side,x,y,r,h,ahead=map(np.asarray,zip(*rows))
        t=t.astype(np.int64); side=side.astype(np.int8); x=x.astype(np.float32); y=np.clip(y.astype(np.float32),-1.2,6)
        r=r.astype(float); h=h.astype(int); ahead=ahead.astype(bool)
        del rows,parts
        base=int(old["trained_to"])
        _,repro_thr,repro=fit(x,y,t,base,args.workers)
        v=np.flatnonzero((t>=base-365*86400)&(t<=base))
        sample=np.random.default_rng(2026).choice(v,min(12000,len(v)),replace=False)
        a=np.array([compact_predict(old,xx) for xx in x[sample]])
        b=repro(x[sample])
        corr=float(np.corrcoef(a,b)[0,1])
        top=a>=old["thr"]; overlap=float(np.mean(b[top]>=repro_thr)) if top.any() else 0.
        drift=abs(repro_thr-float(old["thr"]))/max(abs(float(old["thr"])),1e-9)
        report["reproduction"]={"corr":corr if np.isfinite(corr) else None,"overlap":overlap,"threshold_old":old["thr"],"threshold_reproduced":repro_thr,"relative_drift":drift}
        if not np.isfinite(corr) or corr<.99 or overlap<.8 or drift>.1:
            raise ValueError("deployed model reproduction failed")
        # Proxy candidate is trained strictly before the holdout. The final
        # full-history fit is not claimed to have independent outcomes.
        end=int(t.max())+HOLD*3600
        start=max(base+HOLD*3600, end-60*86400)
        _,thr,proxy=fit(x,y,t,start-1,args.workers)
        te=(t>=start)&(t<end)
        oldsc=np.full(len(t),-np.inf); newsc=oldsc.copy()
        oldsc[te]=[compact_predict(old,xx) for xx in x[te]]
        newsc[te]=proxy(x[te])
        rr=(t,sym,side,x,r,h,ahead)
        o=metrics(rr,oldsc,old["thr"],start,end)
        n=metrics(rr,newsc,thr,start,end)
        report.update(holdout={"start":start,"end":end,"old":o,"proxy":n})
        if not decision(o,n): raise ValueError("out-of-sample quality gate failed")
        ms,thr,pred=fit(x,y,t,int(t.max()),args.workers)
        from lgbpure import export
        model=dict(old,models=[export(m.booster_,old["feats"])["trees"] for m in ms],thr=round(thr,6),trained_to=int(t.max()),retrained={"by":"candidate-only annual Strong Zones runner","validation":"proxy, not final candidate OOS"})
        model["research"]=dict(old["research"],historical_weights=True,historical_trained_to=base)
        check=np.random.default_rng(7).choice(len(t),min(300,len(t)),replace=False)
        expected=pred(x[check]); actual=np.array([compact_predict(model,xx) for xx in x[check]])
        parity=float(np.max(np.abs(expected-actual)))
        report["export_max_abs_error"]=parity
        if parity>.001: raise ValueError("compact predictor parity failed")
        report["status"]="candidate_only"
        report["trained_to"]=model["trained_to"]
        # Existing card is historical research; no invented replacement stats.
        (args.out/"vp_zones_model.candidate.json").write_text(json.dumps(model,separators=(",",":"),allow_nan=False))
    except Exception as e:
        report["status"]="rejected"
        report["reason"]=str(e)
        print("REJECTED:",e,flush=True)
    (args.out/"zones-report.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    print(json.dumps(report,indent=2))
    return 0 if report["status"]=="candidate_only" else 1

if __name__=="__main__":
    raise SystemExit(main())
