import {createRequire} from "node:module";
import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {pathToFileURL} from "node:url";
import assert from "node:assert/strict";
const require=createRequire(import.meta.url);
const {chromium}=require(process.env.ARENA_PLAYWRIGHT || "playwright");
const ge=require(path.resolve(process.env.GE_HOME,"runtime.cjs"));
const [file,out]=process.argv.slice(2);
mkdirSync(out);
const url=pathToFileURL(path.resolve(file)).href;
const data=JSON.parse(readFileSync(file,"utf8").split("const {batch,cards}=")[1].split(/;\r?\nconst \$=/)[0]);
const errors=[], report={};
async function open(profile,run){
 const context=await chromium.launchPersistentContext(path.resolve(out,profile),{
  channel:"chrome",headless:true,offline:true,viewport:{width:1280,height:800}
 });
 try{
  const page=context.pages()[0];
  page.setDefaultTimeout(4000);page.on("pageerror",e=>errors.push(e.message));
  page.on("dialog",dialog=>dialog.accept());
  await page.goto(url);
  await page.waitForSelector(".item");
  assert.equal(await page.locator(".item").count(),165);
  assert(!await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth));
  await run(page);
 }finally{await context.close()}
}
async function backup(page,name){
 const event=page.waitForEvent("download");
 await page.click("#export");
 await (await event).saveAs(path.join(out,name+".json"));
}
await open("profile",async p=>{
 const first=await p.innerText("h2");
 await p.click("#next");assert.notEqual(await p.innerText("h2"),first);
 for(const tag of ["single","changed","unknown","repeat","widget"]){
  await p.selectOption("#risk",tag);
  const n=data.cards.filter(c=>c.tags.includes(tag)).length;
  report[tag]=await p.locator(".item").count();
  assert.equal(report[tag],n);
 }
 assert.equal(await p.locator("#panel section").count(),727);
 assert(await p.isDisabled("#all"));
 await p.selectOption("#risk","repeat");
 for(const [i,c] of data.cards.filter(c=>c.tags.includes("repeat")).entries()){
  await p.locator(".item button").nth(i).click();
  assert.deepEqual(await p.locator(".box pre").allTextContents(),[c.source,c.old,c.draft]);
  assert.deepEqual(await p.locator("section mark").allTextContents(),c.parts.map(()=>c.source));
 }
 await p.check("#all");await p.selectOption("#risk","changed");
 assert.equal(await p.locator(".item input:checked").count(),0);
 await p.click("#defer");
 const hit=await ge.inspectHit(p,"#approve");assert.equal(hit.status,"observed");
 await p.selectOption("#risk","repeat");await p.selectOption("#filter","pending");
 await p.check("#all");await p.click("#approve");
 assert.equal(await p.locator(".item").count(),0);
 const stale=await p.context().newPage();
 await stale.goto(url);await stale.waitForSelector(".item");
 await p.click("#undo");
 await stale.click("#defer");
 assert(await stale.isDisabled("#approve"));await stale.close();
 await p.check("#all");await p.click("#approve");
 report.progress=await p.innerText("#progress");
 assert((await p.innerText("#build")).includes("暂缓 1"));
 await backup(p,"partial");
});
await open("profile",async p=>{
 assert.match(await p.innerText("#saveState"),/已恢复 4/);
 assert.equal(await p.innerText("#progress"),report.progress);
 await p.selectOption("#filter","defer");
 assert.equal(await p.locator(".item").count(),1);
 await p.click("#reset");await p.selectOption("#filter","pending");
 await p.check("#all");await p.click("#approve");
 assert.equal(await p.locator(".item").count(),1);
 assert.equal(await p.locator("#panel section").count(),727);
 await backup(p,"missing");
 await p.click("#approve");
 await p.selectOption("#filter","all");await p.selectOption("#risk","single");
 await p.click("#defer");await backup(p,"one-deferred");await p.click("#undo");
 assert.match(await p.innerText("#build"),/已齐/);
 await backup(p,"complete");
});
await open("clean",async p=>{
 const log=JSON.parse(readFileSync(path.join(out,"complete.json"),"utf8"));
 await p.setInputFiles("#backup",{name:"bad.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify({...log,batch:"wrong"}))});
 await p.waitForSelector("#saveState.error");
 assert.match(await p.innerText("#progress"),/^0 /);
 await p.setInputFiles("#backup",path.join(out,"complete.json"));
 await p.waitForFunction(()=>document.querySelector("#build").textContent.includes("已齐"));
 assert(await p.isDisabled("#import"));
 await p.reload();await p.waitForSelector(".item");
 report.final=await p.innerText("#progress");
 assert.match(report.final,/^165 /);
});
const changed="回去接着工作。";
const selectGroup=async p=>{
 await p.fill("#query","回去继续工作");
 await p.locator(".item button").first().click();
 assert.equal(await p.locator("textarea").count(),4);
};
await open("profile",async p=>{
 await selectGroup(p);
 const box=p.locator("section").nth(0), field=box.locator("textarea");
 const confirm=box.getByText("确认此处",{exact:true});
 assert.equal(await field.inputValue(),"回去继续工作。");
 for(const bad of ["", "<<person>>继续。","她接着工作。","$name","重新。<br>","工作。\n继续。"]){
  await field.fill(bad);assert(await confirm.isDisabled());
 }
 await field.fill(changed);assert(await confirm.isEnabled());
 await confirm.click();
 await p.locator("section").nth(1).getByText("仅此处暂缓").click();
 await p.click("#approve");
 assert.match(await p.innerText("#build"),/暂缓 1/);

 await p.locator("textarea").first().fill("回去继续忙碌。");
 assert.match(await p.innerText("#build"),/待审 1 · 暂缓 1/);
 await p.selectOption("#filter","defer");
 assert.equal(await p.locator(".item").count(),1);
 await p.click("#undo");
 await backup(p,"held-edit");
});
await open("profile",async p=>{
 await selectGroup(p);
 const sections=p.locator("section");
 const values=await p.locator("textarea").evaluateAll(ns=>ns.map(n=>n.value));
 assert.deepEqual(values,[changed,...Array(3).fill("回去继续工作。")]);
 assert.match(await sections.nth(1).locator("strong").last().innerText(),/单独处理 · 暂缓/);
 assert.match(await sections.nth(2).locator("strong").last().innerText(),/跟随组 · 已确认/);
 await sections.first().getByText("恢复跟组").click();
 assert.equal(await p.locator("textarea").first().inputValue(),"回去继续工作。");
 await p.click("#undo");assert.equal(await p.locator("textarea").first().inputValue(),changed);
 await sections.nth(1).getByText("恢复跟组").click();
 assert.match(await p.innerText("#build"),/已齐/);
 await backup(p,"edited");
 await p.locator("textarea").first().fill("继续工作。");
 assert.match(await p.innerText("#build"),/待审 1/);
});
await open("profile",async p=>{
 await selectGroup(p);
 assert.equal(await p.locator("textarea").first().inputValue(),"继续工作。");
 assert.match(await p.innerText("#build"),/待审 1/);
 await p.click("#undo");
 assert.equal(await p.locator("textarea").first().inputValue(),changed);
 report.edit=await p.innerText("#progress");
 report.matrix=await p.evaluate(()=>cards.filter(c=>c.parts).map(c=>{
  const tail=c.draft.slice(c.prefix.length);
  return [c.key,[c.draft,c.prefix+"再"+tail,c.prefix+"<<person>>"+tail,
    c.prefix+"她"+tail,c.prefix+tail.replace(/<<\w+>>/,""),c.draft.replace("<<silently>>","")].map(v=>validEdit(c,v))];
 }));
});
for(const [key,observed] of report.matrix){
 const card=data.cards.find(c=>c.key===key);
 assert.deepEqual(observed,[true,true,false,false,!/<<\w+>>/.test(card.draft.slice(card.prefix.length)),false]);
}
assert.deepEqual(errors,[]);
console.log({...report,matrix:report.matrix.length});
writeFileSync(path.join(out,"metrics.json"),JSON.stringify(report));
