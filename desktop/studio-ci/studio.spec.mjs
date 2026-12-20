import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const root=new URL('../web/',import.meta.url);
const layout=new URL('./fixture.mjs',import.meta.url);
const allowed=new Set(['/it-studio.mjs','/it-studio-preview.mjs','/it-studio-team.mjs','/it-diff-compare.mjs','/it-merge-readiness.mjs','/it-screenshot-draft.mjs']);
const parentCSP="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'";
const doc='<!doctype html><meta name="viewport" content="width=device-width"><main></main><script type="module" src="/fixture.mjs"></script>';
const renderer=await readFile(new URL('it-preview-frame.js',root),'utf-8');
const digest=createHash('sha256').update(renderer).digest('base64');
const frameCSP="default-src 'none'; script-src 'sha256-"+digest+"'; style-src 'unsafe-inline'; img-src data:; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; sandbox allow-scripts";
test.beforeEach(async({page})=>{
 // Nothing in the browser fixture can reach the production site, GitHub, or an AI provider.
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url());if(url.origin!=='http://studio.test')return route.abort();
  const path=url.pathname;
  if(path==='/')return route.fulfill({contentType:'text/html',headers:{'Content-Security-Policy':parentCSP},body:doc});
  if(path==='/web/it-preview-frame.html')return route.fulfill({contentType:'text/html',headers:{'Content-Security-Policy':frameCSP},
   body:'<!doctype html><title>Fixture preview</title><body><script>'+renderer+'</script>'});
  if(path==='/fixture.mjs'||allowed.has(path))return route.fulfill({contentType:'text/javascript',
   body:await readFile(path==='/fixture.mjs'?layout:new URL(path.slice(1),root),'utf-8')});
  return route.abort();
 });
 await page.setViewportSize({width:412,height:850});
 await page.goto('http://studio.test/');
});
test('a fresh PR commit is not certified by a stale green check',async({page})=>{
 await page.getByRole('button',{name:'Ready to merge?',exact:true}).click();
 await expect(page.getByText('The last test run was for a different commit. This commit is not confirmed.')).toBeVisible();
 await expect(page.getByText('VELIA review: 1 findings, 0 files skipped.')).toBeVisible();
 await expect(page.getByRole('link',{name:'All checks on GitHub'})).toHaveAttribute('href','https://github.com/fixture/owned-repo/pull/13');
 expect(await page.evaluate(()=>window.fixtureRequests.map(request=>request[1]))).toEqual(['GET','GET','GET','GET']);
});
test('two static previews use one width without enabling app scripts',async({page})=>{
 await page.getByRole('button',{name:'Preview',exact:true}).click();
 await page.getByLabel('Compare before and after').check();
 const region=page.getByRole('region',{name:'Preview'});
 await region.locator('textarea').nth(0).fill('<h1>Before layout</h1>');
 await region.locator('textarea').nth(1).fill('<h1>After layout</h1><script type="application/json">{}</script>');
 await region.getByRole('button',{name:'Show both versions'}).click();
 const frames=region.locator('iframe');
 await expect(frames.nth(0).contentFrame().getByRole('heading',{name:'Before layout'})).toBeVisible();
 await expect(frames.nth(1).contentFrame().getByRole('heading',{name:'After layout'})).toBeVisible();
 await expect(frames.nth(1).contentFrame().locator('script')).toHaveCount(0);
 await page.getByRole('combobox',{name:'Viewport width'}).selectOption('tablet');
 await expect(frames.nth(0)).toHaveAttribute('width','768');
 await expect(frames.nth(1)).toHaveAttribute('width','768');
});
test('screenshot becomes an editable local task without uploading the picture',async({page})=>{
 await page.getByText('Turn a screenshot into a task',{exact:true}).click();
 await page.getByLabel('Choose screenshot').setInputFiles({name:'sample.png',mimeType:'image/png',
  buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jhJkAAAAASUVORK5CYII=','base64')});
 await expect(page.getByText('Screenshot is only visible in this browser.')).toBeVisible();
 await page.getByLabel('Actual behavior').fill('The button is missing.');
 await page.getByLabel('Expected behavior').fill('The button is visible.');
 await page.getByLabel('Steps to reproduce').fill('Open the project card on a phone.');
 await page.getByRole('button',{name:'Use text in draft'}).click();
 const draft=page.locator('textarea[name=instruction]');
 await expect(draft).toHaveValue(/The button is missing/);
 expect(await draft.inputValue()).not.toContain('sample.png');
 expect(await page.evaluate(()=>window.fixtureRequests)).toEqual([['developer/projects','GET']]);
});
