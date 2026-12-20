import {test} from 'node:test';
import assert from 'node:assert/strict';
import {dietBrief,dietLabelPortion,parseDietRecipe} from '../diet-planner.mjs';
const standard={goal:'budget',scope:'adult',days:'3',servings:'2',avoid:'арахис',pantry:'нут',context:'Без духовки'};
test('diet roles produce one bounded everyday draft with exclusions and purchases',()=>{
 const r=dietBrief(standard,['300 г помидоров']);assert.equal(r.clinical,false);
 for(const s of ['Планировщик:','Покупки:','Проверка порций:','Кухня:','Замены:','перекрёстный контакт','арахис','300 г помидоров','Без духовки'])assert.ok(r.prompt.includes(s),s);
 assert.throws(()=>dietBrief({...standard,goal:'toString'}));assert.throws(()=>dietBrief({...standard,servings:20}));
});
test('clinical intake does not transfer household inputs into a diet plan',()=>{
 const r=dietBrief({...standard,scope:'clinical',context:'Что уточнить врачу?'},['secret ingredient']);
 assert.equal(r.clinical,true);assert.match(r.prompt,/Не подбирай индивидуальные блюда/u);
 assert.doesNotMatch(r.prompt,/арахис|нут|secret ingredient/u);
 assert.throws(()=>dietBrief({...standard,context:'План при диабете'}),/консультация специалиста/ui);
 assert.throws(()=>dietBrief({...standard,context:'pregnancy diet'}),/консультация специалиста/ui);
});
test('recipe JSON-LD includes ingredient strings only, not metadata or remote resources',()=>{
 const row={name:'Салат','@type':['Thing','https://schema.org/Recipe'],recipeIngredient:['Нут','Лук','Нут',{}],nutrition:{calories:'impossible number'},url:'https://example.org'};
 assert.deepEqual(parseDietRecipe(JSON.stringify({'@graph':[row]})),{title:'Салат',ingredients:['Нут','Лук']});
 assert.throws(()=>parseDietRecipe('<script type="application/ld+json">{}'));
 assert.throws(()=>parseDietRecipe(' '.repeat(128001)));
});
test('label calculator preserves explicit zero and unknown quantities',()=>{
 assert.deepEqual(dietLabelPortion({grams:'37,5',energy:400,protein:0,carbs:40}),{energy:150,protein:0,fat:null,carbs:15,fiber:null});
 for(const input of [{grams:0},{grams:2001},{grams:10,fiber:'2–3'},{grams:10,fat:101}])assert.throws(()=>dietLabelPortion(input));
});
