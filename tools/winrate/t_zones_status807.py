#!/usr/bin/env python3
"""Offline Zones route regression. Uses Flask test_client when Flask is installed."""
import json
import logging
import math
import pathlib
import sys
import threading
import time
from types import SimpleNamespace

src = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parents[2] / "vp_poc_screener.py").read_text()
def section(a,b):
    i=src.index(a); return src[i:src.index(b,i+1)]
try:
    from flask import Flask, request, jsonify
    app=Flask("zones_test")
    client=app.test_client()
    def get(path):
        r=client.get(path); return r.status_code, r.get_json()
    flask_mode=True
except ImportError:
    # This still runs the real route functions and compares strict JSON; it
    # does not pretend to exercise Flask dispatch when Flask isn't installed.
    flask_mode=False
    request=SimpleNamespace(args={})
    class App:
        logger=logging.getLogger("zones_test")
        json=SimpleNamespace(dumps=lambda value, **kw: json.dumps(value, sort_keys=True, **kw))
        def route(self,*args,**kwargs): return lambda fn: fn
        def response_class(self,text,mimetype=None): return text
    app=App()
    jsonify=lambda value: json.dumps(value)
    def get(path):
        from urllib.parse import urlsplit,parse_qsl
        u=urlsplit(path);request.args=dict(parse_qsl(u.query))
        r=api_zones_details() if u.path.endswith("/details") else api_zones_status()
        if isinstance(r,tuple): r,status=r
        else: status=200
        return status,json.loads(r)

_zones_lock=threading.RLock()
ZONES={"posts":[{"id":"p1","post_time":1,"own":{"samples":[([1],1),([2],0)],"zones":[]}}],
       "zones":[{"id":"zm1","status":"watch","zm":True,"symbol":"TEST_USDT","levels":[1.25]}],
       "learned":{"risk":0.5,"res":{"n":10,"avg_r":0.4},"risk_tab":{"best":0.5,"rows":[{"risk":0.5}]},"diag":{"n":10}},
       "stats":{"finished":4},"approach":{"posts":5},"monitor_ok":time.time()}
ZONES_ACT={}
_ZMON={"idle_t":0.0}
_OWN_MODEL_CACHE={"key":None,"model":None}
AUTOTRADE_ENABLED_ZONES=AUTOTRADE_ENABLED_ZONES_APPROACH=AUTOTRADE_ENABLED_ZONES_OWN=False
def _zones_strong_only(): return False
ZONES_MARGIN_USE=.9;TELEGRAM_BOT_TOKEN=TELEGRAM_CHAT_ID="";ZONES_MAX_DAYS=14;ZONES_TP_PCT=None;ZONES_LEARN_MIN=15;ZONES_OWN_SCAN=True
called=[]
def own_fit(*a,**k): raise AssertionError("GET trained model")
def own_model_all(*a,**k): raise AssertionError("GET called training cache")
def _own_samples_before(*a,**k): raise AssertionError("GET flattened training samples")
def zones_monitor_stuck_txt(): return ""
def zones_params(): return {"tp":4,"buf":2}
def zones_tpv_rule(): return None
def zones_stopx_rule(): return None
def zones_stopx_txt(*a): return ""
def zones_conc_target(): return {"n":2}
def zm_stats(): return {"on":True,"active":1}
def zones_deps(): return {"ok":True}
def zones_pb_stats(): called.append("pb");return {"n":2}
def zones_pb_variant(): return None
def zones_pb_tg(): return False
def own_exam_list(): called.append("exam");return {"last":[]}
def oc_stats(): called.append("oc");return {"active":3}

exec(section("def own_stats():", "\ndef own_exam_list()"))
if "# v0.99.806 — Serialize" not in src:
    # v805 route: GET with a cold own-model cache reaches own_model_all;
    # our sentinel raises to prove that the optional section fails the entire response.
    zm_stats_safe=zm_stats
    exec(section('@app.route("/api/zones/status")', '@app.route("/api/zones/train_mode"'))
    try:
        status,_=get("/api/zones/status")
        assert status==500, status
    except AssertionError as exc:
        assert "GET called training cache" in str(exc), exc
    print("REPRODUCED v805: own model call on GET can fail entire status")
    sys.exit(0)
