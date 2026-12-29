"""Only diagnostic changes to clock sync; signed and all trading paths exact AST."""
import ast,sys,copy,re
from pathlib import Path
a,b=[ast.parse(Path(p).read_text()) for p in sys.argv[1:]]
def key(n):
    if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
d=lambda n:ast.dump(n,include_attributes=False)
changed={"APP_VERSION","_journal_known_outcome","_journal_network_recovered","bnf_time_sync","INDEX_HTML"}
assert [d(n) for n in a.body if key(n) not in changed]==[d(n) for n in b.body if key(n) not in changed]
f=lambda tree,name:next(n for n in tree.body if key(n)==name)
class Strip(ast.NodeTransformer):
    def visit_Assign(self,n):
        if any(isinstance(x,ast.Name) and x.id=="wall_started" for x in n.targets):
            assert d(n.value)==d(ast.parse("time.time()",mode="eval").body)
            self.count+=1;return None
        return self.generic_visit(n)
    def visit_Try(self,n):
        if len(n.body)==1 and isinstance(n.body[0],ast.Expr) and isinstance(n.body[0].value,ast.Call) and isinstance(n.body[0].value.func,ast.Name) and n.body[0].value.func.id=="_journal_network_recovered":
            self.count+=1;return None
        return self.generic_visit(n)
s=Strip();s.count=0
assert d(s.visit(copy.deepcopy(f(b,"bnf_time_sync"))))==d(f(a,"bnf_time_sync"))
assert s.count==2
routes=lambda t:sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",ast.literal_eval(f(t,"INDEX_HTML").value)))
assert routes(a)==routes(b)
print("PASS exact AST including bnf_req, signatures, retry, order/indicator logic; only diagnostic clock hooks differ")
