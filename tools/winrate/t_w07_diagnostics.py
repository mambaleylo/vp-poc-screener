"""W05/W06/W07 offline diagnostics regression. AST functions only; no external traffic."""
import ast, json, math, pathlib, re, sys, threading, types, unittest
P=pathlib.Path(sys.argv.pop(1)) if len(sys.argv)>1 else pathlib.Path(__file__).parents[2]/"vp_poc_screener.py"
tree=ast.parse(P.read_text())
def setup(names,assignments=(),**g):
 nodes=[n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in names or isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in assignments for t in n.targets)]
 exec(compile(ast.Module(body=nodes,type_ignores=[]),str(P),"exec"),g)
 return g
class End(BaseException):pass
class Test(unittest.TestCase):
 def test_idle_and_stale_alerts(self):
  ns=setup({"zones_monitor_tick","bot_ping_text","stalled_loops","zones_monitor_stuck_txt"},{"LOOP_MAX_GAP_SEC","LOOP_LABELS"},
        time=types.SimpleNamespace(time=lambda:10000),_PROC_START=2000,APP_VERSION="0.99.807",_zones_lock=threading.Lock(),
        ZONES={"posts":[],"zones":[],"monitor_ok":8500},_ZMON={"stage":"old","since":10,"pass_start":2},_loop_waiting_for_slot=lambda _:False,_zones_strong_only=lambda:False)
  ns["zones_monitor_tick"]();p=ns["bot_ping_text"]()
  self.assertIn("нет активных",p);self.assertNotIn("молчит",p)
  ns["_loop_heartbeats"]={k:10000 for k in ns["LOOP_MAX_GAP_SEC"]}
  ns["_loop_heartbeats"].update(zones_monitor_loop=1,zm_loop=1)
  self.assertEqual({x["name"] for x in ns["stalled_loops"]()},{"zones_monitor_loop","zm_loop"})
if __name__=="__main__":unittest.main()
