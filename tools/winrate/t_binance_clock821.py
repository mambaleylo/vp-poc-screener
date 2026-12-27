"""Offline Binance transport timing/protection regression. No bot import, credentials, network or disk state.
python3 tools/winrate/t_binance_clock821.py vp_poc_screener.py
"""
import ast
import concurrent.futures
import hashlib
import hmac
import json
from pathlib import Path
import sys
import threading
import types
import unittest
import urllib.parse

src = Path(sys.argv.pop(1) if len(sys.argv) > 1 else "vp_poc_screener.py").read_text()
tree = ast.parse(src)
names = {"BNF_BASE", "BNF_SYNC_SEC", "_BNF", "_BNF_TL", "_bnf_clock_lock", "_BNF_CLOCK"}
defs = {"_bnf_uptime", "bnf_time_sync", "bnf_req", "BinanceError", "bnf_transient", "bnf_err_ru"}
MODULE = compile(ast.fix_missing_locations(ast.Module(body=[n for n in tree.body if
    (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in defs)
    or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets))],
    type_ignores=[])), "<isolated signed transport>", "exec")
ROOT = "https://fapi.binance.com"
NOW = 1800000000000

class Clock:
    CLOCK_BOOTTIME = 7
    def __init__(self):
        self.ms = 100000
        self.wall_shift = 0
        self.sleep_ms = 0
    def clock_gettime(self, n):
        assert n == self.CLOCK_BOOTTIME
        return self.ms / 1000
    def monotonic(self):
        return (self.ms - self.sleep_ms) / 1000
    def time(self):
        return (NOW + self.ms + self.wall_shift) / 1000

class Reply:
    def __init__(self, status, body):
        self.status_code, self.j, self.text = status, body, json.dumps(body)
    def json(self):
        return self.j
    def raise_for_status(self):
        if self.status_code != 200:
            raise OSError("fake HTTP error")

class Transport:
    utils = types.SimpleNamespace(quote=urllib.parse.quote)
    def __init__(self, clock):
        self.clock = clock
        self.probes, self.calls, self.health, self.log = [], [], [], []
        self.outbound = self.inbound = self.signed_lag = 0
        self.script = []
        self.probe_fault = None
        self.probe_hook = self.send_hook = None
    def get(self, url, timeout):
        assert url == ROOT + "/fapi/v1/time"
        self.probes.append(url)
        if self.probe_hook:
            self.probe_hook()
        if self.probe_fault:
            if isinstance(self.probe_fault, Exception): raise self.probe_fault
            return self.probe_fault
        self.clock.ms += self.outbound
        reply = Reply(200, {"serverTime": NOW + self.clock.ms})
        self.clock.ms += self.inbound
        return reply
    def request(self, method, url, headers=None, timeout=None):
        parts = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parts.query)
        self.calls.append((method, parts.path, query))
        if self.send_hook:
            self.send_hook()
        self.clock.ms += self.signed_lag
        if self.script:
            action = self.script.pop(0)
            if isinstance(action, Exception): raise action
            return action
        if "timestamp" not in query:
            return Reply(200, {"public": True})
        query_str, sep, signature = parts.query.rpartition("&signature=")
        assert sep and signature == hmac.new(b"fictional", query_str.encode(), hashlib.sha256).hexdigest()
        assert headers == {"X-MBX-APIKEY": "fixture"}
        stamp = int(query["timestamp"][0])
        span = int(query["recvWindow"][0])
        assert span == 10000
        drift = NOW + self.clock.ms - stamp
        if drift <= -1000 or drift > span:
            return Reply(400, {"code": -1021, "msg": "outside of recvWindow"})
        return Reply(200, {"ok": True})

