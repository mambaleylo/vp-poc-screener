#!/usr/bin/env python3
"""Offline fixtures: no network or pushes; local temp Git source only."""
import datetime as dt
import hashlib,json,os,subprocess,tempfile
from pathlib import Path
from publish_extra_retrain import *

CUT="2027-01-01"
END=epoch(CUT)
OLD=END-100*DAY
RID="987654321-2"
SECRET="PRIVATE_ACCOUNT_TOKEN_AND_BALANCE_DO_NOT_COPY"

def denied(fn):
    try:fn()
    except (GateError,SkipPublish,ValueError):return
    raise AssertionError("expected rejection")

def test_authorize():
    now=dt.datetime(2027,1,5,14,tzinfo=UTC)
    assert canonical_cut("schedule",{"schedule":"30 12 5 1 *"},"refs/heads/main",now)==CUT
    assert canonical_cut("workflow_dispatch",{"inputs":{"publish":True,"module":"all","cut_at":CUT}},"refs/heads/main",now)==CUT
    assert canonical_cut("workflow_dispatch",{"inputs":{"publish":"true","module":"all","cut_at":""}},"refs/heads/main",now)==CUT
    for event,inputs,ref,t in (
        ("workflow_dispatch",{"inputs":{"publish":False,"module":"all"}}, "refs/heads/main",now),
        ("workflow_dispatch",{"inputs":{"publish":True,"module":"neuro"}}, "refs/heads/main",now),
        ("workflow_dispatch",{"inputs":{"publish":True,"module":"all","cut_at":"2026-12-31"}}, "refs/heads/main",now),
        ("workflow_dispatch",{"inputs":{"publish":1,"module":"all","cut_at":CUT}}, "refs/heads/main",now),
        ("schedule",{"schedule":"30 12 5 1 *"},"refs/heads/feature",now),
        ("schedule",{"schedule":"30 12 5 1 *"},"refs/heads/main",dt.datetime(2027,7,5,tzinfo=UTC))):
        denied(lambda:canonical_cut(event,inputs,ref,t))

def src_models(repo):
    repo.mkdir()
    subprocess.run(["git","init","-q",str(repo)],check=True)
    for module,fn in MODELS.items():
        ms=[[.1,[0,.5,1,.3,-.2]]]
        model={"ver":4,"feats":["feature"],"rule":{"x":7},"models":ms if module=="zones" else {"1":ms,"-1":ms},
               "thr":.5 if module=="zones" else {"1":.5,"-1":.6},"trained_to":OLD,"research":{"public":1},"q":.995}
        (repo/fn).write_bytes(json_bytes(model))
    subprocess.run(["git","-C",str(repo),"add","."],check=True)
    subprocess.run(["git","-C",str(repo),"-c","user.name=Mock","-c","user.email=mock@example.invalid","commit","-qm","fixture"],check=True)
    return git(repo,"rev-parse","HEAD").decode().strip()

def data_manifest(module):
    needs={"zones":"candles","neuro":"funding","cascade":"funding","rbx":"metrics"}
    coins={"BTCUSDT":{"candles":{"last":END-3600,"tail_missing_hours":0,"internal_missing_hours":0}},
           "ETHUSDT":{"candles":{"last":END-3600,"tail_missing_hours":0,"internal_missing_hours":0}}}
    coins.update({str(i):{} for i in range(125)})
    return {"cut_at":CUT,"needs":needs[module],"errors":[],"coins":coins, "private":SECRET}

def zone_report(nt):
    return {"module":"zones","status":"candidate_only","cut_at":CUT,"trained_to":nt,
        "reproduction":{"corr":.995,"overlap":.9,"relative_drift":.05},
        "holdout":{"start":OLD+20*DAY,"end":END,"old":{"n":32,"avg_r":.1,"sum_r":3.2,"drawdown_r":4},
                   "proxy":{"n":33,"avg_r":.2,"sum_r":6.6,"drawdown_r":3}},
        "export_max_abs_error":.0001,"why":SECRET,"private":SECRET}

