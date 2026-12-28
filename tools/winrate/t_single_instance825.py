"""Actual independent processes / generated supervisor scripts, only synthetic
bots in an isolated temp directory. No real bot import, network or exchange.
"""
import ast, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
src=Path(sys.argv[1] if len(sys.argv)>1 else "vp_poc_screener.py")
tree=ast.parse(src.read_text())
funcs={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
keeper=ast.literal_eval(next(n.value for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="_KEEPALIVE_CODE" for t in n.targets)))
names=["_instance_birth","_instance_other_servers","_instance_claim","_instance_execv"]
code="import os,sys,time,json,threading,shutil,re,subprocess\n_INSTANCE_FD=None\n_INSTANCE_ENV='_VP_INSTANCE_FD'\n_INSTANCE_BUSY_EXIT=75\n"+"\n".join(ast.unparse(funcs[n]) for n in names)+"\n"
# The exact generated keeper, with no bot import or external requests.
def scripts(p):
    g=dict(shutil=shutil,os=os,sys=sys,re=__import__("re"),autostart_extras=lambda:[],_KEEPALIVE_CODE=keeper)
    exec(compile(ast.Module(body=[funcs["_sh_q"],funcs["_autostart_scripts"]],type_ignores=[]),"<scripts>","exec"),g)
    return g["_autostart_scripts"](p)
def paths(d):
    return {k:str(d/v) for k,v in dict(bot="vp_poc_screener.py",dir=".",keep="vp_keepalive.sh",check="vp_check.sh",
        pid="vp_keepalive.pid",off="off",log="vp_bot.log",boot="boot.sh").items()}
def wait(pred,secs=8):
    end=time.monotonic()+secs
    while time.monotonic()<end:
        if pred():return
        time.sleep(.05)
    raise AssertionError("timed out")
def lines(p):return p.read_text().splitlines() if p.exists() else []
def proc(args,**kw):return subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,**kw)
checks=0
def ck(v,msg):
    global checks
    assert v,msg;checks+=1
def stop(p):
    if p.poll() is None:
        p.terminate()
        try:p.wait(4)
        except subprocess.TimeoutExpired:p.kill();p.wait(4)
