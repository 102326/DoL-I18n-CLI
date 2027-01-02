import {createRequire} from "node:module";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import path from "node:path";
import {pathToFileURL} from "node:url";
import assert from "node:assert/strict";

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.ARENA_PLAYWRIGHT || "playwright");
const ge=require(path.resolve(process.env.GE_HOME,"runtime.cjs"));
const [file,out]=process.argv.slice(2);
mkdirSync(out);
const browser=await chromium.launch({channel:"chrome",headless:true});
try {
 const results={};
 for(const mode of ["base","inline"]){
  const page=await browser.newPage({viewport:{width:1280,height:800},offline:true});
  page.setDefaultTimeout(4000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.goto(pathToFileURL(path.resolve(file)).href);
  await page.selectOption("#mode",mode);
  const cards=page.locator("article");
  const groups=await cards.evaluateAll(nodes=>nodes.map(n=>({
    blocked:!!n.querySelector("strong"), run:n.querySelector("pre").textContent.startsWith("<<run "),
    count:Number(n.dataset.size), height:n.offsetHeight
  })));
  assert.equal(groups.length,37);
  assert.equal(groups.reduce((n,i)=>n+i.count,0),86);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  const click=async l=>{await l.evaluate(n=>n.scrollIntoView({block:"center"}));await l.click()};
  const toggle=async i=>click(cards.nth(i).locator("input"));
  const yes=[],wait=[];
  for(const [i,g] of groups.entries()){
   const card=cards.nth(i);
   const full=mode==="base"||g.blocked||g.run;
   if(full){
    await click(card.locator("summary"));
    await card.locator("details section").first().waitFor();
   }
   const evidence=card.locator(full?"details section":"div > section");
   assert.equal(await evidence.locator("mark").count(),g.count);
   assert.equal(await evidence.evaluateAll(ns=>ns.every(n=>n.offsetHeight>0)),true);
   if(full)await click(card.locator("summary"));
   (g.blocked||g.run?wait:yes).push(i);
  }
  const denied=groups.findIndex(g=>g.blocked);
  await toggle(denied);
  assert(await page.isDisabled("#confirm"));
  await toggle(denied);
  for(const i of yes)await toggle(i);
  const hit=await ge.inspectHit(page,"#confirm");
  assert.equal(hit.status,"observed",JSON.stringify(hit).slice(0,400));
  await page.click("#confirm");
  for(const i of wait)await toggle(i);
  await page.click("#defer");
  const multi=yes.find(i=>groups[i].count>1);
  const label=cards.nth(multi).locator("b");
  const was=await label.innerText();
  await toggle(multi);await page.click("#clear");
  assert.equal(await label.innerText(),"待审");
  assert.equal(was,"已确认非译");
  await page.click("#undo");
  assert.equal(await label.innerText(),was);
  await toggle(multi);await page.click("#clear");
  assert.equal(await cards.nth(multi).locator("b").innerText(),"待审");
  const ready=page.waitForEvent("download");
  await page.click("#save");
  const dest=path.join(out,mode+".json");
  await (await ready).saveAs(dest);
  const log=JSON.parse(readFileSync(dest,"utf8"));
  assert.equal(log.visits.length,mode==="base"?37:wait.length);
  assert.equal(log.events.length,5);
  assert.deepEqual(errors,[]);
  results[mode]={opens:log.visits.length,confirmed:yes.length-1,deferred:wait.length,
    tallest:Math.max(...groups.map(g=>g.height)),totalHeight:groups.reduce((s,g)=>s+g.height,0),
    multi:groups[multi].count,hit:hit.status};
  console.log(mode,results[mode]);
  await page.close();
 }
 writeFileSync(path.join(out,"metrics.json"),JSON.stringify(results));
} finally {await browser.close()}
