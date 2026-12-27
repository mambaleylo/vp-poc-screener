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
 def test_photo_429_replayed_not_lost(self):
  z={"posts":[],"tg_offset":42,"tg_last_error":"stale"};offs=[];saved=[];sleeps=[];photos=[];nfile=[0]
  def get(url,params=None,timeout=None):
   if url.endswith("getUpdates"):
    offs.append(params["offset"])
    if len(offs)>2:raise End
    return types.SimpleNamespace(json=lambda:{"ok":True,"result":[{"update_id":42,"message":{"chat":{"id":11},"photo":[{"file_id":"mock","file_size":7}]}}]})
   if url.endswith("getFile"):
    nfile[0]+=1
    if nfile[0]==1:return types.SimpleNamespace(status_code=429,json=lambda:{"ok":False,"error_code":429,"parameters":{"retry_after":7}})
    return types.SimpleNamespace(status_code=200,json=lambda:{"ok":True,"result":{"file_path":"photo/m"}})
   if url.endswith("photo/m"):return types.SimpleNamespace(status_code=200,content=b"mock-photo")
   raise AssertionError
  ns=setup({"_ZoneTelegramRetry","_zones_tg_file","zones_tg_loop"},requests=types.SimpleNamespace(get=get),json=json,
           time=types.SimpleNamespace(sleep=sleeps.append),TELEGRAM_BOT_TOKEN="mock",TELEGRAM_CHAT_ID="11",
           ZONES=z,_zones_lock=threading.Lock(),heartbeat=lambda *a:None,zones_save=lambda:saved.append(z["tg_offset"]),
           _zones_strong_only=lambda:False,_zut_seen=lambda *a:False,zones_add_post=lambda data,**kw:(photos.append(data) or {},[]),
           zones_notify=lambda *a:None,zones_post_summary=lambda *a:"posted")
  with self.assertRaises(End):ns["zones_tg_loop"]()
  self.assertEqual(offs,[42,42,43]);self.assertEqual(saved,[42,43]);self.assertEqual(sleeps,[7]);self.assertEqual(photos,[b"mock-photo"])
  self.assertIsNone(z["tg_last_error"])
if __name__=="__main__":unittest.main()
