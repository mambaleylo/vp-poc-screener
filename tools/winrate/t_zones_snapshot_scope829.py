"""Exact scope and entry conditions, read-only snapshot parity."""
import ast,sys,re
from pathlib import Path
a,b=[ast.parse(Path(p).read_text()) for p in sys.argv[1:]]
def key(n):
    if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
d=lambda n:ast.dump(n,include_attributes=False)
changed={"APP_VERSION","_journal_network_recovered","_zm_bn_snapshot","_zm_bn_arm","INDEX_HTML"}
assert [d(n) for n in a.body if key(n) not in changed]==[d(n) for n in b.body if key(n) not in changed]
f=lambda tree,name:next(n for n in tree.body if key(n)==name)
aa,bb=[f(t,"_zm_bn_arm").body for t in (a,b)]
assert [d(x) for x in aa[:2]]==[d(x) for x in bb[:2]],"real order branch unchanged"
assert d(aa[-2])==d(bb[-2]),"entry distance, price side and cadence unchanged"
assert d(aa[-3])==d(bb[-3]),"direction unchanged"
routes=lambda t:sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",ast.literal_eval(f(t,"INDEX_HTML").value)))
assert routes(a)==routes(b)
print("PASS exact scope; order placement, exits, protection, entry distance/cooldown, API routes and other modules unchanged")
