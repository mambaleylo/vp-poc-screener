#!/usr/bin/env python3
"""Offline regression for browser safety, settings, boost guard and status routes; no API calls."""
import json, logging, math, pathlib, threading, time, sys, contextlib
from types import SimpleNamespace
src=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py").read_text()
def section(a,b):
    i=src.index(a); return src[i:src.index(b,i+1)]
def route(a,b):
    return "\n".join(x for x in section(a,b).splitlines() if not x.startswith("@app.route"))
logs=[]; writes=[]; lk=threading.RLock()
g={"math":math,"time":time,"json":json,"threading":threading,"_state_lock":lambda _:lk,"SETTINGS_FILE":"mock","AUTOTRADE_DRY_RUN":False,
   "SETTINGS_KEYS":{"autotrade_dry_run","dlm_boost"},"log_error":logs.append,"jsonify":lambda d:d,"_dlm_lock":lk,"DLM_BOOST":True,"DLM_BOOST_CAP":5,"DLM_BOOST_USD":100,"MSK":10800,
   "DLM_STATE_FILE":"mock","_state_note":logs.append,"_DLM":{"loaded":True,"orders":[],"trades":[],"boost":{"net":-540,"base":0,"off":{"t":1},"day":"1970-01-01"}}}
g["get_settings"]=lambda:{"autotrade_dry_run":g["AUTOTRADE_DRY_RUN"],"dlm_boost":g["DLM_BOOST"]}
g["request"]=SimpleNamespace(get_json=lambda **kw:{"autotrade_dry_run":True})
def fail(*a): raise OSError("simulated disk full")
g["state_write"]=fail
g["_state_read_strict"]=lambda *a:{"orders":[],"trades":[],"boost":{"net":-540,"base":0,"off":{"t":1},"day":"1970-01-01"}}
g["_dlm_state_valid"]=lambda *a:True
g["dlm_save"]=lambda:True
for code in [section("def apply_settings(updates", "_SETTINGS_IO ="),section("_SETTINGS_IO =","def load_settings():"),
             route("def api_get_settings():",'@app.route("/api/credentials", methods=["GET"])'),
             section("def _boost_st():","def _bn_set_margin("),section("def dlm_load():",'@state_saver("DLM_STATE_FILE")')]:
    exec(code,g)
g["_SETTINGS_IO"]["loaded"]=True
r,status=g["api_post_settings"]()
assert status==503 and not r["ok"] and r["applied"] and not r["persisted"]
assert r["settings"]["autotrade_dry_run"] is True and g["AUTOTRADE_DRY_RUN"] is True
assert g["api_get_settings"]()["settings_persisted"] is False and logs
g["state_write"]=lambda path,data:writes.append(json.loads(data))
r=g["api_post_settings"]()
assert r["ok"] and r["persisted"] and writes[-1]["autotrade_dry_run"]
assert g["api_get_settings"]()["settings_persisted"] is True
# Persisted marker + enabled old config: blocked before and after load, no reset on file load.
assert not g["dlm_boost_open"](2_000_000_000)
g["apply_settings"]({"dlm_boost":True},from_disk=True)
assert g["_DLM"]["boost"]["off"]
g["dlm_load"]()
assert not g["DLM_BOOST"] and not g["dlm_boost_open"](2_000_000_000)
g["dlm_save"]=lambda:False
try: g["apply_settings"]({"dlm_boost":True})
except RuntimeError: pass
else: raise AssertionError("failed reset enabled boost")
assert g["_DLM"]["boost"]["off"] and not g["DLM_BOOST"]
g["dlm_save"]=lambda:True
g["apply_settings"]({"dlm_boost":True})
assert g["_DLM"]["boost"]["off"] is None and g["dlm_boost_open"](2_000_000_000)
g["_DLM"]["boost"]["net"]=-1080
assert not g["dlm_boost_open"](2_000_000_000) # numeric cap independent of off marker
print("PASS settings write failure/no rollback, recovery, startup boost block, explicit durable reset and numeric cap")
# UI status uses live eligibility, not the legacy Gate-only modes.
sg={"state_lock":lk,"STATE":{"autotrade_log":[]},"_hdg_lock":lk,"_HDG":{"cfg":{"on":False}},"MODULE_CREDENTIALS":{},
    "MODULE_ACCOUNT_MODES":("neuro","snr","prv","zones","emw"),"AUTOTRADE_DRY_RUN":False,"GATE_API_KEY":"","GATE_API_SECRET":"",
    "BINANCE_API_KEY":"mock","BINANCE_API_SECRET":"mock","BINANCE_MIGRATED_LIVE":True,"BN_MIGRATED_MODES":("neuro","cas","rbx"),
    "BN_OTHERS":False,"BN_OTHERS_MODES":(),"DLM_BINANCE":True,"_DLM":{"loaded":True},"_BNO":{"loaded":True},"ZONES":{},"_zones_ready":True,"_BNO_TRADE_STORES":{},"AUTOTRADE_ENABLED_ZONES_OWN":False,"bn_routed":lambda m:m in ("neuro","cas","rbx"),"jsonify":lambda d:d}
