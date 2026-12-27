"""Compare healthy first-pass scanner output against a pinned prior source.
Usage: python t_healthy_parity818.py NEW.py BASE811.py
No bot import, network, credentials, disk state, or exchange calls.
"""
import ast,sys,math,copy
from pathlib import Path
from types import SimpleNamespace as NS
from contextlib import nullcontext
from unittest.mock import patch
def defs(path):
    tree=ast.parse(Path(path).read_text())
    f={n.name:n for n in tree.body if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    v={}
    for n in tree.body:
        if isinstance(n,ast.Assign):
            for target in n.targets:
                if isinstance(target,ast.Name):v[target.id]=n.value
    return f,v
new,old=map(defs,sys.argv[1:3])
checks=0
def ck(cond,label):
    global checks
    assert cond,label
    checks+=1
def eq(a,b):return ast.dump(a,include_attributes=False)==ast.dump(b,include_attributes=False)
# Explicit critical functions where a change would need review, not merely an
# assertion on overall counts. Other functions are permitted to have safety fixes.
core="""execute_autotrade _execute_autotrade_impl compute_risk_based_position module_risk_pct auto_risk_for bn_routed bn_size bn_heat_cap
bno_open _bno_migrated_open _bno_migrated_reconcile _bno_safe_close _bno_safe_part bnf_order_by_cid bnf_place_cond bnf_order dlm_bn_place
_strategy_entry_ready _strategy_close_confirmed _strategy_trade_candles _cs_walk
nx_series nx_pass nx_score cas_event prx_series prx_event smc_candidates smc_score htf_scores htf_pick
rbx_state rbs_ind rbs_score rbs_events_at rbs_features cfl_score cfl_threshold cfl_features cfl_tf_events_at
zm_score zones_auto_on zm_snap_feats zm_cand_feats _zm_bn_qty""".split()
# v820: only explicit real-level-mode guards are added to the two shared
# executors. Remove precisely the documented new branches from a copy for
# this old-behavior parity assertion; the independent real-exit suite tests
# the new branches. Every pre-existing statement (including original fallback
# behavior for other modes) must still match the pinned baseline.
def level_executor_old_branch(node):
    copied=copy.deepcopy(node)
    guards=[
        'trade is not None and mode in ("emw","smc","htf","cfl") and rec.get("partial") and not rec.get("part_complete") and not rec.get("close_cid") and not rec.get("close_requested")',
        'levels and (rec.get("close_requested") or rec.get("close_cid") or rec.get("part_no_fill"))',
        'levels',
        'mode in ("emw","smc","htf","cfl")',
        'levels and (p or foreign) and rec.pop("miss_t",None) is not None',
    ]
    keys={ast.dump(ast.parse(x,mode="eval").body,include_attributes=False) for x in guards}
    removed=[]
    class Strip(ast.NodeTransformer):
        def visit_Assign(self,n):
            if ast.dump(n,include_attributes=False)==ast.dump(ast.parse('levels = mode in ("emw","smc","htf","cfl")').body[0],include_attributes=False):
                removed.append("mode gate");return None
            return self.generic_visit(n)
        def visit_IfExp(self,n):
            expected=ast.parse('{"ok": False, "note":"no position", "absent":True} if levels else {"ok":False,"note":"no position"}',mode="eval").body
            if ast.dump(n,include_attributes=False)==ast.dump(expected,include_attributes=False):
                removed.append("scoped absence evidence");return n.orelse
            return self.generic_visit(n)
        def visit_If(self,n):
            if ast.dump(n.test,include_attributes=False) in keys:
                assert not n.orelse, "unexpected else on real-level branch"
                removed.append(ast.unparse(n.test));return None
            return self.generic_visit(n)
    copied=Strip().visit(copied)
    expected=1 if node.name=="_bno_safe_close" else 6
    ck(len(removed)==expected,"exact scoped executor additions "+node.name)
    return copied
for k in core:
    n=new[0][k]
    if k in ("_bno_safe_close","_bno_safe_part"):
        n=level_executor_old_branch(n)
    ck(eq(n,old[0][k]),"changed critical function: "+k)
for k in old[1].keys()&new[1].keys():
    if k not in ("APP_VERSION","INDEX_HTML"):
        val=copy.deepcopy(new[1][k])
        if k in ("_ERR_MODULES","_ERR_CAUSES"):
            first=ast.literal_eval(val.elts[0])
            ck(first[0]==("dlm binance adopt" if k=="_ERR_MODULES" else ("Binance -1021:",)),"new scoped timestamp diagnosis")
            val.elts=val.elts[1:]
        if k=="_BNF":
            oldval=copy.deepcopy(old[1][k])
            matches=[i for i,x in enumerate(oldval.keys) if isinstance(x,ast.Constant) and x.value=="synced"]
            ck(len(matches)==1,"legacy wall-clock sync field removed")
            idx=matches[0];oldval.keys.pop(idx);oldval.values.pop(idx)
            ck(eq(val,oldval),"other Binance state defaults unchanged")
            continue
        ck(eq(val,old[1][k]),"changed configuration/constant: "+k)
base=1900800000;now=base+60
coins=["AAA_USDT","BBB_USDT"];prices={coins[0]:101.,coins[1]:102.}
def bars(sec,n=400,sym=None):
    return [dict(time=base-i*sec,open=100.,close=100.,high=101.,low=99.,volume=1.,sym=sym) for i in range(n,0,-1)]
def kl(sec,n=320,forming=True):
    T=list(range(base-n*sec,base,sec))+([base] if forming else [])
    return [T]+[[100.]*len(T) for _ in range(5)]
def noop(*a,**k):pass
def fixture(nodes):
    opened=[];scores=[];errors=[]
    def capture(*a,**kw):
        opened.append((a,kw));return True
    def capture_cfl(c,*a,**kw):
        opened.append(({k:v for k,v in c.items() if k!="retry"},a,kw));return True
    m={"models":{"1":[1],"-1":[1]},"thr":{"1":.5,"-1":.5},"rule":{},"side_cap":12}
    def m_():return m
    g=dict(time=NS(time=lambda:now,sleep=noop),math=math,heartbeat=noop,log_error=errors.append,
           RESEARCH_COINS_127=coins,RESEARCH_COINS_211=coins,PRX_TOP=100,
           _research_syms=lambda *a,**k:list(coins),_nx_closed=lambda sym,tf,sec,*a:bars(sec,sym=sym),
           _cas_closed=lambda sym,tf,sec,*a:bars(sec,sym=sym),_zm_closed=lambda sym,tf,sec,*a:bars(sec,sym=sym),
           bn_closed=lambda sym,tf,sec,*a:bars(sec,sym=sym),mod_live_prices=lambda *a:prices,
           _prx_live_prices=lambda:prices,_rbx_prices=lambda *a:prices)
    for mod in ("nx","cas","prx","rbx","rbs","smc","htf","zm","cfl"):
        g["_"+mod+"_lock"]=nullcontext()
        g["_"+mod.upper()]={"scan":None,"last":[],"watch":[],"trades":[],"first":dict.fromkeys(coins,0),"days":{},"last_bar":None}
        g[mod+"_model"]=m_
        g[mod+"_save"]=lambda:True
        g[mod+"_open"]=capture
    g.update(NX_NAMES=["atr_pct","b_r24","b_r1"],nx_coin_row=lambda sym,*a:([1.,0,0],bars(3600)),
             nx_score=lambda *a:{1:.9,-1:.1},nx_pass=lambda *a:True,_nx_open_count=lambda:[],
             PRX_BAND_NAMES=[],PRX_TFS=(1,4),PRX_BTC_FILTER=6,PRX_BTC_FILTER_1H=3,
             prx_coin_events=lambda sym,*a:[(1,1,[1.,0,0],1.,100.)] if sym==coins[0] else [],
             zm_tree_pred=lambda *a:.9,cas_coin_event=lambda sym,*a:(1,[1.],1.,95.,100.) if sym==coins[0] else None)
    g.update(RBX_CHARTS={"1d":{"hrs":24,"cap":6,"k":2}},RBX_COINS=coins,RBX_TOP=100,_rbx_venue=lambda *a:"binance",
             RBX_MIN_BRK=.5,RBX_STOP_ATR=1.5,RBX_LS_MAX=0,
             rbx_bars=lambda sym,*a,**k:bars(86400,sym=sym),
             rbx_state=lambda b,c:(1 if b[-1]["sym"]==coins[0] else 0,{"rg":1.,"close":100.,"e200":99.,"hh":101.,"ll":99.,"atr":1.,"brk":1.}))
    g.update(RBS_W4=450,cfl_klines=lambda sym,iv,*a:kl({"4h":14400,"1d":86400,"1h":3600}[iv]),
             rbs_model=lambda:{"rule":{"thr":.5},"coins":coins},
             rbs_ind=lambda *a:{"e200":[1.]*320,"atr":[1.]*320},
             rbs_events_at=lambda *a:[(1,20,1.,1.)],
             rbs_features=lambda *a:[.9],rbs_score=lambda *a:.9,
             _bn_gate_sym=lambda sym:(sym,1))
    def cand(h1,*a,**k):return [dict(lv=100.,datr=1.,f=[1.],side=1,fam=0)]
    g.update(smc_model=lambda:{"rule":{},"thr":.5},htf_model=lambda:{"rule":{},"thr_o":.5,"thr_n":.5},
             smc_candidates=cand,smc_score=lambda *a:.9,htf_scores=lambda *a:(.9,.9),htf_pick=lambda *a:"old",
             limit_touched_since=lambda *a:False)
    g.update(ZONES_OWN_BARS=400,ZM_SIDE_CAP=12,_zones_lock=nullcontext(),ZONES={"zones":[]},
             zm_model=lambda:{"rule":{"entry":"far","buf_datr":1.,"tp_r":4.},"thr":.5,"feats":["f"],"ver":4},
             _oc_btc_series=lambda *a:{"v":[0.]},
             oc_candidates_mtf=lambda *a:[{"side":"long","lo":99.,"hi":100.,"tf":1}],
             zm_snap_feats=lambda *a:{"datr":2.},_oc_vec=lambda *a:[1.],oc_ctx_feats=lambda *a:{},
             _OWN_FEATS=["f"],_OC_CTX_FEATS=[],zm_cand_feats=lambda *a:{},zm_score=lambda *a:.9,
             _zm_bn_prices=lambda *a:prices,zones_ahead_ok=lambda *a,**k:True,zones_make=lambda post,side,lv:dict(post,status="watch",side=side,levels=lv),
             zones_save=noop)
    g.update(cfl_model=lambda:{"rule":{},"coins":coins,"thr_coins":coins},cfl_threshold=lambda *a,**k:.5,
             CFL_W1=20,CFL_WD=20,CFL_W4=20,CFL_FAMS=["fam"],cfl_tf_events_at=lambda *a:[1],
             cfl_coin_events=lambda sym,*a:[(0,-1,[0,0,4.])] if sym==coins[0] else [],cfl_oi=lambda *a:{},
             cfl_funding=lambda *a:[],cfl_score=lambda *a:.9,cfl_flt_ok=lambda *a:True,cfl_add_score=lambda *a:scores.append(a),
             cfl_open=capture_cfl)
    names="_ScanMissingData _scan_bar_fresh _scan_merge _scan_work _cfl_closed_ok nx_scan_once prx_scan_once cas_scan_once rbx_scan_once _rbs_closed rbs_scan smc_arm htf_arm zm_scan_once cfl_scan".split()
    exec(compile(ast.Module(body=[nodes[x] for x in names if x in nodes],type_ignores=[]),"<isolated>","exec"),g)
    return g,opened,scores,errors
def result(nodes,mod):
    g,opened,scores,errors=fixture(nodes)
    if mod in ("nx","prx","cas"):g[mod+"_scan_once"]()
    elif mod=="rbx":g["rbx_scan_once"]("1d")
    elif mod in ("rbs","cfl"):g[mod+"_scan"](base)
    elif mod in ("smc","htf"):g[mod+"_arm"]()
    elif mod=="zm":g["zm_scan_once"]()
    state=g["_"+mod.upper()]
    scan=state["last_scan"] if mod=="zm" else state["scan"]["1d"] if mod=="rbx" else state["scan"]
    normalized={k:v for k,v in scan.items() if k in ("coins","signals","opened","near","events","cands","levels","armed","complete","missed","btc_skip","weak","crowd","new")}
    return (opened,scores,errors,normalized,state.get("last"),state.get("watch"),state.get("armed"),g["ZONES"]["zones"])
with patch("socket.socket",side_effect=AssertionError("network forbidden")):
    for mod in ("nx","prx","cas","rbx","rbs","smc","htf","zm","cfl"):
        a=result(old[0],mod);b=result(new[0],mod)
        ck(not a[2] and not b[2],(mod,"unexpected fixture error",a[2],b[2]))
        ck(a[0]==b[0],(mod,"entry candidates",a[0],b[0]))
        ck(a[1]==b[1],(mod,"score store"))
        # Older P/R did not publish completeness on a healthy run.
        ck(all(a[3][k]==b[3][k] for k in a[3].keys()&b[3].keys()),(mod,"healthy scan",a[3],b[3]))
        ck(a[4:]==b[4:],(mod,"armed/near/watch"))
        ck(b[3]["coins"]==2,mod+" coverage")
        print("PARITY",mod,"healthy first pass")
print("PASS",checks,"configuration, critical function and healthy scanner parity checks")
