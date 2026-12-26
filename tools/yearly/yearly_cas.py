#!/usr/bin/env python3
"""Offline CAS annual candidate. No bot import, signed requests, deploy or auto-apply.
Data: ROOT/1h/{BINANCE_SYMBOL}.csv: t,open,high,low,close,quote-volume;
ROOT/funding/{BINANCE_SYMBOL}.csv: t,rate; UTC seconds, sorted and unique.
--cut-at is exclusive UTC candle boundary, e.g. 2027-01-01 uses Dec 31.
--train-to optionally limits event timestamps (the label must finish before cut).
"""
import argparse
import ast
import datetime as dt
import importlib.util
import json
import math
import os
from pathlib import Path
import threading
import time
import tempfile
import traceback
import numpy as np

DAY = 86400
HOUR = 3600
CAS_FEATS = ["rng", "prior", "since_opp", "exc", "move24", "width", "b24", "atrp"]
RULE = {"swing_bars": 24, "swing_pad_atr": 0.2, "take_r": 2.5, "hold_bars": 48,
        "min_risk_pct": 0.2, "part_r": 0.7, "part_f": 0.33}
STATES = ("LOSS", "BREAKEVEN", "WIN", "TIME_EXIT")


def stamp(s):
    d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    return int(d.replace(tzinfo=dt.timezone.utc).timestamp() if d.tzinfo is None else d.timestamp())


def when(t):
    return dt.datetime.fromtimestamp(int(t), dt.timezone.utc).isoformat()


