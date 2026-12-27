"""Exchange reply replay, no imports of the bot, credentials, network or real orders."""
import ast,contextlib,math,sys,threading,unittest,warnings
from pathlib import Path
src=Path(sys.argv.pop(1)) if len(sys.argv)>1 else Path(__file__).resolve().parents[2]/"vp_poc_screener.py"
with warnings.catch_warnings():
    warnings.simplefilter('ignore',SyntaxWarning);tree=ast.parse(src.read_text())
names={'bnf_positions','_bno_match_trade','_bno_owned','_bno_safe_close','_zm_bn_order','_zm_bn_cancel','_zm_bn_own_position','_zm_bn_note','_zm_bn_close'}
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
for n in nodes:n.decorator_list=[]
code=compile(ast.Module(nodes,[]),'<offline close>', 'exec')
def fixture(kind,entry,side=1):
    sym='A_USDT';bs='AUSDT';amt=str(2*side);direction='LONG' if side>0 else 'SHORT'
    row={'symbol':bs,'positionAmt':amt,'positionSide':'BOTH','markPrice':'100'}
    if entry is not None: row['entryPrice']=entry
    rows=[row];writes=[];cleanup=[];now=[300.]
    def mock_order(op,path,params):
        # Only a simulated MARKET close may reach this double. Mark the dummy flat.
        assert op=='POST' and path=='/fapi/v1/order' and params['type']=='MARKET'
        writes.append((op,path,params));rows.clear()
        return {'orderId':2,'status':'FILLED'}
    def done(*a):cleanup.append('cleanup');return True
    g=dict(bnf_any=lambda *a:rows,time=type('C',(),{'time':lambda:now[0]}),math=math,
           _bno_lock=threading.RLock(),bno_save=lambda:True,zones_save=lambda:True,
           bnf_req=mock_order,_bno_safe_cancel=done,_zm_bn_cleanup=done,
           bnf_order=lambda bs_,oid:{'orderId':1,'symbol':bs,'status':'FILLED','avgPrice':'100','executedQty':'2'},
           _bnf_side_params=lambda side_,closing,dual:{'side':'SELL' if side_>0 else 'BUY','reduceOnly':True},
           bn_fmt=lambda n,step:str(n),AUTOTRADE_DRY_RUN=False,log_error=lambda *_:None)
    exec(code,g)
    if kind=='bno':
        rec={'bsym':bs,'mode':'cas','trade_id':'ours','side':side,'qty':2,'entry':100,'entry_px_verified':True,'tick':.01,'step':1,'dual':False,'sl_id':'saved-stop'}
        trade={'id':'ours','symbol':sym,'direction':direction,'real':True,'ex':'binance'}
        g['_BNO']={'loaded':True,'pos':{sym:rec}}
        close=lambda:g['_bno_safe_close']('cas',sym,direction,trade=trade)['ok']
    else:
        leg={'filled':2,'id':'1','cid':'ours','qty':2,'done':True};rec={'bsym':bs,'legs':[leg],'entry_px':100,'avg_px':100,'tick':.01,'step':1,'dual':False,'sl_id':'saved-stop'}
        trade={'real':rec,'symbol':sym,'direction':direction}
        close=lambda:g['_zm_bn_close'](trade,'offline')
    return close,row,writes,cleanup,rec,now
class Cases(unittest.TestCase):
    def test_incomplete_position_price_cannot_issue_market_or_cancel_protection(self):
        for kind in ('bno','zones'):
            for side in (1,-1):
                for price in (None,'0','NaN','-1','Infinity','99'):
                    with self.subTest(kind=kind,side=side,price=price):
                        close,row,writes,cleanup,rec,now=fixture(kind,price,side);self.assertFalse(close())
                        self.assertEqual(writes,[]);self.assertEqual(cleanup,[]);self.assertEqual(rec['sl_id'],'saved-stop')
                        self.assertNotIn('close_cid',rec)
    def test_valid_later_observation_and_healthy_tolerance_unchanged(self):
        for kind in ('bno','zones'):
            for side in (1,-1):
                with self.subTest(kind=kind,side=side):
                    close,row,writes,cleanup,rec,now=fixture(kind,'NaN',side)
                    close();self.assertFalse(writes)
                    row['entryPrice']='100.01';self.assertFalse(close())  # accepts existing 2-tick tolerance; one flat read is not enough
                    self.assertEqual(len(writes),1);self.assertTrue(writes[0][2]['reduceOnly']);self.assertFalse(cleanup)
                    now[0]+=6;self.assertTrue(close());self.assertEqual(len(writes),1);self.assertEqual(len(cleanup),1)
    def test_healthy_unchanged(self):
        for kind in ('bno','zones'):
            close,_,writes,cleanup,_,now=fixture(kind,'100');self.assertFalse(close());self.assertEqual(len(writes),1)
            now[0]+=6;self.assertTrue(close());self.assertTrue(cleanup)
if __name__=='__main__':unittest.main()
