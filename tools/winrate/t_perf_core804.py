"""Offline regression for archive coalescing, summary caching, durable save and index gzip.
No external HTTP, exchange calls, real accounts or actual bot startup.
"""
import ast, copy, gzip, hashlib, json, os, pathlib, sys, tempfile, threading, types
path=pathlib.Path(sys.argv[1]) if len(sys.argv)>1 else pathlib.Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
tree=ast.parse(path.read_text())
nodes={x.name:x for x in tree.body if isinstance(x,ast.FunctionDef)}
def bind(names,g):
    body=[]
    for name in names:
        n=copy.deepcopy(nodes[name]);n.decorator_list=[];body.append(n)
    exec(compile(ast.Module(body=body,type_ignores=[]),'<offline source>', 'exec'),g)
    return g
class Clock:
    t=100000
    def time(self):return self.t
clock=Clock()
class Reply:
    def raise_for_status(self):pass
    def json(self):return {"cas":[{"r":1.0} for _ in range(30)]}
with tempfile.TemporaryDirectory() as td:
    f=os.path.join(td,'archive.json');attempts=[];available=[False]
    def get(*args,**kw):
        attempts.append(clock.time())
        if not available[0]: raise TimeoutError("fixture outage")
        return Reply()
    g=bind(['_bt_trades_get','bt_trades'],dict(os=os,time=clock,requests=types.SimpleNamespace(get=get),threading=threading,json=json,
               BT_TRADES_FILE=f,BT_TRADES_URL="offline",_bt_cache={'d':None,'t':0},_bt_dl_lock=threading.Lock(),log_error=lambda x:None,__file__=__file__))
    for i in range(8):assert g['bt_trades']('cas') is None
    assert len(attempts)==1
    clock.t+=59;assert g['bt_trades']('cas') is None and len(attempts)==1
    clock.t+=1;assert g['bt_trades']('cas') is None and len(attempts)==2
    clock.t+=119;assert g['bt_trades']('cas') is None and len(attempts)==2
    clock.t+=1;available[0]=True
    archive=g['bt_trades']('cas');assert archive['cas'] and len(attempts)==3
    assert g['bt_trades']('cas') is archive and len(attempts)==3
    clock.t+=3601;available[0]=False
    # fake clock is earlier than actual file mtime so fresh path returns identity
    # force a missing module -> network refresh attempt
    assert g['bt_trades']('new_module') is archive and len(attempts)==4
    for i in range(5):assert g['bt_trades']('new_module') is archive
    assert len(attempts)==4
    print('PASS archive: one initial attempt for 8 callers, 60/120 s backoff, automatic recovery, last good snapshot retained')
# Existing formula exactly preserved; static history scanned once, then invalidated by new archive object.
class R(dict):
    reads=0
    def get(self,*a):
        R.reads+=1;return super().get(*a)
history=[R(r=(i%11-5)/3) for i in range(50000)]
archive=[{'cas':history}]
g=bind(['_bt_summary_for','live_vs_bt'],dict(_bt_summary={'archive':None,'mods':{}},_bt_summary_lock=threading.Lock(),bt_trades=lambda need:archive[0]))
def old(hist,rs):
    bt=[float(t['r']) for t in hist if t.get('r') is not None]
    mu=sum(bt)/len(bt);sd=(sum((x-mu)**2 for x in bt)/len(bt))**.5
    wr=round(100*sum(1 for x in bt if x>0)/len(bt));n=len(rs)
    if not n:return {'n':0,'mu':round(mu,3),'wr_bt':wr}
    avg=sum(rs)/n;lo=mu-1.64*sd/n**.5
    return {'n':n,'avg':round(avg,3),'mu':round(mu,3),'lo':round(lo,3),'wr':round(100*sum(1 for x in rs if x>0)/n),'wr_bt':wr,'status':'early' if n<20 else ('ok' if avg>=lo else 'below')}
options=[[],[.2,-.5,1.2],[-1]*20,[2]*50]
expected=[old(history,r) for r in options]
R.reads=0
for _ in range(5):
    for rs,want in zip(options,expected):assert g['live_vs_bt']('cas',rs)==want
assert R.reads==len(history)
archive[0]={'cas':[{'r':2}]*30}
assert g['live_vs_bt']('cas',[])=={'n':0,'mu':2.0,'wr_bt':100}
print('PASS statistics: 20 polls read historical rows once (50k vs 1M); exact output parity, invalidation')
# Use real temporary files and stub only state writer. Unchanged after success skips;
# any new order ID / protection / absence marker persists synchronously, even after a failed write.
with tempfile.TemporaryDirectory() as td:
    f=os.path.join(td,'pos.json');state={'pos':{'A':{'pending':'CID1'}},'loaded':True};writes=[];fail=[False]
    def write(p,d):
        writes.append(d)
        if fail[0]:raise OSError('fixture disk full')
        tmp=p+'.tmp';pathlib.Path(tmp).write_text(d);os.replace(tmp,p)
    g=bind(['bno_save'],dict(_BNO=state,_bno_lock=threading.Lock(),BNO_FILE=f,state_write=write,os=os,hashlib=hashlib,json=json,log_error=lambda x:None))
    assert g['bno_save']();assert len(writes)==1
    for _ in range(8):assert g['bno_save']()
    assert len(writes)==1
    state['pos']['A']['close_cid']='CLOSE1';fail[0]=True;assert not g['bno_save']()
    assert 'close_cid' not in json.loads(pathlib.Path(f).read_text())['pos']['A']
    fail[0]=False;assert g['bno_save']()
    assert json.loads(pathlib.Path(f).read_text())['pos']['A']['close_cid']=='CLOSE1'
    pathlib.Path(f).write_text('{}');assert g['bno_save']()
    assert json.loads(pathlib.Path(f).read_text())['pos']['A']['close_cid']=='CLOSE1'
    os.unlink(f);assert g['bno_save']()
    assert len(writes)==5
    print('PASS save: 8 unchanged writes skipped, new close CID failure reported and reattempted, replaced/deleted files repaired')
# HTTP route itself, mocked Flask request/response only; gzip decoded must equal raw HTML bytes.
class Response:
    def __init__(self,body,mimetype):self.body=body;self.headers={}
html=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='INDEX_HTML' for t in n.targets))
rq=types.SimpleNamespace(accept_encodings={'gzip':1})
g=bind(['index'],dict(request=rq,Response=Response,INDEX_HTML=html,_index_gzip=None,_index_gzip_lock=threading.Lock()))
r=g['index']();assert r.headers['Content-Encoding']=='gzip' and gzip.decompress(r.body)==html.encode()
first=r.body
assert g['index']().body is first
rq.accept_encodings={'gzip':0}
r=g['index']();assert r.body==html and 'Content-Encoding' not in r.headers and r.headers['Vary']=='Accept-Encoding'
assert len(first)<len(html.encode())*.4
print(f'PASS index: {len(html.encode())} -> {len(first)} bytes, shared compressed body; gzip;q=0 receives plain HTML')