for m in ("NEURO","SNR","PRV","EMW","CAS","RBX","SMC","HTF","CFL","DLM","ZM"):
    sg[m+"_ENABLED"]=m=="DLM"
for m in ("NEURO","SNR","PRV","ZONES","ZONES_APPROACH","EMW","CAS","RBX","SMC","HTF","CFL","DLM","ZONES_ZM"):
    sg["AUTOTRADE_ENABLED_"+m]=m=="DLM"
exec(route("def _entry_mode_status(",'@app.route("/api/simulator/status")'),sg)
r=sg["api_autotrade_status"](); assert r["entry_modes"]["dlm"] and r["entry_ready"]["dlm"] and not any(r["enabled"].values())
sg["AUTOTRADE_DRY_RUN"]=True; assert not any(sg["api_autotrade_status"]()["entry_ready"].values())
sg["AUTOTRADE_DRY_RUN"]=False;sg["BINANCE_API_KEY"]="";assert not sg["api_autotrade_status"]()["entry_ready"]["dlm"]
print("PASS Binance-only mode visible, live readiness separate from configured switch/dry-run")
# Existing position summary: actual exchange input shape, complete versus partial.
pg={"time":time,"_POS_SUMMARY_CACHE":{"at":0,"data":None},"_POS_SUMMARY_TTL":15,"using_account":lambda *a:contextlib.nullcontext(),
    "all_account_ids":lambda:["default"],"_current_credentials":lambda:("mock","mock","default"),"get_open_positions":lambda:[],
    "live_http":lambda:contextlib.nullcontext(),"bnf_positions":lambda:{"X":[{"amt":1},{"amt":-1}]},"BINANCE_API_KEY":"mock","BINANCE_API_SECRET":"mock",
    "account_label":str,"jsonify":lambda d:d}
exec(route("def api_positions_summary():",'@app.route("/api/credentials/test"'),pg)
r=pg["api_positions_summary"](); assert r["ok"] and r["complete"] and r["open"]==2 and r["by_account"]["Binance"]==2
pg["_POS_SUMMARY_CACHE"]= {"at":0,"data":None};pg["bnf_positions"]=fail
r=pg["api_positions_summary"](); assert r["ok"] and not r["complete"] and r["open"]==0
print("PASS positions both exchanges, confirmed hedge sides, partial failure")
# Shared ledger exposes no archive as an error rather than a permanent zero.
bg={"request":SimpleNamespace(args={}),"_bt_cache":{},"bt_trades":lambda **kw:None,"jsonify":lambda x:x}
exec(route("def api_bt_trades():","RBX_RULE_VER ="),bg)
r,status=bg["api_bt_trades"]();assert status==503 and r.get("err") and "trades" not in r
bg["bt_trades"]=lambda **kw:{"rbx":[{"t":1},{"t":2}],"made":12}
r=bg["api_bt_trades"]();assert r["trades"][0]["t"]==2 and r["made"]==12
bg["request"].args={"made":"12"};assert bg["api_bt_trades"]()["unchanged"]
print("PASS backtest archive recoverable error and snapshot stamp")
