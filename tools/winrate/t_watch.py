import ast, math, hashlib,json, pathlib,threading,sys
p=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/'vp_poc_screener.py'
a=ast.parse(p.read_text())
names={"_watch_fp","_watch_number","watch_bt_stats","watch_eval","_watch_tin","_watch_snapshot","_watch_exec","watch_check"}
nodes=[n for n in a.body if isinstance(n,ast.FunctionDef) and n.name in names]
ns=dict(math=math,hashlib=hashlib,json=json,WATCH_MIN_N=20,WATCH_REMIND_SEC=604800,WATCH_SLIP=-.1)
exec(compile(ast.Module(body=nodes,type_ignores=[]),'watch_test','exec'),ns)
fp, bt, ev, ex=[ns[x] for x in ("_watch_fp","watch_bt_stats","watch_eval","_watch_exec")]
assert fp({"models":[1]*100})!=fp({"models":[1]*99+[2]})
assert fp({"models":[1],"research":{"a":1}})==fp({"models":[1],"research":{"a":2}})
d=86400; start=1672531200
h=[{"t":start+i*d,"x":start+i*d+1,"r":0.2} for i in range(1500)]
bs=bt(h)
assert bs and bs["n"]==1500
now=start+2000*d
c=[(now-(25-i//2)*d+1,-0.4) for i in range(50)]
m,w=ev(bs,c,[],now-30*d,now)
assert m["availability"]=="reference" and "avg" in w
# 20 same-day correlated losses do not trigger naive avg significance.
m,w=ev(bs,[(now-1,-1)]*20,[],now-30*d,now)
assert m["availability"]=="collecting" and "avg" not in w and "dd" not in w
assert not ev(bs,[],[],now-400*d,now)[1]
assert bt([{"r":float("nan"),"t":1,"x":2}]*30) is None
assert ex([{"autotrade":{"status":"SKIPPED","detail":"позиция уже есть"}}]*3)["hard"]==0
assert ex([{"status":"OPEN","autotrade":{"status":"WAIT","detail":"маржа"}}]*3)["hard"]==0
assert ex([{"status":"CLOSED","r":-1,"autotrade":{"status":"WAIT","detail":"маржа"}}]*3)["hard"]==3
# integration: no archive, not green; three margin skips warn, no trade action.
ns.update(_WATCH_MODS=(),_WATCH_EXTRA=(("neuro","Нейро","_NX","_nx_lock","NX_MODEL_VER","NEURO_ENABLED"),),
          _NX={"model":{"ver":5},"trades":[]},_nx_lock=threading.Lock(),NX_MODEL_VER=5,NEURO_ENABLED=True,
          bt_trades=lambda:{},watch_state=lambda:st,watch_save=lambda v:None,send_telegram=lambda t,category:messages.append(t),log_error=lambda v:None)
st={}; messages=[]
wc=ns["watch_check"]
assert wc(now=now,send=True)["neuro"]["availability"]=="unavailable"
ns["_NX"]["trades"]=[{"rv":5,"hour":now+1,"status":"CLOSED","t_out":now+2,"r":1,"autotrade":{"status":"SKIPPED","detail":"нет маржи"}} for _ in range(3)]
assert wc(now=now+3,send=True)["neuro"]["execution"]["hard"]==3 and len(messages)==1
wc(now=now+4,send=True); assert len(messages)==1
print("PASS")
