#!/usr/bin/env python3
"""Candidate-only yearly retrain of Neuro v5. No bot import, exchange calls, git or publication.
Exact deployed training recipe: Y3=3 RULE=1.0_3.0_48 Q=.995 EXPORT=1 nx_final3.py
(unchanged trees from ver2 to ver5), then preserve the v5 execution rule.
The year-end candidate is *not* scored on its training data as a return estimate.
Validate a proxy cutoff prospectively if no separate future data are supplied.
"""
from __future__ import annotations
import collections
import argparse, ast, bisect, copy, datetime as dt, gzip, hashlib, importlib.util, json, math, os, re, sys, time
from pathlib import Path

HOUR=3600
DAY=24*HOUR
RULE={"stop_atr":1,"take_r":3,"hold_h":12,"entry_lim_atr":.3,"entry_wait":3}
HIST_LABEL_H=48
# nx_lab3 computes every grid label only when its longest 120h horizon exists.
HIST_GRID_H=120
PARAMS=dict(n_estimators=400,learning_rate=.03,num_leaves=31,min_child_samples=2000,
            subsample=.5,subsample_freq=1,colsample_bytree=.5,reg_lambda=10.,verbose=-1,n_jobs=4)
SEEDS=(0,1,2)
SIDE=(1,-1)

def ts(s):
    if isinstance(s,int): return s
    if str(s).isdigit(): return int(s)
    z=dt.datetime.fromisoformat(s)
    if z.tzinfo is None: z=z.replace(tzinfo=dt.timezone.utc)
    # date-only means end of date in UTC; data bars are aligned to the hour.
    return int(z.timestamp())+(DAY-1 if len(s)==10 else 0)

def dstr(t):
    return dt.datetime.fromtimestamp(int(t),dt.timezone.utc).isoformat()

