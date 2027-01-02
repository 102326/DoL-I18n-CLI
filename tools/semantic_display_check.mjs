import {createRequire} from "node:module";
import path from "node:path";
import {pathToFileURL} from "node:url";
import {mkdirSync} from "node:fs";
import assert from "node:assert/strict";

const require=createRequire(import.meta.url);
const {chromium}=require(process.env.ARENA_PLAYWRIGHT || "playwright");
const [file,out]=process.argv.slice(2);
mkdirSync(out);
const browser=await chromium.launch({channel:"chrome",headless:true});
try {
 const p=await browser.newPage({offline:true,viewport:{width:1280,height:800}});
 p.setDefaultTimeout(4000);
 p.on("dialog",d=>d.accept());
 const errors=[];
 p.on("pageerror",e=>errors.push(e.message));
 await p.goto(pathToFileURL(path.resolve(file)).href);
 assert.equal(await p.locator(".item").count(),10);
 await p.check("#all");await p.click("#approve");
 const download=async name=>{
  const waiting=p.waitForEvent("download");
  await p.click("#export");await (await waiting).saveAs(path.join(out,name+".json"));
 };
 for(const [tag,n,edit] of [["story",2,"悉尼正耐心地等着你。"],["option",3,"日常服装"],
     ["link",2,"下一步"],["random",2,"侦探"],["variable",1,"西里斯请全班翻到课本第"]]){
  await p.selectOption("#risk",tag);
  assert.equal(await p.locator(".item").count(),n);
  await p.locator(".item button").first().click();
  const field=p.locator("textarea").first(),accept=p.getByText("确认此处",{exact:true}).first();
  for(const bad of ["", "$rng", "<<run bad()>>","她仍在等。","其他人和他。","尤其他。","修改|目标"]){
   await field.fill(bad);assert(await accept.isDisabled());
  }
  if(tag==="random"){
   assert.equal(await p.locator("textarea").count(),4);
   await field.fill(await p.locator("textarea").nth(1).inputValue());
   assert(await accept.isDisabled());
  }
  await field.fill("其他人");assert(await accept.isEnabled());
  await field.fill(edit);assert(await accept.isEnabled());await accept.click();
 }
 await p.selectOption("#risk","link");
 await p.locator(".item button").last().click();
 assert.equal(await p.locator("textarea").count(),2);
 await p.locator("textarea").first().fill("返回卧室");
 await p.getByText("确认此处",{exact:true}).first().click();
 await p.getByText("仅此处暂缓",{exact:true}).last().click();
 await download("held");await p.reload();
 assert.equal(await p.locator("textarea").first().inputValue(),"返回卧室");
 assert.match(await p.innerText("#build"),/暂缓 1/);
 await p.getByText("恢复跟组",{exact:true}).last().click();
 assert.match(await p.innerText("#build"),/已齐/);
 await download("complete");
 assert.deepEqual(errors,[]);
 console.log(await p.innerText("#progress"));
}finally{await browser.close()}