def neuro_report(nt,old,raw):
    a={"n":20,"signals":25,"long":10,"short":10,"avg_R":.1,"sum_R":2,"dd_R":4,"stress_sum_R":1.5,"wr":.5,"missing_events":0,"scored":30}
    b=dict(a,avg_R=.2,sum_R=4,dd_R=3,stress_sum_R=3)
    return {"model":"neuro","ok":True,"candidate_only":True,"source_model_sha256":digest(old),"candidate_sha256":digest(raw),"trained_to":nt,
        "dates":{"validation_from":dstr(OLD+30*DAY),"validation_to":dstr(END),"training_data_through":dstr(END-3600)},
        "checks":{"feature_parity":{"rows":16,"feature_count":89,"max_relative_error":0},
            "reproduce":{s:{"corr":.999,"top_overlap_jaccard":.9,"threshold_relative_delta":.07,"rows":100001} for s in ("1","-1")},
            "prospective":{"qualification":[],"extra_roundtrip_cost":.001,"old":a,"challenger":b,"exact_candidate":False},
            "native_export_parity":{"max_score_error":.0001},"runtime_score_parity":{"max_error":0}},
        "private":SECRET}

def dstr(x):return dt.datetime.fromtimestamp(x,UTC).isoformat()

def cas_report(nt):
    a={"n":25,"avg":.1,"total":2.5,"dd":3,"streak":4,"wr":.5}
    b=dict(a,avg=.3,total=7.5,dd=2.5,streak=3)
    return {"model":"cas","ok":True,"candidate_only":True,"trained_to":nt,"old_trained_to":OLD,"cut_at":END,
        "checks":{"C_data_parity":{"features":100,"settles":100,"feature_failures":[],"settle_failures":[]},
            "A_reproduce":{s:{"corr":.999,"top_selection_recall":.9,"threshold_old":.5,"threshold_rebuilt":.51} for s in ("1","-1")},
            "D_oos":{"from":OLD+40*DAY,"to":nt,"shadow_train_end":OLD+29*DAY,"sets":{q:{"old":a,"shadow_new":b,"rejected":[]} for q in ("0.995","0.98")}},
            "C_export_parity":{s:{"max_score_error":.00005,"threshold_ratio":1.1} for s in ("1","-1")}}, "private":SECRET}

def rbx_report():
    return {"module":"rbx","ok":True,"decision":"REPORT_ONLY_FIXED_RULES","cutoff":dstr(END),"old_archive_count":200,
            "checks":{"blocking":[],"archive_tested":100,"archive_match_rate":.995,"fresh_closed_count":30},
            "replay":{"fresh_stats_by_close":{"1d":{"2026":{"n":12,"sum_R":4,"avg_R":.333,"dd_R":3,"win_pct":70}},
                                              SECRET:{"2026":{"n":999}}}},"private":SECRET}

def setup_artifacts(repo,arts,sha,rid=RID,seal_all=True):
    arts.mkdir()
    for m in MODULES:
        d=arts/f"secondary-{m}-attempt-{rid.split('-')[1]}";d.mkdir()
        (d/"data-manifest.json").write_bytes(json_bytes(data_manifest(m)))
        if m in MODELS:
            oldb=(repo/MODELS[m]).read_bytes();old=json.loads(oldb)
            # Malicious metadata should disappear; numerical trading weights survive.
            c=dict(old,trained_to=END-2*3600,research={"private":SECRET},retrained={"private":SECRET,"data_through":END-3600})
            if m=="zones":c["models"]=[[.2,[0,.7,1,.2,-.1]]]
            else:c["models"]={"1":[[.2,[0,.7,1,.2,-.1]]],"-1":[[.2,[0,.7,1,.2,-.1]]]}
            raw=json_bytes(c);(d/RAW_MODELS[m]).write_bytes(raw)
            if m=="zones":r=zone_report(c["trained_to"])
            elif m=="neuro":r=neuro_report(c["trained_to"],oldb,raw)
            else:r=cas_report(c["trained_to"])
        else:r=rbx_report()
        (d/REPORTS[m]).write_bytes(json_bytes(r))
        (d/"private-log.txt").write_text(SECRET)
        if seal_all:seal(d,m,CUT,rid,sha)

