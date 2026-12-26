#!/usr/bin/env python3
"""Publish ONLY a known feed's compact manifest to the technical branch.
CAS-style retry on normal fast-forward Git updates; never force-push, never
push main, never stage the checked-out index or use account credentials.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

BRANCH="refs/heads/retrain-reports"
FEEDS={"pr-monthly":{"prv"},"yearly-fallback":{"dlm","smc","htf","cfl","ema"}}
STATES={"accepted","rejected","blocked","audit"}
MAX_SIZE=64*1024


def validate(raw):
    if len(raw)>MAX_SIZE: raise ValueError("manifest too large")
    r=json.loads(raw)
    kind=r.get("kind")
    if r.get("schema")!=1 or kind not in FEEDS or not re.fullmatch(r"[0-9]{1,24}(?:\.[0-9]{1,8})?",r.get("run_id","")):
        raise ValueError("invalid public manifest")
    items=r.get("items")
    if not isinstance(items,list) or not items or len(items)>len(FEEDS[kind]):
        raise ValueError("invalid manifest items")
    seen=set()
    for x in items:
        if (not isinstance(x,dict) or x.get("module") not in FEEDS[kind] or x["module"] in seen
                or x.get("status") not in STATES or not isinstance(x.get("comparison"),dict) or not isinstance(x.get("reason"),str)):
            raise ValueError("invalid manifest item")
        seen.add(x["module"])
    if not isinstance(r.get("created_at"),int): raise ValueError("invalid timestamp")
    return r


def run(repo,args,*,env=None,check=True):
    p=subprocess.run(["git","-C",str(repo),*args],capture_output=True,text=True,env=env)
    if check and p.returncode:
        # Do NOT surface raw remotes or HTTP errors, which can contain secrets.
        raise RuntimeError("git "+args[0]+" failed")
    return p


def run_order(d):
    m=re.fullmatch(r"([0-9]+)(?:\.([0-9]+))?",str(d.get("run_id","")))
    return (int(m.group(1)),int(m.group(2) or 0)) if m else (-1,-1)


def publish(repo,manifest_path,retries=5):
    repo=Path(repo).resolve(); raw=Path(manifest_path).read_bytes()
    r=validate(raw)
    dest=f"{r['kind']}/latest.json"
    gitdir=run(repo,["rev-parse","--absolute-git-dir"]).stdout.strip()
    for n in range(retries):
        # Missing branch is distinguishable from transport/auth failure.
        ls=run(repo,["ls-remote","--exit-code","--heads","origin",BRANCH],check=False)
        if ls.returncode not in (0,2):
            raise RuntimeError("could not read reports branch")
        base=None
        if ls.returncode==0:
            # Use the fetched commit, not a cached remote ref or ls-remote's
            # previous value: another runner may have advanced it.
            run(repo,["fetch","--no-tags","origin",BRANCH])
            base=run(repo,["rev-parse","FETCH_HEAD"]).stdout.strip()
            prev=run(repo,["show",f"{base}:{dest}"],check=False)
            if prev.returncode==0:
                previous=validate(prev.stdout.encode("utf-8"))
                if previous["kind"]!=r["kind"]: raise ValueError("existing feed kind mismatch")
                if run_order(previous)>run_order(r): return "newer run already published"
                if run_order(previous)==run_order(r): return "same run already published"
        with tempfile.TemporaryDirectory(prefix="retrain-report-") as td:
            root=Path(td)/"tree";root.mkdir()
            (root/dest).parent.mkdir(parents=True)
            (root/dest).write_bytes(raw)
            env=dict(os.environ,GIT_DIR=gitdir,GIT_WORK_TREE=str(root),GIT_INDEX_FILE=str(Path(td)/"index"),
                     GIT_AUTHOR_NAME="github-actions[bot]",GIT_AUTHOR_EMAIL="41898282+github-actions[bot]@users.noreply.github.com",
                     GIT_COMMITTER_NAME="github-actions[bot]",GIT_COMMITTER_EMAIL="41898282+github-actions[bot]@users.noreply.github.com")
            run(root,["read-tree",base] if base else ["read-tree","--empty"],env=env)
            run(root,["add","--",dest],env=env)
            tree=run(root,["write-tree"],env=env).stdout.strip()
            args=["commit-tree",tree]+(["-p",base] if base else [])+["-m",f"Retrain report {r['kind']} {r['run_id']}"]
            commit=run(root,args,env=env).stdout.strip()
        # Non-force; a concurrent report changes the base -> rejected normal
        # fast-forward. Rebuild manifest on new parent to preserve both feeds.
        push=run(repo,["push","origin",f"{commit}:{BRANCH}"],check=False)
        if push.returncode==0: return "report published"
        if n+1<retries: time.sleep(min(2**n,8))
    raise RuntimeError("could not publish report branch after retries")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo",default=".");p.add_argument("--manifest",required=True);a=p.parse_args()
    print(publish(a.repo,a.manifest))
