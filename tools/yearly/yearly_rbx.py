#!/usr/bin/env python3
"""Read-only annual audit of RBX (1d/12h), not RBS 4h. Never trains/changes rules.
Uses actual pure signal/settlement functions from the deployed source via AST (no bot import).
Reports old trade-list reproduction, fresh-data completeness, no-lookahead v667 replay,
and unresolved positions at the cutoff. No API calls, no promotion, no repository edits.

Example:
 python tools/yearly/yearly_rbx.py --repo . --labstore /home/user/vp-lab-store \
   --cut-at 2026-12-31 --out /tmp/rbx-2027
Optional documented inactive symbols: --inactive-file PATH (canonical symbol and reason per line).
"""
import argparse
import ast
import bisect
import csv
import datetime as dt
import gzip
import json
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
import sys

HOUR = 3600
UTC = dt.timezone.utc
FUNCS = {"_nx_tr", "_nx_wilder", "_oc_agg", "rbx_ema", "rbx_state", "rbx_walk"}
CONSTS = {
    "RBX_RULE_VER", "RBX_HALF", "RBX_PART_R", "RBX_PART_F", "RBX_MIN_BRK", "RBX_FAIL_K",
    "RBX_LS_MAX", "RBX_LIM_ATR", "RBX_LIM_WAIT", "RBX_CHARTS", "RBX_STOP_ATR", "RBX_DC",
    "RBX_HALF_R", "RBX_TIGHT_R", "RBX_TIGHT_DC", "RBX_RISK_DEFAULT", "RBX_FEE", "RBX_FUND",
}
KR = {"fail": "FAILED", "stop": "LOSS", "be": "BREAKEVEN", "trend": "TREND_END", "time": "TIME_EXIT"}
RK = {v: k for k, v in KR.items()}

def iso(t):
    return dt.datetime.fromtimestamp(t, UTC).isoformat() if t is not None else None

def cut_epoch(day):
    # CLI date is inclusive UTC. All bars and metric hours must close before this boundary.
    return int((dt.datetime.fromisoformat(day).replace(tzinfo=UTC) + dt.timedelta(days=1)).timestamp())

def deployed(repo):
    source = (repo / "vp_poc_screener.py").read_text()
    tree = ast.parse(source)
    ns = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = {t.id for target in node.targets for t in ast.walk(target) if isinstance(t, ast.Name)}
            if names and names <= CONSTS:
                # Reject arbitrary calls in config; only literal values are accepted.
                ast.literal_eval(node.value)
                exec(compile(ast.Module(body=[node], type_ignores=[]), "rbx constants", "exec"), ns)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in FUNCS]
    if {n.name for n in nodes} != FUNCS or CONSTS - ns.keys():
        raise ValueError("RBX source functions/constants changed; audit recipe must be reviewed")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "rbx pure functions", "exec"), ns)
    if ns["RBX_RULE_VER"] != 667:
        raise ValueError("RBX rule not v667; refuse to guess the new recipe")
    m = re.search(r'RESEARCH_COINS_127\s*=\s*tuple\("""(.*?)"""\.split\(\)\)', source, re.S)
    if not m:
        raise ValueError("cannot read canonical research coins")
    coins = sorted(set(m.group(1).split()))
    if len(coins) != 127:
        raise ValueError("unexpected research universe size")
    return ns, coins

def locate(root, symbol):
    b = symbol.removesuffix("_USDT")
    for sym, scale in ((b + "USDT", 1), ("1000" + b + "USDT", 1000)):
        for ext in (".csv.gz", ".csv"):
            p = root / "data" / "1h" / (sym + ext)
            if p.is_file():
                return p, sym, scale
    return None, None, None

