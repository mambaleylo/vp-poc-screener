"""Offline Telegram model-review regression tests, no bot/Telegram/GitHub or trades."""
import ast, base64, hashlib, json, math, os, re, sys, threading, time, copy
from pathlib import Path
from types import SimpleNamespace
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
tree=ast.parse(src.read_text())
names={"retrain_reports_tick","retrain_reports_loop","retrain_callback","retrain_models_command"}
nodes=[]
for n in tree.body:
    if isinstance(n,ast.FunctionDef) and (n.name.startswith("_rr_") or n.name in names):
        nodes.append(n)
    elif isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id.startswith("_RETRAIN_") for t in n.targets):
        nodes.append(n)
out=[]; writes=[]; state={}
ns=globals().copy()
ns.update(__file__=str(src), TELEGRAM_ENABLED=True, TELEGRAM_BOT_TOKEN="mock", TELEGRAM_CHAT_ID="123",
          LAB_REPO="mambaleylo/vp-poc-screener", state_read=lambda *a:None, state_write=lambda p,d:writes.append(copy.deepcopy(d)),
          tg_outbox_push=lambda msg,**kw:out.append((msg,kw)), github_token=lambda:"mock-gh-token")
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(src),"exec"),ns)
def get(n): return ns[n]
owner=get("_rr_owner")
assert owner({"chat":{"type":"private","id":123}},{"id":123,"is_bot":False})
assert not owner({"chat":{"type":"group","id":123}},{"id":123})
assert not owner({"chat":{"type":"private","id":123}},{"id":124})
assert not owner({"chat":{"type":"private","id":123}},{"id":123,"is_bot":True})
sha=get("_rr_git_sha")
now=int(time.time())
old={"ver":4,"rule":{"entry":"far"},"feats":["a"],"models":[[[0,1.0,1,2.0,3.0]]],
     "thr":.3,"trained_to":now-86400*90,"research":{},"q":.95,"side_cap":12}
new=copy.deepcopy(old);new.update(trained_to=now-86400,thr=.31,models=[[[0,1.0,1,4.0,5.0]]])
encode=lambda d:json.dumps(d,separators=(",",":")).encode()
old_raw,new_raw=encode(old),encode(new)
item={"module":"zones","status":"candidate","base_blob_sha":sha(old_raw),"candidate_sha256":hashlib.sha256(new_raw).hexdigest(),
      "candidate_path":"extra-yearly/runs/12345-1/vp_zones_model.json","old_trained_to":old["trained_to"],
      "new_trained_to":new["trained_to"],"comparison":{"old":{"n":30,"avg_R":.2},"new":{"n":31,"avg_R":.3}},"reason":"standalone"}
manifest={"schema":1,"kind":"extra-yearly","run_id":"12345-1","created_at":now,"items":[item]}
validate=get("_rr_validate_manifest")
assert validate("extra-yearly",manifest,now)==manifest
bad=copy.deepcopy(manifest);bad["items"][0]["candidate_path"]="../attack.json"
try:validate("extra-yearly",bad,now)
except ValueError:pass
else:raise AssertionError("path traversal accepted")
assert "Было → стало" in get("_rr_item_text")(item)
legacy={"schema":1,"kind":"pr-monthly","run_id":"23456.1","created_at":now,"items":[{"module":"prv","status":"accepted","comparison":{"signals":{"old":10,"new":11},"pnl_available":False}}]}
assert validate("pr-monthly",legacy,now)==legacy
assert "10 → 11" in get("_rr_item_text")(legacy["items"][0])
assert "Сравнение доходности не опубликовано" in get("_rr_item_text")(legacy["items"][0])
assert get("_rr_model_check")(old_raw,new_raw,item)=="vp_zones_model.json"
broken=copy.deepcopy(new);broken["models"][0][0][0]=42;broken_raw=encode(broken)
try:get("_rr_model_check")(old_raw,broken_raw,dict(item,candidate_sha256=hashlib.sha256(broken_raw).hexdigest()))
except ValueError:pass
else:raise AssertionError("bad tree accepted")
changed=copy.deepcopy(new);changed["rule"]["entry"]="near";changed_raw=encode(changed)
try:get("_rr_model_check")(old_raw,changed_raw,dict(item,candidate_sha256=hashlib.sha256(changed_raw).hexdigest()))
except ValueError:pass
else:raise AssertionError("strategy change accepted")
def r(code,data):return SimpleNamespace(status_code=code,json=lambda:data)
calls=[];current=[sha(old_raw)]
def fake_gh(method,url,tok,**kw):
    assert url.startswith("https://api.github.com/repos/mambaleylo/vp-poc-screener/")
    calls.append((method,url))
    if method=="GET" and "/contents/" in url:return r(200,{"sha":current[0]})
    if method=="GET" and "/git/blobs/" in url:return r(200,{"encoding":"base64","content":base64.b64encode(old_raw).decode()})
    if method=="PUT":
        body=kw["json"];assert body["sha"]==sha(old_raw) and body["branch"]=="main"
        assert base64.b64decode(body["content"])==new_raw
        current[0]=sha(new_raw);return r(200,{})
    raise AssertionError("unexpected call")
