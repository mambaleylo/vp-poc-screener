"""Prove trading path changes are diagnostic calls only."""
import ast,sys,copy,re
from pathlib import Path
def parse(p):
 t=ast.parse(Path(p).read_text())
 def key(n):
  if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
  if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
 return t,{key(n):n for n in t.body if key(n)},key
a,o,key=parse(sys.argv[1]);b,n,_=parse(sys.argv[2])
added={"_journal_confirmed_close"}
ticks={"_level_bn_settle","_nx_finish","_prx_finish","_cas_settle_binance","_rbx_finish"}
changed={"APP_VERSION","_journal_known_outcome","api_errors","INDEX_HTML"}|ticks
d=lambda n:ast.dump(n,include_attributes=False)
assert set(n)-set(o)==added and not(set(o)-set(n))
assert [d(x) for x in a.body if key(x) not in changed|added]==[d(x) for x in b.body if key(x) not in changed|added]
class Strip(ast.NodeTransformer):
 def visit_Try(self,x):
  if (len(x.body)==1 and isinstance(x.body[0],ast.Expr) and isinstance(x.body[0].value,ast.Call)
      and isinstance(x.body[0].value.func,ast.Name) and x.body[0].value.func.id=="_journal_confirmed_close"):
    assert len(x.handlers)==1 and isinstance(x.handlers[0].body[0],ast.Pass)
    self.count+=1;return None
  return self.generic_visit(x)
for fn in ticks:
 q=Strip();q.count=0
 assert d(q.visit(copy.deepcopy(n[fn])))==d(o[fn]),fn
 assert q.count==1
routes=lambda z:sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",ast.literal_eval(z["INDEX_HTML"].value)))
assert routes(o)==routes(n)
print("PASS exact AST except read-only API, journal, UI and five diagnostic calls; no changed API routes")
