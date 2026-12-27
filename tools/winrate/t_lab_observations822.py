"""Isolated lab export projection, no full bot import, account or network."""
import ast
import copy
import json
import math
import os
import base64,gzip,io
from datetime import datetime,timezone
from pathlib import Path
import re
import sys
import threading
import types
import unittest
from collections import deque
SRC=Path(sys.argv.pop(1) if len(sys.argv)>1 else "vp_poc_screener.py").read_text()
TREE=ast.parse(SRC)
names={"lab_signal_observations","lab_export_build","lab_sanitize","lab_upload"}
defs=[n for n in TREE.body if isinstance(n,ast.FunctionDef) and (n.name in names or n.name.startswith("_lab_signal_")) or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and (t.id.startswith("_LAB_SIGNAL_") or t.id in ("_LAB_DROP","_LAB_MONEY_TXT","_LAB_SECRET_TXT","LAB_BRANCH","LAB_PATH","LAB_REPO")) for t in n.targets)]
CODE=compile(ast.fix_missing_locations(ast.Module(body=defs,type_ignores=[])),"<offline lab projection>","exec")
T=1800000000
# Explicit fixture private values must never occur in new observations.
SECRET="private-fixture-credential-aaaaaaaaaaaaaaaaaaaa"
BASE={"id":"private-signal-id","symbol":"TEST_USDT","side":1,"hour":T,"status":"CLOSED","result":"WIN","entry":100.1,"sl":90.,"tp":140.,"r":1.25,"rv":7,"t_out":T+3600,
     "real":False,"price_comment":SECRET,"secret":SECRET,"account":SECRET,"id_account":SECRET,"qty":4234212345,"balance":2843214123,"autotrade":{"status":"SKIPPED","detail":SECRET},"entry_order_id":"private-oid"}