ns["_gh"]=fake_gh;ns["_rr_raw"]=lambda path,limit:new_raw
promote=get("_rr_promote")
assert promote(item)=="опубликована"
assert sum(m=="PUT" for m,_ in calls)==1
assert promote(item)=="уже опубликована"
assert sum(m=="PUT" for m,_ in calls)==1
current[0]="a"*40
try:promote(item)
except ValueError:pass
else:raise AssertionError("stale candidate applied")
assert sum(m=="PUT" for m,_ in calls)==1
current[0]=sha(old_raw)
def timeout_gh(method,url,tok,**kw):
    if method=="PUT":
        fake_gh(method,url,tok,**kw)
        raise TimeoutError()
    return fake_gh(method,url,tok,**kw)
ns["_gh"]=timeout_gh
assert promote(item)=="опубликована"
assert sum(m=="PUT" for m,_ in calls)==2
# No token / no live calls.
ns["github_token"]=lambda:""
before=len(calls)
try:promote(item)
except RuntimeError:pass
else:raise AssertionError("missing token accepted")
assert len(calls)==before
# Report polling is read-only, deduplicated, comparison from legacy feeds arrives too.
ns["_rr_manifest"]=lambda feed:manifest if feed=="extra-yearly" else (
 legacy if feed=="pr-monthly" else None)
poll=get("retrain_reports_tick");poll()
assert len(out)==2
assert sum("reply_markup" in kw for _,kw in out)==1
assert any("принята автоматически" in msg for msg,_ in out)
before=len(out);poll();assert len(out)==before
tok=get("_rr_token")("extra-yearly","12345-1",item)
ns["_rr_promote"]=lambda *_:(_ for _ in ()).throw(AssertionError("reject called promote"))
get("_rr_decide")(tok,"r")
assert ns["_RETRAIN_REVIEW"]["decisions"][tok]["decision"]=="declined"
get("_rr_decide")(tok,"a")
assert ns["_RETRAIN_REVIEW"]["decisions"][tok]["decision"]=="declined"
# A stale manifest can't be accepted, even when the old button is still visible.
ns["_RETRAIN_REVIEW"]["decisions"][tok]["decision"]="pending"
ns["_rr_manifest"]=lambda feed:dict(manifest,run_id="newrun")
get("_rr_decide")(tok,"a")
assert ns["_RETRAIN_REVIEW"]["decisions"][tok]["decision"]=="pending"
# Group callbacks are rejected before a worker/approval can start.
answers=[];ns["_rr_answer"]=lambda q,t:answers.append(t)
ns["_rr_decide"]=lambda *_:(_ for _ in ()).throw(AssertionError("unauthorized"))
assert get("retrain_callback")({"data":"rr:a:"+tok,"message":{"chat":{"type":"group","id":123}},"from":{"id":123}})
assert answers and "только" in answers[-1].lower()
print("PASS: private owner, candidate digest/rules/base SHA, atomic promotion and timeout reconciliation, report-only, rejection, stale buttons")
