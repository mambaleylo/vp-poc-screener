#!/usr/bin/env python3
"""Publish only sanitized public research results and verified model candidates.
No network, git push, exchange access, Telegram, or deployed model edits.
The Actions job separately commits to refs/heads/retrain-reports only.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, math, os, re, stat, subprocess, sys, tempfile, time
from pathlib import Path

MODULES=("zones","neuro","cascade","rbx")
MODELS={"zones":"vp_zones_model.json","neuro":"vp_neuro_model.json","cascade":"vp_cas_model.json"}
RAW_MODELS={**MODELS,"zones":"vp_zones_model.candidate.json"}
REPORTS={"zones":"zones-report.json","neuro":"neuro_report.json","cascade":"cas_report.json","rbx":"rbx_report.json"}
MARKER="publication-gate.json"
DAY=86400
UTC=dt.timezone.utc
RUN_RE=re.compile(r"[1-9][0-9]{0,19}-[1-9][0-9]{0,9}\Z")
SHA_RE=re.compile(r"[0-9a-f]{40}\Z")
MAX_REPORT=16*1024*1024
MAX_MODEL=8*1024*1024
MUTABLE={"models","thr","trained_to","research","retrained"}

class GateError(ValueError):pass
class SkipPublish(ValueError):pass

def require(cond,msg):
    if not cond:raise GateError(msg)

def strict_load(b):
    def pairs(xs):
        d={}
        for k,v in xs:
            if k in d:raise GateError("duplicate JSON key")
            d[k]=v
        return d
    return json.loads(b,object_pairs_hook=pairs,parse_constant=lambda s:(_ for _ in ()).throw(GateError("nonfinite JSON constant")))

def read_regular(root,name,limit):
    p=root/name
    if p.is_symlink() or not p.is_file():raise GateError("missing or nonregular artifact")
    require(p.stat().st_size<=limit,"artifact exceeds size bound")
    return p.read_bytes()

def object_file(root,name,limit=MAX_REPORT):
    b=read_regular(root,name,limit);o=strict_load(b)
    require(isinstance(o,dict),"expected JSON object")
    return o,b

def digest(b):return hashlib.sha256(b).hexdigest()
def gitblob(b):return hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
def json_bytes(o):return (json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def epoch(s):
    require(isinstance(s,str),"expected ISO date/time")
    q=dt.datetime.fromisoformat(s.replace("Z","+00:00"))
    if q.tzinfo is None:q=q.replace(tzinfo=UTC)
    return int(q.timestamp())

def canonical_cut(event_name,event,ref,now=None):
    """Return authorized full-year exclusive UTC cutoff, or deny."""
    now=now or dt.datetime.now(UTC)
    require(ref=="refs/heads/main","only the main workflow may publish reports")
    c=f"{now.year:04d}-01-01"
    if event_name=="schedule":
        require(event.get("schedule")=="30 12 5 1 *","unexpected annual schedule")
        # Prevent a stale scheduled rerun in a later month being treated as a current run.
        require(now.month==1 and 5<=now.day<=15,"scheduled publication outside January annual window")
    elif event_name=="workflow_dispatch":
        inp=event.get("inputs") or {}
        require(inp.get("publish") is True or inp.get("publish")=="true","manual publish was not explicitly requested")
        require(inp.get("module","all")=="all","partial/rehearsal runs are artifact-only")
        require(inp.get("cut_at","") in ("",c),"manual cutoff is not the current canonical January 1")
    else:raise GateError("unsupported trigger")
    return c

def context():
    rid=os.environ.get("GITHUB_RUN_ID","")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","")
    sha=os.environ.get("GITHUB_SHA","")
    require(RUN_RE.fullmatch(rid) is not None,"invalid GitHub run identity")
    require(SHA_RE.fullmatch(sha) is not None,"invalid source commit")
    return rid,sha

def git(repo,*args):
    p=subprocess.run(["git","-C",str(repo),*args],capture_output=True,check=True)
    return p.stdout

def deployed(repo,module,source):
    if module not in MODELS:return (None,None,None)
    f=MODELS[module]
    blob=git(repo,"rev-parse",f"{source}:{f}").decode().strip()
    b=git(repo,"cat-file","blob",blob)
    require(SHA_RE.fullmatch(blob) is not None and gitblob(b)==blob,"deployed git blob integrity")
    require(len(b)<=MAX_MODEL,"deployed model size")
    j=strict_load(b)
    require(isinstance(j,dict),"deployed model object")
    return j,b,blob

def numeric(x):
    return type(x) in (int,float) and math.isfinite(x) and abs(x)<=1e15

def num(o,k):
    require(isinstance(o,dict) and numeric(o.get(k)),"missing/invalid numeric gate")
    return o[k]

def count(o,k):
    x=num(o,k);require(type(x) is int and x>=0,"invalid count");return x

def norm_metrics(o):
    if not isinstance(o,dict):return {}
    aliases={
        "n":("n",),"sum_R":("sum_R","sum_r","total"),"avg_R":("avg_R","avg_r","avg"),
        "dd_R":("dd_R","drawdown_r","dd"),"win_pct":("win_pct","wr"),
        "signals":("signals",),"long":("long",),"short":("short",),
        "stress_sum_R":("stress_sum_R",),"max_losing_run":("max_losing_run","streak"),
        "missing_events":("missing_events",),"scored":("scored",)
    }
    d={}
    for new,keys in aliases.items():
        for k in keys:
            if numeric(o.get(k)):
                x=o[k]
                if new=="win_pct" and k=="wr":x=x*100
                if new in ("n","signals","long","short","max_losing_run","missing_events","scored"):
                    if type(x) is not int or x<0:break
                elif new=="dd_R" and x<0:break
                elif new=="win_pct" and not 0<=x<=100:break
                d[new]=x;break
    return d

def comp(module,r):
    """Public, allowlisted numbers only; never pass error strings, rows or keys through."""
    d={"scope":"standalone_public_history","qualification":"proxy_oos_not_final","portfolio_gate":False,"old":{},"new":{}}
    try:
        if module=="zones":
            h=r["holdout"];d.update(old=norm_metrics(h["old"]),new=norm_metrics(h["proxy"]))
            for k,z in (("holdout_start","start"),("holdout_end","end")):
                if type(h.get(z)) is int and h[z]>=0:d[k]=h[z]
        elif module=="neuro":
            h=r["checks"]["prospective"];d.update(old=norm_metrics(h["old"]),new=norm_metrics(h["challenger"]))
            if h.get("exact_candidate") is True:d["qualification"]="exact_candidate_oos"
            for k,z in (("holdout_start","validation_from"),("holdout_end","validation_to")):
                d[k]=epoch(r["dates"][z])
            if numeric(h.get("extra_roundtrip_cost")):d["extra_roundtrip_cost"]=h["extra_roundtrip_cost"]
        elif module=="cascade":
            h=r["checks"]["D_oos"];p=h["sets"]["0.995"]
            d.update(old=norm_metrics(p["old"]),new=norm_metrics(p["shadow_new"]))
            for k,z in (("holdout_start","from"),("holdout_end","to")):
                if type(h.get(z)) is int and h[z]>=0:d[k]=h[z]
            p=h["sets"]["0.98"]
            d["wider_check"]={"old":norm_metrics(p["old"]),"new":norm_metrics(p["shadow_new"])}
        elif module=="rbx":
            d["scope"]="fixed_rule_public_audit";d["qualification"]="fixed_rule_audit"
            if type(r.get("old_archive_count")) is int and r["old_archive_count"]>=0:d["old"]={"archive_count":r["old_archive_count"]}
            h=r.get("checks") or {};n={}
            for k in ("archive_tested","archive_match_rate","fresh_closed_count"):
                if numeric(h.get(k)):n[k]=h[k]
            d["new"]=n
            by={}
            for c in ("1d","12h"):
                group=(r.get("replay") or {}).get("fresh_stats_by_close",{}).get(c,{})
                if isinstance(group,dict):
                    by[c]={str(y):norm_metrics(group[str(y)]) for y in range(2020,2101) if str(y) in group}
            d["fresh_by_chart_year"]=by
    except (KeyError,TypeError,ValueError,AttributeError):pass
    return d

def data_ok(d,cut,module):
    needs={"zones":"candles","neuro":"funding","cascade":"funding","rbx":"metrics"}
    require(d.get("cut_at")==cut and d.get("needs")==needs[module] and d.get("errors")==[],"data gate failed/missing")
    coins=d.get("coins")
    require(isinstance(coins,dict) and len(coins)==127,"incomplete public data manifest")
    for s in ("BTCUSDT","ETHUSDT"):
        x=coins.get(s,{}).get("candles",{})
        require(x.get("tail_missing_hours")==0 and x.get("internal_missing_hours")==0,"reference data gate")
        require(type(x.get("last")) is int and x["last"]==epoch(cut)-3600,"reference cutoff")

def raw_pass(module,r):
    if module=="zones":return r.get("module")=="zones" and r.get("status")=="candidate_only"
    if module=="neuro":return r.get("model")=="neuro" and r.get("ok") is True and r.get("candidate_only") is True
    if module=="cascade":return r.get("model")=="cas" and r.get("ok") is True and r.get("candidate_only") is True
    if module=="rbx":return r.get("module")=="rbx" and r.get("ok") is True and r.get("decision")=="REPORT_ONLY_FIXED_RULES"
    return False

def independent_gate(module,r,cut):
    """Repeat the standalone numeric gates before publication. Absence = fail closed."""
    require(raw_pass(module,r),"runner did not pass")
    end=epoch(cut)
    if module=="zones":
        require(r.get("cut_at")==cut,"zones report cutoff mismatch")
        p=r["reproduction"]
        require(num(p,"corr")>=.99 and num(p,"overlap")>=.8 and 0<=num(p,"relative_drift")<=.1,"zones reproduce")
        h=r["holdout"];o,n=h["old"],h["proxy"]
        a,b=count(o,"n"),count(n,"n")
        require(a>=30 and b>=30 and .5*a<=b<=2*a and num(n,"avg_r")>0 and num(n,"sum_r")>num(o,"sum_r") and num(n,"drawdown_r")<=num(o,"drawdown_r")+1e-9,"zones holdout")
        require(0<=num(r,"export_max_abs_error")<=.001,"zones export")
        require(type(h["start"]) is int and type(h["end"]) is int and 0<h["start"]<h["end"]<=end,"zones window")
    elif module=="neuro":
        d=r["checks"]
        p=d["feature_parity"]
        require(count(p,"rows")>=8 and count(p,"feature_count")==89 and 0<=num(p,"max_relative_error")<=.01,"neuro feature parity")
        for side in ("1","-1"):
            p=d["reproduce"][side]
            require(num(p,"corr")>=.99 and num(p,"top_overlap_jaccard")>=.8 and 0<=num(p,"threshold_relative_delta")<=.15 and count(p,"rows")>=100000,"neuro reproduce")
        h=d["prospective"];o,n=h["old"],h["challenger"]
        a,b=count(o,"signals"),count(n,"signals")
        require(h.get("qualification")==[] and min(count(o,"n"),count(n,"n"))>=15 and min(count(o,"long"),count(o,"short"),count(n,"long"),count(n,"short"))>=3,"neuro prospective sample")
        require(a>0 and .5*a<=b<=2*a,"neuro frequency")
        require(num(n,"sum_R")>=max(0.,num(o,"sum_R")) and num(n,"avg_R")>=max(0.,num(o,"avg_R")) and num(n,"dd_R")<=max(1.,num(o,"dd_R")*1.10) and num(n,"stress_sum_R")>=max(0.,num(o,"stress_sum_R")),"neuro holdout")
        for stat_ in (o,n):require(count(stat_,"missing_events")<=max(1,.01*count(stat_,"scored")),"neuro missing windows")
        require(num(h,"extra_roundtrip_cost")==.001,"neuro stress assumption")
        require(0<=num(d["native_export_parity"],"max_score_error")<=.005 and 0<=num(d["runtime_score_parity"],"max_error")<=1e-5,"neuro export")
        require(epoch(r["dates"]["validation_from"])<epoch(r["dates"]["validation_to"])<=end and epoch(r["dates"]["training_data_through"])==end-3600,"neuro window/cutoff")
    elif module=="cascade":
        require(r.get("cut_at")==end,"cascade report cutoff")
        d=r["checks"];p=d["C_data_parity"]
        require(count(p,"features")>=100 and count(p,"settles")>=100 and p.get("feature_failures")==[] and p.get("settle_failures")==[],"cascade runtime parity")
        for side in ("1","-1"):
            p=d["A_reproduce"][side];old=num(p,"threshold_old")
            require(num(p,"corr")>=.99 and abs(old-num(p,"threshold_rebuilt"))<=.10*abs(old) and num(p,"top_selection_recall")>=.8,"cascade reproduction")
            p=d["C_export_parity"][side]
            require(0<=num(p,"max_score_error")<=2e-4 and .5<=num(p,"threshold_ratio")<=2.,"cascade export")
        h=d["D_oos"]
        require(type(h["from"]) is int and type(h["to"]) is int and 0<h["shadow_train_end"]<h["from"]<h["to"]<=end and h["from"]-h["shadow_train_end"]>=10*DAY,"cascade embargo/window")
        for q,floor in (("0.995",10),("0.98",20)):
            p=h["sets"][q];o,n=p["old"],p["shadow_new"]
            require(p.get("rejected")==[] and min(count(o,"n"),count(n,"n"))>=floor,"cascade sample")
            require(num(n,"avg")>0 and num(n,"avg")>=num(o,"avg") and num(n,"total")>=num(o,"total") and num(n,"dd")<=max(num(o,"dd")*1.2,num(o,"dd")+2) and count(n,"streak")<=count(o,"streak")+2 and count(n,"n")<=3*count(o,"n")+3,"cascade holdout")
    else:
        require(epoch(r["cutoff"])==end,"rbx cutoff")
        d=r["checks"]
        require(d.get("blocking")==[] and num(d,"archive_match_rate")>=.99 and count(d,"archive_tested")>=50 and count(d,"fresh_closed_count")>0,"rbx audit gate")

def file_names(module):
    a=[REPORTS[module],"data-manifest.json"]
    if module in RAW_MODELS:a.append(RAW_MODELS[module])
    return a

def seal(root,module,cut,rid,sha):
    """Called only after successful runner exit from read-only matrix job."""
    r,_=object_file(root,REPORTS[module])
    require(raw_pass(module,r),"runner has no success report")
    d,_=object_file(root,"data-manifest.json");data_ok(d,cut,module)
    independent_gate(module,r,cut)
    files={f:digest(read_regular(root,f,MAX_MODEL if f in RAW_MODELS.values() else MAX_REPORT)) for f in file_names(module)}
    m={"schema":1,"run_id":rid,"source_commit":sha,"module":module,"cut_at":cut,"files":files}
    require(not (root/MARKER).exists() and not (root/MARKER).is_symlink(),"unexpected existing final gate seal")
    (root/MARKER).write_bytes(json_bytes(m))
    return m

def verify_seal(root,module,cut,rid,sha):
    m,_=object_file(root,MARKER,65536)
    require({k:m.get(k) for k in ("schema","run_id","source_commit","module","cut_at")}=={"schema":1,"run_id":rid,"source_commit":sha,"module":module,"cut_at":cut},"missing or mismatched final gate seal")
    want={f:digest(read_regular(root,f,MAX_MODEL if f in RAW_MODELS.values() else MAX_REPORT)) for f in file_names(module)}
    require(m.get("files")==want,"final gate artifact hash mismatch")

def validate_tree(x,n,depth=0):
    require(depth<=64,"model tree depth")
    if numeric(x):return
    require(isinstance(x,list) and len(x)==5,"invalid tree node")
    i,t,m,a,b=x
    require(type(i) is int and 0<=i<n and numeric(t) and type(m) is int and m in (0,1),"invalid split")
    validate_tree(a,n,depth+1);validate_tree(b,n,depth+1)

def ensembles(m):
    x=m["models"]
    if isinstance(x,list):return {"all":x}
    require(isinstance(x,dict) and set(x)=={"1","-1"},"invalid model sides")
    return x

def verify_and_sanitize(module,old,old_bytes,cand,raw,r,comparison,cut):
    require(old and isinstance(old,dict),"missing base model")
    require(json_bytes({k:v for k,v in old.items() if k not in MUTABLE})==json_bytes({k:v for k,v in cand.items() if k not in MUTABLE}),"immutable model fields changed")
    require("models" in cand and "thr" in cand and "trained_to" in cand,"missing model fields")
    ot,nt=old.get("trained_to"),cand.get("trained_to");end=epoch(cut)
    require(type(ot) is int and type(nt) is int and 0<ot<nt<=end and nt>=end-45*DAY and r.get("trained_to")==nt,"candidate timestamp mismatch/stale")
    require(comparison.get("holdout_start",0)>ot,"holdout not after deployed training")
    if module=="neuro":
        require(r.get("source_model_sha256")==digest(old_bytes) and r.get("candidate_sha256")==digest(raw),"neuro source/candidate hash mismatch")
    if module=="cascade":require(r.get("old_trained_to")==ot,"cascade incumbent timestamp mismatch")
    oo,nn=ensembles(old),ensembles(cand)
    require(set(oo)==set(nn),"candidate model sides changed")
    for side,oldms in oo.items():
        newms=nn[side]
        require(isinstance(newms,list) and len(newms)==len(oldms),"ensemble count mismatch")
        for om,nm in zip(oldms,newms):
            require(isinstance(nm,list) and len(nm)==len(om),"tree count mismatch")
            for t in nm:validate_tree(t,len(old["feats"]))
    oth,nth=old["thr"],cand["thr"]
    if isinstance(oth,dict):
        require(isinstance(nth,dict) and set(oth)==set(nth),"threshold keys changed")
        for k,v in nth.items():require(numeric(v) and numeric(oth[k]) and oth[k]>0 and .5<=v/oth[k]<=2.,"threshold ratio")
    else:require(numeric(nth) and numeric(oth) and oth>0 and .5<=nth/oth<=2.,"threshold ratio")
    # Keep same public historical card and all immutable base keys. Only known
    # new numeric weights, thresholds, timestamps and synthesized public metadata
    # are copied. Never forward arbitrary strings or unknown candidate fields.
    m=dict(old)
    m.update(models=cand["models"],thr=nth,trained_to=nt)
    meta={"by":"candidate-only annual extra runner","source_sha256":digest(old_bytes),
          "validation":comparison["qualification"]}
    rt=cand.get("retrained") or {}
    if module=="neuro":
        through=rt.get("data_through")
        require(type(through) is int and through==end-3600 and nt<=through,"neuro training data cutoff")
        meta["data_through"]=through
        meta["training_label"]="1 ATR/3R/48h (120h maturity)"
    m["retrained"]=meta
    rcard=old.get("research",{})
    require(isinstance(rcard,dict),"base research card")
    m["research"]=dict(rcard,historical_weights=True,historical_trained_to=int(rcard.get("historical_trained_to",ot)),
                       prospective_validation=comparison)
    return json_bytes(m),ot,nt

def protect_dir(path):
    """Existing report branch may not redirect any write through a symlink."""
    if path.is_symlink():raise GateError("symlink in report branch")
    if path.exists():require(path.is_dir(),"report path is not a directory")
    else:path.mkdir()

def write_atomic(p,b):
    require(not p.is_symlink(),"symlink on report file")
    fd,name=tempfile.mkstemp(prefix=".publish-",dir=p.parent)
    try:
        with os.fdopen(fd,"wb") as f:f.write(b)
        os.replace(name,p)
    finally:
        if os.path.exists(name):os.unlink(name)

def run_key(s):
    require(isinstance(s,str) and RUN_RE.fullmatch(s) is not None,"invalid previous run id")
    return tuple(map(int,s.split("-")))

def build(source_repo,artifact_root,out,cut,rid,sha,now=None):
    require(RUN_RE.fullmatch(rid) is not None and SHA_RE.fullmatch(sha) is not None,"invalid run/source id")
    require(git(source_repo,"rev-parse","HEAD").decode().strip()==sha,"source checkout is not exact training commit")
    out.mkdir(parents=True,exist_ok=True)
    base=out/"extra-yearly";protect_dir(base)
    runs=base/"runs";protect_dir(runs)
    latest=base/"latest.json"
    if latest.exists() or latest.is_symlink():
        previous,_=object_file(base,"latest.json",MAX_REPORT)
        require(previous.get("schema")==1 and previous.get("kind")=="extra-yearly","existing latest manifest invalid")
        if run_key(previous["run_id"])>=run_key(rid):raise SkipPublish("newer/equal report already published")
    folder=runs/rid
    require(not folder.exists() and not folder.is_symlink(),"run directory already exists")
    protect_dir(folder)
    rel=f"extra-yearly/runs/{rid}"
    items=[]
    for module in MODULES:
        root=artifact_root/f"secondary-{module}-attempt-{rid.split('-')[1]}"
        o={"module":module,"status":"blocked","base_blob_sha":None,"candidate_sha256":None,"candidate_path":None,
           "old_trained_to":None,"new_trained_to":None,"comparison":comp(module,{}),"reason":"Артефакт отсутствует или неполон; кандидата нет."}
        try:
            old,oldbytes,blob=deployed(source_repo,module,sha);o["base_blob_sha"]=blob
            if old:
                require(type(old.get("trained_to")) is int and old["trained_to"]>0,"invalid base training timestamp")
                o["old_trained_to"]=old["trained_to"]
            require(not root.is_symlink() and root.is_dir(),"artifact directory unavailable")
            r,_=object_file(root,REPORTS[module])
            o["comparison"]=comp(module,r)
            d,_=object_file(root,"data-manifest.json");data_ok(d,cut,module)
            if not raw_pass(module,r):
                o["status"]="blocked" if module=="rbx" else "rejected"
                o["reason"]="Самостоятельная проверка не пройдена; текущая модель и правила не изменены."
            else:
                # No positive result or weights without a successful final step
                # from this exact run attempt/source/cut, plus independent gates.
                verify_seal(root,module,cut,rid,sha)
                try:independent_gate(module,r,cut)
                except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
                    o["status"]="rejected";o["reason"]="Независимая проверка публикации не пройдена или неполна."
                else:
                    if module=="rbx":
                        o["status"]="audit";o["reason"]="Аудит действующих правил на публичной истории пройден; модели и правила не менялись."
                    else:
                        c,cb=object_file(root,RAW_MODELS[module],MAX_MODEL)
                        b,ot,nt=verify_and_sanitize(module,old,oldbytes,c,cb,r,o["comparison"],cut)
                        require(len(b)<=MAX_MODEL,"sanitized model exceeds size limit")
                        p=folder/MODELS[module]
                        write_atomic(p,b)
                        o.update(status="candidate",base_blob_sha=blob,candidate_sha256=digest(b),candidate_path=f"{rel}/{MODELS[module]}",
                                 old_trained_to=ot,new_trained_to=nt,
                                 reason="Отдельные проверки на публичной истории пройдены. Проверка в связке не подтверждена; требуется личное одобрение владельца.")
        except (KeyError,TypeError,ValueError,AttributeError,OverflowError,OSError,subprocess.SubprocessError,RecursionError):
            # Fixed public reasons are intentional: raw errors can contain
            # workspace paths, credentials, input strings or account data.
            if module in MODELS:
                (folder/MODELS[module]).unlink(missing_ok=True)
            o.update(status="blocked",candidate_sha256=None,candidate_path=None,new_trained_to=None,
                     reason="Не подтверждены артефакт, данные, итоговая проверка или формат модели; кандидата нет.")
        items.append(o)
        write_atomic(folder/f"{module}-report.json",json_bytes({"schema":1,"kind":"extra-yearly","run_id":rid,"cut_at":cut,"item":o}))
    stamp=int(time.time() if now is None else now)
    manifest={"schema":1,"run_id":rid,"created_at":stamp,"kind":"extra-yearly","items":items}
    write_atomic(folder/"manifest.json",json_bytes(manifest))
    write_atomic(latest,json_bytes(manifest))
    return manifest

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sp=p.add_subparsers(dest="cmd",required=True)
    sp.add_parser("authorize")
    z=sp.add_parser("seal");z.add_argument("--artifact",type=Path,required=True);z.add_argument("--module",choices=MODULES,required=True);z.add_argument("--cut-at",required=True)
    z=sp.add_parser("build");z.add_argument("--source",type=Path,required=True);z.add_argument("--artifacts",type=Path,required=True);z.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        rid,sha=context()
        if a.cmd=="seal":
            seal(a.artifact,a.module,a.cut_at,rid,sha);return 0
        event=strict_load(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        cut=canonical_cut(os.environ.get("GITHUB_EVENT_NAME",""),event,os.environ.get("GITHUB_REF",""))
        if a.cmd=="authorize":print(cut);return 0
        build(a.source,a.artifacts,a.out,cut,rid,sha);return 0
    except SkipPublish:
        print("No publication: newer/equal canonical report exists",file=sys.stderr);return 5
    except (GateError,KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError):
        # Do not emit arbitrary artifact data.
        print("Publication denied: canonical authorization or local integrity check failed",file=sys.stderr);return 3

if __name__=="__main__":sys.exit(main())
