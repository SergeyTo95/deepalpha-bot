import test from 'node:test';
import assert from 'node:assert/strict';
import {telegramMenuEntry} from '../telegram-menu-entry.mjs';

test('known Telegram entry opens the existing section only after sign-in',()=>{
 const url='https://velyoncore.ai/?utm_source=tg&velia_view=tasks#keep';
 assert.equal(telegramMenuEntry(url,false),null);
 assert.deepEqual(telegramMenuEntry(url,true),{destination:'pulse',location:'/?utm_source=tg#keep'});
 assert.equal(telegramMenuEntry('https://velyoncore.ai/?velia_view=connections',true).destination,'plugins');
 assert.equal(telegramMenuEntry('https://velyoncore.ai/?velia_view=voice',true).destination,'voice');
});
test('unknown, repeated or action-like parameters do not route',()=>{
 for(const name of ['__proto__','https%3A%2F%2Fexample.com','payments','search#velia_view=voice','tasks&velia_view=voice'])
   assert.equal(telegramMenuEntry('https://velyoncore.ai/?velia_view='+name,true),null);
});