exec(section("# v0.99.806 — Serialize", '@app.route("/api/zones/train_mode"'))
status,core=get("/api/zones/status?view=core")
assert status==200 and not core["field_errors"] and core["zones"][0]["symbol"]=="TEST_USDT"
assert not called and not any(k in core for k in ("own","oc","pb","stats","approach"))
assert "samples" not in core["posts"][0]["own"] and "diag" not in core["learned"]
assert core["learned"]["risk_tab"]=={"best":.5}
status,old=get("/api/zones/status")
assert status==200 and set(called)=={"exam","oc","pb"} and not old["field_errors"]
assert old["own"]["model"] is None and old["own"]["model_pending"] and old["own"]["pos"]==1
assert old["learned"]["diag"]=={"n":10} and "stats" in old
_OWN_MODEL_CACHE.update({"key":(("p1",2),),"model":{"n":2,"pos":1}})
status,source=get("/api/zones/details?view=src")
assert status==200 and source["own"]["model"]=={"n":2,"pos":1} and not source["own"]["model_pending"]
assert "zones" not in source and "pb" not in source
def failure(): raise ValueError("synthetic optional failure")
oc_stats=failure
own_exam_list=lambda:{"last":[math.nan]}
zones_pb_stats=lambda:{"mixed":{1:1,"2":2}}
status,source=get("/api/zones/details?view=src")
assert status==200 and source["oc"] is None and source["own_exams"] is None
assert set(source["field_errors"])=={"oc","own_exams"} and source["own"] is not None
status,analysis=get("/api/zones/details?view=anal")
assert status==200 and analysis["pb"] is None and "pb" in analysis["field_errors"]
status,legacy=get("/api/zones/status")
assert status==200 and legacy["zones"][0]["symbol"]=="TEST_USDT"
assert set(legacy["field_errors"])=={"oc","own_exams","pb"}
ZONES["zones"] += [{"id":"bad", "status":"watch","levels":[float("nan")]}, {"id":"missing-levels","status":"watch"}, "bad-row"]
ZONES["learned"]["risk"]=float("inf")
zm_stats=failure
status,partial=get("/api/zones/status?view=core")
assert status==200 and len(partial["zones"])==1 and partial["zones"][0]["id"]=="zm1"
assert partial["field_errors"]["zones"]["omitted"]==3 and partial["zm"] is None
assert "zm" in partial["field_errors"] and partial["learned"] is None and "learned" in partial["field_errors"]
assert partial["act"] is None and "act" in partial["field_errors"]
assert get("/api/zones/details?view=unknown")[0]==400
if 'return jsonify({"error": ZONES["load_error"]}), 503' in src:
    reason="Не удалось прочитать сохранённые зоны и резервную копию; файлы оставлены без изменений."
    ZONES["load_error"]=reason
    for path in ("/api/zones/status", "/api/zones/status?view=core"):
        assert get(path)==(503, {"error":reason})
    ZONES.pop("load_error")
    assert get("/api/zones/status?view=core")[0]==200

# Strong-only route lazily serves archive on explicit Sources request; core
# contains only strong rows and retained live legacy groups.
import ast
wanted={"_zones_strong_only","_zones_legacy_claim","_zones_monitor_active","_zones_real_live","zones_group_key"}
exec(compile(ast.Module([n for n in ast.parse(src).body if isinstance(n,ast.FunctionDef) and n.name in wanted],[]),"<mode helpers>","exec"))
AUTOTRADE_ENABLED_ZONES_ZM=True
ZONES["zones"]=[{"id":"strong","status":"watch","zm":True,"symbol":"S_USDT","side":"long","levels":[1]},
                {"id":"paper","status":"watch","symbol":"P_USDT","side":"long","levels":[1]},
                {"id":"legacy","status":"in_trade","symbol":"L_USDT","side":"long","levels":[1],
                 "trade":{"status":"OPEN","legs":[{}],"real":{"ex":"gate","legs":[{"id":"x"}]}}}]
status,core=get("/api/zones/status?view=core")
assert status==200 and core["strong_only"] and {z["id"] for z in core["zones"]}=={"strong","legacy"}
status,archive=get("/api/zones/details?view=src")
assert status==200 and {z["id"] for z in archive["zones"]}=={"strong","legacy","paper"}
print("PASS zones route isolation, no GET fitting, core/legacy/details, strict JSON, valid rows preserved; " + ("Flask test_client" if flask_mode else "stub dispatch (Flask unavailable)"))