BAD = Reply(400, {"code": -1021, "msg": "outside of recvWindow"})
class Checks(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.io = Transport(self.clock)
        self.ns = {"threading": threading, "time": self.clock, "hmac": hmac, "hashlib": hashlib,
                   "requests": self.io, "log_error": self.io.log.append, "_network_signed_result": self.io.health.append,
                   "RETRYABLE_NETWORK_EXCEPTIONS": (OSError,), "BINANCE_API_KEY": "fixture", "BINANCE_API_SECRET": "fictional",
                   "BNF_TRANSIENT_CODES": (-1007, -1001)}
        exec(MODULE, self.ns)
        self.err = self.ns["BinanceError"]
    def req(self, method="GET", **kwargs):
        return self.ns["bnf_req"](method, "/fapi/v1/order", {"symbol":"DEMOUSDT", "id":"a b"}, **kwargs)
    def accepted(self, method="GET"):
        self.assertEqual(self.req(method), {"ok": True})
    def test_a_asymmetric_four_second_probe(self):
        self.io.outbound = 4000
        self.accepted()
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,1))
    def test_b_forward_wall_jump_first_request_needs_no_retry(self):
        self.accepted()
        self.clock.wall_shift += 105000
        self.accepted()
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,2))
    def test_c_backward_wall_jump_first_request_needs_no_retry(self):
        self.accepted()
        self.clock.wall_shift -= 105000
        self.accepted()
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,2))
    def test_d_suspend_does_not_freeze_timestamp(self):
        self.accepted()
        self.clock.sleep_ms = 120000; self.clock.ms += 120000
        self.accepted()
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,2))
    def test_e_failed_probe_must_not_poison_good_sample(self):
        self.accepted()
        self.clock.ms += 301000
        self.clock.wall_shift = -1000000
        self.io.probe_fault = Reply(200, {"serverTime": -27})
        self.accepted()
        self.assertEqual(len(self.io.probes), 2)
        self.assertTrue(self.io.log)
    def test_f_concurrent_refresh_is_singleflight(self):
        enter = threading.Event(); release = threading.Event()
        def hook():
            enter.set(); self.assertTrue(release.wait(2))
        self.io.probe_hook = hook
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(self.req) for _ in range(8)]
            self.assertTrue(enter.wait(2))
            release.set()
            self.assertTrue(all(f.result() == {"ok":True} for f in futures))
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,8))
    def test_g_two_rejections_exposed(self):
        self.accepted()
        self.io.script = [BAD, BAD]
        with self.assertRaises(self.err) as got: self.req()
        self.assertEqual(got.exception.code, -1021)
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(2,3))
    def test_h_write_unknown_no_replay(self):
        self.io.script = [OSError("read timed out")]
        with self.assertRaises(self.err) as got: self.req("POST")
        self.assertTrue(self.ns["bnf_transient"](got.exception))
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,1))
    def test_i_write_after_definite_rejection_keeps_identity(self):
        self.accepted(); self.io.outbound = 20
        self.io.script = [BAD]
        self.accepted("POST")
        prev, new = self.io.calls[-2:]
        self.assertEqual((prev[:2],prev[2]["id"],prev[2]["symbol"]),(new[:2],new[2]["id"],new[2]["symbol"]))
        self.assertNotEqual(prev[2]["timestamp"],new[2]["timestamp"])
        self.assertNotEqual(prev[2]["signature"],new[2]["signature"])
        self.assertEqual(len(self.io.calls),3)
    def test_j_server_error_never_replays_write(self):
        self.io.script = [Reply(503, {"code":-1021,"msg":"ambiguous response"})]
        with self.assertRaises(self.err) as got: self.req("POST")
        self.assertEqual(got.exception.status,503)
        self.assertTrue(self.ns["bnf_transient"](got.exception))
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(1,1))
    def test_k_public_timeout_has_no_clock_probe_or_retry(self):
        self.io.script = [OSError("read timed out")]
        with self.assertRaises(self.err): self.req(signed=False)
        self.assertEqual((len(self.io.probes),len(self.io.calls),len(self.io.health)),(0,1,0))
    def test_l_concurrent_definite_rejections_share_new_sample(self):
        self.accepted()
        n = 5; barrier = threading.Barrier(n); state = threading.local()
        def stale():
            if not getattr(state,"first",True): return
            state.first = False; barrier.wait(3)
        self.io.send_hook = stale
        old_request = self.io.request
        def wrapped(method,url,**kwargs):
            prior = getattr(state,"first",True)
            result = old_request(method,url,**kwargs)
            return BAD if prior else result
        self.io.request = wrapped
        with concurrent.futures.ThreadPoolExecutor(max_workers=n) as pool:
            futures = [pool.submit(self.req) for _ in range(n)]
            self.assertTrue(all(f.result() == {"ok":True} for f in futures))
        self.assertEqual((len(self.io.probes),len(self.io.calls)), (2,1+2*n))
    def test_m_public_probe_failure_does_not_block_protection(self):
        self.io.probe_fault = OSError("time endpoint unavailable")
        self.accepted("POST")
        self.accepted()
        self.assertEqual(len(self.io.probes),1)
        self.assertTrue(self.io.log)
    def test_n_failed_resync_does_not_resubmit_mutation(self):
        self.accepted(); self.io.probe_fault = OSError("unavailable")
        self.io.script = [BAD]
        with self.assertRaises(self.err) as got: self.req("DELETE")
        self.assertEqual(got.exception.code,-1021)
        self.assertEqual([x[0] for x in self.io.calls],["GET","DELETE"])
    def test_o_real_network_delay_beyond_window_is_not_hidden(self):
        self.io.signed_lag = 11000
        with self.assertRaises(self.err) as got: self.req()
        self.assertEqual(got.exception.code,-1021)
        self.assertEqual(len(self.io.calls),2)
    def test_p_slow_probe_reported_does_not_replace_good_sample(self):
        self.accepted(); self.clock.ms += 301000
        self.io.outbound = 6500; self.clock.wall_shift = -600000
        self.accepted()
        self.assertTrue(self.io.log)
        self.assertEqual((len(self.io.probes),len(self.io.calls)),(2,2))
    def test_q_unrelated_rejection_not_retried(self):
        self.io.script = [Reply(400, {"code":-2019,"msg":"margin"})]
        with self.assertRaises(self.err) as got: self.req("POST")
        self.assertEqual(got.exception.code, -2019); self.assertEqual(len(self.io.calls),1)

if __name__ == "__main__":
    unittest.main()
