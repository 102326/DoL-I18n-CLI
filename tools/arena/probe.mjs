export async function probe({spec,route,negative}){
 const {State:q,Story,setup,Wikifier}=window.SugarCube;
 const V=q.variables,T=q.temporary,F=setup.foodstuff;
 const out={summary:{},bad:[],search:[],dialogue:[],errors:[]};
 const check=(ok,...why)=>{if(!ok)out.bad.push(why)};
 const wiki=code=>{const el=document.createElement('div');new Wikifier(el,code);
  for(const err of el.querySelectorAll('.error,.error-view'))out.errors.push(err.textContent.slice(0,120));return el};
 const orig=[V,T].map(o=>Object.getOwnPropertyDescriptors(o)),turn=q.turns,pull=q.prng.pull;
 const digest=async o=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(o)))),b=>b.toString(16).padStart(2,'0')).join('');
 const before=await digest(F),keys=Object.keys(F),refs=keys.map(k=>F[k]);
 out.food=before;
 const isBase=route==='base';
 const plan=spec.changes[isBase?'typeb':route];
 const tea='Passout Gwylan Hot Cold';
 for(const [name,[f,t]] of Object.entries(plan)){
  const body=Story.get(name).text,want=negative&&name===tea?spec.altered:isBase?f:t;
  const dom=document.querySelector('tw-passagedata[name="'+name+'"]')?.textContent||'';
  check(dom.split(want).length===2,'dom',name);
  if(name===tea)check(body.split(want).length===2,'body',name);
  else check(window.SugarCube.Macro.has(name==='Widgets Text'?'persons':'journalInventory'),'registered',name);
  if(negative&&name===tea)check(!body.includes(t),'overwrite');
 }
 const text=Story.get(tea).text, [en,zh]=plan[tea];
 const actual=[spec.altered,en,zh].find(x=>text.includes(x));
 out.summary.tea=actual===zh?'zh':actual===en?'en':actual===spec.altered?'prior':'unknown';
 q.pushLocal();
 try{
  V.NPCList=[{type:'human',intro:1,name_known:1,name:'Arena'}];V.index=0;V.npc_named=0;V.npcadult=1;V.description='quiet';V.role='normal';
  const ref=V.NPCList;
  for(const gender of ['m','f','m']){
   V.pronoun=gender;
   const a=gender==='m', he=a?'he':'she', his=a?'his':'her', person=a?'quiet man':'quiet woman';
   const chinese=!negative&&!isBase;
   const visible=actual?wiki(actual).textContent.trim():'';
   const expected=(chinese?spec.catalog.tea.text:negative?spec.altered:en).replace('<<he>>',chinese?spec.catalog.labels.he[he]:he).replace('<<his>>',chinese?spec.catalog.labels.his[his]:his);
   check(visible===expected,'tea',gender);
   const after=T.text_output;
   const who=wiki('<<person>>').textContent.trim(), val=T.text_output;
   const possessive=wiki('<<persons>>').textContent.trim(), last=T.text_output;
   check(who===person&&possessive===(isBase?person+"'s":spec.catalog.labels.persons[person+"'s"]),'persons',gender);
   check(V.pronoun===gender&&V.index===0&&V.NPCList===ref&&ref[0].intro===1,'state',gender);
   out.dialogue.push({gender,visible,after,who,val,possessive,last});
  }
  V.npcrow=[];V.enemytype='human';
  out.intro=[ref[0].intro,wiki('<<He>>').textContent.trim(),ref[0].intro,wiki('<<He>>').textContent.trim(),ref[0].intro];
  check(out.intro.join('|')==='1|Arena|0|He|0','intro');
  V.foodstuff=Object.fromEntries(keys.map(k=>[k,{amount:0,marketStall:false}]));
  V.options={...V.options,ingredientsSearch:'recipes'};
  const inventory=Object.keys(spec.cases).filter(k=>F[k]);
  out.summary.inventory=inventory.length;
  T.foodstuffKeys=inventory;
  for(const n of [0,1,2,1000]){
   for(const k of inventory)V.foodstuff[k].amount=n;
   const items=[...wiki('<<journalInventory "all">>').querySelectorAll('.item')];
   check(items.length===(n?inventory.length:0),'rows',n,items.length);
   for(const [i,item]of items.entries()){
    const k=inventory[i],form=n===1?'singular':'plural';
    const v=(!isBase&&spec.catalog.labels.food[k])?spec.catalog.labels.food[k][+(n!==1)]:F[k][form];
    if(item.getAttribute('tooltip')!=='<span class="green">'+n+'</span> '+v||item.textContent.trim()!==(n===1000?'1k':String(n)))check(false,'tip',k,n);
   }
  }
  T.ingredientsSupplied=keys.slice();
  const stock=JSON.stringify(V.foodstuff);
  for(const k of inventory){
   const c=spec.cases[k];if(c.singular[0]===c.singular[1])continue;
   for(const term of new Set([F[k].singular,F[k].plural].flatMap(x=>x.split(/[_ ]/)).filter(Boolean))){
    T.marketSearch=term;wiki('<<marketFilter>>');
    const ids=T.marketKeys.map(v=>v.key);
    out.search.push([k,term,ids]);
   }
  }
  check(stock===JSON.stringify(V.foodstuff)&&keys.every((k,i)=>F[k]===refs[i]),'stock');
 }finally{
  q.popLocal();
  for(const[i,o]of [V,T].entries()){for(const k of Object.keys(o))if(!Object.hasOwn(orig[i],k))delete o[k];Object.defineProperties(o,orig[i])}
 }
 out.summary.words=out.search.length;out.summary.hits=out.search.filter(([k,,ids])=>ids.includes(k)).length;
 out.summary.bad=out.bad.length;out.summary.errors=out.errors.length;
 out.summary.stable=before===await digest(F)&&q.turns===turn&&q.prng.pull===pull&&q.passage==='Start'&&!window.SugarCube.Dialog.isOpen()&&!document.querySelector('.error,.error-view');
 return out;
}
