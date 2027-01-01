import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const html = readFileSync(new URL('./shipyard.html',import.meta.url),'utf8');

test('Shipyard loads the heat model, instruments and helpers at one version',()=>{
  const {imports} = JSON.parse(html.match(/<script type="importmap">([\s\S]*?)<\/script>/)[1]);
  const version = new URL(imports['./yard-ui.mjs'],import.meta.url).search;
  assert.match(version,/^\?v=.+/);
  for (const name of [
    'app','ui','hud','dashboard','catalog-view','launch','wings','glide','pilot','soaring','soaring-panel',
    'contra','service','engineering','systems','thermal','flight','controls','catalog','sailplane','ship',
  ]) {
    const path = './yard-'+name+'.mjs';
    assert.equal(imports[path],path+version);
  }
});

test('a missing heat export shows the load error and reload instructions',async t=>{
  const loading = {hidden:true};
  globalThis.document = {getElementById:id=>id==='loading' && loading};
  t.after(()=>{delete globalThis.document;});
  const log = t.mock.method(console,'error',()=>{});
  const startup = html.match(/<script type="module">([\s\S]*?)<\/script>/)[1];
  const moduleURL = code=>'data:text/javascript,'+encodeURIComponent(code);
  const broken = moduleURL('import { exhaustReadingKW } from "data:text/javascript,export default 0"');
  await import(moduleURL(startup.replace('./yard-app.mjs',broken)));
  assert.equal(loading.hidden,false);
  assert.match(loading.textContent,/exhaustReadingKW/);
  assert.match(loading.textContent,/reload/i);
  assert.doesNotMatch(loading.textContent,/WebGL/);
  assert.ok(log.mock.calls[0].arguments[0] instanceof SyntaxError);
});
