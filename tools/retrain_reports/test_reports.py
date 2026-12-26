#!/usr/bin/env python3
"""Offline unit tests and local-only Git branch tests. No GitHub requests."""
from pathlib import Path
import concurrent.futures as cf
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import report
import publish

def git(repo,*argv):
    return subprocess.check_output(["git","-C",str(repo),*argv],stderr=subprocess.STDOUT,text=True).strip()

def put(path,x):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(x),encoding="utf-8")


class ReportTest(unittest.TestCase):
    def test_prv(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            put(p/"prv_month_cmp.json",{"old_trained_to":1700000000,"trained_to":1703000000,
                   "cmp":{"1":{"old":4,"new":6,"both":2,"events":100,"thr_old":.2,"thr_new":.3,"secret":"raw-password"},
                          "-1":{"old":5,"new":7,"both":3}}})
            put(p/"prv_repro.json",{"1":{"corr":.99,"rebuilt":10,"bot":10,"both":9,"token":"raw-secret"}})
            yes=report.build_prv(p,True,True,"0")
            self.assertEqual(yes["status"],"accepted")
            self.assertEqual(yes["comparison"]["signals"],{"old":9,"new":13})
            self.assertEqual(yes["comparison"]["by_side"]["long"]["reproduction"]["overlap"],.9)
            self.assertFalse(yes["comparison"]["pnl_available"])
            self.assertNotIn("raw-",json.dumps(yes))
            self.assertEqual(report.build_prv(p,True,False,"0")["status"],"blocked")
            self.assertEqual(report.build_prv(p,True,True,"2")["status"],"rejected")
            self.assertEqual(report.build_prv(p,False,False,"0")["status"],"audit")
            missing=report.build_prv(p/"missing",True,False,"")
            self.assertEqual(missing["status"],"blocked")
            self.assertFalse(missing["comparison"]["metrics_available"])

    def test_yearly(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); repo=p/"repo"; repo.mkdir(); arts=p/"arts"; arts.mkdir()
            old={"trained_to":1700000000,"thr":.4}
            new={"trained_to":1730000000,"thr":.6}
            for k in report.YEARLY:
                put(repo/report.FILES[k],old)
            report.snapshot(repo,p/"old.json")
            put(arts/"ema"/"ema_report.json",{"ok":True,"trained_to":1730000000,"checks":{"A":{"corr":.99,"why":"PRIVATE_TOKEN"},"C":{"failed":[]}}})
            put(arts/"ema"/"vp_ema_model.json",new)
            put(repo/"vp_ema_model.json",new)
            put(arts/"dlm"/"dlm_report.json",{"ok":True})
            put(arts/"dlm"/"vp_dlm_model.json",dict(new,streams=[{"name":"wick4h","trained_to":1730000000,"thr":.5}]))
            put(arts/"dlm"/"dlm2h_report.json",{"ok":False})
            put(arts/"cfl"/"cfl_report.json",{"ok":False})
            put(p/"selected.json",{"selected":["ema","dlm"]})
            rows={x["module"]:x for x in report.build_yearly(repo,arts,p/"old.json",p/"selected.json",True,True)}
            self.assertEqual(rows["ema"]["status"],"accepted")
            self.assertEqual(rows["ema"]["old_trained_to"],1700000000)
            self.assertEqual(rows["ema"]["new_trained_to"],1730000000)
            self.assertEqual(rows["dlm"]["status"],"accepted")
            self.assertEqual(rows["dlm"]["comparison"]["components"]["dlm2h"]["decision"],"rejected")
            self.assertEqual(rows["cfl"]["status"],"rejected")
            self.assertEqual(rows["smc"]["status"],"blocked")
            self.assertNotIn("PRIVATE_TOKEN",json.dumps(rows))
            no={x["module"]:x for x in report.build_yearly(repo,arts,p/"old.json",p/"selected.json",True,False)}
            self.assertEqual(no["ema"]["status"],"blocked")
            audit=report.build_yearly(repo,arts,p/"old.json",p/"selected.json",False,False)
            self.assertTrue(all(x["status"]=="audit" for x in audit))
            no_side={x["module"]:x for x in report.build_yearly(repo,arts,p/"old.json",p/"missing.json",True,True)}
            self.assertEqual(no_side["ema"]["status"],"blocked")



class GitTest(unittest.TestCase):
    def test_concurrent_reports_only_branch(self):
        # Tests use a bare repository on the local temporary filesystem only.
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); remote=p/"remote.git"; a=p/"a";b=p/"b"
            subprocess.check_call(["git","init","--bare","--quiet",str(remote)])
            subprocess.check_call(["git","init","--quiet","-b","main",str(a)])
            git(a,"config","user.name","Test");git(a,"config","user.email","test@example.invalid")
            (a/"main.txt").write_text("production sentinel")
            git(a,"add","main.txt");git(a,"commit","-qm","initial");git(a,"remote","add","origin",str(remote))
            git(a,"push","-q","origin","main")
            main=git(a,"rev-parse","HEAD")
            subprocess.check_call(["git","clone","--quiet","-b","main",str(remote),str(b)])
            pr=report.manifest("pr-monthly",[report.item("prv","accepted",1,2,{},"public")],"101.1")
            yr=report.manifest("yearly-fallback",[report.item("ema","accepted",1,2,{},"public")],"102.1")
            put(p/"pr.json",pr);put(p/"yr.json",yr)
            # Both feeds race on the same initially absent branch. A normal
            # rejected push retries from the current remote HEAD.
            with cf.ThreadPoolExecutor(2) as ex:
                fut=[ex.submit(publish.publish,a,p/"pr.json"),ex.submit(publish.publish,b,p/"yr.json")]
                self.assertEqual([x.result(timeout=30) for x in fut],["report published","report published"])
            git(a,"fetch","-q","origin","retrain-reports")
            tree=git(a,"ls-tree","-r","--name-only","FETCH_HEAD").splitlines()
            self.assertEqual(set(tree),{"pr-monthly/latest.json","yearly-fallback/latest.json"})
            self.assertEqual(git(a,"rev-parse","HEAD"),main)
            self.assertEqual(git(a,"status","--porcelain"),"")
            self.assertEqual(git(remote,"rev-parse","refs/heads/main"),main)
            # Existing unrelated feed must be retained, e.g. the extra runner.
            git(a,"checkout","-qb","technical-local","FETCH_HEAD")
            (a/"extra-yearly").mkdir()
            (a/"extra-yearly"/"latest.json").write_text("extra-sentinel")
            git(a,"add","extra-yearly/latest.json");git(a,"commit","-qm","extra")
            git(a,"push","-q","origin","HEAD:refs/heads/retrain-reports")
            git(a,"checkout","-q","main")
            newer=dict(pr,run_id="103.1")
            put(p/"new.json",newer)
            self.assertEqual(publish.publish(a,p/"new.json"),"report published")
            self.assertEqual(publish.publish(a,p/"pr.json"),"newer run already published")
            self.assertEqual(publish.publish(a,p/"new.json"),"same run already published")
            git(a,"fetch","-q","origin","retrain-reports")
            self.assertEqual(git(a,"show","FETCH_HEAD:extra-yearly/latest.json"),"extra-sentinel")
            self.assertEqual(json.loads(git(a,"show","FETCH_HEAD:yearly-fallback/latest.json"))["run_id"],"102.1")
            self.assertEqual(json.loads(git(a,"show","FETCH_HEAD:pr-monthly/latest.json"))["run_id"],"103.1")
            self.assertEqual(git(a,"rev-parse","HEAD"),main)

if __name__=="__main__": unittest.main(verbosity=2)
