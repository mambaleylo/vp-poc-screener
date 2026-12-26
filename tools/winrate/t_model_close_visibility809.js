const assert=require('assert'),fs=require('fs'),vm=require('vm');
const src=fs.readFileSync(process.argv[2],'utf8'), i=src.indexOf('function modelClosedUnverifiedHtml('), j=src.indexOf('function btRowHtml(',i);
const box={};vm.createContext(box);vm.runInContext(src.slice(i,j),box);
const html=box.modelClosedUnverifiedHtml({closed_unverified:1,closed_unverified_last:[{symbol:'TEST_USDT',side:1,r_basis:'exchange_confirmed_absence',t_out:1000}]});
assert(html.includes('R не подтверждён')&&html.includes('закрытие подтверждено')&&html.includes('TEST')&&!html.includes('0R'));
assert.strictEqual(box.modelClosedUnverifiedHtml({closed_unverified:0}), '');
assert(src.includes("tile('закрыто с R'"));console.log('UI PASS unverified closure details do not display 0R/open');

