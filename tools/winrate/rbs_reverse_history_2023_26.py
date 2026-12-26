"""Read-only replay of the original exported, annually walk-forward RBS cohort.
Run from a scratch directory: python /path/to/rbs_reverse_history_2023_26.py
Pinned public source and trade list, public Binance monthly candles only.
Cache + results.json are written here, never production state. No orders.
"""
import hashlib
import urllib.request
from pathlib import Path
BASE="https://raw.githubusercontent.com/mambaleylo/vp-poc-screener/d018ea3706be96a9e6a7478a8a704028cf6def5e/"
INPUTS={"vp_bt_trades.json":"58316123e99a6f7491370a61504d85d86cc7c28c","vp_poc_screener.py":"d3d08c3b1704d9bcbf428e88fd45a3fbbf00c2c2","vp_rbs_model.json":"160888b25896fbb2f3e8bce913321e9a4e3bf12c"}
for name,sha in INPUTS.items():
    p=Path(name)
    if not p.exists():
        with urllib.request.urlopen(BASE+name,timeout=60) as response:
            p.write_bytes(response.read())
    b=p.read_bytes()
    assert hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()==sha, name
import ast,collections,concurrent.futures as cf,csv,datetime as dt,io,json,math,os,statistics,urllib.request as u,urllib.error,zipfile
from pathlib import Path
D=json.load(open('vp_bt_trades.json'))['rbs']; m=json.load(open('vp_rbs_model.json')); coins=set(m['coins']); rule=m['rule']; STEP=14400
tr=ast.parse(Path('vp_poc_screener.py').read_text());tr.body=[n for n in tr.body if isinstance(n,ast.FunctionDef) and n.name=='rbs_walk'];g={};exec(compile(tr,'rbs_walk','exec'),g)
def month(t):return dt.datetime.fromtimestamp(t,dt.timezone.utc).strftime('%Y-%m')
def candidates(row):
 s=row['s'].replace('_',''); out=[]
 for sym,scale in ((s,1),('1000'+s,1000)):
  if sym in coins:out.append((sym,scale))
 return out
jobs=set()
for row in D:
 for sym,scale in candidates(row):
  for i in range(12):jobs.add((sym,month(row['t']+STEP*i)))
print('rows',len(D),'archives',len(jobs),'unmapped',collections.Counter(r['s'] for r in D if not candidates(r)),flush=True)
def fetch(job):
 c,mo=job;url=f'https://data.binance.vision/data/futures/um/monthly/klines/{c}/4h/{c}-4h-{mo}.zip';fn=Path('cache')/f'{c}-{mo}.zip';fn.parent.mkdir(exist_ok=True)
 try:
  if fn.exists():b=fn.read_bytes()
  else:
   for i in range(3):
    try:
     with u.urlopen(url,timeout=16) as r:b=r.read()
     break
    except urllib.error.HTTPError as e:
     if e.code==404:return job,{},'404'
     if i==2:raise
    except Exception:
     if i==2:raise
   fn.write_bytes(b)
  out={}
  with zipfile.ZipFile(io.BytesIO(b)) as z:
   for row in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))):
    try:t=int(row[0]);a=list(map(float,row[1:5]))
    except ValueError:continue
    if t>10**15:t//=10**6
    elif t>10**12:t//=1000
    out[t]=[t]+a
  return job,out,None
 except Exception as e:return job,{},str(e)
data={};errs=collections.Counter()
with cf.ThreadPoolExecutor(max_workers=32) as ex:
 fs=[ex.submit(fetch,j) for j in sorted(jobs)]
 for i,f in enumerate(cf.as_completed(fs),1):
  job,rows,err=f.result();data[job]=rows
  if err:errs[err]+=1
  if i%100==0:print('download',i,'errors',errs.most_common(3),flush=True)
print('archive errors',errs,flush=True)
def sim(r,path,flip,stop,rr,slip=0):
 e=path[0][1];s=r['d']*flip;atr=abs(r['e']-r['sl'])/1.5;risk=stop*atr;sl=e-s*risk;tp=e+s*rr*risk
 if min(sl,tp)<=0 or risk<=0:return None
 w=g['rbs_walk'](path,s,e,sl,tp,12)
 if not w:return None
 kind,exit,j=w
 R=s*(exit-e)/risk-(e*rule['fee']+e*rule['fund']*(j+1)*4/24+slip*(e+exit))/risk
 return (r['t'],r['t']+STEP*(j+1),R,kind,r['s'])
M=[];miss=collections.Counter();parity=[]
for r in D:
 t=r['t'];matches=[]
 for sym,scale in candidates(r):
  path=[data.get((sym,month(t+i*STEP)),{}).get(t+i*STEP) for i in range(12)]
  if all(path):
   path=[[a[0]]+[x/scale for x in a[1:]] for a in path]
   if abs(path[0][1]/r['e']-1)<0.00002:matches.append(path)
 if len(matches)!=1:miss['no exact complete path' if not matches else 'ambiguous']+=1;continue
 path=matches[0];res=sim(r,path,1,1.5,2)
 if not res:miss['baseline invalid']+=1;continue
 parity.append(abs(res[2]-r['r']))
 if abs(res[2]-r['r'])>0.004:miss['baseline R mismatch']+=1;continue
 M.append((r,path))
print('matched',len(M),'miss',miss,'baseline deviations',len(parity),'median',statistics.median(parity),'max',max(parity),flush=True)
variants=[('original',1,1.5,2),('inverse_1.5_2',-1,1.5,2),('inverse_2_2',-1,2,2),('inverse_3_0.5',-1,3,.5),('inverse_3_1',-1,3,1),('inverse_3_2',-1,3,2)]
def stat(out):
 if not out:return {'n':0}
 vals=[x[2] for x in out];win=[v for v in vals if v>0];loss=[-v for v in vals if v<0];p=peak=dd=0
 for x in sorted(out,key=lambda x:x[1]):p+=x[2];peak=max(peak,p);dd=max(dd,peak-p)
 return dict(n=len(vals),sum=round(sum(vals),2),avg=round(statistics.mean(vals),3),wr=round(len(win)/len(vals)*100,1),payoff=round(statistics.mean(win)/statistics.mean(loss),3) if win and loss else None,dd=round(dd,2),tp=sum(x[3]=='WIN' for x in out),sl=sum(x[3]=='LOSS' for x in out),time=sum(x[3]=='TIME_EXIT' for x in out))
result={}
for tag,flip,sk,rr in variants:
 out=[];last={};stress=[];invalid=overlap=0
 for r,path in sorted(M,key=lambda x:(x[0]['t'],x[0]['s'])):
  if r['t']<last.get(r['s'],0):overlap+=1;continue
  res=sim(r,path,flip,sk,rr)
  if not res:invalid+=1;continue
  out.append(res);stress.append(sim(r,path,flip,sk,rr,.0002));last[r['s']]=res[1]
 months=sorted(set(month(x[0]) for x in out));years=sorted(set(x[:4] for x in months))
 row={'all':stat(out),'stress':stat(stress),'years':{y:stat([x for x in out if month(x[0]).startswith(y)]) for y in years},'months':{mo:stat([x for x in out if month(x[0])==mo]) for mo in months},'skipped_overlap':overlap,'invalid':invalid}
 row['positive_months']=sum(x['sum']>0 for x in row['months'].values());row['months_n']=len(months)
 result[tag]=row;print('RESULT',tag,json.dumps({k:v for k,v in row.items() if k!='months'}),flush=True)
json.dump({'matched':len(M),'total':len(D),'miss':dict(miss),'results':result},open('results.json','w'),indent=2)
