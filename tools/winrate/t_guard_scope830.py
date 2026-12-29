"""Only version, read-only guard code and its status displays changed."""
import ast,re,sys
from pathlib import Path
a,b=[ast.parse(Path(x).read_text()) for x in sys.argv[1:]]
def key(n):
    if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
def d(n):return ast.dump(n,include_attributes=False)
changed={"APP_VERSION","_tg_guard_algo_rows","_tg_snapshot","_tg_evaluate","trade_guard_once","bot_status_text","INDEX_HTML"}
assert [d(n) for n in a.body if key(n) not in changed]==[d(n) for n in b.body if key(n) not in changed]
def routes(t):
    html=ast.literal_eval(next(n.value for n in t.body if key(n)=="INDEX_HTML"))
    return sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",html))
assert routes(a)==routes(b)
print("PASS: exact AST outside guard/status/version/HTML; shared order parser, all trading and strategies untouched")