with tempfile.TemporaryDirectory(prefix="vp-instance-test-") as tmp:
    d=Path(tmp)
    # This is a small fixture script, not the actual bot. Explicitly exercise
    # the production lock helpers and a real execv preserving the same PID.
    bot=d/"vp_poc_screener.py";events=d/"events";go=d/"go";quit_=d/"quit"
    body=f"""
EVENTS={str(events)!r}
if '--legacy' in sys.argv or '--calc-worker' in sys.argv:
    with open(EVENTS,'a') as f:f.write('legacy '+str(os.getpid())+'\\n')
    while not os.path.exists({str(quit_)!r}):time.sleep(.05)
    sys.exit(0)
if not _instance_claim():sys.exit(75)
with open(EVENTS,'a') as f:f.write(('after' if '--after' in sys.argv else 'start')+' '+str(os.getpid())+' '+str(_INSTANCE_FD)+'\\n')
if '--exec' in sys.argv:
    while not os.path.exists({str(go)!r}):time.sleep(.02)
    _instance_execv(sys.executable,[sys.executable,__file__,'--after'])
while not os.path.exists({str(quit_)!r}):time.sleep(.05)
"""
    bot.write_text(code+body)
    a=b=c=None
    try:
        a=proc([sys.executable,str(bot),"--exec"])
        wait(lambda:len(lines(events))==1)
        b=proc([sys.executable,str(bot)])
        ck(b.wait(5)==75 and a.poll() is None,"duplicate declined without killing owner")
        go.touch()
        wait(lambda:len(lines(events))==2)
        first,last=lines(events)
        ck(first.split()[1]==last.split()[1]==str(a.pid),"exec PID retained")
        ck(last.startswith("after "),"new image acquired inherited lock")
        c=proc([sys.executable,str(bot)])
        ck(c.wait(5)==75 and a.poll() is None,"after exec lock held")
        quit_.touch();ck(a.wait(5)==0,"owner exits normally")
    finally:
        for p in (a,b,c):
            if p:stop(p)
    quit_.unlink();go.unlink();events.unlink()
    # Simultaneous startup, not a mere sequential test.
    a=proc([sys.executable,str(bot)]);b=proc([sys.executable,str(bot)])
    try:
        wait(lambda:(a.poll()==75 or b.poll()==75) and len(lines(events))==1)
        ck(sum(p.poll() is None for p in (a,b))==1,"one owner in concurrent start")
        quit_.touch()
        ck(sorted([a.wait(4),b.wait(4)])==[0,75],"concurrent outcomes")
    finally:stop(a);stop(b)
    quit_.unlink();events.unlink()
    a=proc([sys.executable,str(bot),"--legacy"])
    try:
        wait(lambda:len(lines(events))==1)
        b=proc([sys.executable,str(bot)])
        ck(b.wait(6)==75 and a.poll() is None,"old unguarded same-path process not killed")
        ck(len(lines(events))==1,"legacy guarded before new business")
    finally:stop(a)
    events.unlink()
    a=proc([sys.executable,str(bot),"--calc-worker"])
    try:
        wait(lambda:len(lines(events))==1)
        b=proc([sys.executable,str(bot)])
        wait(lambda:len(lines(events))==2)
        ck(a.poll() is None and b.poll() is None,"calculator independent of real server lock")
        quit_.touch();ck(a.wait(4)==b.wait(4)==0,"fixture both end")
    finally:stop(a);stop(b)
    # Supervisor lock, actual negative signal status from the child and normal
    # exit status; exact generated shell, two simultaneous starts.
    d2=d/"super";d2.mkdir();p=paths(d2);starts=d2/"starts"
    Path(p["bot"]).write_text(f"""import os,sys,json,signal
f={str(starts)!r}
n=len(open(f).read().splitlines()) if os.path.exists(f) else 0
with open(f,'a') as o:o.write(json.dumps([os.environ.get('_VP_KEEP_EXIT_CODE'),os.environ.get('_VP_KEEP_EXIT_AT')])+'\\n')
if n==0:os.kill(os.getpid(),signal.SIGTERM)
sys.exit(42)
""")
    sc=scripts(p);Path(p["keep"]).write_text(sc["keep"]);Path(p["check"]).write_text(sc["check"])
    ck(subprocess.run(["sh","-n",p["keep"]]).returncode==0,"valid generated shell")
    a=proc(["sh",p["keep"]]);b=proc(["sh",p["keep"]])
    try:
        wait(lambda:len(lines(starts))==1 and (a.poll()==0 or b.poll()==0))
        ck(len(lines(starts))==1,"one supervisor")
        wait(lambda:len(lines(starts))>=3,secs=26)
        samples=[json.loads(x) for x in lines(starts)]
        ck(samples[0][0] is None and samples[1][0]=="-15" and samples[2][0]=="42","real child returncodes passed")
        ck(samples[1][1] and samples[2][1],"recorded stop timestamp")
        text=Path(p["log"]).read_text()
        ck("returncode= -15" in text and "returncode= 42" in text,"actual returncodes in log")
        Path(p["off"]).touch()
        ck(a.wait(4)==b.wait(4)==0,"off ends supervisor without duplicate")
    finally:
        Path(p["off"]).touch();stop(a);stop(b)
    # Actual controlled handover, protected by the two OS locks; only the old
    # fixture may exit itself, the supervisor never kills another process.
    d3=d/"handover";d3.mkdir();p=paths(d3);events=d3/"events";ex=d3/"exit";note=d3/"note"
    helpers=ast.unparse(funcs["_autostart_handover"])
    body=f"""
EVENTS={str(events)!r}
if not _instance_claim():sys.exit(75)
with open(EVENTS,'a') as f:f.write(json.dumps([os.getpid(),os.environ.get('_VP_HANDOVER_NOTE_TOKEN')])+'\\n')
if '--handover' in sys.argv:
    _SELF_RESTART_LOCK=threading.Lock();_XOP={{'terminating':False}};EXCH_QUIET_SEC=1
    exchange_quiesce=lambda *a,**k:True
    save_everything_before_exit=lambda:True
    _exchange_resume=lambda:None
    tg_outbox_push=log_error=lambda *a,**k:None
    def _restart_json_read(p):
        with open(p) as f:return json.load(f)
    def _restart_write_note(why,detail,token):
        with open({str(note)!r},'w') as f:json.dump([why,token],f)
        return True
    {helpers.replace(chr(10),chr(10)+'    ')}
    _autostart_handover({p!r})
    sys.exit(10)
while not os.path.exists({str(ex)!r}):time.sleep(.05)
"""
    Path(p["bot"]).write_text(code+body);sc=scripts(p);Path(p["keep"]).write_text(sc["keep"])
    a=proc([sys.executable,p["bot"],"--handover"])
    try:
        ck(a.wait(20)==0,"predecessor exits only after readiness")
        wait(lambda:len(lines(events))==2,secs=10)
        old,new=(json.loads(x) for x in lines(events))
        ck(old[0]==a.pid and old[0]!=new[0] and new[1]==json.loads(note.read_text())[1],"handover token exact")
        Path(p["off"]).touch();ex.touch()
        wait(lambda: "returncode= 0" in Path(p["log"]).read_text(),secs=6)
    finally:
        Path(p["off"]).touch();ex.touch();stop(a)
print("PASS",checks,"real process/keeper/exec/handover checks")
