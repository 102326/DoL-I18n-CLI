import assert from "node:assert/strict";

export async function displayProbe(page, entries, targets, result) {
 const out=result.display={};
 if(entries)out.checks=await page.evaluate(async ({entries,targets})=>{
  const {State,Story,Wikifier}=window.SugarCube;
  const check=(ok,name)=>{if(!ok)throw Error(name)};
  const hash=async s=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(s))),
   b=>b.toString(16).padStart(2,"0")).join("");
  const live=new Map(),summary={};
  for(const target of Object.values(targets)){
   const node=Array.from(document.querySelectorAll("tw-passagedata")).find(el=>el.getAttribute("name")===target.name);
   const body=node?.textContent;
   check(body&&await hash(body)===target.after,"DOM body "+target.name);
   if(Story.has(target.name))check(Story.get(target.name).text===body,"Story body "+target.name);
   live.set(target.name,body);
  }
  summary.bodies=live.size;
  const select=k=>entries.filter(e=>e.kind===k);
  for(const e of entries){
   const body=live.get(e.name);
   const at=e.pos+entries.filter(x=>x.name===e.name&&x.pos<e.pos).reduce((a,x)=>a+x.text.length-x.original.length,0);
   e.actual=body.slice(at,at+e.text.length);
   check(e.actual===e.text,"position "+e.name);
  }
  const wiki=text=>{
   const box=document.createElement("div");new Wikifier(box,text);
   check(!box.querySelector(".error,.error-view"),"wikifier error");return box;
  };
  const V=State.variables,T=State.temporary;
  const orig=Object.getOwnPropertyDescriptor(V,"rng");
  try{
   for(const e of select("story"))check(wiki(e.actual).textContent===e.fields[0],"story");
   summary.story=select("story").length;
   const v=select("variable")[0];
   for(const n of [7,23]){
    V.rng=n;
    check(wiki(v.actual).textContent===v.fields.join(String(n))&&V.rng===n,"variable");
   }
   summary.variable=[7,23];
   const options=select("option");
   check(!Object.hasOwn(T,"desk16"),"temp collision");
   const el=wiki('<<listbox "_desk16">>'+options.map(e=>e.actual).join("")+'<</listbox>>').querySelector("select");
   check(el?.options.length===3,"listbox");
   summary.values=[];
   for(const i of [1,2,0]){
    check(el.options[i].textContent===options[i].fields[0],"option text");
    el.selectedIndex=i;el.dispatchEvent(new Event("change",{bubbles:true}));
    summary.values.push(T.desk16);
   }
   check(summary.values.join(",")==="sleep,swim,normal","option value");
   for(const e of select("link")){
    const anchor=wiki(e.actual).querySelector("a");
    check(anchor?.textContent===e.fields[0]&&anchor.dataset.passage===e.fixed[1].split("]")[0].slice(1),"link");
   }
   summary.links=select("link").length;
   summary.random=[];
   for(const e of select("random")){
    const hits=e.fields.map(()=>0);
    for(let i=0;i<80&&hits.includes(0);i++){
     const ix=e.fields.indexOf(wiki(e.actual).textContent);
     check(ix>=0,"unexpected random output");hits[ix]++;
    }
    check(!hits.includes(0),"missing random branch");summary.random.push(hits);
   }
   return summary;
  }finally{
   if(orig)Object.defineProperty(V,"rng",orig);else delete V.rng;
   delete T.desk16;
  }
 },{entries,targets});
 const state=()=>page.evaluate(()=>({passage:SugarCube.State.passage,
  errors:document.querySelectorAll(".error,.error-view").length,dialog:SugarCube.Dialog.isOpen()}));
 out.initial=await state();
 const start=page.locator("#settingsExit button").first();
 if(!await start.isVisible())await page.locator("#startSelectionDefault button").first().click();
 await start.waitFor({timeout:4000});
 assert.match((await start.innerText()).trim(),/^(\(1\) )?Start Game!?$/);
 await start.click();
 await page.waitForTimeout(1100);
 out.next=await state();
 const link=page.locator('#passages a[data-passage="Orphanage Intro"]').filter({hasText:entries?/下一步/:/Next/});
 await link.click({timeout:5000});
 await page.waitForTimeout(600);
 out.arrived=await state();
 assert.equal(out.next.passage,"Start2");
 assert.equal(out.arrived.passage,"Orphanage Intro");
 assert.equal(out.next.errors+out.arrived.errors,0);
}