def read_mod(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def pure_bot(path):
    """Load only selected pure AST definitions, never import the trading app."""
    tree=ast.parse(path.read_text(encoding="utf-8"))
    defs={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    wanted={"_oc_agg","emw_bars","emw_period_start","nx_series","nx_score","zm_tree_pred","nx_pass"}
    queue=list(wanted)
    while queue:
        n=defs[queue.pop()]
        for q in ast.walk(n):
            if isinstance(q,ast.Call) and isinstance(q.func,ast.Name) and q.func.id.startswith("_nx_") and q.func.id in defs and q.func.id not in wanted:
                wanted.add(q.func.id);queue.append(q.func.id)
    body=[]
    for n in tree.body:
        if isinstance(n,ast.FunctionDef) and n.name in wanted:
            m=copy.deepcopy(n);m.decorator_list=[];body.append(m)
        elif isinstance(n,ast.Assign):
            names={x.id for x in n.targets if isinstance(x,ast.Name)}
            if names & {"NX_NAMES","NX_FEE","NX_FUND"} or (len(n.targets)==1 and isinstance(n.targets[0],ast.Tuple) and {x.id for x in n.targets[0].elts if isinstance(x,ast.Name)}=={"NX_MAX_ADX","NX_BTC_1H"}):
                body.append(n)
    g=dict(math=math,bisect=bisect,deque=collections.deque,time=time,datetime=dt.datetime,timezone=dt.timezone)
    exec(compile(ast.Module(body=body,type_ignores=[]),str(path),"exec"),g)
    if len(g.get("NX_NAMES",[]))!=89: raise RuntimeError("bot Neuro feature schema changed")
    return g

def load_raw(path,through):
    read=gzip.open if path.suffix==".gz" else open
    out=[];last=-1
    with read(path,"rt") as f:
        for line in f:
            if not line.strip():continue
            v=line.strip().split(",")
            if len(v)!=6: raise ValueError(f"{path}: expected t,o,h,l,c,v")
            t=int(v[0])
            if t>through:break
            o,h,l,c,vol=map(float,v[1:])
            if t<=last or t%HOUR or not all(math.isfinite(x) for x in (o,h,l,c,vol)) or min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,h,c) or vol<0:
                raise ValueError(f"{path}: invalid/non-monotonic candle at {t}")
            out.append(dict(time=t,open=o,high=h,low=l,close=c,volume=vol));last=t
    return out

def load_fund(path,through):
    if not path.exists():return []
    read=gzip.open if path.suffix==".gz" else open
    out=[];last=-1
    with read(path,"rt") as f:
        for line in f:
            if not line.strip():continue
            a,b=line.strip().split(",");t=int(a);r=float(b)
            if t>through:break
            if t<=last or not math.isfinite(r):raise ValueError(f"{path}: invalid/non-monotonic funding {t}")
            out.append((t,r));last=t
    return out

def pfile(root,sym):
    p=root/(sym+".csv")
    if p.exists():return p
    p=root/(sym+".csv.gz")
    return p

def raw_label(cs,atr,i,s):
    """Exact nx_lab3 training label (48h), including its no-gap stop price.
    The model labels market entry; *only execution validation* uses v5 limits.
    """
    if i+HIST_GRID_H>=len(cs) or not atr or not math.isfinite(atr):return math.nan
    e=cs[i+1]["open"];st=e-s*atr;tp=e+s*3*atr
    k=HIST_LABEL_H-1;ex=cs[i+1+k]["close"]
    for q,b in enumerate(cs[i+1:i+1+HIST_LABEL_H]):
        if (b["low"]<=st if s>0 else b["high"]>=st):k=q;ex=st;break
        if (b["high"]>=tp if s>0 else b["low"]<=tp):k=q;ex=tp;break
    return (s*(ex-e)-(0.001+0.0003*(k+1)/24)*e)/atr

def eval_trade(cs,i,s,a,end,extra_cost=0.0):
    """Conservative exact deployed virtual rule: signal at next bar open,
    pending occupies a slot; wait 3h; 0.3 ATR limit; stop first; gap at stop;
    hold 12h. None means no reliable completion *within* holdout.
    Return (end_time, net_R or None if no fill, extra-cost-stressed R).
    """
    if not math.isfinite(a) or a<=0 or i+15>=len(cs):return None
    t=cs[i]["time"]
    if t+16*HOUR>end or any(cs[j]["time"]!=t+(j-i)*HOUR for j in range(i+1,i+16)):return None
    lv=cs[i+1]["open"]-s*.3*a;f=None
    for j in range(i+1,i+4):
        b=cs[j]
        if b["low"]<=lv if s>0 else b["high"]>=lv:f=j;break
    if f is None:return (t+4*HOUR,None,None)
    e=min(lv,cs[f]["open"]) if s>0 else max(lv,cs[f]["open"])
    st=e-s*a;tp=e+s*3*a
    if min(st,tp)<=0:return None
    k=11;ex=cs[f+11]["close"]
    for q,b in enumerate(cs[f:f+12]):
        if b["low"]<=st if s>0 else b["high"]>=st:
            k=q
            ex=b["open"] if q>0 and (b["open"]<=st if s>0 else b["open"]>=st) else st
            break
        if b["high"]>=tp if s>0 else b["low"]<=tp:k=q;ex=tp;break
    r=(s*(ex-e)-(0.001+0.0003*(k+1)/24)*e)/a
    return cs[f+k]["time"]+HOUR,r,r-extra_cost*e/a

def replay(events,cap=12):
    """(signal, -score, symbol, side, end, R, stressed R); all limits occupy a slot."""
    busy={};active=[];out=[];signals=0
    for t,neg,sym,s,end,r,stress in sorted(events):
        active=[v for v in active if v[0]>t]
        if busy.get((sym,s),0)>t or sum(v[1]==s for v in active)>=cap:continue
        busy[(sym,s)]=end;active.append((end,s));signals+=1
        if r is not None:out.append((end,sym,s,r,stress))
    return out,signals

def metrics(events,signals):
    # Close-time, not signal-time, realized sequence.
    vals=sorted(events);r=[v[3] for v in vals];st=[v[4] for v in vals]
    c=peak=dd=0.
    for x in r:c+=x;peak=max(peak,c);dd=max(dd,peak-c)
    return {"n":len(r),"signals":signals,"long":sum(x[2]==1 for x in vals),"short":sum(x[2]==-1 for x in vals),
            "sum_R":sum(r),"avg_R":sum(r)/len(r) if r else 0.,"dd_R":dd,"stress_sum_R":sum(st),
            "wr":sum(x>0 for x in r)/len(r) if r else 0.}

def safe_json(path,obj):
    tmp=path.with_suffix(path.suffix+".tmp")
    with open(tmp,"w") as f:json.dump(obj,f,ensure_ascii=False,indent=1,allow_nan=False)
    os.replace(tmp,path)

def evaluate_gate(a,b,min_trades):
    reasons=[]
    if min(a["n"],b["n"])<min_trades:reasons.append("too few completed prospective trades")
    if min(a["long"],a["short"],b["long"],b["short"])<3:reasons.append("too few completed trades on one side")
    if not a["signals"] or not (.5<=b["signals"]/a["signals"]<=2):reasons.append("signal frequency moved outside x0.5..2")
    if b["sum_R"]<max(0.,a["sum_R"]):reasons.append("candidate net R nonpositive or worse")
    if b["avg_R"]<max(0.,a["avg_R"]):reasons.append("candidate average R nonpositive or worse")
    if b["dd_R"]>max(1.,a["dd_R"]*1.10):reasons.append("candidate drawdown exceeds 110% of incumbent")
    if b["stress_sum_R"]<max(0.,a["stress_sum_R"]):reasons.append("candidate fails extra fee/slippage stress")
    return reasons

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--repo",required=True,type=Path);a.add_argument("--data",required=True,type=Path)
    a.add_argument("--cut-at",required=True,help="last available data date, inclusive UTC")
    a.add_argument("--train-to",help="candidate last data date, inclusive UTC; default cut-at")
    a.add_argument("--out",required=True,type=Path)
    a.add_argument("--validation-days",type=int,default=45)
    a.add_argument("--min-new-days",type=int,default=60)
    a.add_argument("--min-trades",type=int,default=15)
    args=a.parse_args(argv)
    out=args.out.resolve();repo=args.repo.resolve();data=args.data.resolve()
    if out==repo or repo in out.parents:raise ValueError("--out must be outside repository; never replace live model")
    out.mkdir(parents=True,exist_ok=True)
    report=out/"neuro_report.json";candidate=out/"vp_neuro_model.json"
    candidate.unlink(missing_ok=True)
    rep={"model":"neuro","ok":False,"candidate_only":True,"checks":{},"why":"run incomplete"}
    safe_json(report,rep)
    def refuse(msg):
        rep["ok"]=False;rep["why"]=msg;candidate.unlink(missing_ok=True);safe_json(report,rep);print("REFUSE:",msg,flush=True);return 3
    try:
        import numpy as np
        import lightgbm as lgb
        feat=read_mod(repo/"tools/neuro_model/nx_feat.py","nx_feat")
        exp=read_mod(repo/"tools/neuro_model/lgbpure.py","nx_export")
        tv=read_mod(repo/"tools/winrate/treevec.py","nx_treevec")
        bot=pure_bot(repo/"vp_poc_screener.py")
        m0=json.loads((repo/"vp_neuro_model.json").read_text())
        if (m0["ver"]!=5 or m0["kind"]!="neuro_v3" or m0["feats"]!=feat.NAMES or m0["feats"]!=bot["NX_NAMES"] or m0["rule"]!=RULE or m0["side_cap"]!=12 or m0.get("q")!=.995 or m0.get("max_adx")!=30 or m0.get("btc_1h")!=1 or any([len(x) for x in m0["models"][str(s)]]!=[400]*3 for s in SIDE)):
            return refuse("deployed recipe/schema differs from Neuro v5; manual review required")
        rep["source_model_sha256"]=hashlib.sha256((repo/"vp_neuro_model.json").read_bytes()).hexdigest()
        rep["dependencies"]={"numpy":np.__version__,"lightgbm":lgb.__version__}
        end0=int(m0["trained_to"])
        # Original dataset ended 30 Sep 2026 23UTC, features through 22UTC.
        oldraw=int((m0.get("retrained") or {}).get("data_through",end0+HOUR))
        cut=ts(args.cut_at)
        train_raw=ts(args.train_to) if args.train_to else cut
        if train_raw>cut:return refuse("train-to exceeds data cut")
        cut-=cut%HOUR;train_raw-=train_raw%HOUR
        if train_raw-oldraw<args.min_new_days*DAY:return refuse("not enough new data")
        # Prospective evaluation of a proxy model if candidate is trained to all available data.
        proxy_raw=train_raw if cut-train_raw>=args.validation_days*DAY else train_raw-args.validation_days*DAY
        if proxy_raw-oldraw<14*DAY:return refuse("prospective validation leaves less than 14 days of new training history")
        eval_start=proxy_raw+HOUR
        eval_end=cut+HOUR
        rep["dates"]={"old_trained_to":dstr(end0),"old_data_through":dstr(oldraw),"training_data_through":dstr(train_raw),
                      "proxy_data_through":dstr(proxy_raw),"validation_from":dstr(eval_start),"validation_to":dstr(eval_end)}
        code=(repo/"tools/zones_model/dl.py").read_text()
        names=sorted(x+"USDT" for x in re.search(r'COINS = """(.*?)"""',code,re.S).group(1).split())
        if len(names)!=127:return refuse("research universe changed")
        meta={};missing=[];stale_funding=[];raw_counts={}
        for sym in names:
            p=pfile(data/"1h",sym)
            if not p.exists():missing.append(sym);continue
            cs=load_raw(p,cut)
            if len(cs)<24*60:missing.append(sym);continue
            f=load_fund(pfile(data/"funding",sym),cut)
            if cs[-1]["time"]>=cut-2*DAY and (not f or f[-1][0]<cut-2*DAY):stale_funding.append(sym)
            meta[sym]=(p,cs[-1]["time"])
            times=[c["time"] for c in cs]
            raw_counts[sym]={raw:bisect.bisect_right(times,raw) for raw in (oldraw,proxy_raw,train_raw)}
        if "BTCUSDT" not in meta or "ETHUSDT" not in meta:return refuse("BTC/ETH history missing")
        live=[s for s,(_,last) in meta.items() if last>=cut-DAY]
        rep["checks"]["data"]={"coins":len(meta),"active":len(live),"missing":missing,"stale_funding":stale_funding,
                               "btc_end":dstr(meta["BTCUSDT"][1]),"eth_end":dstr(meta["ETHUSDT"][1])}
        if len(meta)<115 or len(live)<90 or any(meta[s][1]<cut-HOUR for s in ("BTCUSDT","ETHUSDT")) or stale_funding:
            return refuse("incomplete Binance 1h/funding coverage")
        refs={sym:load_raw(meta[sym][0],cut) for sym in ("BTCUSDT","ETHUSDT")}
        eval_bars={};Xs=[];Ys=[];Ts=[];Sids=[];Idx=[];VX=[];VI=[];feature_err=0.;feature_rows=0
        # Build exact two-hour training sample; holdout is every hourly signal.
        for sid,(sym,(path,last)) in enumerate(sorted(meta.items())):
            cs=load_raw(path,cut);fund=load_fund(pfile(data/"funding",sym),cut)
            high=bot["_oc_agg"](cs,4);d1=bot["_oc_agg"](cs,24);w1=bot["emw_bars"](d1,"1w")
            rows=feat.nx_series(cs,high,d1,w1,refs["BTCUSDT"],refs["ETHUSDT"],fund)
            tt=np.array([c["time"] for c in cs],dtype=np.int64)
            at=feat._wilder(feat._tr([c["high"] for c in cs],[c["low"] for c in cs],[c["close"] for c in cs]),14)
            idx=[i for i in range(300,len(cs)-1,2) if rows[i] is not None and np.float32(rows[i][feat.NAMES.index("atr_pct")])>=.1]
            if not idx:continue
            xx=np.asarray([rows[i] for i in idx],np.float32)
            yy=np.asarray([[raw_label(cs,at[i],i,s) for s in SIDE] for i in idx],np.float32)
            yy[np.abs(yy)>20]=np.nan
            Xs.append(xx);Ys.append(yy);Ts.append(tt[idx]);Sids.append(np.full(len(idx),sid,np.int16));Idx.append(np.asarray(idx,np.int32))
            vi=[i for i in range(300,len(cs)-1) if eval_start<=tt[i]+HOUR<eval_end and tt[i]+16*HOUR<=eval_end and rows[i] is not None and rows[i][feat.NAMES.index("atr_pct")]>=.1]
            if vi:
                VX.append(np.asarray([rows[i] for i in vi],np.float32))
                offset=vi[0]
                eval_bars[sym]=cs[offset:]
                VI.extend((sym,i-offset,at[i]) for i in vi)
            # Pure bot/lab feature parity sampled at chronological tail (no trading module import).
            if sid%20==0 and vi:
                start=max(300,vi[-1]-24)
                br=bot["nx_series"](cs,high,d1,w1,refs["BTCUSDT"],refs["ETHUSDT"],fund,start=start)
                for i in (vi[-1],max(start,vi[-1]-11)):
                    x,y=rows[i],br[i-start]
                    if x is None or y is None:raise ValueError("feature row missing in parity check")
                    diff=np.max(np.abs(np.asarray(x)-np.asarray(y))/(np.abs(np.asarray(x))+1))
                    if not np.isfinite(diff):raise ValueError("nonfinite feature parity")
                    feature_err=max(feature_err,float(diff));feature_rows+=1
            print("features",sym,len(idx),len(vi),flush=True)
        X=np.concatenate(Xs);Y=np.concatenate(Ys);T=np.concatenate(Ts)
        S=np.concatenate(Sids);I=np.concatenate(Idx);del Xs,Ys,Ts,Sids,Idx
        # Need sid mapping when some coin has no rows; derive from sorted bars (same sid).
        ordered=sorted(meta)
        if len(X)<100000 or not VX or feature_rows<8 or feature_err>.01:return refuse("training/holdout data or feature parity insufficient")
        rep["checks"]["feature_parity"]={"rows":feature_rows,"max_relative_error":feature_err,"feature_count":len(feat.NAMES)}
        VX=np.concatenate(VX)
        boundaries={}
        for raw in (oldraw,proxy_raw,train_raw):
            nraw={sid:raw_counts[sym][raw] for sid,sym in enumerate(ordered)}
            lastidx=np.asarray([nraw[sid] for sid in range(len(ordered))])[S]
            rowmask=(I<lastidx-1)
            if not rowmask.any():return refuse("empty training cutoff")
            end=int(T[rowmask].max())
            boundaries[raw]=(end,rowmask,I+HIST_GRID_H<lastidx)
        if boundaries[oldraw][0]!=end0:return refuse("old training cutoff does not reproduce old sampled timestamp")
        def fit(raw,need_eval,emit=True):
            end,rows,label_known=boundaries[raw]
            train=(T<end-2*DAY)&rows&label_known
            cal=(T>=end-365*DAY)&rows
            models={};thr={};preds={};counts={}
            for si,s in enumerate(SIDE):
                ok=train&np.isfinite(Y[:,si]);xtrain=X[ok];ytrain=Y[ok,si].clip(-1.5,4.)
                if ok.sum()<100000 or not cal.any():raise ValueError("insufficient mature train/calibration samples")
                pc=np.zeros(cal.sum());pe=np.zeros(len(need_eval));trees=[]
                for seed in SEEDS:
                    m=lgb.LGBMRegressor(**PARAMS,random_state=seed).fit(xtrain,ytrain)
                    pc+=m.predict(X[cal])/3;pe+=m.predict(need_eval)/3
                    if emit:trees.append(exp.export(m.booster_,feat.NAMES)["trees"])
                    del m
                del xtrain,ytrain
                if not np.isfinite(pc).all() or not np.isfinite(pe).all():raise ValueError("nonfinite prediction")
                models[str(s)]=trees;thr[str(s)]=round(float(np.quantile(pc,m0["q"])),6)
                preds[s]=pe;counts[str(s)]=int(ok.sum())
            return models,thr,preds,counts
        rng=np.random.default_rng(1)
        oldrows=np.where(boundaries[oldraw][1])[0]
        sample=rng.choice(oldrows,min(60000,len(oldrows)),replace=False)
        # stratify calibration sample to get enough top .5% predictions for overlap.
        calrows=np.where(boundaries[oldraw][1] & (T>=end0-365*DAY))[0]
        scals=rng.choice(calrows,min(60000,len(calrows)),replace=False)
        test0=X[np.concatenate([sample,scals])]
        _,th0,p0,n0=fit(oldraw,test0,emit=False)
        checks={}
        for s in SIDE:
            ref=tv.model_score(m0["models"][str(s)],test0)
            got=p0[s];corr=float(np.corrcoef(ref,got)[0,1])
            refsel=ref[len(sample):]>=m0["thr"][str(s)];newsel=got[len(sample):]>=th0[str(s)]
            union=int((refsel|newsel).sum());overlap=float((refsel&newsel).sum()/union) if union else 0.
            delta=abs(th0[str(s)]-m0["thr"][str(s)])/max(abs(m0["thr"][str(s)]),1e-9)
            checks[str(s)]={"corr":corr if math.isfinite(corr) else None,"top_overlap_jaccard":overlap,"threshold_relative_delta":delta,"threshold_old":m0["thr"][str(s)],"threshold_rebuilt":th0[str(s)],"rows":n0[str(s)]}
            if not (math.isfinite(corr) and corr>=.99 and overlap>=.80 and delta<=.15 and union>=100):
                rep["checks"]["reproduce"]=checks
                return refuse("old Neuro weights/thresholds not reproduced")
        rep["checks"]["reproduce"]=checks;safe_json(report,rep)
        proxy_models,proxy_thr,p1,_=fit(proxy_raw,VX)
        scores0={s:tv.model_score(m0["models"][str(s)],VX) for s in SIDE}
        def run_eval(scores,thresholds):
            ev=[];missing_events=0;scored=0
            ia=feat.NAMES.index("adx");ib=feat.NAMES.index("b_r1")
            for s in SIDE:
                vals=scores[s]
                good=(vals>=thresholds[str(s)])&(VX[:,ia]<30)&(s*VX[:,ib]>-1)
                for j in np.where(good)[0]:
                    scored+=1
                    sym,i,atr=VI[j];z=eval_trade(eval_bars[sym],i,s,atr,eval_end,extra_cost=.001)
                    if z is not None:
                        t=eval_bars[sym][i]["time"]+HOUR
                        ev.append((t,-float(vals[j]),sym,s,*z))
                    else:missing_events+=1
            trades,nsig=replay(ev,12)
            return dict(metrics(trades,nsig),missing_events=missing_events,scored=scored)
        oldmet=run_eval(scores0,m0["thr"]);newmet=run_eval(p1,proxy_thr)
        reasons=evaluate_gate(oldmet,newmet,args.min_trades)
        for name,stat in (("incumbent",oldmet),("challenger",newmet)):
            if stat["missing_events"]>max(1,.01*stat["scored"]):reasons.append(name+" missing too many forward signal windows")
        rep["checks"]["prospective"]={"exact_candidate":proxy_raw==train_raw,"old":oldmet,"challenger":newmet,
                                      "extra_roundtrip_cost":.001,"qualification":reasons}
        if reasons:return refuse("; ".join(reasons))
        if proxy_raw==train_raw:
            trees,thr=proxy_models,proxy_thr
            chk_X=VX[:256];native_score={q:p1[q][:len(chk_X)] for q in SIDE}
        else:
            chk_X=test0[:256]
            trees,thr,native_score,_=fit(train_raw,chk_X)
        export_diff=max(float(np.max(np.abs(tv.model_score(trees[str(q)],chk_X)-native_score[q]))) for q in SIDE)
        rep["checks"]["native_export_parity"]={"rows":len(chk_X),"max_score_error":export_diff}
        if not math.isfinite(export_diff) or export_diff>.005:return refuse("compact tree export differs from native LightGBM scores")
        for s in SIDE:
            x=thr[str(s)]/m0["thr"][str(s)]
            if not (.5<=x<=2.):return refuse("final threshold moves outside x0.5..2")
        m=copy.deepcopy(m0);m["models"]=trees;m["thr"]=thr;m["trained_to"]=boundaries[train_raw][0]
        m["retrained"]={"by":"candidate-only yearly Neuro runner","data_through":train_raw,
                        "source_sha256":rep["source_model_sha256"],"training_label":"1 ATR/3R/48h (nx_lab3, 120h maturity)",
                        "validation":"prospective proxy (not final candidate OOS)" if proxy_raw!=train_raw else "prospective exact candidate"}
        # Existing historical research card must not be silently reassigned to new weights.
        # Preserve historical published statistics explicitly marked as old.
        m["research"]=dict(m0["research"],historical_weights=True,historical_trained_to=end0,
                           prospective_validation=rep["checks"]["prospective"])
        # Export/runtime score parity: compact tree model vs vector evaluator / pure bot.
        z=VX[:min(64,len(VX))]
        err=0.
        for s in SIDE:
            vec=tv.model_score(m["models"][str(s)],z)
            pure=np.asarray([bot["nx_score"](m,list(x))[s] for x in z])
            err=max(err,float(np.max(np.abs(vec-pure))))
        rep["checks"]["runtime_score_parity"]={"rows":len(z),"max_error":err}
        if not math.isfinite(err) or err>1e-5:return refuse("exported compact trees differ from bot")
        safe_json(candidate,m)
        rep["ok"]=True;rep["why"]="candidate passed isolated checks; portfolio replay and user approval still required"
        rep["trained_to"]=m["trained_to"];rep["candidate_sha256"]=hashlib.sha256(candidate.read_bytes()).hexdigest();safe_json(report,rep)
        print("CANDIDATE ONLY:",candidate,flush=True);return 0
    except Exception as e:
        return refuse(f"{type(e).__name__}: {e}")

if __name__=="__main__":sys.exit(main())
