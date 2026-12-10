import test from 'node:test';
import assert from 'node:assert/strict';
import {splitGenUI,validateGenUI,tableChart} from '../genui.mjs';
const f=String.fromCharCode(96).repeat(3);
const spec={v:1,type:'nutrition',foods:[{id:171706,name:'Avocado',values:{kcal:160,fat_g:14.7,unknown:99,protein_g:-1},grams:150,retrieval:'local_usda'}]};
test('valid nutrition block hides transport and preserves verified values',()=>{
 const result=splitGenUI('Answer\n'+f+'velia-genui\n'+JSON.stringify(spec)+'\n'+f);
 assert.equal(result.text,'Answer');assert.equal(result.spec.foods[0].grams,150);
 assert.deepEqual(result.spec.foods[0].values,{kcal:160,fat_g:14.7});
});
test('invalid or incomplete widgets fail closed; pending hides transport',()=>{
 assert.equal(validateGenUI({v:1,type:'html',html:'<script>x</script>'}),null);
 assert.equal(validateGenUI({...spec,foods:[{...spec.foods[0],id:'javascript:'}]}),null);
 assert.equal(splitGenUI('Text\n'+f+'velia-genui\n{',{pending:true}).text,'Text');
 assert.equal(splitGenUI('Text\n'+f+'javascript\nalert(1)\n'+f).spec,null);
});
test('table comparisons only use consistent numeric columns',()=>{
 const d=tableChart([['Food','Protein','Range'],['A','2,1','2–4'],['B','5','9']]);
 assert.deepEqual(d,{labels:['A','B'],columns:[{title:'Protein',unit:'',values:[2.1,5]}]});
 assert.equal(tableChart([['A','B'],['x','~2'],['y','3']]),null);
 assert.equal(tableChart([['A','B'],['x','2%'],['y','3']]),null);
});
