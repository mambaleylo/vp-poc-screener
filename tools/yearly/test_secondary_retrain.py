"""Small offline checks for annual extra indicators, no API/real trading."""
from pathlib import Path
import json
import tempfile
import subprocess
import sys
import numpy as np
import prepare_secondary as p
import yearly_zones as z

assert len(p.COINS)==127==len(set(p.COINS))
cut=p.date_epoch("2027-01-01")
assert list(p.months(p.date_epoch("2026-11-30"),cut))==["2026-11","2026-12"]
assert list(p.days(p.date_epoch("2026-12-31"),cut))==["2026-12-31"]
assert z.epoch("2027-01-01")==cut
assert p.candle_lines([f"{cut*1000},1,2,1,2,0,0,10"],cut)=={}
f,r=z.split_masks(np.array([0,z.HOLD*3600,z.HOLD*3600+1]),z.HOLD*3600+1)
assert f.tolist()==[True,False,False]
assert z.decision({"n":30,"avg_r":.1,"sum_r":3,"drawdown_r":4},{"n":35,"avg_r":.2,"sum_r":7,"drawdown_r":3})
assert not z.decision({"n":30,"avg_r":.1,"sum_r":3,"drawdown_r":4},{"n":35,"avg_r":.2,"sum_r":7,"drawdown_r":5})
# Same symbol, side and snapshot: an ineligible winner prevents a lower-ranked
# zone from substituting; opposite side, different coin, next scan remain independent.
t=np.array([3600,3600,3600,3600,3*3600])
sides=np.array([1,1,-1,1,1])
syms=np.array(["A","A","A","B","A"])
scores=np.array([.9,.8,.7,.6,.6])
rs=np.array([-1.,4.,2.,3.,1.]); holds=np.ones(5)
rows=(t,syms,sides,None,rs,holds,np.array([False,True,True,True,True]))
m=z.metrics(rows,scores,.5,0,10*3600)
assert m["n"]==3 and m["sum_r"]==6, m
# Invalid/rejected job writes a report and never emits a model.
with tempfile.TemporaryDirectory() as tmp:
    repo=Path(tmp)/"repo";repo.mkdir(); out=Path(tmp)/"results"
    proc=subprocess.run([sys.executable,str(Path(z.__file__)),"--repo",str(repo),"--data",str(repo),"--cut-at","2025-01-01","--out",str(out)],capture_output=True)
    assert proc.returncode!=0
    assert json.loads((out/"zones-report.json").read_text())["status"]=="rejected"
    assert not (out/"vp_zones_model.candidate.json").exists()
print("PASS: archive cutoffs, purged labels, acceptance gate, fail-closed zones output")
