"""Offline research only. No API keys, live orders, state or application imports.\nReproduces the frozen 2026-09-29-trained model on Binance USD-M monthly 4h archives,\nOctober–November 2026, excluding incomplete terminal horizons; engine code pinned to d018ea3.\nRun: python tools/winrate/rbs_reverse_oos_202610_11.py\nDownloads about 1000 public archives; outputs JSON metrics. No local writes.\n"""
import urllib.request as u, urllib.error, concurrent.futures as cf, io, zipfile, csv, json, ast, struct, math, datetime as dt, hashlib, time, collections, bisect, statistics, sys
BASE='https://raw.githubusercontent.com/mambaleylo/vp-poc-screener/d018ea3706be96a9e6a7478a8a704028cf6def5e/'
def get(url, retry=2):
 for i in range(retry):
  try:
   with u.urlopen(url, timeout=15) as r:return r.read()
  except urllib.error.HTTPError as e:
   if e.code==404:return None
   if i+1==retry:raise
  except Exception:
   if i+1==retry:raise
def blob(b):return hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
src=get(BASE+'vp_poc_screener.py');mod=get(BASE+'vp_rbs_model.json');m=json.loads(mod);rule=m['rule']; print('source',blob(src),'model',blob(mod),'trained',dt.datetime.fromtimestamp(m['trained_to'],dt.timezone.utc),'model coins',len(m['coins']),flush=True)
assert blob(src)=='d3d08c3b1704d9bcbf428e88fd45a3fbbf00c2c2'
assert blob(mod)=='160888b25896fbb2f3e8bce913321e9a4e3bf12c'
names={'_rbs_ema','_rbs_wilder','_rbs_sma','rbs_ind','rbs_events_at','_f32','rbs_features','rbs_score','zm_tree_pred','rbs_walk'}
tree=ast.parse(src.decode()); tree.body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]; g={'struct':struct,'_NAN':float('nan')};exec(compile(tree,'rbs_subset','exec'),g)
coins=m['coins']; months=['2026-%02d'%i for i in range(4,12)]; jobs=[(c,mo) for c in coins for mo in months]; print('jobs',len(jobs),flush=True)
def one(x):
 coin,mo=x; url=f'https://data.binance.vision/data/futures/um/monthly/klines/{coin}/4h/{coin}-4h-{mo}.zip'
 try:
  b=get(url)
  if b is None:return x,None,'404'
  with zipfile.ZipFile(io.BytesIO(b)) as z:
   rows=[]
   for a in csv.reader(io.TextIOWrapper(z.open(z.namelist()[0]))):
    try: t=int(a[0]); values=list(map(float,a[1:6]))
    except ValueError:continue
    if t>10**15:t//=10**6
    elif t>10**12:t//=1000
    rows.append([t]+values)
  return x,rows,None
 except Exception as e:return x,None,str(e)
d=collections.defaultdict(dict);errors=collections.Counter()
with cf.ThreadPoolExecutor(max_workers=48) as ex:
 fs={ex.submit(one,j):j for j in jobs}
 for n,f in enumerate(cf.as_completed(fs),1):
  (c,mo),row,e=f.result()
  if row:d[c][mo]=row
  else:errors[e]+=1
  if n%100==0:print('download',n,'errors',errors.most_common(4),flush=True)
print('downloads finished',errors.most_common(),flush=True)
start=int(dt.datetime(2026,10,1,tzinfo=dt.timezone.utc).timestamp()); split=int(dt.datetime(2026,11,1,tzinfo=dt.timezone.utc).timestamp());end=int(dt.datetime(2026,12,1,tzinfo=dt.timezone.utc).timestamp()); step=14400
data={c:[r for mo in months for r in d[c].get(mo,[])] for c in coins}
def tocols(rows):return list(map(list,zip(*rows)))
def coverage(rows):
 ts=[r[0] for r in rows]
 return len(ts)==len(set(ts)) and all(b-a==step for a,b in zip(ts,ts[1:])) and ts[0]<=start-999*step and ts[-1]==end-step
eligible=[c for c,rows in data.items() if rows and coverage(rows)]; print('eligible',len(eligible),'excluded',sorted(set(coins)-set(eligible)),flush=True)
assert 'BTCUSDT' in eligible
btc=tocols(data['BTCUSDT']); btcidx={t:i for i,t in enumerate(btc[0])}
Bcache={}
def btc_at(t):
 if t not in Bcache:
  j=btcidx[t]+1; bt=[x[max(0,j-999):j] for x in btc];bi=g['rbs_ind'](*bt[1:]);Bcache[t]={'T':bt[0],'C':bt[4],'e200':bi['e200'],'atr':bi['atr']}
 return Bcache[t]
