#!/usr/bin/env python3
"""Build compact, PUBLIC-research-only reports. Never imports bot or copies logs/models.
CLI: snapshot yearly previous metadata; build prv or yearly manifest after application attempt.
"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import time

KINDS = ("pr-monthly", "yearly-fallback")
MODULES = ("prv", "dlm", "smc", "htf", "cfl", "ema")
YEARLY = ("dlm", "smc", "htf", "cfl", "ema")
FILES = {k: f"vp_{k}_model.json" for k in MODULES}
FILES["dlm2h"] = FILES["dlm"]
STREAMS = ("wick4h", "wick4h_o2", "close2h")
STATUSES = ("accepted", "rejected", "blocked", "audit")
# No arbitrary strings or keys from reports. The source reports may contain
# local filenames, exception messages, etc.; they are deliberately excluded.
CHECK_KEYS = frozenset(("A","B","C","D","corr","corr_old_new","top1_lift","finite",
 "thr_deployed","thr_rebuilt","thr_new","thr_ratio","top03_shared","events","q_level","thr_q99",
 "cut","old_cut","last_event","end","old_end","need","thr","lift","o","n",
 "wick4h","wick4h_o2","close2h","failed_count"))
METRICS_UNAVAILABLE = "Сопоставимых новых и старых результатов PnL на независимом периоде в отчёте нет."


def get_json(path):
    try:
        v = json.loads(Path(path).read_text(encoding="utf-8"))
        return v if isinstance(v,dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    t = p.with_name(p.name + ".tmp")
    t.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))+"\n", encoding="utf-8")
    t.replace(p)


def num(x):
    if type(x) not in (int, float):
        return None
    try:
        return x if math.isfinite(x) and abs(x)<=10**15 else None
    except (OverflowError, TypeError):
        return None


def date(x):
    n = num(x)
    return int(n) if n is not None and 0 < n < 4102444800 else None


def bool_(x):
    return str(x).lower() == "true"


def numbers(x, keys=CHECK_KEYS, depth=0):
    # Small known nested schemas only; no free-form text or arrays of logs.
    if depth>4: return None
    if isinstance(x,bool): return x
    if type(x) in (int,float): return num(x)
    if isinstance(x,list):
        if len(x)<=8 and all(type(y) in (int,float) or isinstance(y,bool) for y in x):
            return [numbers(y,keys,depth+1) for y in x]
        return None
    if isinstance(x,dict):
        out={}
        for k,v in x.items():
            if k in keys:
                n=numbers(v,keys,depth+1)
                if n is not None: out[k]=n
        return out or None
    return None


def meta(path, module):
    m=get_json(path)
    if not m: return {"trained_to":None,"thresholds":{}}
    tt=date(m.get("trained_to"))
    out={"trained_to":tt,"thresholds":{}}
    if module=="dlm":
        st={}
        for v in m.get("streams") or []:
            if not isinstance(v,dict) or v.get("name") not in STREAMS: continue
            name=v["name"]
            # In the deployed format 2h's date is the top-level date.
            st[name]={"trained_to":date(v.get("trained_to")) or (tt if name=="close2h" else None),
                      "threshold":num(v.get("thr"))}
        known=[v["trained_to"] for v in st.values() if v["trained_to"]]
        out["trained_to"]=min(known+[tt] if tt else known) if known else tt
        out["streams"]=st
    else:
        for k in ("thr","thr_o","thr_n","thr_coins"):
            v=m.get(k)
            n=num(v)
            if n is not None:
                out["thresholds"][k]=n
            elif isinstance(v,dict):
                # P/R only: thresholds +/-1. Never copy coin labels or user keys.
                x={key:num(v.get(key)) for key in ("1","-1") if num(v.get(key)) is not None}
                if x: out["thresholds"][k]=x
    return out


def public_meta(m):
    """Snapshot sidecar must contain only this numeric public metadata."""
    if not isinstance(m,dict): return {}
    out={"trained_to":date(m.get("trained_to")),
         "thresholds":numbers(m.get("thresholds"),frozenset(("thr","thr_o","thr_n","thr_coins","1","-1"))) or {}}
    st={}
    for name in STREAMS:
        v=(m.get("streams") or {}).get(name) if isinstance(m.get("streams"),dict) else None
        if isinstance(v,dict): st[name]={"trained_to":date(v.get("trained_to")),"threshold":num(v.get("threshold"))}
    if st: out["streams"]=st
    return out


def snapshot(repo, output):
    write_json(output,{k:meta(Path(repo)/FILES[k],k) for k in MODULES})


def item(module,status,old,new,cmp,reason):
    return {"module":module,"status":status,"old_trained_to":date(old),"new_trained_to":date(new),
            "comparison":cmp,"reason":reason}


def manifest(kind, items, run_id=None):
    run_id=run_id or (os.environ.get("GITHUB_RUN_ID","")+"."+os.environ.get("GITHUB_RUN_ATTEMPT","1"))
    if not re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,8})?",run_id):
        raise ValueError("invalid public GitHub run ID")
    return {"schema":1,"run_id":run_id,"created_at":int(time.time()),"kind":kind,"items":items}


def build_prv(out, requested, main_confirmed, rc, snapshot_path=None):
    p=Path(out)
    cm=get_json(p/"prv_month_cmp.json"); oldrp=get_json(p/"prv_repro.json")
    cmp={"kind":"signal_count_sanity","pnl_available":False,"performance_note":METRICS_UNAVAILABLE,
         "sample_note":"Сигналы на новом месяце: для старой модели это новые данные, для новой — часть обучающей истории. Не независимое сравнение прибыли."}
    by={}
    for side, name in (("1","long"),("-1","short")):
        z=(cm.get("cmp") or {}).get(side,{})
        if not isinstance(z,dict): z={}
        d={k:num(z.get(k)) for k in ("events","old","new","both","new_month_avg","train","thr_old","thr_new")}
        d={k:v for k,v in d.items() if v is not None}
        r=oldrp.get(side,{})
        if not isinstance(r,dict): r={}
        rp={k:num(r.get(k)) for k in ("corr","both","rebuilt","bot")}
        rp={k:v for k,v in rp.items() if v is not None}
        if all(k in rp for k in ("both","rebuilt","bot")):
            rp["overlap"]=rp["both"]/max(1,rp["rebuilt"],rp["bot"])
        if rp: d["reproduction"]=rp
        if d: by[name]=d
    cmp["metrics_available"]=bool(by)
    if by:
        cmp["by_side"]=by
        if all(name in by and all(k in by[name] for k in ("old","new")) for name in ("long","short")):
            cmp["signals"]={k:sum(by[name][k] for name in ("long","short")) for k in ("old","new")}
    else:
        cmp["metrics_available"]=False
    cmp["decision_rc"]=int(rc) if str(rc) in ("0","1","2","3") else None
    if not requested:
        status="audit"
        reason=("Проверка без применения: критерии выполнены." if rc=="0" else
                "Проверка без применения: критерии не выполнены." if rc=="2" else
                "Проверка без применения не завершена.")
    elif rc=="0" and main_confirmed:
        status="accepted"; reason="Автоматическое решение принято; публикация в main подтверждена."
    elif rc=="2":
        status="rejected"; reason="Автоматическая проверка не прошла; модель не выбрана."
    else:
        status="blocked"; reason="Нет подтверждения завершённого автоматического решения и публикации."
    old_snap=get_json(snapshot_path) if snapshot_path else {}
    old_meta=old_snap.get("prv",{}) if isinstance(old_snap.get("prv"),dict) else {}
    return item("prv",status,cm.get("old_trained_to") or old_meta.get("trained_to"),
                cm.get("trained_to") or meta(p/FILES["prv"],"prv")["trained_to"],cmp,reason)


def find_report(arts,key):
    # Artifact download layout is exactly <arts>/<job>/<key>_report.json.
    found=list(Path(arts).glob(f"*/{key}_report.json"))
    if len(found)!=1: return None,{}
    return found[0],get_json(found[0])


def decision_component(arts,key,selected):
    rp,r=find_report(arts,key)
    file=rp.parent/FILES[key] if rp is not None else None
    has_file=file is not None and file.is_file()
    old_checks=r.get("checks",{})
    checks=numbers(old_checks) or {}
    if isinstance(old_checks,dict) and isinstance(old_checks.get("C"),dict):
        failures=old_checks["C"].get("failed")
        if isinstance(failures,list): checks.setdefault("C",{})["failed_count"]=len(failures)
    if key in selected and r.get("ok") is True and has_file:
        state="selected"
    elif r.get("ok") is False:
        state="rejected"
    else:
        state="blocked"
    comp={"decision":state,"checks":checks,"report_available":bool(r),"candidate_available":bool(has_file)}
    m=meta(file,"dlm" if key=="dlm2h" else key) if has_file else {"trained_to":None}
    if not m.get("trained_to"): m["trained_to"]=date(r.get("trained_to"))
    return state,comp,m


def build_yearly(repo,arts,snap_path,selected_path,requested,main_confirmed):
    snap=get_json(snap_path)
    ss=get_json(selected_path).get("selected")
    # Only actual selections recorded in yearly_finish are authoritative.
    selected=set(k for k in ss if k in (*YEARLY,"dlm2h")) if isinstance(ss,list) else set()
    out=[]
    for module in YEARLY:
        ks=("dlm","dlm2h") if module=="dlm" else (module,)
        components={}; states=[]; candidates=[]
        for key in ks:
            st,comp,m=decision_component(arts,key,selected)
            components[key]=comp
            states.append(st); candidates.append(m)
        old=public_meta(snap.get(module,{}))
        # The finish loop copies accepted candidates in order (2h after 4h).
        # Candidate metadata is taken from the actual resulting checkout if
        # a selection occurred, not inferred merely from an artifact.
        m_after=meta(Path(repo)/FILES[module],module) if "selected" in states and main_confirmed else {}
        m_new=m_after or next((x for x in reversed(candidates) if x.get("trained_to")),{})
        cmp={"kind":"recipe_quality_checks","pnl_available":False,"performance_note":METRICS_UNAVAILABLE,
             "components":components,
             "thresholds":{"old":old.get("thresholds",{}),"new":m_new.get("thresholds",{})}}
        if module=="dlm":
            cmp["streams"]={"old":old.get("streams",{}),"new":m_new.get("streams",{})}
        if not requested:
            status="audit"
            reason=("Ручная проверка, изменения не применялись. Результат отбора: "
                    + ("кандидат выбран." if "selected" in states else "кандидат не выбран; отчёт неполный или критерии не прошли."))
        elif "selected" in states and main_confirmed:
            status="accepted"
            reason=("Автоматическое применение подтверждено." if all(s=="selected" for s in states) else
                    "Автоматическое применение подтверждено лишь для части потоков; остальные оставлены без изменений.")
        elif "selected" in states:
            status="blocked"; reason="Кандидат выбран, но публикация в main не подтверждена."
        elif all(s=="rejected" for s in states):
            status="rejected"; reason="Автоматическая проверка не прошла; модель не выбрана."
        elif "rejected" in states and module!="dlm":
            status="rejected"; reason="Автоматическая проверка не прошла; модель не выбрана."
        else:
            status="blocked"; reason="Нет полного отчёта или подтверждённого отбора; изменение не подтверждено."
        out.append(item(module,status,old.get("trained_to"),m_new.get("trained_to"),cmp,reason))
    return out


def cli():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    s=sub.add_parser("snapshot")
    s.add_argument("--repo",required=True);s.add_argument("--output",required=True)
    q=sub.add_parser("prv")
    q.add_argument("--out",required=True);q.add_argument("--decision-rc",default="");q.add_argument("--snapshot")
    y=sub.add_parser("yearly")
    y.add_argument("--repo",required=True);y.add_argument("--arts",required=True)
    y.add_argument("--snapshot",required=True);y.add_argument("--selected",required=True)
    for w in (q,y):
        w.add_argument("--requested",default="false");w.add_argument("--main-confirmed",default="false")
        w.add_argument("--output",required=True);w.add_argument("--run-id")
    a=p.parse_args()
    if a.cmd=="snapshot": return snapshot(a.repo,a.output)
    requested=bool_(a.requested); confirmed=bool_(a.main_confirmed)
    if a.cmd=="prv":
        out=manifest("pr-monthly",[build_prv(a.out,requested,confirmed,a.decision_rc,a.snapshot)],a.run_id)
    else:
        out=manifest("yearly-fallback",build_yearly(a.repo,a.arts,a.snapshot,a.selected,requested,confirmed),a.run_id)
    write_json(a.output,out)


if __name__=="__main__":
    cli()
