import {createRequire} from 'node:module';
import {mkdirSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';
const {chromium}=createRequire(import.meta.url)(process.env.ARENA_PLAYWRIGHT||'playwright');
const [file,out]=process.argv.slice(2);
mkdirSync(out);
const browser=await chromium.launch({channel:'chrome',headless:true});
try{
 const p=await browser.newPage({offline:true,viewport:{width:1280,height:800}});
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 p.setDefaultTimeout(3500);
 await p.goto(pathToFileURL(path.resolve(file)).href);
 const key=k=>p.keyboard.press('Alt+'+k);
 const get=()=>p.evaluate(()=>[document.querySelector('.item.active button span')?.textContent,
   document.querySelector('#work').textContent,document.querySelector('#progress').textContent]);
 const start=await get();
 const total=Number(start[2].match(/\/ (\d+)/)[1]);
 assert.equal(total,235);
 await p.check('#auto');
 await p.focus('textarea');await key('a');
 assert.deepEqual(await get(),start);
 await p.click('h2');await key('j');assert.notEqual((await get())[0],start[0]);
 await p.locator('.item button').first().click();
 await key('d');assert.match((await get())[1],/剩余 243 处 · 待审 242 · 暂缓 1/);
 const before=await get();await p.reload();assert.deepEqual(await get(),before);
 await p.click('#undo');assert.deepEqual((await get()).slice(1),start.slice(1));
 await p.selectOption('#risk','variable');
 await p.click('h2');await key('d');
 assert.match(await p.innerText('#panel h2'),/第 214 组/);
 await p.click('#undo');await p.selectOption('#risk','all');
 await p.locator('.item button').nth(46).click();
 await p.getByText('仅此处暂缓',{exact:true}).first().click();
 assert.match(await p.innerText('#panel h2'),/第 47 组/);
 await key('a');assert.match((await get())[1],/剩余 242 处 · 待审 241 · 暂缓 1/);
 await p.click('#undo');await p.click('#undo');
 await p.locator('.item button').first().click();
 assert.deepEqual(await get(),start);
 const times=[];
 for(let i=0;i<total;i++){
   assert.match(await p.innerText('#panel h2'),new RegExp('第 '+(i+1)+' 组'));
   const t=performance.now();
   await key('a');
   times.push(performance.now()-t);
   assert.equal((await get())[2],(i+1)+' / '+total+' 组确认');
   if(i===110){const checkpoint=await get();await p.reload();assert.deepEqual(await get(),checkpoint)}
 }
 assert.match((await get())[1],/剩余 0 处 · 待审 0 · 暂缓 0 · 已确认 243/);
 const waiting=p.waitForEvent('download');
 await p.click('#export');await (await waiting).saveAs(path.join(out,'complete.json'));
 assert.deepEqual(errors,[]);
 times.sort((a,b)=>a-b);
 const result={total,summary:await get().then(a=>a.slice(1)),median:times[117],p95:times[223],sum:times.reduce((a,b)=>a+b)};
 writeFileSync(path.join(out,'stats.json'),JSON.stringify(result));
 console.log(result);
}finally{await browser.close()}