signals=[]; events=0; near=[]
for nc,c in enumerate(eligible,1):
 rows=data[c]; T,O,H,L,C,V=tocols(rows)
 for i,t in enumerate(T):
  ct=t+step
  if ct<start or ct>=end-12*step:continue # all variants mature before cutoff
  # exact candidate check using full rolling features then bot's exact 999-bar window
  # cheap rule skip: no range breakout at any N
  if not any((C[i]>max(H[i-N:i]) and C[i-1]<=max(H[i-1-N:i-1])) or (C[i]<min(L[i-N:i]) and C[i-1]>=min(L[i-1-N:i-1])) for N in (20,30,50)):continue
  x=max(0,i+1-999); TT,OO,HH,LL,CC,VV=[col[x:i+1] for col in (T,O,H,L,C,V)];ix=len(TT)-1
  ind=g['rbs_ind'](OO,HH,LL,CC,VV);ev=g['rbs_events_at'](ind,HH,LL,CC,ix,rule)
  if not ev:continue
  B=btc_at(t);best=None
  for s,N,rg,brk in ev:
   f=g['rbs_features'](TT,OO,HH,LL,CC,VV,ind,ix,s,N,rg,brk,B)
   if f is None:continue
   score=g['rbs_score'](m,f);events+=1
   if best is None or score>best[0]:best=(round(score,4),s,N)
  if not best:continue
  score,s,N=best;atr=ind['atr'][ix]
  if score>rule['thr'] and 1.5*atr>CC[-1]*.003:
   signals.append((ct,c,score,s,N,atr,rows[i+1:i+1+12]))
 if nc%20==0:print('scanned',nc,'signals',len(signals),flush=True)
signals.sort(key=lambda e:(e[0],-e[2],e[1]));print('signals',len(signals),'model events',events,'Bcache',len(Bcache),flush=True)
def sim(signals, flip, sk, rr, slip=0.0):
 out=[];until={}
 for ct,c,score,s,N,a,path in signals:
  if ct<until.get(c,0):continue
  s*=flip; e=path[0][1]; risk=sk*a; sl=e-s*risk;tp=e+s*rr*risk
  if min(sl,tp)<=0:continue
  cs=[row[:5] for row in path];res=g['rbs_walk'](cs,s,e,sl,tp,12)
  if not res:continue
  kind,ex,j=res;until[c]=ct+(j+1)*step
  r=s*(ex-e)/risk-(e*rule['fee']+e*rule['fund']*(j+1)*4/24+slip*(e+ex))/risk
  out.append((ct,until[c],r,kind,c))
 return out
def stats(out,lo,hi):
 out=[x for x in out if lo<=x[0]<hi];out.sort(key=lambda x:x[1]);r=[x[2] for x in out]
 if not r:return {'n':0}
 p=peak=dd=0
 for x in r:p+=x;peak=max(peak,p);dd=max(dd,peak-p)
 w=[x for x in r if x>0]; l=[-x for x in r if x<0]
 return dict(avg_win=round(statistics.mean(w),3) if w else None,avg_loss=round(statistics.mean(l),3) if l else None,payoff=round(statistics.mean(w)/statistics.mean(l),3) if w and l else None,med_hours=statistics.median((x[1]-x[0])/3600 for x in out),time_exit_med_hours=statistics.median((x[1]-x[0])/3600 for x in out if x[3]=='TIME_EXIT') if any(x[3]=='TIME_EXIT' for x in out) else None,n=len(r),avg=round(sum(r)/len(r),3),sum=round(sum(r),2),wr=round(100*sum(x>0 for x in r)/len(r),1),dd=round(dd,2),wins=sum(x[3]=='WIN' for x in out),losses=sum(x[3]=='LOSS' for x in out),time=sum(x[3]=='TIME_EXIT' for x in out))
for flip,sk,rr in [(1,1.5,2)]+[(-1,s,r) for s in (1,1.5,2,3) for r in (.5,1,1.5,2,3,4)]:
 if flip==-1 and rr==.5 and sk!=3:continue
 out=sim(signals,flip,sk,rr);stress=sim(signals,flip,sk,rr,.0002)
 print('RESULT',flip,sk,rr,json.dumps({'oct':stats(out,start,split),'nov':stats(out,split,end),'all':stats(out,start,end),'slip':stats(stress,start,end)}),flush=True)
