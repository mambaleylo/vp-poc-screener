"""v825 startup/restart-only AST check, no application import."""
import ast, sys
from pathlib import Path
def read(p):return ast.parse(Path(p).read_text())
a,b=read(sys.argv[1]),read(sys.argv[2])
def key(n):
 if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
 if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
 if isinstance(n,ast.If) and "__name__" in ast.unparse(n.test):return "_early_main" if n.lineno<1000 else "_main"
 return None
changed={"APP_VERSION","boot_guard","_early_main","_main","_autostart_scripts","_autostart_handover","autostart_set","_restart_start_record","self_restart"}
added={"_INSTANCE_FD","_INSTANCE_ENV","_INSTANCE_BUSY_EXIT","_instance_birth","_instance_other_servers","_instance_claim","_instance_execv","_KEEPALIVE_CODE","_autostart_script_write","_autostart_refresh_generated","_RESTART_KEEP_EXIT","_RESTART_KEEP_AT","_RESTART_HANDOVER_TOKEN"}
removed={"stop_previous_instances"}
dump=lambda n:ast.dump(n,include_attributes=False)
assert [dump(n) for n in a.body if key(n) not in changed|removed]==[dump(n) for n in b.body if key(n) not in changed|added]
m0=next(n for n in a.body if key(n)=="_main");m1=next(n for n in b.body if key(n)=="_main")
assert [dump(n) for n in m0.body if ast.unparse(n)!="stop_previous_instances()"]==[dump(n) for n in m1.body if ast.unparse(n)!="_autostart_refresh_generated()"]
# Every original state load and every original scanner/worker start preserved.
print("PASS unchanged trading/model/UI Python AST and all entry-point worker starts")
