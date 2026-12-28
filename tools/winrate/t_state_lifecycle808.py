"""Offline, AST-extracted production lifecycle functions. Pass --baseline to reproduce v807.
Uses temporary files, synthetic source, event barriers and fake exchange/exec callbacks only."""
import argparse,ast,threading,sys,os,shutil,time,json,re,hashlib,queue,tempfile,warnings
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
warnings.simplefilter("ignore",SyntaxWarning)
ap=argparse.ArgumentParser();ap.add_argument("source",nargs="?",default=str(Path(__file__).resolve().parents[2]/"vp_poc_screener.py"));ap.add_argument("--baseline",action="store_true");a=ap.parse_args()
tree=ast.parse(Path(a.source).read_text());base=a.baseline
names={"boot_clear","_state_lock","state_saver","state_write","state_read","bno_load","bno_save","_bno_reserved","_zm_bn_reserved","zones_save","zones_load","zones_auto_on","_zones_outbox_save","zones_outbox_load","_outbox_note","_outbox_valid","save_everything_before_exit","exchange_op","exchange_guarded","exchange_quiesce","_exchange_resume","_boot_read","_boot_write","_file_version","boot_guard","self_update_download","self_restart","_instance_execv","_autostart_handover","_zm_bn_serialized"}
assign={"EXCH_QUIET_SEC","_XOP","_SELF_RESTART_LOCK","_SELF_RESTART_SCHEDULE","_STATE_IO","_zones_ready","_zones_save_seq","_zones_save_lock","_zones_lock","_zones_outbox","_zones_outbox_lock","_zones_outbox_io","_zones_outbox_loaded","_zones_outbox_diag","ZONES","_UPDATE_INSTALL_LOCK","BOOT_OK_SEC","BOOT_FAILS","BOOT_UPD_SEC","BOOT_LOOP_SEC"}
nodes=[]
for n in tree.body:
 if getattr(n,"name",None) in names or isinstance(n,ast.Assign) and any(getattr(x,"id",None) in assign for x in n.targets):nodes.append(n)
isolated=compile(ast.fix_missing_locations(ast.Module(nodes,type_ignores=[])),"<actual code>","exec")
tested=[]
def ck(name,cond):
 assert cond,name
 tested.append(name)
def fixture(d):
 g=dict(os=os,shutil=shutil,json=json,threading=threading,time=time,re=re,hashlib=hashlib,sys=sys,__file__=str(d/"bot.py"),
  BNO_FILE=str(d/"bno.json"),ZONES_FILE=str(d/"zones.json"),ZONES_OUTBOX_FILE=str(d/"out.json"),BOOT_FILE=str(d/"bot.boot"),
  _BNO={"pos":{}},_bno_lock=threading.Lock(),_zm_bn_lock=threading.RLock(),_telegram_send_queue=queue.Queue(),
  APP_VERSION="0.99.807",SELF_UPDATE_RAW_AT="mock/{sha}",RESTART_NOTE_FILE=str(d/"restart.json"),AUTOTRADE_ENABLED_ZONES_ZM=True,
  BINANCE_MIGRATED_LIVE=True,AUTOTRADE_DRY_RUN=False,AUTOTRADE_ENABLED_ZONES=True,AUTOTRADE_ENABLED_ZONES_OWN=True,_INSTANCE_FD=None,_INSTANCE_ENV="_INSTANCE_TEST")
 logs=[];notes=[];g.update(log_error=logs.append,_state_note=notes.append,tg_outbox_push=notes.append,notes=notes,logs=logs)
 exec(isolated,g)
 return g
