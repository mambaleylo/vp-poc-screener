"""Regression tests for network alert debounce; no exchange or Telegram calls."""
import ast, math
from collections import deque
from pathlib import Path
import re
import sys
import threading
import time
from types import SimpleNamespace

src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "vp_poc_screener.py"
tree = ast.parse(src.read_text())
names = {"_NETWORK_ERROR_MARKERS", "_network_error_lock", "_network_public", "_network_private",
         "_NETWORK_LABELS", "_network_service", "_network_note", "_network_probe",
         "_network_check", "_network_signed_result", "_LVL_INFO", "_LVL_WARN", "_journal_known_outcome", "log_level"}
nodes = [n for n in tree.body if
         (isinstance(n, ast.FunctionDef) and n.name in names) or
         (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets))]
out = []
ns = dict(deque=deque, threading=threading, time=time, re=re, math=math,
          TELEGRAM_ALERTS_NETWORK=True, NETWORK_ALERT_THRESHOLD=5, NETWORK_ALERT_WINDOW_SEC=600,
          NETWORK_ALERT_CONFIRM_SEC=120, BNF_BASE="https://fapi.binance.com", GATE_BASE="https://api.gateio.ws/api/v4",
          send_telegram=lambda msg, category: out.append((msg, category)))
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(src), "exec"), ns)
note, check, private = ns["_network_note"], ns["_network_check"], ns["_network_signed_result"]
def reset():
    ns["_network_public"].clear()
    ns["_network_private"].update(first=None, last=None, count=0, alerted=False)
    ns["TELEGRAM_ALERTS_NETWORK"] = True
    out.clear()
def burst(service="Binance", now=0):
    for _ in range(5):
        note(f"{service} Read timed out", now=now)

# A huge concurrent burst should not itself send anything.
reset()
burst()
for _ in range(100):
    note("Binance ConnectionError", now=0)
assert not out
check(now=0, probe=lambda _: True)
assert not out and not ns["_network_public"]
# Two failed probes, then recovery: still silent.
reset()
burst()
for t in (0, 60):
    check(now=t, probe=lambda _: False)
assert not out
check(now=120, probe=lambda _: True)
assert not out
# Even three failed checks close together do not qualify.
reset()
burst()
for t in (0, 1, 2, 119):
    check(now=t, probe=lambda _: False)
assert not out
check(now=120, probe=lambda _: False)
assert len(out) == 1 and "Binance" in out[0][0]
for t in (180, 1800, 3600):
    check(now=t, probe=lambda _: False)
assert len(out) == 1
check(now=3660, probe=lambda _: True)
assert len(out) == 2 and "восстановлено" in out[-1][0]
# A separate outage can notify again, without stale counts.
burst(now=4000)
for t in (4000, 4060, 4120):
    check(now=t, probe=lambda _: False)
assert len(out) == 3
# Count service independently; unrelated failures are only log entries.
reset()
for _ in range(10):
    note("telegram network: ConnectionError Binance", now=0)
    note("GitHub не ответил: ConnectionError", now=0)
    note("ConnectionError unknown", now=0)
assert not ns["_network_public"]
for _ in range(4):
    note("Binance ConnectionError", now=0)
    note("Gate ConnectionError", now=0)
check(now=0, probe=lambda _: False)
assert not out and all(not s["active"] for s in ns["_network_public"].values())
note("Gate ConnectionError", now=1)
for t in (1, 61, 121):
    check(now=t, probe=lambda service: service != "gate")
assert len(out) == 1 and "Gate" in out[0][0] and "позиции" not in out[0][0]
# Signed transport tracks actual consecutive failures, not successful traffic.
reset()
for t in (0, 60, 120):
    private(False, now=t)
    private(True, now=t + 1)
assert not out
for t in (200, 260, 320):
    private(False, now=t)
assert len(out) == 1 and "API счёта" in out[0][0]
burst(now=320)
for t in (320, 380, 440):
    check(now=t, probe=lambda _: False)
assert len(out) == 1  # no duplicate public Binance alert while private outage is active
private(True, now=441)
assert len(out) == 2
check(now=442, probe=lambda _: True)
assert len(out) == 2
# Old attempts do not manufacture an incident after long inactivity.
reset()
private(False, now=0)
private(False, now=1)
private(False, now=1000)
assert not out
ns["TELEGRAM_ALERTS_NETWORK"] = False
burst()
private(False, now=2000)
check(now=2000, probe=lambda _: False)
assert not out and not ns["_network_public"]
# Critical stop warnings stay errors, even when they contain a network timeout.
for text in ("emergency SL placement ALSO failed: Read timed out",
             "reconcile: missing SL, auto-heal retry failed: Read timed out",
             "old SL cancelled but new breakeven SL failed: ConnectionError"):
    assert ns["log_level"](text) == "error", text
assert ns["log_level"]("Binance Read timed out") == "warn"
# Probe validates real price payload instead of accepting an arbitrary HTTP 200.
class Response:
    def __init__(self, data):
        self.data = data
    def raise_for_status(self):
        pass
    def json(self):
        return self.data
for service, data in (("binance", {"symbol":"BTCUSDT", "price":"123"}),
                      ("gate", [{"contract":"BTC_USDT", "last":"123"}])):
    ns["requests"] = SimpleNamespace(get=lambda *a, **k: Response(data))
    assert ns["_network_probe"](service)
    ns["requests"] = SimpleNamespace(get=lambda *a, **k: Response({"bad": "body"}))
    assert not ns["_network_probe"](service)
assert all(cat == "network" for _, cat in out)
print("network incident tests passed (offline, no trading/API calls)")