def next_month(t):
    d = dt.datetime.fromtimestamp(int(t), dt.timezone.utc)
    return int(dt.datetime(d.year + (d.month == 12), d.month % 12 + 1, 1, tzinfo=dt.timezone.utc).timestamp())


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def only_functions(path, names, env):
    """Compile exactly named source functions, not the bot's top-level code."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    defs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in defs} != set(names) or len(defs) != len(names):
        raise RuntimeError(f"unexpected source functions: {path}: {names}")
    for n in defs:
        # Original functions have @njit(cache=True); dynamic AST has no
        # persistent cache locator. Only alter that cache switch.
        for deco in n.decorator_list:
            if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Name) and deco.func.id == "njit":
                for kw in deco.keywords:
                    if kw.arg == "cache":
                        kw.value = ast.Constant(False)
    exec(compile(ast.fix_missing_locations(ast.Module(defs, [])), str(path), "exec"), env)
    return env


def universe(repo):
    # Preserve original data manifest and alphabetic symbol ordering of cas_wf.
    tree = ast.parse((repo/"tools/zones_model/dl.py").read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(q,ast.Name) and q.id=="COINS" for q in node.targets):
            raw = node.value.func.value.value
            syms = sorted(v+"USDT" for v in raw.split())
            if len(syms) != 127 or len(set(syms)) != 127:
                raise RuntimeError("original 127-coin manifest changed")
            return syms
    raise RuntimeError("127-coin manifest not found")


def load_candles(path, cutoff):
    bars = []
    last = None
    for i, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        z = line.split(",")
        if len(z) != 6:
            raise RuntimeError(f"{path}:{i}: invalid OHLCV row")
        t = int(z[0]); o,h,l,c,v = map(float, z[1:])
        if t >= cutoff:
            continue
        if t % HOUR or (last is not None and t <= last):
            raise RuntimeError(f"{path}:{i}: not unique sorted UTC hourly bars")
        if not all(math.isfinite(x) for x in (o,h,l,c,v)) or min(o,h,l,c) <= 0 or v < 0 or h < max(o,c,l) or l > min(o,c,h):
            raise RuntimeError(f"{path}:{i}: invalid OHLCV values")
        if t < stamp("2020-01-01"):
            continue
        bars.append(dict(time=t,open=o,high=h,low=l,close=c,volume=v))
        last = t
    if len(bars) < 300:
        raise RuntimeError(f"{path}: <300 usable candles")
    return bars


def load_funding(path, cutoff):
    rows = []
    for line in path.read_text().splitlines():
        if not line.strip(): continue
        t, r = line.split(","); t, r = int(t), float(r)
        if t > cutoff: continue
        if not math.isfinite(r) or (rows and t <= rows[-1][0]):
            raise RuntimeError(f"{path}: invalid or duplicate funding time")
        rows.append((t,r))
    if not rows: raise RuntimeError(f"{path}: funding absent")
    return rows


def replay(T, SY, SD, R, K, score, selected, cap=6):
    """Exact cas_part.py ordering/cap (each coin/side only until actual exit).
    Score order breaks ties at same time, actual rule results, fee included.
    """
    ids = np.flatnonzero(selected & np.isfinite(R) & np.isfinite(score) & (K>0))
    ids = sorted(ids, key=lambda i:(int(T[i]),-float(score[i]),int(SY[i]),int(SD[i]),int(i)))
    busy, active, out = {}, [], []
    for i in ids:
        t, sy, s = int(T[i]),int(SY[i]),int(SD[i])
        if busy.get((sy,s),0)>t: continue
        active = [a for a in active if a[0] > t]
        if sum(a[1]==s for a in active)>=cap: continue
        end=t+int(K[i])*HOUR
        busy[(sy,s)] = end
        active.append((end,s))
        out.append((t,end,float(R[i]),s,int(i)))
    return out


def metrics(trades):
    r=np.array([x[2] for x in sorted(trades,key=lambda x:x[1])],float)
    if not len(r): return dict(n=0, avg=None, total=0.0, wr=None, dd=0.0, streak=0)
    c=np.r_[0.,np.cumsum(r)]
    longest=cur=0
    for z in r:
        cur=cur+1 if z<0 else 0; longest=max(longest,cur)
    return dict(n=len(r),avg=float(r.mean()),total=float(r.sum()),wr=float((r>0).mean()),
                dd=float((np.maximum.accumulate(c)-c).max()),streak=longest)


def holdout_gate(old, new, q):
    floor=10 if q==.995 else 20
    reasons=[]
    if min(old["n"],new["n"]) < floor:
        reasons.append(f"q={q:g}: too few holdout trades (need {floor} in both)")
        return reasons
    if new["avg"] <= 0:
        reasons.append(f"q={q:g}: new average <=0")
    if new["avg"] < old["avg"] or new["total"] < old["total"]:
        reasons.append(f"q={q:g}: new mean/total R lower than old")
    if new["dd"] > max(old["dd"]*1.2, old["dd"]+2):
        reasons.append(f"q={q:g}: new drawdown exceeds tolerance")
    if new["streak"] > old["streak"]+2:
        reasons.append(f"q={q:g}: new losing run too long")
    if new["n"] > 3*old["n"]+3:
        reasons.append(f"q={q:g}: new signal count too high")
    return reasons


def cascade_runtime(bot, emas):
    """Pure parity fixture: virtual trades have no live entry/order intent."""
    return only_functions(bot,["_oc_agg","emw_bars","emw_period_start","cas_event","rbx_ema",
                               "_nx_wilder","_nx_tr","cas_settle","_strategy_entry_ready","zm_tree_pred"],
                          {"time":time,"datetime":dt.datetime,"timezone":dt.timezone,
                           "CAS_EMAS":tuple(emas)})


def collect(repo, data, cutoff, old_cut, out, model, rep):
    from numba import njit
    nx = load_module(repo/"tools/neuro_model/nx_feat.py","cas_nx_features")
    if CAS_FEATS+nx.NAMES != model["feats"]:
        raise RuntimeError("deployed 97-feature order does not match recipe")
    bot = repo/"vp_poc_screener.py"
    helpers=cascade_runtime(bot,model["emas"])
    syms=universe(repo)
    paths={s:(data/"1h"/(s+".csv"),data/"funding"/(s+".csv")) for s in syms}
    missing=[str(p) for pair in paths.values() for p in pair if not p.is_file()]
    if missing:
        raise RuntimeError(f"missing {len(missing)} candle/funding files: {missing[:8]}")
    btc=load_candles(paths["BTCUSDT"][0],cutoff)
    eth=load_candles(paths["ETHUSDT"][0],cutoff)
    if any(c[-1]["time"]+HOUR != cutoff for c in (btc,eth)):
        raise RuntimeError("BTC/ETH hourly source ends before requested cut")
    Xs,Ts,SDs,SYs,LABs,Rs,Ks,OLDs,GAPs=[],[],[],[],[],[],[],[],[]
    coverage=[]; feat_n=0; feat_bad=[]; settle_n=0; settle_bad=[]
    rng=np.random.default_rng(2)
    with tempfile.TemporaryDirectory(prefix="cas-data-",dir=out) as tmp:
        D=Path(tmp); (D/"cas").mkdir()
        cache={"BTCUSDT":btc,"ETHUSDT":eth}
        def load(sym):
            return cache[sym] if sym in cache else load_candles(paths[sym][0],cutoff)
        # Existing cas_ev.run, restricted to the one exact deployed label.
        env=only_functions(repo/"tools/cascade/cas_ev.py",["run","ema","label"],
                           {"np":np,"os":os,"D":str(D),"load":load,"njit":njit,
                            "NS":tuple(model["emas"]),"STOPS":(-1.0,),"EXITS":("t2",),"HOLDS":(48,)})
        sim=only_functions(repo/"tools/cascade/cas_part.py",["sim"],{"np":np,"njit":njit})["sim"]
        for sy,sym in enumerate(syms):
            cs=load(sym)
            if sym not in ("BTCUSDT","ETHUSDT"): cache[sym]=cs
            funding=load_funding(paths[sym][1],cutoff)
            if funding[-1][0] < cs[-1]["time"]-3*DAY:
                raise RuntimeError(f"{sym}: funding stale for active candle tail")
            tt=np.array([c["time"] for c in cs],np.int64)
            maxgap=int(np.diff(tt).max()) if len(tt)>1 else 0
            if maxgap>DAY:
                raise RuntimeError(f"{sym}: >24h internal candle gap ({maxgap/HOUR:g}h); clean source first")
            # Check original/historical coverage without inventing post-delisting data.
            old_n=int(np.searchsorted(tt,old_cut,side="left"))
            h4=helpers["_oc_agg"](cs,4); d1=helpers["_oc_agg"](cs,24)
            rows=nx.nx_series(cs,h4,d1,helpers["emw_bars"](d1,"1w"),btc,eth,funding)
            if len(rows)!=len(cs): raise RuntimeError(f"{sym}: nx rows not aligned")
            _, n=env["run"](sym)
            if n<=0: raise RuntimeError(f"{sym}: no cascade events")
            with np.load(D/"cas"/(sym+".npz")) as z:
                F=z["F"]; labels=z["Y"][:,0,0,0]
            idx=np.searchsorted(tt+HOUR,F[:,0]).astype(int)
            # This reproduces nxf's join T_event = hourly open + 3600 exactly,
            # omitting early unavailable feature rows.
            keep=np.array([i<len(tt) and tt[i]+HOUR==t and rows[i] is not None for i,t in zip(idx,F[:,0])])
            idx=idx[keep]; F=F[keep]; labels=labels[keep]
            feats=np.hstack([F[:,2:10].astype(np.float32),np.array([rows[i] for i in idx],np.float32)])
            if feats.shape[1]!=97 or not np.all(np.isfinite(feats)):
                raise RuntimeError(f"{sym}: invalid CAS feature matrix")
            O,H,L,C=[np.array([c[k] for c in cs],float) for k in ("open","high","low","close")]
            tr=np.r_[H[0]-L[0],np.maximum(H[1:]-L[1:],np.maximum(abs(H[1:]-C[:-1]),abs(L[1:]-C[:-1])))]
            atr=np.full(len(C),np.nan); a=tr[:14].mean()
            for j in range(14,len(C)): a=(a*13+tr[j])/14; atr[j]=a
            rs=np.full(len(idx),np.nan,np.float32); ks=np.zeros(len(idx),np.int16)
            outcomes={}
            gap=np.zeros(len(idx),bool)
            for j,i in enumerate(idx):
                # Never train or validate on 48-bar labels crossing an hourly gap.
                gap[j]=bool(i+48>=len(tt) or tt[i+48]-tt[i] != 48*HOUR)
                if gap[j]: continue
                z=sim(O,H,L,C,int(i),int(F[j,1]),float(atr[i]),RULE["take_r"],RULE["hold_bars"],RULE["part_r"],RULE["part_f"])
                rs[j],ks[j]=z[0],z[1]
                if j<8: outcomes[j]=z
            # Compare original event features with actual v0.99.800 bot on
            # live-sized history; compare current partial-settle simulation
            # with the bot in a no-exchange AST-only harness.
            sample=[int(v) for v in rng.choice(len(idx),min(3,len(idx)),replace=False)]
            for j in sample:
                i=int(idx[j]); t=int(F[j,0]); sd=int(F[j,1])
                if i>=1300:
                    ev=helpers["cas_event"](cs[i-999:i+1],btc,t)
                    feat_n+=1
                    if not ev or ev[0]!=sd or (np.abs(np.asarray(ev[1])-F[j,2:10])/np.maximum(1e-9,np.abs(F[j,2:10])+1e-3)).max()>.01:
                        feat_bad.append((sym,t))
                if not gap[j] and np.isfinite(rs[j]):
                    rr,k,px,kind,took,stop=outcomes.get(j) or sim(O,H,L,C,i,sd,float(atr[i]),2.5,48,.7,.33)
                    rec={"symbol":sym,"side":sd,"direction":"LONG" if sd>0 else "SHORT","entry":None,
                         "hour":t,"until":t+48*HOUR,"hold":48,"sl":stop,"take_r":2.5,
                         "part_r":.7,"part_f":.33,"real":False,"status":"OPEN"}
                    helpers.update(_CAS={"trades":[rec]},_cas_lock=threading.Lock(),PRX_FEE=.001,PRX_FUND=.0003,
                                   _cas_trade_candles=lambda *args, cs=cs,i=i:cs[i+1:i+49],
                                   trade_exchange=lambda *args:"binance",_cas_close_confirmed=lambda tr,reason: not tr["real"],
                                   log_error=lambda msg: (_ for _ in ()).throw(RuntimeError(msg)),
                                   cas_save=lambda:None,notify_trade_result=lambda *args,**kwargs:None)
                    helpers["cas_settle"](t+48*HOUR)
                    settle_n+=1
                    if rec.get("result")!=STATES[kind] or rec.get("t_out")!=t+k*HOUR or abs(rec.get("r",1e9)-rr)>.001 or rec.get("part")!=bool(took):
                        settle_bad.append((sym,t,rec.get("result"),STATES[kind]))
            Xs.append(feats); Ts.append(F[:,0].astype(np.int64)); SDs.append(F[:,1].astype(np.int8)); SYs.append(np.full(len(idx),sy,np.int16)); LABs.append(labels); Rs.append(rs); Ks.append(ks); OLDs.append(idx<old_n-50); GAPs.append(gap)
            coverage.append({"sym":sym,"first":int(tt[0]),"last":int(tt[-1]),"n_bars":len(tt),"max_gap_h":maxgap/HOUR,
                             "events":len(idx),"funding_last":funding[-1][0],"gap_labels":int(gap.sum())})
            if sym not in ("BTCUSDT","ETHUSDT"): cache.pop(sym,None)
            print(f"{sy+1}/127 {sym} {len(idx)} events",flush=True)
    rep["coverage"]=coverage
    rep["checks"]["C_data_parity"]={"features":feat_n,"feature_failures":feat_bad,"settles":settle_n,"settle_failures":settle_bad}
    if feat_bad or settle_bad or feat_n<100 or settle_n<100:
        raise RuntimeError("bot CAS event/partial settlement parity failed")
    data=[np.concatenate(v) for v in (Xs,Ts,SDs,SYs,LABs,Rs,Ks,OLDs,GAPs)]
    return (*data,helpers["zm_tree_pred"])


def fit_models(X,T,SD,lab,mask,q,train_end,names,export):
    import lightgbm as lgb
    fitted={}; trees={}; counts={}; thr={}
    for side in (1,-1):
        idx=np.flatnonzero(mask&(SD==side)&np.isfinite(lab))
        if len(idx)<10000: raise RuntimeError(f"side {side}: too few training events")
        counts[str(side)]=int(len(idx))
        if len(idx)>400000: idx=np.random.default_rng(1).choice(idx,400000,replace=False)
        ms=[lgb.LGBMRegressor(n_estimators=300,learning_rate=.03,num_leaves=15,min_child_samples=1000,
              subsample=.7,subsample_freq=1,colsample_bytree=.5,reg_lambda=10.0,verbose=-1,n_jobs=4,
              random_state=seed).fit(X[idx],lab[idx].clip(-1.5,4)) for seed in range(3)]
        key=str(side); fitted[key]=ms; trees[key]=[export(m.booster_,names)["trees"] for m in ms]
        ref=np.flatnonzero(mask&(SD==side)&(T>=train_end-365*DAY)&(T<=train_end))
        if len(ref)<10000: raise RuntimeError(f"side {side}: too few score calibration events")
        scores=sum(m.predict(X[ref]) for m in ms)/3
        if not np.all(np.isfinite(scores)) or np.std(scores)<=0: raise RuntimeError("non-finite/constant candidate scores")
        thr[key]={str(z):float(np.quantile(scores,z)) for z in (.995,.98)}
    return fitted,trees,counts,thr


def main(args,rep):
    repo=Path(args.repo).resolve(); data=Path(args.data).resolve(); out=Path(args.out).resolve()
    model=json.loads((repo/"vp_cas_model.json").read_text())
    if model.get("ver")!=2 or model.get("rule")!=RULE or model.get("side_cap")!=6 or model.get("q")!=.995 or len(model.get("feats",[]))!=97 or any(len(model["models"][str(s)])!=3 for s in (1,-1)):
        raise RuntimeError("deployed CAS schema/rules differ from current v2 recipe")
    ex=load_module(repo/"tools/neuro_model/lgbpure.py","cas_lgbpure")
    tv=load_module(repo/"tools/winrate/treevec.py","cas_treevec")
    old_end=int(model["trained_to"]); cut=stamp(args.cut_at)
    if cut%HOUR or cut>time.time(): raise RuntimeError("cut must be a past UTC hour; future data cannot be fabricated")
    old_cut=stamp(args.old_data_cut) if args.old_data_cut else next_month(old_end)
    if cut-old_end<60*DAY or old_cut<=old_end: raise RuntimeError("need >=60 days of new source after old model")
    rep.update(old_trained_to=old_end,cut_at=cut,old_data_cut=old_cut,recipe="CAS v2; 97 features; label swing 2R/48h; 3 seeded models per side; q .995; rules unchanged")
    X,T,SD,SY,lab,R,K,old_available,gap,bot_pred=collect(repo,data,cut,old_cut,out,model,rep)
    oldmask=old_available&(T<=old_end)
    if int(T[oldmask].max())!=old_end:
        raise RuntimeError("original last event cannot be reproduced")
    # Previous exact recipe: retain original label mask, including any historic
    # gaps present in old archival data. New/holdout excludes interrupted labels.
    mo,to,no,thr0=fit_models(X,T,SD,lab,oldmask,.995,old_end,model["feats"],ex.export)
    rng=np.random.default_rng(7); A={}; old_q98={}
    for side in (1,-1):
        key=str(side); idx=np.flatnonzero(oldmask&(SD==side))
        sample=rng.choice(idx,min(30000,len(idx)),replace=False)
        dep=tv.model_score(model["models"][key],X[sample]); rebuild=sum(m.predict(X[sample]) for m in mo[key])/3
        corr=float(np.corrcoef(dep,rebuild)[0,1]); actual=float(model["thr"][key]); fitted=thr0[key]["0.995"]
        ref=idx[T[idx]>=old_end-365*DAY]
        d=tv.model_score(model["models"][key],X[ref]); n=sum(m.predict(X[ref]) for m in mo[key])/3
        lhs=d>=actual; rhs=n>=fitted; overlap=float((lhs&rhs).sum()/max(1,lhs.sum()))
        old_q98[key]=float(np.quantile(d,.98))
        A[key]={"corr":corr,"threshold_old":actual,"threshold_rebuilt":fitted,"top_selection_recall":overlap,"n":no[key]}
        rep["checks"]["A_reproduce"]=A
        if not (math.isfinite(corr) and corr>=.99 and abs(actual-fitted)<=.10*abs(actual) and overlap>=.8):
            raise RuntimeError(f"old CAS model did not reproduce side={side}: correlation/threshold/selection")
    del mo,to
    requested=stamp(args.train_to) if args.train_to else int(T.max())
    if requested>int(T.max()) or not np.any((T<=requested)&~gap):
        raise RuntimeError("requested train-to not supported by complete event data")
    target=int(T[(T<=requested)&~gap].max())
    if target-old_end<60*DAY:
        raise RuntimeError("train-to cannot exceed available complete event data or be <60d newer")
    rep["checks"]["B_new_data"]={"old":old_end,"candidate":target,"new_events":int(((T>old_end)&(T<=target)&~gap).sum())}
    # The evaluated shadow is trained only before the held-out interval.
    # Never assert that the final full-data trees themselves were OOS tested.
    val_start=stamp(args.validate_from) if args.validate_from else ((old_end+(target-old_end)//2)//DAY)*DAY
    embargo=10*DAY   # cas_sel3.py's original purged fold gap; >48h label horizon
    if val_start<old_end+25*DAY or target-val_start<30*DAY:
        raise RuntimeError("holdout too short: need >=25d new past and >=30d unseen events")
    trainmask=(T<val_start-embargo)&~gap
    holdout=(T>=val_start)&(T<=target)&~gap
    if not np.any(trainmask) or not np.any(holdout): raise RuntimeError("empty temporal split")
    shadow_end=int(T[trainmask].max())
    shadow,_,scount,sth=fit_models(X,T,SD,lab,trainmask,.995,shadow_end,model["feats"],ex.export)
    score_old=np.full(len(T),np.nan); score_new=np.full(len(T),np.nan)
    for side in (1,-1):
        key=str(side); idx=np.flatnonzero(holdout&(SD==side))
        score_old[idx]=tv.model_score(model["models"][key],X[idx]); score_new[idx]=sum(m.predict(X[idx]) for m in shadow[key])/3
    val={"from":val_start,"to":target,"shadow_train_end":shadow_end,"embargo_days":10,"new_shadow_counts":scount,"sets":{}}
    reasons=[]
    for q in (.995,.98):
        oldsel=np.zeros(len(T),bool); newsel=np.zeros(len(T),bool)
        for side in (1,-1):
            key=str(side); sub=holdout&(SD==side)
            oldsel|=sub&(score_old>=(float(model["thr"][key]) if q==.995 else old_q98[key]))
            newsel|=sub&(score_new>=sth[key][str(q)])
        rt0=replay(T,SY,SD,R,K,score_old,oldsel,6); rt1=replay(T,SY,SD,R,K,score_new,newsel,6)
        m0,m1=metrics(rt0),metrics(rt1)
        why=holdout_gate(m0,m1,q); reasons.extend(why)
        val["sets"][str(q)]={"old":m0,"shadow_new":m1,"rejected":why}
        # Aggregator can replay the same OOS entries with existing portfolio.
        syms=universe(repo)
        def portfolio_rows(rows):
            return [{"t":t,"x":end,"r":r,"d":side,"symbol":syms[int(SY[i])]}
                    for t,end,r,side,i in rows]
        (out/f"cas_oos_{q}.json").write_text(json.dumps({"old":portfolio_rows(rt0),"new":portfolio_rows(rt1),
                                                     "validation_from":val_start,"validation_to":target},separators=(",",":")))
    rep["checks"]["D_oos"]=val
    if reasons: raise RuntimeError("; ".join(reasons))
    del shadow
    # Only after OOS shadow approval, train the unpublished full-data candidate.
    finalmask=(T<=target)&~gap
    fm,trees,counts,thresholds=fit_models(X,T,SD,lab,finalmask,.995,target,model["feats"],ex.export)
    parity={}
    for side in (1,-1):
        k=str(side); idx=np.flatnonzero(holdout&(SD==side)); sample=rng.choice(idx,min(100,len(idx)),replace=False)
        py=np.array([sum(bot_pred(t,X[i]) for t in trees[k])/3 for i in sample])
        ref=sum(m.predict(X[sample]) for m in fm[k])/3
        err=float(np.max(np.abs(ref-py))); frac=thresholds[k]["0.995"]/float(model["thr"][k])
        parity[k]={"max_score_error":err,"threshold_ratio":frac,"sample":len(sample)}
        rep["checks"]["C_export_parity"]=parity
        if err>2e-4 or not .5<=frac<=2.0: raise RuntimeError("final CAS pure-tree export sanity failed")
    candidate=dict(model,models=trees,thr={k:round(v["0.995"],6) for k,v in thresholds.items()},trained_to=target,
                   retrained={"by":"offline CAS annual candidate", "events":counts,"t":int(time.time())})
    rep["trained_to"]=target
    rep["notes"]=["The final refit uses the holdout only after its shadow test passed; no claim of final-model OOS proof.",
                  "Historical research card retained as historical walk-forward; current side_cap=6, old card metadata cap=12; do not infer new performance from that card.",
                  "Independent portfolio acceptance and user approval are still required before deployment."]
    return candidate


def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",required=True); p.add_argument("--data",required=True)
    p.add_argument("--out",required=True); p.add_argument("--cut-at",required=True)
    p.add_argument("--train-to");p.add_argument("--old-data-cut");p.add_argument("--validate-from")
    a=p.parse_args(); out=Path(a.out).resolve(); repo=Path(a.repo).resolve()
    if out==repo or repo in out.parents:
        raise SystemExit("out must be outside checkout (candidate only)")
    out.mkdir(parents=True,exist_ok=True)
    result=out/"vp_cas_model.json"; report=out/"cas_report.json"
    if result.exists() or report.exists():
        raise SystemExit("choose a fresh output directory: refuses to overwrite previous artifacts")
    rep={"model":"cas","ok":False,"checks":{},"candidate_only":True}
    try:
        m=main(a,rep)
        tmp=out/"vp_cas_model.json.tmp";tmp.write_text(json.dumps(m,separators=(",",":"),allow_nan=False));tmp.replace(result)
        rep["ok"]=True;rep["why"]="candidate passes standalone checks; portfolio + user decision pending"
    except Exception as e:
        rep["why"]=str(e)
        traceback.print_exc()
    def json_safe(x):
        if isinstance(x,dict): return {k:json_safe(v) for k,v in x.items()}
        if isinstance(x,(tuple,list)): return [json_safe(v) for v in x]
        if isinstance(x,(float,np.floating)) and not math.isfinite(x): return None
        return x
    report.write_text(json.dumps(json_safe(rep),indent=2,ensure_ascii=False,default=float,allow_nan=False))
    print(json.dumps({"model":"cas","ok":rep["ok"],"why":rep["why"]},ensure_ascii=False))
    return 0 if rep["ok"] else 3


if __name__=="__main__":
    raise SystemExit(cli())
