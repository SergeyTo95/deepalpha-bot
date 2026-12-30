import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const html = readFileSync(new URL('../media-studio-owner.html', import.meta.url), 'utf8');
const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];
new vm.Script(script);
const sync = script.match(/^function sync\(\).*$/m)[0];

test('owner UI accepts a request after the old lifetime cap, but retains safety gates', () => {
  const elements = {};
  const $ = id => elements[id] ||= {
    value: 'Animate the scene', replaceChildren() {}, classList: {toggle() {}},
  };
  const state = {
    $, quote: () => ({estimate: 400000, reserve: 800000}),
    node: () => ({}), usd: n => '$' + n / 1000000,
    document: {createTextNode: s => s}, tabs: [], errors: {},
    kind: 'video', busy: false, sourceLoading: false, running: false,
    available: true, closed: false, reserved: 5000000, limit: null,
    needsPVideo: () => true, activeModel: () => 'pvideo',
    videoFormat: () => '1080p',
  };
  const ctx = vm.createContext(state);
  const draw = new vm.Script(sync + '\nsync();');
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, false);
  assert.match(elements.budget.textContent, /без общего лимита/);
  assert.equal(elements.status.textContent, '');
  state.limit = 5000000;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
  assert.match(elements.status.textContent, /Недостаточно резерва/);
  state.limit = null;
  state.closed = true;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
  assert.match(elements.status.textContent, /цена провайдера/);
  state.closed = false;
  state.running = true;
  draw.runInContext(ctx);
  assert.equal(elements.create.disabled, true);
});