def read_candles(path, scale, cut):
    rows, bad, future = [], 0, 0
    fp = gzip.open(path, "rt") if path.suffix == ".gz" else path.open()
    with fp:
        for row in csv.reader(fp):
            if not row or not row[0].strip().isdigit():
                continue
            try:
                t = int(row[0])
                if t > 10**12:
                    t //= 1000
                if t + HOUR > cut:
                    future += 1
                    continue
                o, h, l, c = (float(x) / scale for x in row[1:5])
                v = float(row[5]) if len(row) > 5 else 0.0
                if t % HOUR or not all(math.isfinite(x) and x > 0 for x in (o,h,l,c)) or not l <= min(o,c) <= max(o,c) <= h or not math.isfinite(v) or v < 0:
                    raise ValueError("invalid candle")
                rows.append({"time":t, "open":o, "high":h, "low":l, "close":c, "volume":v})
            except (ValueError, IndexError):
                bad += 1
    # No silently repaired holes or reorderings in a live contract.
    gaps = sum(b["time"] - a["time"] != HOUR for a,b in zip(rows, rows[1:]))
    return rows, bad, gaps, future

def read_metrics(path, cut):
    out = {}
    bad = 0
    if not path.is_file():
        return out, 0
    with path.open() as fp:
        for row in csv.reader(fp):
            if not row or not row[0].isdigit():
                continue
            try:
                t = int(row[0])
                if t + HOUR > cut:
                    continue
                v = float(row[5])
                if t % HOUR or t in out:
                    bad += 1
                    continue
                if v > 0 and math.isfinite(v):
                    out[t] = math.log(v)
            except (ValueError, IndexError):
                bad += 1
    return out, bad

def crowd(metrics, signal_close):
    # Hour t is known at t+1h. No historical '+ timeframe' lookahead.
    t = signal_close - HOUR
    return metrics[t] - metrics[t - 24*HOUR] if t in metrics and t-24*HOUR in metrics else None

def make_trade(ns, b, times, i, symbol, chart, side, info, cut):
    cfg = ns["RBX_CHARTS"][chart]
    sec, t = cfg["hrs"] * HOUR, b[i]["time"] + cfg["hrs"] * HOUR
    risk = ns["RBX_STOP_ATR"] * info["atr"]
    wait, lim = ns["RBX_LIM_WAIT"], ns["RBX_LIM_ATR"]
    # Research entry level uses the next chart bar's open; fill not assumed at scan price.
    idx = i+1
    base = {"s":symbol,"d":side,"c":chart,"t":t,"brk":info["brk"],"rg":info["rg"]}
    if idx >= len(b) or times[idx] != t:
        return dict(base, status="PENDING", end=cut+1)
    lv = b[idx]["open"] - side * lim * info["atr"]
    f = next((j for j in range(idx,min(idx+wait,len(b))) if (b[j]["low"] <= lv if side>0 else b[j]["high"] >= lv)),None)
    if f is None:
        if len(b)-idx < wait:
            return dict(base, status="PENDING", end=cut+1, lv=lv)
        return dict(base, status="NO_FILL", end=t+wait*sec, lv=lv)
    e = min(b[f]["open"], lv) if side>0 else max(b[f]["open"],lv)
    tr = {"side":side,"risk":risk,"entry":e,"sl":e-side*risk,"hold":cfg["hold"],"hrs":cfg["hrs"],
          "part":True,"part_r":ns["RBX_PART_R"],"part_f":ns["RBX_PART_F"],"fail_k":ns["RBX_FAIL_K"],
          "lvl":info["hh"] if side>0 else info["ll"]}
    base.update({"e":e,"sl":tr["sl"],"lv":lv,"f":b[f]["time"],"pt":e+side*risk,"hh":info["hh"],"ll":info["ll"],"n":cfg["n"],"fk":ns["RBX_FAIL_K"]})
    res = ns["rbx_walk"](b, f, tr)
    if res is None:
        return dict(base,status="OPEN",end=cut+1)
    kind, ex, j, value = res
    x = b[f+j]["time"]+sec
    return dict(base,status="CLOSED",end=x,x=x,xp=ex,r=round(value,3),k=RK[kind])

