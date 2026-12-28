"""Prove that v826 changes journal diagnostics only, including scheduler branches."""
import ast,sys,copy
from pathlib import Path
def parse(p):
    t=ast.parse(Path(p).read_text())
    def key(n):
        if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
    return t,{key(n):n for n in t.body if key(n)},key
a,old,key=parse(sys.argv[1]);b,new,_=parse(sys.argv[2])
added={"_journal_known_outcome","_journal_partial_failure","_PARTIAL_JOURNAL_LOCK","_PARTIAL_JOURNAL_SEEN"}
ticks={"cas_part_tick","emx_part_tick","smc_be_tick","rbx_half_tick"}
changed={"APP_VERSION","error_to_russian","_errors_with_ru","log_level","log_error","_LVL_INFO"}|ticks
dump=lambda n:ast.dump(n,include_attributes=False)
assert set(new)-set(old)==added
assert not(set(old)-set(new))
assert [dump(n) for n in a.body if key(n) not in changed|added]==[dump(n) for n in b.body if key(n) not in changed|added]
class Strip(ast.NodeTransformer):
    def visit_Expr(self,n):
        c=n.value
        if isinstance(c,ast.Call) and isinstance(c.func,ast.Name):
            if c.func.id=="_journal_partial_failure" or (c.func.id=="log_error" and "не подтверждено —" in ast.unparse(c)):
                self.n+=1;return None
        return self.generic_visit(n)
for fn in ticks:
    x,y=Strip(),Strip();x.n=y.n=0
    assert dump(x.visit(copy.deepcopy(old[fn])))==dump(y.visit(copy.deepcopy(new[fn]))),fn
    assert y.n==1 and x.n==(1 if fn=="cas_part_tick" else 0)
print("PASS exact AST invariants: 4 scheduler diagnostic-only changes, everything else including HTML and trading helpers unchanged")
