"""Offline resource regressions against the actual app functions (v0.99.804).
Run: python tools/winrate/t_perf_workers804.py [path/to/vp_poc_screener.py]
The app is never imported and no market, network, account or real subprocess is used.
"""
import ast
from concurrent.futures import (ThreadPoolExecutor, TimeoutError, as_completed,
                                wait, FIRST_COMPLETED)
from pathlib import Path
import sys, threading, time, math, tempfile, os, subprocess
from unittest.mock import patch

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "vp_poc_screener.py"
root = ast.parse(SRC.read_text())
functions = {n.name: n for n in root.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

def extracted(names, **g):
    exec(compile(ast.Module(body=[functions[n] for n in names], type_ignores=[]), "<app functions>", "exec"), g)
    return g

# Exercise actual calc_run entry with injected process-launch failures, verify
# fallback output, busy counter and recovery when the failure threshold resets.
class Proc:
    def __init__(self):
        self.killed = False
    def poll(self):
        return 0 if self.killed else None

attempts = []
killed = []
def spawn_fail():
    attempts.append(1)
    raise OSError("mock Popen failure")
def kill(p):
    assert not p.killed
    p.killed = True
    killed.append(p)

calc = extracted(
    ["NeuroCancelled", "_CalcWorkerDied", "_calc_acquire", "_calc_release", "calc_limit",
     "calc_apply_limit", "calc_boost", "calc_run", "_calc_spawn"],
    _calc_busy=0, _calc_pool=[], _calc_cond=threading.Condition(), _calc_boost=set(),
    CALC_WORKERS=3, CALC_WORKERS_BOOST=8, CALC_FUNCS=("square",),
    _calc_spawn=spawn_fail, _calc_kill=kill, _calc_exchange=lambda proc, fn, kw: kw["x"]**2,
    _CALC_FN_MODULE={"square":"test"}, _calc_busy_by={}, _calc_failures=0,
    _calc_stats={"tasks":0,"fallbacks":0,"restarts":0}, square=lambda x:x*x,
    neuro_check_cancel=lambda:None, log_error=lambda _:None,
    os=os, sys=sys, __file__=__file__,
)
# extracted _calc_spawn is overwritten only for the mocked entry tests.
original_spawn = calc["_calc_spawn"]
calc["_calc_spawn"] = spawn_fail
for x in range(4):
    assert calc["calc_run"]("square", {"x":x}) == x*x
    assert calc["_calc_busy"] == 0
assert len(attempts) == 3 and calc["_calc_stats"]["fallbacks"] == 3
calc["_calc_failures"] = 2
calc["_calc_spawn"] = Proc
assert calc["calc_run"]("square", {"x":7}) == 49
assert calc["_calc_busy"] == 0 and len(calc["_calc_pool"]) == 1
assert calc["_calc_stats"]["tasks"] == 1 and calc["_calc_busy_by"]["test"] == 0
assert calc["_calc_failures"] == 0
fallbacks_before = calc["_calc_stats"]["fallbacks"]
normal_exchange = calc["_calc_exchange"]
def dead_worker(*_): raise calc["_CalcWorkerDied"]("mock death")
calc["_calc_exchange"] = dead_worker
assert calc["calc_run"]("square", {"x":3}) == 9
assert calc["_calc_failures"] == 1 and calc["_calc_stats"]["fallbacks"] == fallbacks_before+1
assert calc["_calc_busy"] == 0 and not calc["_calc_pool"]
calc["_calc_exchange"] = normal_exchange
assert calc["calc_run"]("square", {"x":4}) == 16 and calc["_calc_failures"] == 0

# A launch failure at capacity wakes a waiting thread without the old 20s
# condition timeout. Monkeypatch only the spawn, not acquire/release.
calc["_calc_pool"].clear()
calc["CALC_WORKERS"] = 1
launching, release_launch, waiting, recovered = [threading.Event() for _ in range(4)]
spawn_threads = []
def staged_spawn():
    spawn_threads.append(threading.get_ident())
    if len(spawn_threads) == 1:
        launching.set()
        assert release_launch.wait(2)
        raise OSError("mock worker failure")
    return Proc()
class Condition(threading.Condition):
    def wait(self, timeout=None):
        waiting.set()
        return super().wait(timeout)
calc["_calc_cond"] = Condition()
calc["_calc_spawn"] = staged_spawn
errors = []
def first():
    try: calc["_calc_acquire"]()
    except OSError: return
    except BaseException as e: errors.append(e)
    else: errors.append("unexpected process")
def waiter():
    try:
        p = calc["_calc_acquire"]()
        calc["_calc_release"](p,True)
        recovered.set()
    except BaseException as e: errors.append(e)
t1,t2 = threading.Thread(target=first,daemon=True), threading.Thread(target=waiter,daemon=True)
t1.start(); assert launching.wait(2)
t2.start(); assert waiting.wait(2)
release_launch.set()
assert recovered.wait(2), "reserved slot leaked or waiters not notified"
t1.join(2); t2.join(2)
assert not errors and not t1.is_alive() and not t2.is_alive() and calc["_calc_busy"] == 0

# An already-queued cooperative job is cancelled at the acquisition checkpoint.
# It must not be classified as launch failure, nor enter local computation.
class InstantCondition(threading.Condition):
    def wait(self, timeout=None): return True
def cancelled_checkpoint(): raise calc["NeuroCancelled"]()
calc["_calc_cond"] = InstantCondition()
calc["_calc_busy"] = 1
calc["neuro_check_cancel"] = cancelled_checkpoint
before = (calc["_calc_failures"], dict(calc["_calc_stats"]))
def unexpected_local(*args,**kwargs): raise AssertionError("cancelled computation entered fallback")
calc["square"] = unexpected_local
try:
    calc["calc_run"]("square", {"x":1})
except calc["NeuroCancelled"]: pass
else: raise AssertionError("cancellation was swallowed")
assert before == (calc["_calc_failures"], calc["_calc_stats"])
assert calc["_calc_busy"] == 1  # the other job still owns its slot
calc["_calc_cond"] = threading.Condition()
calc["_calc_busy"] = 0
calc["neuro_check_cancel"] = lambda:None
calc["square"] = lambda x:x*x

# Open process stderr log is closed even if Popen fails.
calc["__file__"] = __file__
with tempfile.TemporaryDirectory() as tmp:
    calc["__file__"] = str(Path(tmp)/"app.py")
    handles = []
    def bad_popen(*args, **kwargs):
        handles.append(kwargs["stderr"])
        raise OSError("mock spawn failure")
    with patch.object(subprocess, "Popen", bad_popen):
        try: original_spawn()
        except OSError: pass
        else: raise AssertionError("failure expected")
    assert handles and handles[0].closed

# Nested scopes of same module and inactive scopes never lower boost
# prematurely. On final exit all excess idle workers are killed.
calc["CALC_WORKERS"] = 3
calc["_calc_pool"][:] = [Proc() for _ in range(8)]
killed.clear()
with calc["calc_boost"]("test",True):
    with calc["calc_boost"]("test",True):
        assert calc["calc_limit"]() == 8
    with calc["calc_boost"]("test",False):
        assert calc["calc_limit"]() == 8
    assert calc["calc_limit"]() == 8 and len(calc["_calc_pool"]) == 8
assert calc["calc_limit"]() == 3
assert len(calc["_calc_pool"]) == 3 and len(killed) == 5
# Busy processes are never killed by shrinking: as they finish, over-limit
# releases retire only their own process and never keep more than the cap.
killed.clear(); calc["_calc_pool"][:] = [Proc(),Proc(),Proc()]
calc["_calc_busy"] = 5
with calc["calc_boost"]("test",True): pass
assert calc["_calc_busy"] == 5 and not calc["_calc_pool"] and len(killed) == 3
p1,p2=Proc(),Proc()
calc["_calc_release"](p1,True); calc["_calc_release"](p2,True)
assert p1.killed and p2.killed and calc["_calc_busy"] == 3
for _ in range(3): calc["_calc_release"](Proc(),True)
assert calc["_calc_busy"] == 0 and len(calc["_calc_pool"]) == 3

# Enter the real candle-batch helper with one running task/9 queued
# tasks; after the mocked timeout the queue must not issue any more work.
started, release, finished = threading.Event(), threading.Event(), threading.Event()
executed=[]
def hold(symbol,**kw):
    executed.append(symbol)
    if symbol=="0":
        started.set()
        release.wait(3)
        finished.set()
    return []
def immediate_timeout(futures,**kwargs):
    assert started.wait(2)
    raise TimeoutError("mock caller timeout")
candle = extracted(["fetch_candles_concurrent"],
    WORKERS=1,HTTP_TIMEOUT=1,ThreadPoolExecutor=ThreadPoolExecutor,
    as_completed=immediate_timeout,FutureTimeoutError=TimeoutError,
    math=math,get_candles=hold,log_error=lambda _:None)
specs=[(str(i),"1h",1) for i in range(10)]
assert candle["fetch_candles_concurrent"](specs,1) == [None]*10
release.set(); assert finished.wait(2)
time.sleep(.1)
assert executed == ["0"], executed
candle["as_completed"] = as_completed
candle["get_candles"] = lambda symbol,**kw:[symbol]
assert candle["fetch_candles_concurrent"](specs,3) == [[str(i)] for i in range(10)]

# Every existing abandoned pool was updated; no change to waiting exits.
nonwait=[]
for n in ast.walk(root):
    if not isinstance(n,ast.Call) or not isinstance(n.func,ast.Attribute) or n.func.attr!="shutdown":
        continue
    kwargs={k.arg:k.value for k in n.keywords}
    if isinstance(kwargs.get("wait"),ast.Constant) and kwargs["wait"].value is False:
        nonwait.append(n.lineno)
        assert isinstance(kwargs.get("cancel_futures"),ast.Constant) and kwargs["cancel_futures"].value is True, n.lineno
assert len(nonwait) >= 18, nonwait

# Test the actual progress-aware pool when the caller abandons a batch;
# no queued work or CPU-heavy cooperative job is allowed to continue.
neuro = extracted(["NeuroCancelled","neuro_check_cancel","neuro_cancel_thread",
                   "_neuro_run_cancellable","run_pool_with_progress"],
    threading=threading,time=time,ThreadPoolExecutor=ThreadPoolExecutor,
    futures_wait=wait,FIRST_COMPLETED=FIRST_COMPLETED,
    NEURO_WAIT_POLL_SEC=.05,POOL_STALL_SEC=10,POOL_HARD_MAX_SEC=20,
    _neuro_worker_progress={},_neuro_cancelled_threads=set(),
    _neuro_cancel_lock=threading.Lock(),_neuro_active_boxes={},
    heartbeat=lambda _:None)
results={}
neuro["run_pool_with_progress"](lambda x:x*x,range(6),2,"normal",lambda x,f:results.update({x:f.result()}),lambda *_:None)
assert results=={x:x*x for x in range(6)}
begin, go, cancelled = [threading.Event() for _ in range(3)]
activity=[]
def cancellable(i):
    activity.append(i)
    if i==0:
        begin.set(); assert go.wait(2)
        try: neuro["neuro_check_cancel"]()
        except neuro["NeuroCancelled"]:
            cancelled.set()
            raise
def first_wait(pending,**kw):
    assert begin.wait(2)
    return set(),pending
neuro["futures_wait"] = first_wait
def stop_caller(_): raise RuntimeError("mock caller failure")
neuro["heartbeat"] = stop_caller
try:
    neuro["run_pool_with_progress"](cancellable,range(10),1,"abandon",lambda *_:None,lambda *_:None)
except RuntimeError: pass
else: raise AssertionError("caller exception not propagated")
go.set(); assert cancelled.wait(2)
time.sleep(.1)
assert activity == [0], activity
# Late cancel of a previous job must not hit a new job on the same thread.
old,new=[],[]
neuro["_neuro_run_cancellable"](old,lambda:None)
def next_job():
    neuro["neuro_cancel_thread"](old)
    neuro["neuro_check_cancel"]()
neuro["_neuro_run_cancellable"](new,next_job)
pending=[]
neuro["neuro_cancel_thread"](pending)
try: neuro["_neuro_run_cancellable"](pending,lambda: (_ for _ in ()).throw(AssertionError("cancelled task ran")))
except neuro["NeuroCancelled"]: pass
else: raise AssertionError("cancelled task started")
assert not neuro["_neuro_cancelled_threads"] and not neuro["_neuro_active_boxes"]

print("PASS: launch failure recovery+waiter wakeup+stderr close; boost 8->3 with busy protection; "
      "queued tasks cancelled across abandoned pools; cooperative worker cancellation and reused-thread safety; "
      "normal batch output unchanged.")