def signals(ns, b, symbol, chart, metrics, cut, start):
    cfg = ns["RBX_CHARTS"][chart]; N=cfg["n"]; sec=cfg["hrs"]*HOUR
    capwin = 1000 if chart=="1d" else 8000//12
    times = [c["time"] for c in b]
    events, no_metrics, rejected = [],0,0
    for i in range(229,len(b)):
        t=times[i]+sec
        if t<start:
            continue
        prev=b[i-N:i]; old=b[i-N-1:i-1]
        h=max(c["high"] for c in prev); l=min(c["low"] for c in prev)
        ph=max(c["high"] for c in old); pl=min(c["low"] for c in old)
        # Exact cheap crossing predicate before calling deployed indicator code.
        if not ((b[i]["close"]>h and b[i-1]["close"]<=ph) or (b[i]["close"]<l and b[i-1]["close"]>=pl)):
            continue
        segment=b[max(0,i-capwin+1):i+1]
        s, info = ns["rbx_state"](segment,cfg)
        if not s or info["brk"]<ns["RBX_MIN_BRK"] or ns["RBX_STOP_ATR"]*info["atr"]<=info["close"]*0.003:
            continue
        ls=crowd(metrics,t)
        if ls is None:
            no_metrics+=1
        elif s*ls>ns["RBX_LS_MAX"]:
            rejected+=1
            continue
        events.append(make_trade(ns,b,times,i,symbol,chart,s,info,cut))
    return events,no_metrics,rejected

def verify_archive(ns, b, archived, chart, cut):
    cfg=ns["RBX_CHARTS"][chart]; sec=cfg["hrs"]*HOUR; times=[c["time"] for c in b]; result=Counter()
    for x in archived:
        if x.get("x",cut+1)>cut:
            result["after_cut"]+=1
            continue
        # Old export forced TIME on a truncated final series; exclude those from claimed parity
        # and report separately. The full replay never does this.
        if x.get("k")=="time" and x["x"]-x["f"] < cfg["hold"]*sec:
            result["premature_time"]+=1
            continue
        k=bisect.bisect_left(times,int(x["f"]))
        k0=bisect.bisect_left(times,int(x["t"]))
        if k>=len(b) or k0>=len(b) or k<32 or times[k]!=x["f"] or times[k0]!=x["t"]:
            result["not_in_data"]+=1
            continue
        s=int(x["d"]); risk=abs(float(x["e"])-float(x["sl"]))
        if not risk:
            result["mismatch"]+=1
            continue
        lv=b[k0]["open"]-s*ns["RBX_LIM_ATR"]*risk/ns["RBX_STOP_ATR"]
        f=next((j for j in range(k0,min(k0+ns["RBX_LIM_WAIT"],len(b))) if (b[j]["low"]<=lv if s>0 else b[j]["high"]>=lv)),None)
        if f!=k:
            result["fill_mismatch"]+=1
            continue
        e=min(b[k]["open"],lv) if s>0 else max(b[k]["open"],lv)
        # Preserve historical recorded stop distance; verify research's exit against actual bot function.
        t={"side":s,"risk":risk,"entry":e,"sl":e-s*risk,"hold":cfg["hold"],"hrs":cfg["hrs"],
           "part":True,"part_r":ns["RBX_PART_R"],"part_f":ns["RBX_PART_F"],"fail_k":x.get("fk",ns["RBX_FAIL_K"]),
           "lvl":x["hh"] if s>0 else x["ll"]}
        walk=ns["rbx_walk"](b,k,t)
        if walk is None:
            result["unresolved"]+=1
            continue
        kind, ex, j, rr=walk
        good=(kind==KR.get(x["k"]) and times[k+j]+sec==x["x"] and abs(rr-x["r"])<0.015
              and math.isclose(e,x["e"],rel_tol=1e-6,abs_tol=1e-10))
        result["matched" if good else "mismatch"]+=1
    return result

def replay(events, ns):
    # Actual scan: daily first at midnight, then 12h; strongest first within chart.
    # PENDING holds a live slot until fill/expiry; cross-chart duplicate symbol+side blocked.
    busy={}; acts=defaultdict(list); taken=[]
    for e in sorted(events,key=lambda a:(a["t"],0 if a["c"]=="1d" else 1,-a["brk"],a["s"],a["d"])):
        t=e["t"]; key=(e["s"],e["d"]); group=(e["c"],e["d"])
        acts[group]=[x for x in acts[group] if x>t]
        if busy.get(key,0)>t or len(acts[group])>=ns["RBX_CHARTS"][e["c"]]["cap"]:
            continue
        busy[key]=e["end"]; acts[group].append(e["end"]); taken.append(e)
    return taken

