#!/usr/bin/env python3
"""Offline restart history regression tests. Extract functions only; never start app or exchange."""
import ast
import copy
import json
import math
import os
import re
import sys
import threading
import time
import types
import unittest
from pathlib import Path

NAMES = {"_restart_start_record", "_restart_good_version", "_restart_number",
         "restart_history_status_text", "restart_note_on_start", "api_restarts",
         "_restart_write_note", "stall_restart_check", "self_restart", "_on_sigterm",
         "bot_status_text", "_instance_execv"}

def extract(src):
    tree = ast.parse(src)
    keep = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
    assert {n.name for n in keep} == NAMES
    for n in keep:
        n.decorator_list = []
    return compile(ast.Module(body=keep, type_ignores=[]), "<restart functions>", "exec")

CODE = None

class RestartTests(unittest.TestCase):
    def setUp(self):
        self.disk, self.logs, self.tg = {}, [], []
        self.boot = {}
        self.keepalive = False
        self.n = 10000
        def read(p):
            ans = self.disk.get(p)
            if isinstance(ans, Exception):
                raise ans
            return copy.deepcopy(ans)
        def write(p, value):
            self.disk[p] = copy.deepcopy(value)
        def unlink(p):
            del self.disk[p]
        self.g = dict(os=types.SimpleNamespace(getpid=lambda: 99, unlink=unlink, environ={}),
                      time=time, math=math, re=re, json=json, sys=sys,
                      APP_VERSION="0.99.812", _PROC_START=self.n,
                      RESTART_HISTORY_FILE="history", RESTART_NOTE_FILE="note", RESTART_HISTORY_LIMIT=30,
                      _restart_history=[], _restart_history_error=None, _restart_history_recorded=False,
                      _RESTART_EXEC_TOKEN="", _RESTART_EXEC_ENV="_TOKEN",
                      _RESTART_HANDOVER_TOKEN="", _RESTART_KEEP_EXIT="", _RESTART_KEEP_AT="",
                      _INSTANCE_FD=None, _INSTANCE_ENV="_INSTANCE_TEST",
                      _restart_json_read=read, _restart_json_write=write,
                      _boot_read=lambda: copy.deepcopy(self.boot),
                      _boot_write=lambda x: self.boot.update(x),
                      _under_keepalive=lambda: self.keepalive, BOOT_UPD_SEC=3600, BOOT_FAILS=3,
                      STALL_RESTART=True, STALL_RESTART_LOOPS=("dlm_loop", "bno_loop"),
                      STALL_RESTART_GAP_SEC=10800, LOOP_LABELS={"dlm_loop": "Лимитки", "bno_loop": "Binance"},
                      log_error=self.logs.append,
                      tg_outbox_push=lambda txt, **kw: self.tg.append(txt),
                      jsonify=lambda x: x)
        exec(CODE, self.g)
    def start(self, token="", version=None):
        self.n += 10
        self.g.update(_PROC_START=self.n, _RESTART_EXEC_TOKEN=token, _restart_history=[],
                      _restart_history_error=None, _restart_history_recorded=False)
        if version:
            self.g["APP_VERSION"] = version
        return self.g["_restart_start_record"]()
    def marker(self, why, token="same", pid=99, **kw):
        self.disk["note"] = dict(t=self.n+1, old=self.g["APP_VERSION"], why=why, token=token,
                                 pid=pid, start=self.n, **kw)
    def test_first_start_and_no_double_record(self):
        row = self.start()
        self.assertEqual(row["reason"], "initial")
        self.assertIs(self.g["_restart_start_record"](), row)
        self.assertEqual(len(self.disk["history"]), 1)
        self.assertEqual(self.g["api_restarts"]()["current"], row)
    def test_unknown_keepalive(self):
        self.start()
        self.keepalive = True
        row = self.start()
        self.assertEqual(row["reason"], "unknown")
        self.assertTrue(row["keepalive"])
        self.assertFalse(row["confirmed"])
        self.assertIn("не подтверждена", row["detail"])
    def test_supervisor_signal_code_no_initiator_claim(self):
        self.start()
        self.keepalive=True
        self.g.update(_RESTART_KEEP_EXIT="-9",_RESTART_KEEP_AT=str(self.n+5))
        row=self.start()
        self.assertEqual((row["reason"],row["exit_code"]),("signal",-9))
        self.assertIn("SIGKILL",row["label"])
        self.assertIn("инициатор неизвестен",row["detail"])
        self.assertFalse(row["confirmed"])
    def test_supervisor_numeric_exit_and_stale_evidence(self):
        self.start()
        self.keepalive=True
        self.g.update(_RESTART_KEEP_EXIT="42",_RESTART_KEEP_AT=str(self.n+5))
        row=self.start()
        self.assertEqual((row["reason"],row["exit_code"]),("unknown",42))
        self.assertIn("кодом 42",row["detail"])
        self.g["_RESTART_KEEP_AT"]="1"
        row=self.start()
        self.assertNotIn("exit_code",row)
        self.assertEqual(row["reason"],"unknown")
    def test_handover_marker_exact(self):
        self.start()
        self.keepalive=True
        self.marker("handover",token="abc",pid=12)
        self.g["_RESTART_HANDOVER_TOKEN"]="abc"
        row=self.start()
        self.assertTrue(row["confirmed"])
        self.assertEqual(row["label"],"Передача автозапуску")
    def test_planned_update_precedes_exit_evidence(self):
        self.start()
        self.keepalive=True
        self.g.update(_RESTART_KEEP_EXIT="-9",_RESTART_KEEP_AT=str(self.n+5))
        self.marker("update",detail="auto")
        row=self.start("same")
        self.assertEqual(row["reason"],"update")
        self.assertNotIn("exit_code",row)
    def test_manual(self):
        self.start()
        self.marker("restart")
        row = self.start("same")
        self.assertEqual((row["reason"], row["confirmed"], row["elapsed_sec"]), ("manual", True, 9))
        self.assertNotIn("note", self.disk)
    def test_auto_update(self):
        self.start()
        self.marker("update", detail="auto")
        row = self.start("same", "0.99.813")
        self.assertEqual((row["reason"], row["previous_version"]), ("update", "0.99.812"))
        self.assertIn("GitHub", row["detail"])
        self.assertTrue(row["confirmed"])
    def test_watchdog_specific_loop(self):
        self.start()
        self.marker("stall", detail="bno_loop")
        row = self.start("same")
        self.assertEqual((row["reason"], row["detail"], row["confirmed"]), ("watchdog", "Binance", True))
    def test_leftover_marker_unconfirmed(self):
        self.start()
        self.marker("stall", detail="dlm_loop")
        row = self.start()  # real exec did not carry token
        self.assertEqual(row["reason"], "unknown")
        self.assertFalse(row["confirmed"])
    def test_pid_mismatch(self):
        self.start()
        self.marker("restart", pid=12)
        self.assertEqual(self.start("same")["reason"], "unknown")
    def test_legacy_marker_not_proof(self):
        self.disk["note"] = {"t": self.n, "old": "0.99.811", "why": "update"}
        row = self.start()
        self.assertEqual(row["reason"], "unknown")
        self.assertEqual(row["previous_version"], "0.99.811")
        self.assertFalse(row["confirmed"])
    def test_observed_sigterm_no_claim_initiator(self):
        self.start()
        self.marker("signal", token=None)
        row = self.start()
        self.assertEqual(row["reason"], "signal")
        self.assertIn("неизвестен", row["detail"])
        self.assertFalse(row["confirmed"])
    def test_unrelated_signal_marker(self):
        self.start()
        self.disk["note"] = {"why": "signal", "t": self.n+1, "start": 12}
        self.assertEqual(self.start()["reason"], "unknown")
    def test_rollback_precedence(self):
        self.start()
        self.marker("update", detail="auto")
        self.boot = {"rolled": dict(t=self.n, **{"from": "0.99.813", "to": "0.99.812"})}
        row = self.start("same")
        self.assertEqual((row["reason"], row["previous_version"], row["confirmed"]), ("rollback", "0.99.813", True))
    def test_old_rollback_not_current_cause(self):
        self.start()
        self.boot = {"rolled": dict(t=1, **{"from": "0.99.813", "to": "0.99.812"})}
        self.assertEqual(self.start()["reason"], "unknown")
    def test_history_bound(self):
        for _ in range(42):
            self.start()
        self.assertEqual(len(self.disk["history"]), 30)
        self.assertEqual(self.disk["history"][0]["t"], self.n)
        self.assertGreater(self.disk["history"][0]["t"], self.disk["history"][-1]["t"])
    def test_corrupt_history_is_preserved(self):
        self.disk["history"] = "bad"
        row = self.start()
        self.assertEqual(row["reason"], "unknown")
        self.assertEqual(self.disk["history"], "bad")
        self.assertFalse(self.g["api_restarts"]()["ok"])
    def test_failed_write_exposes_current(self):
        def fail(*a): raise OSError("disk")
        self.g["_restart_json_write"] = fail
        row = self.start()
        self.assertEqual(self.g["api_restarts"]()["current"], row)
        self.assertFalse(self.g["api_restarts"]()["ok"])
    def test_notification_and_status_reason(self):
        self.start()
        self.marker("stall", detail="bno_loop")
        self.g.update(_PROC_START=self.n+10, _RESTART_EXEC_TOKEN="same",
                      _restart_history_recorded=False)
        self.g["restart_note_on_start"]()
        self.assertTrue(any("Сторож зависаний: Binance" in msg for msg in self.tg))
        self.g.update(_zones_lock=threading.Lock(), ZONES={"zones":[]}, _zones_outbox_lock=threading.Lock(),
                      _zones_outbox=[], _outbox_dest=lambda *a: None, TELEGRAM_BOT_TOKEN=None,
                      TELEGRAM_CHAT_ID=None, AUTOTRADE_ENABLED_NEURO=False,
                      AUTOTRADE_ENABLED_SNR=False, AUTOTRADE_ENABLED_PRV=False,
                      AUTOTRADE_ENABLED_ZONES=False, AUTOTRADE_DRY_RUN=True,
                      _entry_mode_status=lambda **kw: ({},{},{}), trade_guard_status=lambda: {"status":"unknown"})
        self.assertIn("Сторож зависаний: Binance", self.g["bot_status_text"]())
    def test_watchdog_caller_preserves_loop(self):
        calls = []
        self.g["self_restart"] = lambda *a, **kw: calls.append((a,kw))
        self.assertEqual(self.g["stall_restart_check"]([dict(name="bno_loop",label="Binance",silent_min=16)],now=20000), "bno_loop")
        self.assertEqual(calls, [(("stall",3),{"detail":"bno_loop"})])
    def setup_restart(self, saved):
        calls, targets = [], []
        g = self.g
        g.update(_SELF_RESTART_SCHEDULE=threading.Lock(), _SELF_RESTART_LOCK=threading.Lock(),
                 threading=types.SimpleNamespace(Thread=lambda target,daemon: types.SimpleNamespace(start=lambda: targets.append(target))),
                 exchange_quiesce=lambda *a,**k: True, _exchange_resume=lambda: calls.append("resume"),
                 save_everything_before_exit=lambda **kw: calls.append("save") or saved,
                 EXCH_QUIET_SEC=1, time=types.SimpleNamespace(sleep=lambda sec: None,time=lambda: self.n))
        g["os"].listdir=lambda p: []
        g["os"].urandom=lambda n: b"a"*n
        def execv(*a):
            calls.append("exec")
            assert g["os"].environ["_TOKEN"] == "61"*16
            raise OSError("test failed exec")
        g["os"].execv=execv
        g["_restart_write_note"]=lambda *a: calls.append(("note",a)) or True
        return calls, targets
    def test_failed_exec_clears_token_and_resumes(self):
        calls, targets=self.setup_restart(True)
        self.g["self_restart"]("restart")
        self.assertEqual(calls, [])
        with self.assertRaises(OSError): targets[0]()
        self.assertEqual(calls[0], "save")
        self.assertEqual(calls[1][0], "note")
        self.assertEqual(calls[2:], ["exec", "resume"])
        self.assertNotIn("_TOKEN", self.g["os"].environ)
    def test_deferred_stop_no_marker(self):
        calls, targets=self.setup_restart(False)
        self.g["self_restart"]("restart")
        targets[0]()
        self.assertEqual(calls, ["save", "resume"])
        self.assertNotIn("_TOKEN", self.g["os"].environ)
    def test_sigterm_note_after_saves(self):
        calls=[]
        self.g.update(_XOP={"lock": threading.Lock()},
                      save_everything_before_exit=lambda **kw: calls.append("save") or True,
                      _restart_write_note=lambda *a: calls.append("note"),
                      boot_clear=lambda: calls.append("clear"))
        self.g["os"]._exit=lambda code: (_ for _ in ()).throw(SystemExit(code))
        with self.assertRaises(SystemExit): self.g["_on_sigterm"](15,None)
        self.assertEqual(calls, ["save","note"])


def run(src):
    global CODE
    CODE = extract(src)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RestartTests)
    return unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()

if __name__ == "__main__":
    sys.exit(0 if run(Path(sys.argv[1]).read_text()) else 1)
