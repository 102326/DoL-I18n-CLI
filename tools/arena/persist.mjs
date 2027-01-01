// Only in a fresh non-persistent browser context created by drive.mjs.
import assert from 'node:assert/strict';

async function ready(page,name){
  await page.waitForFunction(key=>SugarCube.State.passage===key,name,{timeout:12000}).catch(async e=>{
    const from=await page.evaluate(()=>SugarCube.State.passage);
    throw Error(from+' did not reach '+name+' '+e.name);
  });
  await page.waitForTimeout(600);
  assert.equal(await page.locator('#passages .passage:not(.passage-out) .error').count(),0);
}
async function read(page){
  return page.evaluate(()=>{
    const s=SugarCube, V=s.State.variables, f=s.setup.foodstuff.red_rose;
    return {passage:s.State.passage,slot:s.Save.slots.get(0)?.metadata?.saveName,
      identity:s.Save.slots.get(0)?.metadata?.saveId===V.saveId, food:[f.singular,f.plural],
      amount:V.foodstuff?.red_rose?.amount??null, runtime:typeof window.DolArenaLookup,
      mod:window.modUtils.getModListNameNoAlias().filter(k=>['ArenaDisplay','ModI18N'].includes(k))};
  });
}
export async function persist(page,ctx,files,baseHTML,route,spec,record){
  assert.equal(ctx.pages().length,1);
  assert.equal(await page.evaluate(()=>SugarCube.Save.slots.count()),0);
  const button=page.locator('#settingsExit button').filter({hasText:/Start Game!/});
  await button.click();
  await ready(page,'Start2');
  for(const target of ['Orphanage Intro','Bedroom']){
    await page.locator('#passages .passage:not(.passage-out) a[data-passage="'+target+'"]').click();
    await ready(page,target);
  }
  record.written=await page.evaluate(()=>{
    const {Save,State}=SugarCube,V=State.variables;
    if(State.passage!=='Bedroom'||V.ironmanmode||Save.slots.has(0)||V.saveId==null)return false;
    return Save.slots.save(0,null,{saveId:V.saveId,saveName:'Arena',ironman:false});
  });
  assert.equal(record.written,true);
  record.before=await read(page);
  assert.equal(record.before.slot,'Arena');
  assert(record.before.identity);
  assert.deepEqual(record.before.mod,[route==='hybrid'?'ArenaDisplay':'ModI18N']);
  const url=page.url();
  await page.close();
  files.set('index.html',baseHTML);
  const clean=await ctx.newPage();
  clean.on('dialog',d=>{(record.dialogs??=[]).push(d.message().slice(0,180));return d.dismiss()});
  clean.on('pageerror',e=>(record.errors??=[]).push(e.message.slice(0,120)));
  await clean.route('**/*',r=>{
    const u=new URL(r.request().url()), n=u.pathname.slice(1);
    if(u.origin!=='http://127.0.0.1')return r.abort();
    if(n==='modList.json')return r.fulfill({json:[]});
    if(!files.has(n))return r.fulfill({status:404});
    return r.fulfill({body:files.get(n),contentType:n.endsWith('.js')?'application/javascript':'text/html; charset=utf-8'});
  });
  await clean.goto(url,{waitUntil:'domcontentloaded',timeout:45000});
  await clean.locator('#startSelectionDefault button').waitFor({state:'attached',timeout:35000});
  await ready(clean,'Start');
  const box=clean.locator('#ui-dialog #checkbox--verify');
  if(await box.isVisible()){
    await box.check();
    await clean.locator('#ui-dialog button').filter({hasText:/^Enter$/}).click();
  }
  assert.equal(await clean.evaluate(()=>SugarCube.Save.slots.get(0)?.metadata?.saveName),'Arena');
  record.loaded=await clean.evaluate(()=>SugarCube.Save.slots.load(0));
  assert(record.loaded);
  await ready(clean,'Bedroom');
  record.after=await read(clean);
  assert.deepEqual(record.after,{...record.before,runtime:'undefined',mod:[]});
  record.restored=await clean.evaluate(plan=>{
    const dom=n=>document.querySelector('tw-passagedata[name="'+n+'"]').textContent;
    const el=document.createElement('div'),s=SugarCube;
    const V=s.State.variables,T=s.State.temporary;
    const saved=[V,T].map(o=>Object.getOwnPropertyDescriptors(o));
    try{
      V.pronoun='m';V.foodstuff={red_rose:{amount:2}};T.foodstuffKeys=['red_rose'];
      const tea=plan['Passout Gwylan Hot Cold'][0];
      if(!Object.entries(plan).every(([n,[f]])=>dom(n).includes(f)))return false;
      new s.Wikifier(el,tea+'<<journalInventory "all">>');
      return el.textContent.includes('he disappears')&&el.querySelector('.item')?.getAttribute('tooltip')?.endsWith(' red roses')&&!el.querySelector('.error');
    } finally {
      for(const[i,o]of [V,T].entries()){
        for(const k of Object.keys(o))if(!Object.hasOwn(saved[i],k))delete o[k];
        Object.defineProperties(o,saved[i]);
      }
    }
  },spec.changes[route]);
  assert(record.restored);
}