D=Path(tempfile.mkdtemp(prefix="vp-behavior-"))
try:
 def testdir(s): d=D/s;d.mkdir();return d
 g=fixture(testdir("zones"));primary=Path(g["ZONES_FILE"]);bak=Path(str(primary)+".bak")
 z={"posts":[{"id":"p1"},{"id":"p2"}],"zones":[{"id":"z1","status":"live"}],"tg_offset":200}
 for path in primary,bak:path.write_text(json.dumps(z))
 for name in ("save_state","save_neuro_state","save_nq_state","save_settings","dlm_save","emx_save","prx_save","smc_save","htf_save","cfl_save","nx_save","cas_save","rbx_save","rbs_save"):
  g[name]=lambda:None
 g["save_everything_before_exit"](wait_tg=0,quiet=0);g["zones_load"]()
 ck("preload flush "+("erases primary+backup" if base else "preserves primary+backup"),all((not json.loads(p.read_text())['zones']) if base else json.loads(p.read_text())==z for p in (primary,bak)))
 g=fixture(testdir("zonefallback"));primary=Path(g["ZONES_FILE"]);bak=Path(str(primary)+".bak"); primary.write_text("[]");bak.write_text(json.dumps(z))
 g["zones_load"]();ck("semantic zone corruption vs healthy backup",(g["ZONES"]["tg_offset"]==0 if base else g["ZONES"]["tg_offset"]==200))
 if not base:
  ck("healthy restored strong zones still enabled",g["zones_auto_on"]({"zm":True}))
  primary.write_text("bad-one");bak.write_text("bad-two");g=fixture(primary.parent);g["zones_load"]()
  ck("two unreadable zone copies block writes/entries",g["zones_save"]() is False and not g["zones_auto_on"]({"zm":True}) and primary.read_text()=="bad-one" and bak.read_text()=="bad-two" and len(g["notes"])==1 and g["_zm_bn_reserved"]("STXUSDT"))
  g=fixture(testdir("first"));g["zones_load"]();ck("real first install remains writable",g["zones_save"]() is True and Path(g["ZONES_FILE"]).exists())
  e=next(n for n in tree.body if isinstance(n,ast.If) and n.lineno>55000 and '"__main__"' in ast.unparse(n.test).replace("'","\""))
  src=ast.unparse(e);ck("loads and initial saves precede SIGTERM and first worker",all(src.index(n)<src.index("_signal.signal(")<src.index("target=_telegram_sender_worker") for n in ("zones_load()","zones_outbox_load()","load_state()","load_neuro_state()","load_nq_state()","zones_fix_dup_pids()","restart_note_on_start()")))
  legacy=Path(g["ZONES_OUTBOX_FILE"]);out=Path(str(legacy)+".v2")
  item={"t":1,"text":"pending","target":"9001:17"}
  out.write_text(json.dumps({"version":2,"items":[item]}))
  g2=fixture(out.parent)
  ck("unloaded outbox loads before flush, preserves pending",g2["_zones_outbox_save"]() is True and json.loads(out.read_text())["items"]==[item])
  g2["zones_outbox_load"]();ck("queued notification preserved without duplication",g2["_zones_outbox"]==[item] and g2["_zones_outbox_save"]())
  out.write_text("damaged");g2=fixture(out.parent);g2["zones_outbox_load"]()
  ck("damaged outbox preserved outside active queue",g2["_zones_outbox_save"]() is True and any(q.read_text()=="damaged" for q in out.parent.glob(out.name+".invalid-*")))

 good={"pos":{"STX_USDT":{"mode":"cas","bsym":"STXUSDT","pending":"test"}}}
 g=fixture(testdir("bno"));p=Path(g["BNO_FILE"]);b=Path(str(p)+".bak");p.write_text('{"pos":"broken"}');b.write_text(json.dumps(good))
 g["bno_load"]();ck("malformed BNO vs healthy backup",g["_BNO"]["pos"]==({} if base else good["pos"]))
 ck("BNO save is durable",g["bno_save"]() is True)
 ck("recovery backup "+("was destroyed" if base else "retains ownership"),json.loads(b.read_text())==({"pos":"broken"} if base else good))
 if not base:
  for variant in ("{",json.dumps({"pos":None}),json.dumps({"pos":{"STX_USDT":None}}),json.dumps({"pos":{"STX_USDT":{"mode":[],"bsym":"STXUSDT"}}}),json.dumps({"pos":[]}),"{}", "[]"):
   p.write_text(variant);b.write_text("broken");g=fixture(p.parent)
   for _ in range(2):
    ck("unreadable BNO is not a new empty account",g["bno_load"]() is False and g["bno_save"]() is False and g["_bno_reserved"]("STXUSDT") and p.read_text()==variant and b.read_text()=="broken")
  p.unlink();b.unlink();g=fixture(p.parent);ck("new BNO init legitimate",g["bno_load"]() and g["_BNO"]["loaded"] and not g["_bno_reserved"]("STXUSDT"))
  p.write_text('{"pos":{}}');b.write_text(json.dumps(good));g=fixture(p.parent);ck("legit empty BNO primary overrides backup",g["bno_load"]() and g["_BNO"]["pos"]=={})
 # Deterministic interleaving: gate admission precisely before acquiring the real lock. No sleeps to select ordering.
 g=fixture(testdir("quiet"));arr=threading.Event();go=threading.Event();ran=threading.Event()
 class Gate:
  def __init__(self,inner): self.inner=inner
  def __enter__(self):
   if threading.current_thread().name=="op" and not arr.is_set():arr.set();assert go.wait(3)
   return self.inner.__enter__()
  def __exit__(self,*args):return self.inner.__exit__(*args)
  def __getattr__(self,k):return getattr(self.inner,k)
 g["_XOP"]["lock"]=Gate(g["_XOP"]["lock"])
 @g["exchange_guarded"]
 def op():ran.set()
 t=threading.Thread(name="op",target=op);t.start();assert arr.wait(2);ck("quiesce sees no previously admitted operation",g["exchange_quiesce"](0.04));go.set()
 ck("post-quiesce operation "+("enters anyway" if base else "does not start"),ran.wait(.15)==base)
 if base:g["_XOP"]["stop"]=0
 else:g["_exchange_resume"]()
 t.join(2);ck("explicit resume admits once",ran.is_set() and not t.is_alive() and not g["_XOP"]["n"])
 if not base:
  entered=threading.Event();finish=threading.Event();complete=[]
  @g["exchange_guarded"]
  def inner():complete.append("protected")
  @g["exchange_guarded"]
  def outer():entered.set();finish.wait(2);inner()
  t=threading.Thread(target=outer);t.start();assert entered.wait(2)
  ck("bounded drain on admitted operation",g["exchange_quiesce"](0.02,hold=True) is False)
  finish.set();t.join(2);ck("nested protection completes during stop",complete==["protected"] and g["exchange_quiesce"](0.05,hold=True) and not g["_XOP"]["n"])
  g["_exchange_resume"]()
  # External timeout cannot enter a state save that waits on the stuck operation.
  g2=fixture(testdir("stuckflush"))
  g2["exchange_quiesce"]=lambda *_:False
  g2["save_state"]=lambda:(_ for _ in ()).throw(AssertionError("tried flushing during active exchange operation"))
  ck("failed drain does not enter state locks",g2["save_everything_before_exit"](wait_tg=0,quiet=0) is False)
  for node in tree.body:
   if getattr(node,"name",None) in {"_zm_bn_place","_zm_bn_close","_zm_bn_step","_bno_safe_close","_bno_safe_part","bno_open","_dlm_entry_recover","dlm_bn_place"}:
    ck("exchange admission precedes venue lock "+node.name,ast.unparse(node.decorator_list[0])=="exchange_guarded")
  # Handover cannot compete with exec, and releases on a successful spawn that never takes over.
  g3=fixture(testdir("handover"));seen=[];delays=[]
  clock=[0.]
  def handover_sleep(n):delays.append(n);clock[0]+=n
  def handover_spawn(*_a,**_kw):
   seen.append("spawn")
   return NS(pid=444,poll=lambda:None)
  g3.update(time=NS(time=time.time,monotonic=lambda:clock[0],sleep=handover_sleep),
            subprocess=NS(DEVNULL=None,Popen=handover_spawn),_instance_birth=lambda pid:"123",
            _restart_json_read=lambda p:None)
  g3["exchange_quiesce"]=lambda sec,hold=False:seen.append(("drain",hold)) or True
  g3["save_everything_before_exit"]=lambda:seen.append("flush") or True
  g3["_exchange_resume"]=lambda:seen.append("resume")
  p3={"off":str(D/"not-off"),"keep":"fake.sh"}
  with g3["_SELF_RESTART_LOCK"]:
   ck("handover blocked while another restart executing",not g3["_autostart_handover"](p3) and not seen)
  ck("replacement never arrived: old process resumed at bounded deadline",not g3["_autostart_handover"](p3) and seen==[("drain",True),"flush","spawn","resume"] and delays[0]==2 and all(x==.2 for x in delays[1:]) and 15<=sum(delays[1:])<15.3 and not g3["_SELF_RESTART_LOCK"].locked())
  # An external stop racing the delayed resume owns the closed gate.
  g["_XOP"]["terminating"]=True;g["_XOP"]["stop"]=float("inf");g["_exchange_resume"]()
  ck("SIGTERM admission cannot be reopened by delayed handover",g["_XOP"]["stop"]==float("inf"))
  g["_XOP"]["terminating"]=False;g["_exchange_resume"]()
  # Normal restart: first drain times out, second succeeds; mocked exec returns, so admission must be restored as well.
  sleeps=[];events=[];g.update(time=NS(time=time.time,sleep=sleeps.append),threading=NS(Thread=lambda target,**kw:NS(start=target)),
    os=NS(listdir=lambda _:[],execv=lambda *args:events.append("exec"),environ={},urandom=lambda n:b"x"*n),_RESTART_EXEC_ENV="test_restart_token",_restart_write_note=lambda *args:True,save_everything_before_exit=lambda:events.append("flush"),
    _exchange_resume=lambda:events.append("resume"));q=[False,True]
  g["exchange_quiesce"]=lambda sec,hold=False:(events.append(("drain",hold)),q.pop(0))[1]
  g["self_restart"]("update",0);ck("restart retries drain, permits protection, flushes before exec",events==[("drain",True),"resume",("drain",True),"flush","exec","resume"] and sleeps==[0,60] and not g["_SELF_RESTART_LOCK"].locked() and not g["_SELF_RESTART_SCHEDULE"].locked())
 old="0.99.807";new="0.99.808"
 def code(ver):return ('APP_VERSION = "'+ver+'"\n# app.run(\n#'+'a'*100000).encode()
 def update_fixture(name):
  g=fixture(testdir(name));me=Path(g["__file__"]);me.write_bytes(code(old));bak=Path(str(me)+".bak")
  g["requests"]=NS(get=lambda *a,**kw:NS(raise_for_status=lambda:None,content=code(new)));g["self_update_url"]=lambda:"mock/manual";return g,me,bak
 g,me,bak=update_fixture("update");dl=g["self_update_download"]
 ck("stages candidate",dl(True,"a"*40)==new and bak.read_bytes()==code(old));ck("duplicate staged update",dl()==new and bak.read_bytes()==code(new if base else old))
 g["_boot_write"](dict(g["_boot_read"](),fails=3,t=time.time()))
 # No boot/exec/timer started: crash-loop check runs on disposable real code files.
 with patch.object(threading,"Timer",lambda *a,**k:NS(start=lambda:None)):
  rolled=g["boot_guard"](me=str(me),restart=lambda:None)
 ck("rollback after duplicate stage",rolled==(not base) and me.read_bytes()==code(new if base else old))
 if not base:
  g,me,bak=update_fixture("backupfailure")
  with patch.object(shutil,"copy2",side_effect=OSError("disk full")):
   try:g["self_update_download"](True,"a"*40)
   except RuntimeError:pass
   else:raise AssertionError("update installed without usable backup")
  ck("failed backup keeps running file and no staging residue",me.read_bytes()==code(old) and not bak.exists() and not list(me.parent.glob("*.tmp")))
  g,me,bak=update_fixture("same");bak.write_bytes(code("0.99.806"))
  g["requests"]=NS(get=lambda *a,**kw:NS(raise_for_status=lambda:None,content=code(old)))
  ck("same-version manual update leaves existing fallback untouched",g["self_update_download"]()==old and bak.read_bytes()==code("0.99.806"))
 print(("BASELINE reproduces" if base else "CANDIDATE passes"),len(tested),"checks")
 for k in dict.fromkeys(tested):print(" -",k)
finally: shutil.rmtree(D)

