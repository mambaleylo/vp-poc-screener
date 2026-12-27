#!/usr/bin/env python3
"""Offline regression for DLM durable per-bar scan coverage and guarded catch-up."""
import ast
import bisect
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
import threading
import time

src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "vp_poc_screener.py"
tree = ast.parse(src.read_text())
names = {"_dlm_scan_signature", "_dlm_short_history_complete", "dlm_scan", "_dlm_scan_core", "dlm_save", "dlm_load",
         "_dlm_grid", "_dlm_off", "_dlm_shift", "_dlm_streams", "_dlm_stream", "_dlm_hit",
         "_dlm_cu_check", "dlm_catch_up", "dlm_rescan_add", "dlm_rescan_run"}
body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
assert len(body) == len(names)
for n in body:
    n.decorator_list = []
code = compile(ast.Module(body=body, type_ignores=[]), "<offline extracted>", "exec")
bar = 14400 * 120000
stream = {"name": "wick4h", "bar_sec": 14400, "tf": "4h", "thr": .5,
          "models": [1], "alive_bars": 4}
model = {"ver": 3, "trained_to": 1, "streams": [stream], "rule": {"min_bars": 3}}
universe = ["AAA_USDT", "BBB_USDT"]
bad_coins = set()
calls = []
store = {}
write_count = [0]
save_fails = [False]
stale_btc = [False]
block = [None]
def write(path, raw):
    if save_fails[0]:
        raise OSError("mock storage failure")
    write_count[0] += 1
    store.clear()
    store.update(json.loads(raw))
def chart(sym, st, n, t):
    calls.append((sym, st["name"], t))
    if block[0] and sym == "BTC_USDT":
        entered, release = block[0]
        entered.set()
        assert release.wait(3)
    if sym in bad_coins:
        return []
    bs = st["bar_sec"]
    count = 120 if sym == "BTC_USDT" else 3
    end = t - bs * (2 if sym == "BTC_USDT" and stale_btc[0] else 1)
    return [{"time": end - i*bs, "open": 1., "high": 2., "low": .4, "close": 1.2,
             "volume": 10., "bn": 1} for i in reversed(range(count))]
def state():
    return {"orders": [], "trades": [], "loaded": True, "scan": None, "model": model}
g = dict(math=math,hashlib=hashlib, bisect=bisect, json=json, threading=threading, time=time,
         _DLM=state(), _dlm_lock=threading.Lock(), _dlm_scan_active=set(),
         _BNC={}, _bnc_lock=threading.Lock(), DLM_MODEL_VER=3, DLM_BINANCE=True, DLM_BOOST=False, DLM_STATE_FILE="mock", DLM_RESCAN_SEC=(1, 2, 4),
         dlm_model=lambda: model, dlm_coins=lambda: list(universe),
         _dlm_chart=chart, heartbeat=lambda *a: None, log_error=lambda *a: None,
         dlm_candidates4=lambda *a, **k: [{"side": 1, "lv": .5, "atr": .2, "f": [1]}] if len(a[0]) >= k["min_bars"] else [],
         zm_tree_pred=lambda *a: 1., _sl_too_tight=lambda *a: False,
         state_write=write, _state_read_strict=lambda *a: copy.deepcopy(store), _dlm_state_valid=lambda *a: True)
exec(code, g)