def bymod(m):return {x["module"]:x for x in m["items"]}

test_authorize()
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);repo=p/"source";sha=src_models(repo);arts=p/"artifacts";out=p/"out"
    setup_artifacts(repo,arts,sha)
    # An unrelated concurrently published feed is not owned by this builder.
    other=out/"annual-main";other.mkdir(parents=True);(other/"latest.json").write_text("other publisher feed")
    man=build(repo,arts,out,CUT,RID,sha,now=END+5*DAY)
    assert man.keys()=={"schema","run_id","created_at","kind","items"}
    assert man["run_id"]==RID and man["created_at"]==END+5*DAY
    m=bymod(man);assert [m[x]["status"] for x in MODULES]==["candidate","candidate","candidate","audit"]
    for module,fn in MODELS.items():
        item=m[module];q=out/item["candidate_path"]
        assert q==out/"extra-yearly"/"runs"/RID/fn
        b=q.read_bytes();assert digest(b)==item["candidate_sha256"]
        assert item["base_blob_sha"]==gitblob((repo/fn).read_bytes())
        assert b"PRIVATE" not in b
        o=json.loads((repo/fn).read_bytes());n=json.loads(b)
        assert {k:v for k,v in o.items() if k not in MUTABLE}=={k:v for k,v in n.items() if k not in MUTABLE}
        assert n["research"]["public"]==1 and n["research"]["historical_weights"] is True
        if module=="neuro":assert n["retrained"]["data_through"]==END-3600
    for f in out.rglob("*"):
        if f.is_file():assert SECRET not in f.read_text()
    assert not (out/"main").exists()
    assert (other/"latest.json").read_text()=="other publisher feed"
    assert m["zones"]["comparison"]["new"]["sum_R"]==6.6
    assert m["neuro"]["comparison"]["new"]["avg_R"]==.2
    assert m["cascade"]["comparison"]["new"]["sum_R"]==7.5
    assert m["rbx"]["candidate_path"] is None and m["rbx"]["base_blob_sha"] is None
    denied(lambda:build(repo,arts,out,CUT,RID,sha))
    denied(lambda:build(repo,arts,out,CUT,"987654321-1",sha))
    # Rejected, corrupt/missing seal and schema changes must only produce reports.
    arts2=p/"artifacts2";rid="987654322-1";setup_artifacts(repo,arts2,sha,rid)
    z=arts2/"secondary-zones-attempt-1"
    (z/REPORTS["zones"]).write_bytes(json_bytes({"module":"zones","status":"rejected","reason":SECRET}))
    n=arts2/"secondary-neuro-attempt-1";(n/MARKER).unlink()
    c=arts2/"secondary-cascade-attempt-1";candidate=json.loads((c/RAW_MODELS["cascade"]).read_text())
    candidate["rule"]={"x":9};(c/RAW_MODELS["cascade"]).write_bytes(json_bytes(candidate))
    # Attestation has been corrupted; publication must still fail on immutable rule.
    (c/MARKER).unlink();seal(c,"cascade",CUT,rid,sha)
    m=bymod(build(repo,arts2,out,CUT,rid,sha))
    assert [m[x]["status"] for x in MODULES]==["rejected","blocked","blocked","audit"]
    assert all(m[x]["candidate_path"] is None and m[x]["candidate_sha256"] is None for x in MODULES)
    assert not any((out/"extra-yearly"/"runs"/rid/f).exists() for f in MODELS.values())
    assert json.loads((out/"extra-yearly/latest.json").read_text())["run_id"]==rid
    assert (other/"latest.json").read_text()=="other publisher feed"
    # A different attempt cannot adopt old artifacts. Missing matrix jobs report blocked.
    m=bymod(build(repo,arts2,out,CUT,"987654322-2",sha))
    assert all(m[x]["status"]=="blocked" for x in MODULES)
    # Source checkout must match the training commit.
    denied(lambda:build(repo,arts2,out,CUT,"987654323-1","1"*40))
print("PASS: canonical/opt-in/rehearsal, source blob verification, sanitized candidate+metrics, report-only rejection, missing/tampered final gate, attempt isolation, monotonic latest")
