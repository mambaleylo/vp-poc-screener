"""Check v824 only adds diagnostic observation around existing read operations.
Usage: python t_network_recovery_scope824.py BASE823.py CANDIDATE824.py
"""
import ast, sys, copy
from pathlib import Path
def named(path):
    tr=ast.parse(Path(path).read_text())
    def name(n):
        if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
        return None
    return tr,{name(n):n for n in tr.body if name(n) is not None},name
a,old,key=named(sys.argv[1]);b,new,_=named(sys.argv[2])
added={"_journal_network_recovered","_journal_positions_recovered","_journal_candles_recovered"}
changed={"APP_VERSION","INDEX_HTML","_ERR_MODULES","_ERR_CAUSES","error_to_russian","binance_recent","dlm_bn_tick"}
assert set(new)-set(old)==added, set(new)-set(old)
assert not (set(old)-set(new))
dump=lambda n:ast.dump(n,include_attributes=False)
assert [dump(n) for n in a.body if key(n) not in changed|added] == [dump(n) for n in b.body if key(n) not in changed|added]
class Strip(ast.NodeTransformer):
    def visit_Try(self,n):
        # All new hooks are best-effort and have one call under try/except.
        if (len(n.body)==1 and isinstance(n.body[0],ast.Expr) and isinstance(n.body[0].value,ast.Call)
                and isinstance(n.body[0].value.func,ast.Name) and n.body[0].value.func.id in added):
            assert len(n.handlers)==1 and isinstance(n.handlers[0].body[0],ast.Pass)
            self.removed+=1;return None
        return self.generic_visit(n)
    def visit_Assign(self,n):
        if len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id=="started":
            assert ast.unparse(n.value)=="time.time()"
            self.removed+=1;return None
        return n
for name,count in (("binance_recent",2),("dlm_bn_tick",1)):
    t=Strip();t.removed=0
    assert dump(t.visit(copy.deepcopy(new[name])))==dump(old[name]),name
    assert t.removed==count,(name,t.removed)
import re
def routes(d):
    return sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",ast.literal_eval(d["INDEX_HTML"].value)))
assert routes(old)==routes(new)
print("PASS exact core read/trading functions after removing observation hooks; other Python AST and UI API paths unchanged")