def trade(**kw):return dict(BASE,**kw)
class Cases(unittest.TestCase):
    def fixture(self):
        self.g={"math":math,"re":re,"json":json,"os":os,"time":types.SimpleNamespace(time=lambda:T+80000),
                "_zones_ready":True,"_zones_lock":threading.RLock(),"_bno_lock":threading.RLock(),"_nx_lock":threading.RLock(),
                "_cas_lock":threading.RLock(),"_rbx_lock":threading.RLock(),"_rbs_lock":threading.RLock(),
                "_BN_ERRORS":deque(),"STATE":{"errors":[]},"APP_VERSION":"synthetic","DLM_BINANCE":True,
                "BINANCE_API_KEY":"","BINANCE_API_SECRET":"","_BNF":{},"_BNO":{"loaded":True,"pos":{}},"ZONES":{"zones":[]},
                "_NX":{"loaded":True,"trades":[]},"_CAS":{"loaded":True,"trades":[]},"_RBX":{"loaded":True,"trades":[]},"_RBS":{"loaded":True,"trades":[]},
                "_autostart_paths":lambda:{"log":"/nonexistent-fake-log"},"log_error":lambda _:None}
        self.g.update({f:"/nonexistent-fake-file-"+f for f in ("DLM_STATE_FILE","PRX_STATE_FILE","SMC_STATE_FILE","EMX_STATE_FILE","HTF_STATE_FILE","CFL_STATE_FILE","BNO_FILE")})
        def forbidden(*_a,**_k): self.fail("unexpected real network")
        self.g["bnf_req"]=self.g["_gh"]=forbidden
        exec(CODE,self.g)
        return self.g
    def setUp(self):self.fixture()
    def rows(self,k):return self.g["lab_signal_observations"]()["modules"][k]["rows"]
    def test_all_modules_and_old_file_schema_preserved(self):
        self.g["_NX"]["trades"]=[trade()]
        self.g["_CAS"]["trades"]=[trade(status="OPEN",r=None,result=None),trade(status="PENDING",entry=None)]
        self.g["_RBX"]["trades"]=[trade(day=T,chart="12h",sl=99.9,real=True,entry_real=102,entry_real_t=T+5,entry_facts_oid="private-oid",ex="binance",r_basis="actual_entry_chart_estimate")]
        self.g["_RBS"]["trades"]=[trade(t_in=T)]
        z={"symbol":"TEST_USDT","side":"long","post_time":T,"status":"watch","zm":True,"zm_ver":4,"levels":[100.],"zm_tpr":4}
        self.g["ZONES"]["zones"]=[z]
        out=self.g["lab_export_build"]()
        self.assertEqual(out["files"],{})
        m=out["observations"]["modules"]
        self.assertEqual({k:len(v["rows"]) for k,v in m.items()},dict(zm=1,neuro=1,cas=2,rbx=1,rbs=1))
        self.assertEqual(m["rbs"]["rows"][0]["execution"],"virtual")
        self.assertTrue(m["rbs"]["virtual_only"])
        self.assertEqual(m["rbx"]["rows"][0]["r_basis"],"chart_estimate")
        self.assertEqual(m["rbx"]["rows"][0]["execution"],"confirmed_entry")
        self.assertEqual(m["rbx"]["rows"][0]["rule_ver"],7)
        self.assertEqual(m["rbx"]["rows"][0]["chart"],"12h")
        self.assertEqual(m["zm"]["rows"][0]["zone_levels"],[100.])
        self.assertEqual(m["zm"]["rows"][0]["take_r"],4)
        self.assertIsNone(m["zm"]["rows"][0]["entry"])
        self.assertEqual(m["neuro"]["rows"][0]["model_ver"],7)
        self.assertEqual(m["neuro"]["rows"][0]["r_basis"],"virtual_candles")
        safe=json.dumps(out["observations"],allow_nan=False)
        for private in (SECRET,"private-signal-id","private-oid","4234212345","2843214123",'"qty"','"id"','"account"','"risk_pct"','"balance"','"autotrade"'):
            self.assertNotIn(private,safe)
    def test_unknown_real_never_fabricates_exchange_r(self):
        for extra in ({"real":True}, {"entry_pending":True}, {"close_pending":{"r":1.5}}, {"autotrade":{"status":"ERROR"}}, {"autotrade":{"status":"OPENED_TP_SL_FAILED"}}):
            with self.subTest(extra=extra):
                self.g["_NX"]["trades"]=[trade(**extra)]
                r=self.rows("neuro")[0]
                self.assertEqual(r["execution"],"unknown")
                self.assertEqual(r["r_basis"],"unverified")
                self.assertIsNone(r["confirmed_entry"])
        self.g["_NX"]["trades"]=[trade(real=True,ex="binance",r=None,result="EXCHANGE_EXIT",r_basis="exchange_confirmed_absence")]
        self.assertIsNone(self.rows("neuro")[0]["r"])
        self.assertEqual(self.rows("neuro")[0]["r_basis"],"none")
    def test_exact_bno_match_and_wrong_owner(self):
        self.g["_CAS"]["trades"]=[trade(id="match",entry_pending=True,r=None,entry=None,status="PENDING"),trade(id="wrong",real=True),trade(id="match",side=-1,real=True)]
        rec={"mode":"cas","trade_id":"match","side":1,"entry_id":"private-order","entry":1000.01,"entry_t":T+1,"scl":10,"entry_px_verified":True,"entry_time_verified":True,"qty":99.999,"account":SECRET}
        self.g["_BNO"]["pos"]={"TEST_USDT":rec}
        yes,no,wrongside=self.rows("cas")
        self.assertEqual(yes["execution"],"confirmed_entry")
        self.assertAlmostEqual(yes["confirmed_entry"],100.001)
        self.assertEqual(yes["confirmed_entry_t"],T+1)
        self.assertEqual(no["execution"],"unknown")
        self.assertEqual(wrongside["execution"],"unknown")
        rec["entry_time_verified"]=False
        self.assertEqual(self.rows("cas")[0]["execution"],"unknown")
    def test_recorded_model_and_entry_provenance(self):
        self.g["_NX"]["trades"]=[trade(lab_model_ver=19,rv=6,px=105,paper_entry=101,entry=102)]
        [r]=self.rows("neuro")
        self.assertEqual((r["model_ver"],r["signal_entry"],r["paper_entry"],r["entry"]),(19,105,101,102))
        self.g["_CAS"]["trades"]=[trade(id="match",ex="gate",real=True)]
        self.g["_BNO"]["pos"]={"TEST_USDT":dict(mode="cas",trade_id="match",side=1,entry_id="private-order",entry=100,entry_t=T,scl=1,entry_px_verified=True,entry_time_verified=True)}
        [r]=self.rows("cas")
        self.assertEqual(r["execution"],"unknown")
        self.assertEqual(r["venue"],"gate")
        self.assertIsNone(r["confirmed_entry"])
    def test_zone_ladder_dedup_real_r_is_paper(self):
        z={"id":"private-z","symbol":"TEST_USDT","side":"short","post_time":T,"zm":True,"zm_ver":4,"status":"closed","levels":[105.],"result":{"r":2.5,"result":"WIN"}}
        t={"status":"CLOSED","pnl_r":2.5,"entry":105,"sl":110,"tp":90,"exit_price":90,"exit_time":T+300,"result":"WIN","real":{"ex":"binance","legs":[{"id":"private-leg","filled":17, "qty":20, "cid":"private-order","price":105}],"risk":1.22},"legs":[{"lim":105,"fill":104}]}
        z["trade"]=t
        bad=trade()
        self.g["ZONES"]["zones"]=[z,dict(z,id="private-sibling",lead="private-z",trade=None),{"zm":False,"private":SECRET},dict(z,zm=True,status="deleted")]
        [r]=self.rows("zm")
        self.assertEqual(r["execution"],"confirmed_entry")
        self.assertEqual(r["r_basis"],"paper_on_confirmed_entry")
        self.assertEqual(r["entry_limits"],[105])
        self.assertNotIn("private",json.dumps(r))
        t["real"]["legs"][0]["filled"]=0
        self.assertEqual(self.rows("zm")[0]["execution"],"order_recorded")
    def test_bad_rows_omitted_no_leak_and_unknown_versions(self):
        self.g["_NX"]["trades"]=[None,trade(symbol="not-a-ticker "+SECRET),trade(side="nonsense"),trade(hour=None),trade(status=SECRET),
                                  trade(rv=SECRET,r=float("nan"),entry=float("inf"),sl=10**1000,tp=SECRET,result=SECRET)]
        m=self.g["lab_signal_observations"]()["modules"]["neuro"]
        self.assertEqual(m["omitted"],5)
        [r]=m["rows"]
        for k in ("model_ver","r","entry","stop","take","result"):self.assertIsNone(r[k])
        self.assertNotIn(SECRET,json.dumps(m,allow_nan=False))
    def test_unavailable_not_empty_success(self):
        self.g["_NX"]["loaded"]=False
        self.g["_CAS"]["load_error"]=SECRET
        self.g["_zones_ready"]=False
        self.g["_RBS"]["trades"]=[trade(t_in=T,real=True)]
        m=self.g["lab_signal_observations"]()["modules"]
        for k in ("zm","neuro","cas"):self.assertEqual(m[k]["state"],"unavailable")
        self.assertEqual(m["rbs"]["rows"][0]["execution"],"unknown")
        self.assertNotIn(SECRET,json.dumps(m))
    def test_mock_upload_preserves_old_files_and_counts(self):
        payload={"trades":[{"entry":12.5,"qty":123,"r":1.1}]}
        path=self.g["DLM_STATE_FILE"]
        def read_fixture(p,*_a,**_k):
            if p==path:return io.StringIO(json.dumps(payload))
            raise FileNotFoundError(p)
        self.g["open"]=read_fixture
        self.g["_RBX"]["trades"]=[trade(day=T),trade(day=T-86400)]
        calls=[]
        def gh(m,url,tok,**kwargs):
            assert tok=="synthetic"
            calls.append((m,url,kwargs))
            rc=201 if m=="PUT" else 200 if url.endswith("/branches/lab-data") else 404
            return types.SimpleNamespace(status_code=rc,text="",json=lambda:{})
        self.g.update(github_token=lambda:"synthetic",_gh=gh,datetime=datetime,timezone=timezone,_LAB={"last":None})
        out=self.g["lab_upload"]()
        self.assertEqual(out["n"],{os.path.basename(path):1})
        self.assertEqual(out["observations"]["rbx"]["n"],2)
        puts=[x for x in calls if x[0]=="PUT"]
        [put]=puts
        self.assertEqual(put[2]["json"]["branch"],"lab-data")
        blob=json.loads(gzip.decompress(base64.b64decode(put[2]["json"]["content"])))
        self.assertEqual(blob["files"][os.path.basename(path)],{"trades":[{"entry":12.5,"r":1.1}]})
        self.assertEqual(len(blob["observations"]["modules"]["rbx"]["rows"]),2)
        self.assertNotIn("private-oid",json.dumps(blob["observations"]))
    def test_all_retained_rows_not_recent_ui_subset(self):
        self.g["_NX"]["trades"]=[trade(hour=T-i) for i in range(901)]
        self.assertEqual(len(self.rows("neuro")),901)
        before=copy.deepcopy(self.g["_NX"])
        self.rows("neuro")
        self.assertEqual(before,self.g["_NX"])

if __name__=="__main__":unittest.main()
