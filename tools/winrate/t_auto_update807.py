#!/usr/bin/env python3
"""Regression for immutable automatic-update SHA; no network, exchange, real restart, or app import."""
import ast
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "vp_poc_screener.py"
OLD = "--expect-old" in sys.argv
src = SRC.read_text()
tree = ast.parse(src)
names = {"self_update_url", "self_update_download", "auto_update_check", "_file_version"}
mod = ast.Module(body=[n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in names)
    or (isinstance(n, ast.Assign) and any(isinstance(t,ast.Name) and t.id == "_UPDATE_INSTALL_LOCK" for t in n.targets))],
    type_ignores=[])
app_version = "0.99.806"
next_version = "0.99.807"
A = "a" * 40
B = "b" * 40
API = "https://api.github.com/repos/example/vp/commits/main"
RAW = "https://raw.githubusercontent.com/example/vp/{sha}/vp_poc_screener.py"
BRANCH = RAW.format(sha="main")


def code(version, invalid=False):
    return ('APP_VERSION = "' + version + '"\n# app.run(\n#' + 'x'*100100 + '\n' + ('def :' if invalid else '')).encode()


class Reply:
    def __init__(self, status=200, text="", content=b""):
        self.status_code, self.text, self.content = status, text, content

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError("HTTP " + str(self.status_code))


def fixture(tmp, replies, bad=None):
    calls, events = [], []
    me = Path(tmp) / "bot.py"
    me.write_bytes(code(app_version))
    q = list(replies)
    def get(url, **kw):
        calls.append(url)
        assert q, ("unexpected request", url)
        expected, reply = q.pop(0)
        assert url == expected, (url, expected)
        if isinstance(reply, Exception):
            raise reply
        return reply
    boot = {"bad": bad}
    g = {"re": re, "os": os, "shutil": shutil, "time": time, "threading": threading, "APP_VERSION": app_version,
         "SELF_UPDATE_API": API, "SELF_UPDATE_RAW_AT": RAW, "SELF_UPDATE_URL": BRANCH,
         "__file__": str(me), "requests": SimpleNamespace(get=get),
         "_auto_upd": {"sha": None, "t": None, "err": None},
         "_boot_read": lambda: dict(boot), "_boot_write": lambda d: boot.update(d),
         "tg_outbox_push": lambda msg: events.append(("tg", msg)),
         "zones_save": lambda: events.append(("save",)),
         "self_restart": lambda *args, **kw: events.append(("restart", *args))}
    exec(compile(mod, str(SRC), "exec"), g)
    return g, me, calls, events, q


def run(replies, check, bad=None):
    with tempfile.TemporaryDirectory() as tmp:
        g, me, calls, events, q = fixture(tmp, replies, bad)
        check(g, me, calls, events)
        assert not q, q


if OLD:
    def reproduce(g, me, calls, events):
        assert g["auto_update_check"]() is None
        assert g["_auto_upd"]["sha"] == A
        assert g["auto_update_check"]() is None
        assert me.read_bytes() == code(app_version) and not events
    run([(API, Reply(text=A)), (API, Reply(status=503)), (BRANCH, Reply(content=code(app_version))),
         (API, Reply(text=A))], reproduce)
    print("REPRODUCED v806: stale fallback incorrectly marked new SHA seen")
    raise SystemExit(0)


def success(g, me, calls, events):
    assert g["auto_update_check"]() == next_version
    assert g["_auto_upd"]["sha"] == A
    assert me.read_bytes() == code(next_version)
    assert Path(str(me)+".bak").read_bytes() == code(app_version)
    assert [x[0] for x in events] == ["tg", "save", "restart"]
    assert calls == [API, RAW.format(sha=A)]


run([(API, Reply(text=A)), (RAW.format(sha=A), Reply(content=code(next_version)))], success)


def retry(g, me, calls, events):
    try:
        g["auto_update_check"]()
    except RuntimeError:
        pass
    else:
        raise AssertionError("failed or invalid exact file accepted")
    assert g["_auto_upd"]["sha"] is None and not events
    assert me.read_bytes() == code(app_version) and not Path(str(me)+".bak").exists()
    assert g["auto_update_check"]() == next_version
    assert g["_auto_upd"]["sha"] == A
    assert [x[0] for x in events] == ["tg", "save", "restart"]
    assert me.read_bytes() == code(next_version)


for bad_response in (Reply(status=503), Reply(content=b"truncated"), Reply(content=code(next_version, True)), TimeoutError("offline")):
    run([(API, Reply(text=A)), (RAW.format(sha=A), bad_response),
         (API, Reply(text=A)), (RAW.format(sha=A), Reply(content=code(next_version)))], retry)


def unchanged(g, me, calls, events):
    assert g["auto_update_check"]() is None
    assert g["_auto_upd"]["sha"] == A
    assert g["auto_update_check"]() is None
    assert me.read_bytes() == code(app_version) and not events
    assert not Path(str(me)+".bak").exists()


run([(API, Reply(text=A)), (RAW.format(sha=A), Reply(content=code(app_version))), (API, Reply(text=A))], unchanged)
run([(API, Reply(text=A)), (RAW.format(sha=A), Reply(content=code(next_version))), (API, Reply(text=A))], unchanged, bad=next_version)


def next_commit(g, me, calls, events):
    assert g["auto_update_check"]() is None
    assert g["_auto_upd"]["sha"] == A
    assert g["auto_update_check"]() == next_version
    assert g["_auto_upd"]["sha"] == B
    assert me.read_bytes() == code(next_version)


run([(API, Reply(text=A)), (RAW.format(sha=A), Reply(content=code(app_version))),
     (API, Reply(text=B)), (RAW.format(sha=B), Reply(content=code(next_version)))], next_commit)


def manual(g, me, calls, events):
    assert g["self_update_download"]() == next_version
    assert me.read_bytes() == code(next_version)
    assert not events  # caller remains responsible for notification/restart


run([(API, Reply(status=503)), (BRANCH, Reply(content=code(next_version)))], manual)
print("PASS: immutable SHA, failed/download/compile retry, same-version no restart, bad-version guard, next commit, existing manual fallback")
