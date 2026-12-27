"""Scope check for v823 UI-only change: python t_ui_scope823.py BASE822.py CANDIDATE823.py."""
import ast,sys,re,collections
from html.parser import HTMLParser
from pathlib import Path
def get(path):
    t=ast.parse(Path(path).read_text())
    idx=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='INDEX_HTML' for x in n.targets))
    vv=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='APP_VERSION' for x in n.targets))
    html=ast.literal_eval(idx.value)
    tree=[ast.dump(n,include_attributes=False) for n in t.body if n not in (idx,vv)]
    return html,tree,ast.literal_eval(vv.value)
a,ta,va=get(sys.argv[1]);b,tb,vb=get(sys.argv[2])
assert ta==tb,'Non-HTML executable Python changed'
print('PASS all',len(ta),'top-level Python AST nodes excluding APP_VERSION and INDEX_HTML identical',va,'→',vb)
class Events(HTMLParser):
    def __init__(self):
        super().__init__();self.events=collections.Counter();self.ids=collections.Counter()
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k.startswith('on'):self.events[(tag,k,v)]+=1
            if k=='id': self.ids[v]+=1
def inventory(s):
    p=Events();p.feed(s);return p
pa,pb=inventory(a),inventory(b)
assert not(pa.events-pb.events),f'Existing inline HTML actions removed: {pa.events-pb.events}'
assert not(pa.ids-pb.ids),f'Existing static IDs removed: {pa.ids-pb.ids}'
print('PASS existing static actions and ids retained',sum(pa.events.values()),sum(pa.ids.values()))
routes=lambda s:collections.Counter(re.findall(r'[/]api/[A-Za-z0-9_/-]+',s))
assert routes(a)==routes(b),f'API endpoint references changed: removed {routes(a)-routes(b)}, added {routes(b)-routes(a)}'
print('PASS identical embedded endpoint occurrences',sum(routes(a).values()))
