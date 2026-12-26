"""Offline regressions for the durable Telegram outbox. No bot import, credentials, orders or network.
Run: python tools/winrate/t_outbox_destinations.py [path/to/vp_poc_screener.py]
"""
import ast
import builtins
import glob
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace

SOURCE = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "vp_poc_screener.py"
TREE = ast.parse(SOURCE.read_text())
NAMES = {"_state_lock","state_write","zones_outbox_load","_zones_outbox_save","zones_outbox_loop","_outbox_note",
         "_outbox_dest","_outbox_valid","_outbox_remove","zones_notify","tg_outbox_push"}
NODES = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
CODE = compile(ast.Module(body=NODES,type_ignores=[]),str(SOURCE),"exec")
TOKEN1 = "9001:fake-A"
TOKEN2 = "9002:fake-B"

class Stop(BaseException):
    pass
class EndEvent:
    def set(self): pass
    def clear(self): pass
    def wait(self, timeout=None): raise Stop
def halt(*_):
    raise Stop

class TestOutbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name)/"out.json")
        self.sent = []
        self.logs = []
        self.n = self.boot()

    def boot(self):
        n = dict(os=os,shutil=shutil,re=re,json=json,math=math,threading=threading,time=time,
            _STATE_IO={"locks":{},"guard":threading.Lock()},
            ZONES_OUTBOX_FILE=self.path,_zones_outbox=[],_zones_outbox_lock=threading.Lock(),
            _zones_outbox_event=EndEvent(),_zones_outbox_loaded=[False],_zones_outbox_diag={"key":None,"at":0.},
            TELEGRAM_ENABLED=True, TELEGRAM_ALERTS_ZONES=True,TELEGRAM_BOT_TOKEN=TOKEN1,TELEGRAM_CHAT_ID="17",
            log_error=self.logs.append,requests=SimpleNamespace(post=self.post))
        exec(CODE,n);return n

    def post(self,url,json=None,**kwargs):
        self.sent.append((url, dict(json)))
        return SimpleNamespace(ok=True,status_code=200)

    def run_loop(self,n=None):
        with self.assertRaises(Stop): (n or self.n)["zones_outbox_loop"]()

    def test_concurrent_writers_reload_without_loss(self):
        a,b_started,b_done,go=map(lambda _:threading.Event(),range(4))
        def blocked_open(name,mode="r",*args,**kwargs):
            if threading.current_thread().name=="delayed_writer" and "w" in mode and not a.is_set():
                a.set()
                if not go.wait(4): raise AssertionError("concurrent release timed out")
            return builtins.open(name,mode,*args,**kwargs)
        self.n["open"]=blocked_open
        def second():
            b_started.set();self.n["zones_notify"]("second");b_done.set()
        t1=threading.Thread(target=lambda:self.n["tg_outbox_push"]("first"),name="delayed_writer")
        t2=threading.Thread(target=second)
        t1.start();self.assertTrue(a.wait(3));t2.start();self.assertTrue(b_started.wait(3))
        # Old code: second save completes first; fixed code: second waits for serialized snapshot/commit.
        b_done.wait(.25);go.set();t1.join(3);t2.join(3)
        self.assertFalse(t1.is_alive() or t2.is_alive())
        after=self.boot();self.run_loop(after)
        self.assertEqual([b["text"] for _,b in self.sent],["first","second"])
        self.assertFalse(self.logs)

    def test_mute_and_rotation_and_recipient(self):
        n=self.n
        n["tg_outbox_push"]("private-old",reply_markup={"inline_keyboard":[]},plain=True)
        n["TELEGRAM_ENABLED"]=False;self.run_loop();self.assertEqual(self.sent,[])
        n["TELEGRAM_ENABLED"]=True;n["TELEGRAM_CHAT_ID"]="-91"
        n["zones_notify"]("only-new");self.run_loop()
        self.assertEqual([(b["text"],b["chat_id"]) for _,b in self.sent],[("only-new","-91")])
        n=self.boot();n["TELEGRAM_BOT_TOKEN"]=TOKEN2;self.run_loop(n);self.assertEqual(len(self.sent),1)
        n["TELEGRAM_BOT_TOKEN"]="9001:rotated-fake-token";self.run_loop(n)
        self.assertEqual(self.sent[-1][1]["text"],"private-old")
        self.assertEqual(self.sent[-1][1]["chat_id"],"17")
        self.assertNotIn("parse_mode",self.sent[-1][1]);self.assertIn("reply_markup",self.sent[-1][1])
        for f in glob.glob(self.path+"*"):
            self.assertNotIn("fake-",Path(f).read_text())

    def test_legacy_quarantine_does_not_block_bound(self):
        Path(self.path).write_text(json.dumps([{"text":"unbound-old","t":time.time()}]))
        self.n["tg_outbox_push"]("new");self.run_loop()
        self.assertEqual([b["text"] for _,b in self.sent],["new"])
        self.assertEqual(len(glob.glob(self.path+".unbound-*")),1)
        self.assertFalse(Path(self.path).exists())
        self.assertIn("unbound-old",Path(glob.glob(self.path+".unbound-*")[0]).read_text())

    def test_backlog_not_discarded_on_forbidden(self):
        n=self.n;n["tg_outbox_push"]("hold")
        n["requests"]=SimpleNamespace(post=lambda *a,**kw:SimpleNamespace(ok=False,status_code=403))
        n["time"]=SimpleNamespace(time=time.time,time_ns=time.time_ns,monotonic=time.monotonic,sleep=halt)
        self.run_loop()
        n=self.boot();self.run_loop(n)
        self.assertEqual([b["text"] for _,b in self.sent],["hold"])

    def test_bad_timestamp_does_not_terminate_sender(self):
        n=self.n;n["tg_outbox_push"]("deliver")
        p=Path(self.path+".v2");doc=json.loads(p.read_text())
        doc["items"].insert(0,{"t":"wrong","target":"9001:17","text":"bad"});p.write_text(json.dumps(doc))
        self.run_loop(self.boot())
        self.assertEqual([b["text"] for _,b in self.sent],["deliver"])
        self.assertTrue(glob.glob(str(p)+".invalid-*"))

if __name__ == "__main__":
    unittest.main()
