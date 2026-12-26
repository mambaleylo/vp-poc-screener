#!/usr/bin/env python3
"""No network, no trading module import, no LightGBM necessary."""
import importlib.util, json, tempfile, sys, math
from pathlib import Path
here=Path(__file__).resolve().parent
from yearly_neuro import *
assert ts("2026-12-31")-ts("2026-12-30")==DAY
assert dstr(ts("2026-12-31"))=="2026-12-31T23:59:59+00:00"
def fixture(n=140):
    return [dict(time=i*HOUR,open=100.,low=99.9,high=100.1,close=100.,volume=1.) for i in range(n)]
cs=fixture()
assert eval_trade(cs,0,1,1.,20*HOUR)==(4*HOUR,None,None)
cs[1].update(low=99.6)
cs[2].update(high=103)
r=eval_trade(cs,0,1,1.,20*HOUR,.001)
assert abs(r[1]-(3-(.001+.0003*2/24)*99.7))<1e-6 and r[2]<r[1]
cs[2].update(low=98.)
r=eval_trade(cs,0,1,1.,20*HOUR)
assert r[1]<-1 and r[0]==3*HOUR  # same bar stop & take -> stop
cs=fixture();cs[1].update(high=100.4);cs[2].update(low=97)
assert eval_trade(cs,0,-1,1.,20*HOUR)[1]>2.8
assert eval_trade(cs,0,-1,1.,15*HOUR) is None
# Exact historic label: grid needs 120h, stop no gap correction, 48h hold.
cs=fixture();cs[1].update(low=98.,high=104.)
assert raw_label(cs,1.,0,1)<-1
assert math.isnan(raw_label(cs,1.,20,1))
# Pending no-fill still occupies slot, even without a position.
ev=[(0,-1.,"A",1,3*HOUR,None,None),(HOUR,-2.,"A",1,2*HOUR,5.,5.),
    (2*HOUR,-3.,"B",1,4*HOUR,5.,5.),(4*HOUR,-1.,"A",1,6*HOUR,1.,.8)]
trades,signals=replay(ev,1);assert signals==2 and len(trades)==1 and trades[0][3]==1.
m=metrics(trades,signals);assert m["n"]==1 and m["dd_R"]==0 and evaluate_gate(m,m,15)
# Test current code's pure AST parity with actual source or a supplied minimal fixture.
if len(sys.argv)>1:
    p=Path(sys.argv[1]); f=Path(sys.argv[2])
else:
    p=here/"fixture_bot800.py";f=here/"fixture_nx_feat.py"
bot=pure_bot(p);feat=read_mod(f,"fixture_features")
assert list(bot["NX_NAMES"])==list(feat.NAMES)
# Causal data with 1h, 4h, daily, weekly bars and funding. No network.
cs=[]
for i in range(4500):
    x=100+math.sin(i/20)*4+i*.001;z=x+math.cos(i)*.1
    cs.append(dict(time=i*HOUR,open=x,close=z,high=max(x,z)+.25,low=min(x,z)-.25,volume=1+i%17))
d1=bot["_oc_agg"](cs,24);h4=bot["_oc_agg"](cs,4);w1=bot["emw_bars"](d1,"1w");fund=[(i*HOUR,.0001) for i in range(0,len(cs),8)]
ar=bot["nx_series"](cs,h4,d1,w1,cs,cs,fund,start=len(cs)-5)
br=feat.nx_series(cs,h4,d1,w1,cs,cs,fund,start=len(cs)-5)
assert len(ar)==len(br)==5
assert max(abs(x-y)/(1+abs(y)) for a,b in zip(ar,br) for x,y in zip(a,b))<1e-8
m={"models":{"1":[[.1,.2]],"-1":[[.3,-.2]]}}
assert abs(bot["nx_score"](m,ar[0])[1]-.3)<1e-9
# Fail-closed when dependencies/input unavailable; stale candidate is removed.
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);o=root/"out";repo=root/"repo";o.mkdir();repo.mkdir()
    (o/"vp_neuro_model.json").write_text("stale")
    status=main(["--repo",str(repo),"--data",str(root/"data"),"--cut-at","2026-12-31","--out",str(o)])
    assert status==3 and not (o/"vp_neuro_model.json").exists()
    assert json.loads((o/"neuro_report.json").read_text())["ok"] is False
print("PASS: training label, 120h maturity, v5 limit/stop/TP, no fill, side cap, causal AST parity and fail-closed publication")
