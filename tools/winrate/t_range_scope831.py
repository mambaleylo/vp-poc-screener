"""No trading or scan changes outside diagnostic wrapper."""
import ast, re, sys, copy
from pathlib import Path
a,b=[ast.parse(Path(x).read_text()) for x in sys.argv[1:]]
def key(n):
    if isinstance(n,(ast.FunctionDef,ast.ClassDef)):return n.name
    if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):return n.targets[0].id
def d(n):return ast.dump(n,include_attributes=False)
changed={"APP_VERSION","_journal_range_recovered","_journal_network_recovered","binance_klines","INDEX_HTML"}
assert [d(n) for n in a.body if key(n) not in changed]==[d(n) for n in b.body if key(n) not in changed]
def routes(t):
    html=ast.literal_eval(next(n.value for n in t.body if key(n)=="INDEX_HTML"))
    return sorted(re.findall(r"/api/[A-Za-z0-9_/-]+",html))
assert routes(a)==routes(b)
# The actual HTTP call and candle conversion expression are bytecode-AST identical.
def call(t):
    fn=next(n for n in t.body if key(n)=="binance_klines")
    return [d(n) for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute)
       and ((isinstance(n.func.value,ast.Name) and n.func.value.id=="requests") or n.func.attr=="json")], [d(n) for n in ast.walk(fn) if isinstance(n,ast.ListComp)]
assert call(a)==call(b)
print("PASS: AST scope, HTTP/parse, scan and trading unchanged")
