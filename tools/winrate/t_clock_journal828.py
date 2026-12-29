"""Actual clock/transport and journal entry points, entirely mocked."""
import ast
import math
import re
import threading
import unittest
from collections import deque
import t_binance_clock821 as old

# Reuse the original transport fixtures, not the production bot.
names = {"_NETWORK_ERROR_MARKERS", "_ERR_MODULES", "_ERR_PROCESS", "_ERR_CAUSES",
         "_ERR_MODE_LABELS", "_LVL_INFO", "_LVL_WARN", "_journal_known_outcome",
         "_errors_with_ru", "log_level", "error_to_russian", "log_error",
         "_journal_network_recovered"}
nodes = [n for n in old.tree.body if
         (isinstance(n, ast.FunctionDef) and n.name in names) or
         (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets))]
code = compile(ast.Module(body=nodes, type_ignores=[]), "<clock journal>", "exec")
BAD = "binance time sync: неподтверждённое время сервера или ответ дольше 5 с"
NET = "binance time sync: Read timed out"
ORDER = "dlm binance adopt: Binance -1021: Timestamp for this request is outside of the recvWindow."
UNSAFE = "binance time sync: emergency SL placement ALSO failed: Read timed out"

class Journal(unittest.TestCase):
    def setUp(self):
        self.fixture = old.Checks()
        self.fixture.setUp()
        self.g = self.fixture.ns
        self.io = self.fixture.io
        self.clock = self.fixture.clock
        self.rows = deque(maxlen=30)
        self.g.update(math=math, re=re, state_lock=threading.Lock(),
                      STATE={"errors": self.rows}, _BN_ERRORS=deque(maxlen=400), _network_note=lambda _:None)
        exec(code,self.g)

    def log(self,msg):
        self.g["log_error"](msg)
        self.clock.ms += 100
        return self.rows[-1]

    def test_exact_screenshot_is_warning_and_old_row_projected(self):
        self.assertEqual(self.g["log_level"](BAD),"warn")
        self.assertEqual(self.g["log_level"](ORDER),"error")
        self.assertEqual(self.g["log_level"](UNSAFE),"error")
        old_row = {"msg":BAD,"lvl":"error","t":self.clock.time()-10,"ru":"old"}
        self.assertEqual(self.g["_errors_with_ru"]([old_row])[0]["lvl"],"warn")
        self.assertEqual(old_row["lvl"],"error")

    def test_slow_probe_then_fresh_valid_probe(self):
        self.fixture.accepted()
        sample = self.g["_BNF_CLOCK"]["sample"]
        self.clock.ms += 301000
        self.io.outbound = 6500
        self.fixture.accepted() # uses the prior sample, no added POST/GET
        row = self.rows[-1]
        self.assertEqual(row["msg"], BAD)
        self.assertEqual(row["lvl"],"warn")
        self.assertIs(self.g["_BNF_CLOCK"]["sample"],sample)
        self.assertNotIn("resolved_t",row)
        self.io.outbound = 20
        self.fixture.accepted() # cooldown, no probe, no false resolution
        self.assertNotIn("resolved_t",row)
        self.clock.ms += 5100
        self.fixture.accepted()
        self.assertEqual(row["resolution"],"clock")
        self.assertEqual(len(self.io.probes),3)
        self.assertEqual(len(self.io.calls),4)
        self.assertGreater(row["resolved_t"],row["t"])

    def test_only_matching_probe_warning_and_old_exact_error_recover(self):
        row = self.log(BAD); row["lvl"]="error"
        net = self.log(NET)
        other = [self.log(x) for x in (ORDER, UNSAFE, "binance 1m TESTUSDT: Read timed out",
                                      "dlm binance positions: Read timed out",
                                      "binance time sync: 401 Client Error")]
        self.io.outbound=10
        self.fixture.accepted()
        for x in (row,net):
            self.assertEqual(x["resolution"],"clock")
        for x in other:
            self.assertNotIn("resolved_t",x)

    def test_failed_sample_and_cached_sample_never_confirm(self):
        self.fixture.accepted()
        row=self.log(BAD)
        self.fixture.accepted()
        self.assertNotIn("resolved_t",row)
        self.clock.ms += 301000
        self.io.probe_fault = old.Reply(200,{"serverTime":-1})
        self.fixture.accepted()
        self.assertNotIn("resolved_t",row)
        self.assertNotIn("resolved_t",self.rows[-1])

    def test_real_rejection_cannot_be_cleared_by_fresh_clock(self):
        row=self.log(ORDER)
        self.fixture.accepted()
        self.io.script=[old.BAD,old.BAD]
        with self.assertRaises(self.fixture.err) as got:
            self.fixture.req("POST")
        self.assertEqual(got.exception.code,-1021)
        self.assertNotIn("resolved_t",row)
        self.assertEqual(len(self.io.calls),3)

    def test_diagnostic_failure_does_not_change_timestamp(self):
        row = self.log(BAD)
        self.g["_journal_network_recovered"]=lambda *a: (_ for _ in ()).throw(RuntimeError("fixture"))
        self.fixture.accepted()
        self.assertNotIn("resolved_t",row)
        self.assertEqual(len(self.io.calls),1)

    def test_does_not_resolve_concurrent_newer_or_future_rows(self):
        row=self.log(BAD)
        def during():
            self.clock.ms+=100
            self.log(BAD)
        self.io.probe_hook=during
        self.fixture.accepted()
        self.assertEqual(row["resolution"],"clock")
        self.assertNotIn("resolved_t",self.rows[-1])

if __name__=="__main__": unittest.main()
