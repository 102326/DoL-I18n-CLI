import {createRequire} from 'node:module';
import {createHash} from 'node:crypto';
import {realpathSync,existsSync,readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import {persist} from './persist.mjs';
import {observe} from './calls.mjs';
import {probe} from './probe.mjs';

const require = createRequire(import.meta.url);
const {chromium} = require(process.env.ARENA_PLAYWRIGHT || 'playwright');
const ge = require(path.resolve(process.env.GE_HOME,'runtime.cjs'));
const [base, batch, ...runs] = process.argv.slice(2);
const dest = path.join(base, batch);
assert.match(batch,/^[a-zA-Z0-9_-]+$/);
mkdirSync(dest);
const hash = b=>createHash('sha256').update(b).digest('hex');
const store=(file, value)=>writeFileSync(path.join(dest,file+'.json'), JSON.stringify(value), {flag:'wx'});
async function run(browser,ver,arm){
  const root = path.join(base,ver);
  const spec = JSON.parse(readFileSync(path.join(root,'spec.json')));
  const [route,negative] = arm.split('-');
  const files = new Map();
  const installed=[];
  for (const [name,digest] of Object.entries(spec.assets)){
    const content = readFileSync(path.join(spec.directory,name));
    assert.equal(hash(content),digest);
    files.set(name,content);
  }
  const list = [];
  const desk = route==='desk' && JSON.parse(readFileSync(path.join(process.env.DISPLAY_BUILD,'receipt.json')));
  if(desk){
    assert.equal(desk.mode,'simulation');assert.equal(desk.scope,'display-only');
    assert.equal(desk.report.profile,'merged');assert.equal(desk.entries.length,11);
    assert.equal(spec.digest,'f6659c9a6f93c252199d7e5793808d780a96ca62cec506031baa87ff1f17b9ec');
    assert.equal(hash(readFileSync(path.join(root,'index.html'))),'f2344e786bbf97bb2fa8210d4beebbb443cad1ca0e9bdcc1e07ad8c4ac789d3b');
  }
  if(negative) list.push('prior');
  if(route!=='base'&&route!=='plain') list.push(route);
  const data = list.map(name=>{
    if(desk){
      const [a]=desk.report.artifacts;
      const bytes=readFileSync(a.path);
      assert.equal(hash(bytes),a.sha256);
      installed.push({version:a.mod_version,name:'ModI18N',sha256:a.sha256,scripts:[]});
      return bytes.toString('base64');
    }
    const bytes=readFileSync(path.join(root,name+'.zip'));
    assert.equal(hash(bytes),spec.packages[name+'.zip']);
    installed.push({version:name==='typeb'?'v'+ver+'-arena':'1.0.0',name:({prior:'ArenaPrior',typeb:'ModI18N',hybrid:'ArenaDisplay'})[name],sha256:hash(bytes),scripts:[]});
    return bytes.toString('base64');
  });
  const seedBytes=readFileSync(path.join(base,'seeds.json'));
  assert.equal(hash(seedBytes),'7645832b868272f188e387d3f29009f23ae86d36245088229761a140de9412ef');
  const seeds=JSON.stringify(JSON.parse(seedBytes));
  const html = readFileSync(path.join(root,'index.html'),'utf8');
  files.set('index.html',html.replace('/*PACKS*/',()=> 'window.modDataValueZipList='+seeds+';window.modDataValueZipList.push(...'+JSON.stringify(data)+');'));
  const ctx = await browser.newContext({serviceWorkers:'block',viewport:{width:1440,height:960}});
  const page = await ctx.newPage();
  page.setDefaultTimeout(10000);
  const result = {ver,arm,browser:browser.version(),errors:[],dialogs:[],installed};
  const start = performance.now();
  try {
    if(process.env.ARENA_DISPLAY_TRACE==='1'){
      result.trace=[];
      page.on('console',m=>{if(m.text().startsWith('deskTrace ') && result.trace.length<100)
        result.trace.push(JSON.parse(m.text().slice(10)))});
      await page.addInitScript(()=>{
        const log=(...detail)=>console.debug('deskTrace '+JSON.stringify([window.SugarCube?.State?.passage,...detail]));
        const desc=x=>[x?.tagName,x?.id,x?.className?.toString().slice(0,60),x?.src?.slice(0,120)];
        window.addEventListener('unhandledrejection',e=>log('reject',e.reason?.type,desc(e.reason?.target),e.reason?.stack?.slice(0,350)));
        window.addEventListener('error',e=>{if(e.message)log('error',e.message,e.lineno,e.colno)},true);
        window.ResizeObserver=class extends ResizeObserver{
          constructor(fn){
            const origin=new Error().stack.split('\n').slice(2,5);
            super((items,o)=>{log('resize',origin,items.slice(0,3).map(i=>desc(i.target)));fn.call(o,items,o)});
          }
        };
      });
    }
    const zipAudit = process.env.ARENA_ZIP_TRACE === '1';
    let phase = 'startup';
    if(zipAudit){
      const cdp = await ctx.newCDPSession(page);
      result.zipTrace=[];
      cdp.on('Runtime.consoleAPICalled',event=>{
        if(event.args[0]?.value!=='ModZipReader zip was released.')return;
        const frames=event.stackTrace?.callFrames.slice(0,9).map(f=>[f.functionName,f.lineNumber,f.columnNumber]);
        result.zipTrace.push({phase,type:event.type,frames});
      });
      await cdp.send('Runtime.enable');
    }
    const assets=process.env.ARENA_DISPLAY_ASSETS || 'both';
    const display=desk||route==='plain';
    if(display){
      assert.ok(['thin','css','png','both'].includes(assets));
      result.resources={assets,served:{},missing:[]};
    }
    await page.route('**/*',r=>{
      const url=new URL(r.request().url());
      if(url.origin!=='http://127.0.0.1')return r.abort();
      const name=url.pathname.slice(1);
      if(name==='modList.json')return r.fulfill({json:[]});
      if(display && (assets==='css'||assets==='both') && name==='thalia-game-styles.css'){
        const body=readFileSync(path.join(spec.directory,name));
        result.resources.served[name]=hash(body);
        return r.fulfill({body,contentType:'text/css'});
      }
      if(display && (assets==='png'||assets==='both') && /^img\/[a-z0-9_ /.-]+\.png$/i.test(name)){
        const file=path.join(spec.directory,name);
        if(existsSync(file)&&realpathSync(file).startsWith(realpathSync(spec.directory)+path.sep+'img'+path.sep)){
          const body=readFileSync(file);
          result.resources.served[name]=hash(body);
          return r.fulfill({body,contentType:'image/png'});
        }
      }
      if(display&&!files.has(name))result.resources.missing.push(name);
      return files.has(name)?r.fulfill({body:files.get(name),contentType:name.endsWith('.js')?'application/javascript':'text/html; charset=utf-8'}):r.fulfill({status:404});
    });
    page.on('console',m=>{if(/Passout Gwylan Hot Cold/.test(m.text()))(result.targetLogs??=[]).push([m.type(),m.text().slice(0,130)]);if(m.type()==='error'&&!m.text().includes('Failed to load resource'))(result.console??=[]).push(m.text().slice(0,160))});
    page.on('pageerror',e=>result.errors.push(e.message.slice(0,160)));
    page.on('dialog',d=>{result.dialogs.push(d.message().slice(0,250));return d.dismiss()});
    await page.goto('http://127.0.0.1/index.html',{waitUntil:'domcontentloaded',timeout:45000});
    await page.locator('#startSelectionDefault button').waitFor({state:'attached',timeout:35000});
    result.readyMs=performance.now()-start;
    const box=page.locator('#ui-dialog #checkbox--verify');
    await box.waitFor();
    assert.match(await box.evaluate(x=>x.closest('label').textContent),/18 years of age|18岁|十八岁/);
    await page.waitForTimeout(1450); await box.check();
    await page.locator('#ui-dialog button').filter({hasText:/^Enter$|^进入游戏$/}).click();
    await box.waitFor({state:'hidden'});
    phase='version';
    result.info=await page.evaluate(()=>({versions:window.modUtils.getModListNameNoAlias().slice(-3).map(name=>[name,window.modUtils.getModAndFromInfo(name)?.mod?.version]),game:window.StartConfig.version,loader:window.modUtils.getModLoaderVersion?.(),
      mods:window.modUtils.getModListNameNoAlias(),receipt:window.DolArenaReceipt}));
    assert.equal(result.info.game,ver);
    phase='inspect';
    if(installed.length) result.ge=await ge.inspectLoadedMods(page,installed,{checkOrder:true});
    if(desk||route==='plain'){
      if(desk){
        assert.equal(result.ge.order,'matched');
        assert.equal(result.info.versions.at(-1)[1],installed[0].version);
      }
      const {displayProbe}=await import('./display.mjs');
      await displayProbe(page,desk&&desk.entries,desk&&JSON.parse(readFileSync(path.join(desk.report.directory,'targets.json'))),result);
      if(assets==='both')assert.equal(result.resources.served['thalia-game-styles.css'],'2b5fb4475f5a7026e291e76b233ef03ae97213e9eacef274a1ef3f68570e636a');
      console.log(result.display);
      assert.equal(result.errors.length+result.dialogs.length,0);
      return;
    }
    if(zipAudit){
      phase='after';
      await page.waitForTimeout(400);
      console.log(ver,arm,result.zipTrace);
      return;
    }
    if(process.env.ARENA_SAVE==='1'){
      assert(!negative && route!=='base');
      result.save={};
      await persist(page,ctx,files,html.replace('/*PACKS*/',()=> 'window.modDataValueZipList='+seeds+';'),route,spec,result.save);
      console.log(ver,arm,'saved, loaded and restored');
      return;
    }
    if(process.env.ARENA_CALLS==='1'){
      assert(!negative);
      result.trace=await observe(page,spec,route);
      console.log(ver,arm,result.trace);
      assert.deepEqual(result.trace.calls,['he','his','persons','person']);
      assert.deepEqual(result.trace.state,['his',"quiet man's",1,0]);
      assert(!result.trace.error);
      return;
    }
    result.probe=await page.evaluate(probe,{spec,route,negative:!!negative});
    if(result.probe.bad.length || result.probe.errors.length || !result.probe.summary.stable) process.exitCode=1;
    console.log(ver,arm,result.ge?.order,result.info.receipt,result.probe.summary,result.errors.length,result.dialogs.length);
  } catch(e) {
    result.failure=String(e).slice(0,400);
    console.log(ver,arm,result.failure,result.errors.slice(0,2),result.dialogs.slice(0,2));process.exitCode=1;
  } finally {
    store(ver+'-'+arm,result);
    await ctx.close();
  }
}
const browser=await chromium.launch({channel:'chrome',headless:true});
try {
  for(const task of runs){
    const [minor,arm]=task.split(':');
    assert.match(task,/^(?:(13|14):(base|typeb|hybrid)(-prior)?|13:(desk|plain))$/);
    await run(browser,'0.5.'+minor+'.8',arm);
    if(process.exitCode)break;
  }
} finally { await browser.close(); }
