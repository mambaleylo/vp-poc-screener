"""Generated-script migration and simultaneous check smoke, synthetic files only."""
import ast, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
tree=ast.parse(Path(sys.argv[1]).read_text())
names={"_sh_q","_autostart_scripts","_autostart_script_write","_autostart_refresh_generated","_KEEPALIVE_CODE"}
nodes=[n for n in tree.body if getattr(n,"name",None) in names or isinstance(n,ast.Assign) and any(getattr(t,"id",None) in names for t in n.targets)]
checks=0
def ck(v,msg):
 global checks
 assert v,msg;checks+=1
with tempfile.TemporaryDirectory(prefix="vp-autostart-fixture-") as x:
 d=Path(x);p={k:str(d/v) for k,v in dict(bot="fake.py",dir=".",keep="vp_keepalive.sh",check="vp_check.sh",pid="vp_keepalive.pid",off="off",log="vp_bot.log",boot="boot.sh").items()}
 logs=[];g=dict(os=os,shutil=shutil,re=re,sys=sys,tempfile=tempfile,autostart_extras=lambda:[],_autostart_paths=lambda:p,log_error=logs.append)
 exec(compile(ast.Module(body=nodes,type_ignores=[]),"<scripts>","exec"),g)
 k,c=Path(p["keep"]),Path(p["check"])
 oldk="# VP-POC: the bot again 10 s after it stops\n";oldc="# VP-POC: start the keepalive loop unless the bot answers\n"
 k.write_text(oldk);c.write_text(oldc)
 Path(p["off"]).touch();g["_autostart_refresh_generated"]();ck(k.read_text()==oldk and c.read_text()==oldc,"off unchanged")
 Path(p["off"]).unlink();g["_autostart_refresh_generated"]()
 ck("keepalive guard v0.99.825" in k.read_text() and "atomic lock" in c.read_text(),"generated legacy scripts upgraded")
 ck(k.stat().st_mode&0o777==0o755 and c.stat().st_mode&0o777==0o755,"execute bit retained")
 # Partial migration must be retryable; custom script must not be overwritten.
 c.write_text(oldc);g["_autostart_refresh_generated"]();ck("atomic lock" in c.read_text(),"partial retry")
 custom="# personal script";k.write_text(custom);g["_autostart_refresh_generated"]();ck(k.read_text()==custom,"custom untouched")
 sc=g["_autostart_scripts"](p);k.write_text(sc["keep"])
 # Synthetic failed health probe only. The simultaneous checks exercise the
 # real shell launch and supervisor lock despite a stale PID of a live process.
 c.write_text("\n".join("false" if "urllib.request.urlopen" in ln else ln for ln in sc["check"].splitlines())+"\n")
 starts=d/"starts";Path(p["bot"]).write_text(f"with open({str(starts)!r}, 'a') as f:f.write('start\\n')\n")
 Path(p["pid"]).write_text(str(os.getpid()))
 procs=[subprocess.Popen(["sh",str(c)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) for _ in range(6)]
 try:
  for t in procs:t.wait(4)
  end=time.monotonic()+5
  while not starts.exists() and time.monotonic()<end:time.sleep(.1)
  time.sleep(1)
  ck(starts.exists() and starts.read_text().splitlines()==["start"],"six checks single keeper despite stale live PID")
  ck(int(Path(p["pid"]).read_text())!=os.getpid(),"actual supervisor PID recorded")
 finally:
  Path(p["off"]).touch();time.sleep(1.3)
 ck(not logs,logs)
print("PASS",checks,"migration/check race tests")