# A partial scan saves its successful orders and remembers only missing coins.
bad_coins.add("BBB_USDT")
assert g["dlm_scan"](bar, stream) == ["BBB_USDT"]
assert [x[0] for x in calls] == ["BTC_USDT", "AAA_USDT", "BBB_USDT"]
assert len(store["orders"]) == 1 and store["scan_coverage"]["wick4h:"+str(bar)]["miss"] == ["BBB_USDT"]
g["_DLM"] = state()  # process restarted
g["dlm_load"]()
assert g["_DLM"]["orders"][0]["cu"] is True  # historical order stayed unarmed pending price replay
bad_coins.clear()
calls.clear()
assert g["dlm_scan"](bar, stream, cu=True, only={"BBB_USDT"}) == []
assert [x[0] for x in calls] == ["BTC_USDT", "BBB_USDT"]  # no recomputation of AAA
assert len(store["orders"]) == 2
assert store["scan"]["by"][stream["name"]]["coins"] == 2
# On another restart, completed coverage skips all expensive candle work.
g["_DLM"] = state()
g["dlm_load"]()
calls.clear()
assert g["dlm_scan"](bar, stream, cu=True) == []
assert not calls
# Changed model weights/metadata or universe invalidates prior record.
model["trained_to"] = 2
assert g["dlm_scan"](bar, stream, cu=True) == []
assert [x[0] for x in calls] == ["BTC_USDT", "AAA_USDT", "BBB_USDT"]
calls.clear()
universe.append("CCC_USDT")
assert g["dlm_scan"](bar, stream, cu=True, only={"BBB_USDT"}) == []
assert [x[0] for x in calls] == ["BTC_USDT", "AAA_USDT", "BBB_USDT", "CCC_USDT"]
# Changing the configured research source invalidates previously certified coverage.
g["RESEARCH_SOURCE_BINANCE"] = False
calls.clear()
assert g["dlm_scan"](bar, stream, cu=True) == []
assert len(calls) == len(universe) + 1
g["RESEARCH_SOURCE_BINANCE"] = True
# Structurally short, full young-coin history is a completed no-signal; uncertain short is retried.
model["rule"]["min_bars"] = 4
g["_BNC"][("AAA_USDT", "4h")] = {"full": True, "cols": [[bar-14400]]}
g["_BNC"][("BBB_USDT", "4h")] = {"full": False, "cols": [[bar-14400]]}
calls.clear()
assert g["dlm_scan"](bar, stream, cu=True) == ["BBB_USDT", "CCC_USDT"]
calls.clear()
assert g["dlm_scan"](bar, stream, cu=True) == ["BBB_USDT", "CCC_USDT"]
assert [x[0] for x in calls] == ["BTC_USDT", "BBB_USDT", "CCC_USDT"]
model["rule"]["min_bars"] = 3
# Missing/stale BTC is not success.
calls.clear(); stale_btc[0] = True
future = bar + 14400
assert set(g["dlm_scan"](future, stream, cu=True)) == set(universe)
assert [x[0] for x in calls] == ["BTC_USDT"]
assert "wick4h:"+str(future) not in store["scan_coverage"]
stale_btc[0] = False
# No false in-memory coverage after failed durable write.
save_fails[0] = True
assert set(g["dlm_scan"](future, stream, cu=True)) == set(universe)
assert "wick4h:"+str(future) not in g["_DLM"]["scan_coverage"]
save_fails[0] = False
calls.clear()
assert g["dlm_scan"](future, stream, cu=True) == []
assert len(calls) == len(universe) + 1
# Busy overlapping scanner returns immediately (does not hold _dlm_lock or wait).
next_bar = future + 14400
entered, release = threading.Event(), threading.Event()
block[0] = entered, release
out = []
th = threading.Thread(target=lambda: out.append(g["dlm_scan"](next_bar, stream, cu=True)))
th.start()
assert entered.wait(2)
assert g["dlm_scan"](next_bar, stream) is None
assert g["_dlm_lock"].acquire(timeout=.2)
g["_dlm_lock"].release()
release.set(); th.join(3)
block[0] = None
assert out == [[]]
# Retry queue survives restart and removes completed jobs.
g["dlm_rescan_add"](stream, next_bar, None, now=bar)
assert store["rescan"]
before = write_count[0]
g["dlm_rescan_add"](stream, next_bar, ["BBB_USDT"], now=bar)
assert write_count[0] == before
g["_DLM"] = state()
g["dlm_load"]()
assert g["_DLM"]["rescan"]
# Complete before retry; make wall-time-expiry test deterministic with fake now.
calls.clear()
g["_dlm_hit"] = lambda *a, **k: False
g["dlm_rescan_run"](now=next_bar)
assert store["rescan"] == [] and not calls
# Full catch-up for all three streams once, no redundant scans on second start.
stream2 = dict(stream, name="close2h", bar_sec=7200, tf="2h")
stream3 = dict(stream, name="wick4h_o2", off=7200)
model["streams"] = [stream, stream2, stream3]
g["_DLM"] = state()
calls.clear()
g["dlm_catch_up"](bar)
first = len(calls)
assert first == 12 * (len(universe) + 1)
g["_DLM"] = state(); g["dlm_load"]()
calls.clear()
g["dlm_catch_up"](bar)
assert not calls
# Legacy disk without trustworthy coverage MUST replay once.
store.pop("scan_coverage")
g["_DLM"] = state(); g["dlm_load"]()
calls.clear()
g["dlm_catch_up"](bar)
assert len(calls) == first
# Unknown historical price never arms a restored waiting order; a known clean replay does.
g["_DLM"]["orders"] = [dict(status="OPEN", symbol="AAA_USDT", cu=True, bs=14400)]
o = g["_DLM"]["orders"][0]
g["_dlm_hit"] = lambda *a, **k: None
g["_dlm_cu_check"]()
assert o["cu"] and not o.get("cu_chk")
g["_dlm_hit"] = lambda *a, **k: False
o.pop("cu_retry_t", None)
g["_dlm_cu_check"]()
assert not o.get("cu")
# Exact historical hour coverage is required for a negative touch result.
hit_node = next(n for n in body if n.name == "_dlm_hit")
exec(compile(ast.Module(body=[hit_node], type_ignores=[]), "<hit>", "exec"), g)
o = {"symbol":"AAA_USDT", "t0":bar, "until":bar+14400, "side":1,"lv":.5,"atr":.2,"bs":14400}
def hour(t): return {"time":t,"low":.8,"high":1.1,"open":1.}
g["bn_closed"] = lambda *a: [hour(bar+3600)]  # first closed hour missing
assert g["_dlm_hit"](o, bar+7200, require_complete=True) is None
g["bn_closed"] = lambda *a: [hour(bar),hour(bar+3600)]
# Complete closed history is insufficient while the current hour is forming.
g["binance_klines"]=lambda *a:[]
assert g["_dlm_hit"](o,bar+7200,require_complete=True) is None
g["binance_klines"]=lambda *a:[hour(bar+7200)]
assert g["_dlm_hit"](o,bar+7200,require_complete=True) is False
print("PASS: partial replay only missing coins; durable/fingerprint invalidation; no stale BTC certification; save failure; nonblocking same-bar scan single-flight; persistent retry; 12 catch-up jobs -> 0 expensive scans on restart; old waiting order guard.")