def stats(rows):
    out={}
    groups=defaultdict(list)
    for r in rows:
        if r["status"]=="CLOSED":
            groups[(r["c"],str(dt.datetime.fromtimestamp(r["x"],UTC).year))].append(r)
    for (c,y), rr in sorted(groups.items()):
        vals=[x["r"] for x in sorted(rr,key=lambda x:x["x"])]
        cum=peak=dd=0.;cur=streak=0
        for v in vals:
            cum+=v;peak=max(peak,cum);dd=max(dd,peak-cum)
            cur=cur+1 if v<0 else 0;streak=max(streak,cur)
        out.setdefault(c,{})[y]={"n":len(vals),"sum_R":round(cum,3),"avg_R":round(cum/len(vals),3),
                                "win_pct":round(100*sum(v>0 for v in vals)/len(vals),2),"dd_R":round(dd,3),"max_losing_run":streak}
    return out

def inactive(path):
    out={}
    if path:
        for line in Path(path).read_text().splitlines():
            line=line.strip()
            if line and not line.startswith("#"):
                pair=line.split(maxsplit=1)
                if len(pair)!=2:
                    raise ValueError("inactive list requires canonical symbol and verified reason")
                out[pair[0]]=pair[1]
    return out

def audit(args):
    root, lab=Path(args.repo),Path(args.labstore)
    cut=cut_epoch(args.cut_at); start=int(dt.datetime(2021,1,1,tzinfo=UTC).timestamp())
    ns, coins=deployed(root); old=json.loads((root/"vp_bt_trades.json").read_text())["rbx"]
    if not old:
        raise ValueError("deployed RBX archive is empty")
    old_end=max(r["x"] for r in old)
    archives=defaultdict(list)
    for t in old:
        archives[t["s"],t["c"]].append(t)
    ignored=inactive(args.inactive_file)
    if set(ignored)-set(coins):
        raise ValueError("inactive list contains symbols not in deployed universe")
    events=[];data=[];blocking=[];parity=Counter();no_metrics=reject=0
    for symbol in coins:
        p,bn,scale=locate(lab,symbol)
        if not p:
            rec={"symbol":symbol,"problem":"missing candles","inactive_reason":ignored.get(symbol)}
            data.append(rec)
            if symbol not in ignored:
                blocking.append(symbol+": missing candles")
            for chart in ns["RBX_CHARTS"]:
                parity["not_in_data"]+=len(archives[symbol,chart])
            continue
        rows,bad,gaps,future=read_candles(p,scale,cut)
        met,mbad=read_metrics(lab/"data"/"metrics"/(bn+".csv"),cut)
        last=rows[-1]["time"]+HOUR if rows else None
        first=rows[0]["time"] if rows else None
        # Only compare the newly added interval and at most the final 90d in rehearsals.
        lo=max(cut-90*86400,old_end if old_end<cut-7*86400 else cut-30*86400,first or cut)
        hi=min(cut,last or lo); n=max(0,(hi-lo)//HOUR); m=sum(t in met for t in range(lo,hi,HOUR))
        coverage=m/n if n else 0.
        rec={"symbol":symbol,"binance":bn,"first":iso(first),"last_close":iso(last),"rows":len(rows),"invalid":bad,"gaps":gaps,
             "metric_new_coverage":round(coverage,4),"metric_invalid":mbad,"future_rows_ignored":future,"inactive_reason":ignored.get(symbol)}
        data.append(rec)
        if bad or gaps or not rows:
            blocking.append(symbol+": invalid or non-contiguous candles")
            continue
        if last!=cut and symbol not in ignored:
            blocking.append(symbol+": data does not reach cutoff")
        if coverage<0.95 and symbol not in ignored:
            blocking.append(symbol+": less than 95% valid metrics in latest period")
        if mbad and symbol not in ignored:
            blocking.append(symbol+": malformed/duplicate metrics")
        for chart,cfg in ns["RBX_CHARTS"].items():
            b=ns["_oc_agg"](rows,cfg["hrs"])
            parity.update(verify_archive(ns,b,archives[symbol,chart],chart,cut))
            if b:
                ev,nm,rj=signals(ns,b,symbol,chart,met,cut,start)
                events.extend(ev);no_metrics+=nm;reject+=rj
        print(symbol, len(rows), "candles", "cut", iso(last), flush=True)
    tested=sum(parity[k] for k in ("matched","mismatch","fill_mismatch","unresolved"))
    eligible=len([x for x in old if x["x"]<=cut])-parity["premature_time"]
    if tested<max(50,int(eligible*.90)):
        blocking.append("insufficient archive parity coverage")
    if not tested or parity["matched"]/tested<.99:
        blocking.append("archive settlement reproduction below 99%")
    if cut-old_end<30*86400:
        blocking.append("less than 30 new complete calendar days after deployed archive")
    taken=replay(events,ns); statuses=Counter(e["status"] for e in taken)
    closed=[x for x in taken if x["status"]=="CLOSED"]
    fresh=[x for x in closed if x["x"]>old_end]
    if not fresh:
        blocking.append("no newly closed trade at cutoff; cannot assess new period")
    report={"module":"rbx","rule_version":667,"cut_at_inclusive":args.cut_at,"cutoff":iso(cut),"old_archive_count":len(old),
            "old_archive_last_close":iso(old_end),"data_symbols":data,"checks":{"archive_settle_parity":dict(parity),"archive_tested":tested,
            "archive_match_rate":parity["matched"]/tested if tested else None,"fresh_closed_count":len(fresh),"blocking":blocking},
            "replay":{"candidate_signals":len(events),"accepted_statuses":dict(statuses),"crowd_filtered":reject,"crowd_missing_at_signal":no_metrics,
                      "annual_stats":stats(taken),"fresh_stats_by_close":stats(fresh)},
            "ok":not blocking,"decision":"REPORT_ONLY_FIXED_RULES" if not blocking else "BLOCKED_DO_NOT_APPLY",
            "notes":["No training or rule change; not trading advice.","Virtual next-bar-open entry, cap and pending slots modeled; real fill/slippage not reproduced.",
                     "Crowd filter reads last complete hour at signal close, not the old exporter lookahead. Archive parity compares settlement, not selection.",
                     "Unresolved tail retained OPEN/PENDING; no artificial time close. Research universe is hindsight-selected; no OOS rule optimisation here."]}
    return report,taken

def self_test():
    assert cut_epoch("2026-12-31")==int(dt.datetime(2027,1,1,tzinfo=UTC).timestamp())
    assert crowd({-3600:3,-90000:2,0:100},0)==1
    ns={"RBX_CHARTS":{"1d":{"hrs":24,"cap":6,"hold":180,"n":20},"12h":{"hrs":12,"cap":6,"hold":360,"n":30}},
        "RBX_STOP_ATR":2.,"RBX_LIM_WAIT":3,"RBX_LIM_ATR":.2,"RBX_PART_R":1.,"RBX_PART_F":.25,"RBX_FAIL_K":2,
        "rbx_walk":lambda *a:None}
    b=[{"time":0,"open":10.,"high":12.,"low":9.,"close":11.},{"time":86400,"open":10.,"high":11.,"low":9.,"close":10.}]
    ev=make_trade(ns,b,[x["time"] for x in b],0,"TEST_USDT","1d",1,{"atr":1.,"brk":1.,"rg":1.,"hh":10.,"ll":8.},172800)
    assert ev["status"]=="OPEN" and "r" not in ev
    assert len(replay([ev,dict(ev,c="12h",t=ev["t"]+1)],ns))==1
    print("RBX self-test OK")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo",default=".");ap.add_argument("--labstore",default=os.environ.get("LABSTORE","/home/user/vp-lab-store"))
    ap.add_argument("--cut-at");ap.add_argument("--out");ap.add_argument("--inactive-file");ap.add_argument("--self-test",action="store_true")
    args=ap.parse_args()
    if args.self_test:
        self_test();return 0
    if not args.cut_at or not args.out:
        ap.error("--cut-at and --out required")
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    try:
        report,replay_rows=audit(args)
    except Exception as e:
        report={"module":"rbx","ok":False,"decision":"BLOCKED_DO_NOT_APPLY","error":str(e)}
        replay_rows=[]
    (out/"rbx_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    if report["ok"]:
        (out/"rbx_replay.json").write_text(json.dumps(replay_rows,ensure_ascii=False,allow_nan=False))
    print(report["decision"],report.get("checks",{}),report.get("error",""),flush=True)
    return 0 if report["ok"] else 3

if __name__=="__main__":
    sys.exit(main())
