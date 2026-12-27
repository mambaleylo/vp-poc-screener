#!/usr/bin/env python3
"""Offline AST extraction of the exact v822 rbs_scan entrypoint, no API imports."""
import ast,sys,threading
from pathlib import Path
from types import SimpleNamespace
from research_public_signals_20261227 import get_trades,split,metrics,PERIODS
import json
src=Path(sys.argv[1]);data=json.loads(Path(sys.argv[2]).read_text())
node=next(n for n in ast.parse(src.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=="rbs_scan")
score={"A":.7999,"B":.8000,"C":.8001,"D":.9999,"E":1.0000,"F":1.0001}
CLOSE=1730000000//14400*14400
def run(threshold):
    t=[CLOSE+i*14400 for i in range(-310,1)]
    opened=[];features=[]
    def klines(sym,tf,n):
        v=score.get(sym,10.)
        vals=[v]*len(t)
        return [t,vals,vals,vals,vals,vals]
    def closed(cols,cut):
        return [v[:-1] for v in cols]
    def ind(*cols):return {"e200":[1]*310,"atr":[1]*310}
    def events(*args):return [(1,20,.5,.2)]
    def feat(T,O,H,L,C,V,ind,i,s,N,rg,brk,B):return C[i]
    def open_trade(c,t,m):
        opened.append(c["bsym"]);features.append(c);return True
    def merge(prev,d,partial,missed,uni,fields):return dict(d,complete=True)
    g=dict(rbs_model=lambda:{"rule":{"thr":threshold},"coins":list(score)},
           _RBS={},_rbs_lock=threading.RLock(),RBS_W4=310,_scan_work=lambda prev,t,field,uni:(uni,False),
           cfl_klines=klines,_rbs_closed=closed,rbs_ind=ind,rbs_events_at=events,rbs_features=feat,rbs_score=lambda m,f:f,
           _scan_merge=merge,heartbeat=lambda *a:None,time=SimpleNamespace(sleep=lambda n:None,time=lambda:CLOSE),
           rbs_save=lambda:None,rbs_open=open_trade,_bn_gate_sym=lambda s:(s,1),
           log_error=lambda e:(_ for _ in ()).throw(AssertionError(e)))
    exec(compile(ast.Module(body=[node],type_ignores=[]),str(src),"exec"),g)
    g["rbs_scan"](CLOSE)
    assert g["_RBS"]["scan"]["complete"]
    assert all(z["fill"] is not None for z in features)
    return opened
assert run(.8)==["F","E","D","C"],run(.8)
assert run(1.)==["F"],run(1.)
print("Exact scanner entry point: strict > and sorted candidates, 6 scores at/around boundaries, offline OK")
# Export score rounded to 3 decimals vs scanner to 4. Compare exclusion of ambiguous 1.000 for sensitivity.
rows=get_trades(data,["rbs"])
for label,lo,hi in PERIODS:
    base=split([(t,1.) for t in rows],lo,hi);strict=[(t,w) for t,w in base if t.score>1.]
    print(label,"strict >1.0",metrics(strict,0),"stress +25bps",metrics(strict,25))

