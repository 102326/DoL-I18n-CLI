export async function exercise(spec) {
 const s=SugarCube,q=s.State,V=q.variables,T=q.temporary,C=s.setup.clothes;
 const assert=(ok,k)=>{if(!ok)throw Error(k)};
 const H=async t=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(t))),b=>b.toString(16).padStart(2,'0')).join('');
 const out={checked:[],errors:[],actors:[],patterns:[],labels:[]};
 const texts=new Map([...document.querySelectorAll('tw-storydata > tw-passagedata')].map(t=>[t.getAttribute('name'),t.textContent]));

 for(const [n,d] of Object.entries(spec.digests))if(!texts.has(n)||await H(texts.get(n))!==d) (out.mismatch??=[]).push(n);
 out.mismatch??=[];
 out.summary={checked:0};out.cases=[];out.bad=[];
 const initial=[V,T].map(o=>Object.getOwnPropertyDescriptors(o)),pull=q.prng.pull,turn=q.turns,local=JSON.stringify(q.peekLocal());
 const restore=()=>{for(const[i,o]of [V,T].entries()){for(const k of Object.keys(o))if(!Object.hasOwn(initial[i],k))delete o[k];Object.defineProperties(o,initial[i])}};
 function wiki(x,key){
  const el=document.createElement('div');
  new s.Wikifier(el,x);
  if(el.querySelector('.error,.error-view,.error-view-toggle'))out.errors.push([key,el.querySelector('.error,.error-view,.error-view-toggle').textContent.slice(0,180)]);
  return el
 }
 const checks=[]; q.pushLocal();
 try {
  for (const n of 'He He_Short Hers Hes Him His he hers hes him himself his person persons personsimple personssimple person1 person3 personselect'.split(' ')) assert(s.Macro.get(n)?.isWidget,n);
  const names=['Bailey','Robin','Eden'];
  function sample(key,code,g,index,intro,expect,custom={}){
    restore();
    const actors=names.map((name,j)=>({name,fullDescription:'doctor',description:'doctor',adult:1,pronoun:j===index?g:g==='m'?'f':'m',intro,role:'normal',type:'human',name_known:1}));
    Object.assign(V,{index,pronoun:g,npcadult:1,npc_named:1,role:'normal',enemytype:'man',description:'doctor',NPCList:actors,npcrow:[0,1,2],npc:[...names],npcnum:[0,1,2],NPCName:names.map(n=>({nam:n,title:'doctor'}))});
    if(custom.unknown) V.npc[index]='UniqueProbeName';
    if(custom.beast){actors[index].type='bee';V.npc_named=0;}
    if(custom.hidden) actors[index].name_known=0;
    const result=wiki(code,key).textContent.trim();
    const end=custom.end??index;
    const state=V.index===end&&V.pronoun===actors[end].pronoun&&actors.every((v,j)=>v.intro===(custom.consume?.includes(j)?0:intro));
    if(!state||result.split('|').map(s=>s.trim()).join('|')!==expect)out.bad.push({key,result,expect,state});
    out.cases.push({key,result,state});out.summary.checked++
  }
  const cn=spec.mod!=='v0.5.13.8-UNREVIEWED-compat-6058c8e4131b';
  for(const g of ['m','f'])for(const i of [0,2]){
    const id=g+i,he=cn?(g==='m'?'他':'她'):(g==='m'?'He':'She'),named=cn?['贝利','罗宾','伊甸']:names;
    sample('normal'+id,'<<He>>',g,i,0,he);
    sample('first'+id,'<<He>>|<<He>>',g,i,1,named[i]+'|'+he,{consume:[i]});
    sample('lower'+id,'<<he>>',g,i,1,cn?he:he.toLowerCase());
    sample('missing'+id,'<<He>>',g,i,1,'UniqueProbeName',{unknown:true,consume:[i]});
    sample('unknown'+id,'<<He>>',g,i,1,cn?'医生':'The doctor',{hidden:true,consume:[i]});
    sample('switch'+id,'<<person3>><<He>>|<<person1>><<He>>|<<person3>><<He>>',g,i,1,named[2]+'|'+named[0]+'|'+(i===2?he:cn?(g==='m'?'她':'他'):(g==='m'?'She':'He')),{end:2,consume:[0,2]});
    sample('person'+id,'<<person>>',g,i,1,cn?'医生':'doctor');
  }
  if(cn){
    for(const [g,he] of [['m','他'],['f','她'],['n','其中一个'],['t','他们'],['i','它']]){
      sample('check-'+g,'<<He>>|<<he>>',g,0,0,he+'|'+he);
    }
    for(const [g,he] of [['m','他'],['f','她']]){
      sample('all-'+g,'<<He_Short>>|<<Hers>>|<<Hes>>|<<Him>>|<<His>>|<<hers>>|<<hes>>|<<him>>|<<himself>>|<<his>>',g,2,0,Array.from({length:10},(_,i)=>i===8?he+'自己':he).join('|'));
      const gender=g==='m'?'男人':'女人';
      sample('simple-'+g,'<<personsimple>>|<<personssimple>>|<<persons>>',g,0,0,gender+'|'+gender+'|医生');
      sample('species-'+g,'<<personsimple>>',g,0,0,'蜜蜂'+gender,{beast:true});
    }
    sample('invalid','<<he>>','invalid',0,0,'[错误: 无法识别的代词值 invalid 在 "he"]');
  }


  out.count=0;out.chinese=0;out.groups={};out.states=[];out.switches=[];out.faults=[];
  const side=+spec.trial;
  assert(spec.trial && spec.cases[1].length===193,"V08 fixture");
  const all=['Bailey','Robin','Eden','Alex','Sydney','Kylar'];
  function init(intro) {
    restore();
    const actors=all.map((name,j)=>({name,fullDescription:'doctor',description:'doctor',adult:1,pronoun:j%2?'f':'m',intro,role:'normal',type:'human',name_known:1}));
    Object.assign(V,{index:1,pronoun:'f',npcadult:1,npc_named:1,role:'normal',enemytype:'man',description:'doctor',NPCList:actors,npcrow:[0,1,2,3,4,5],npc:[...all],npcnum:[0,1,2,3,4,5],NPCName:all.map(n=>({nam:n,title:'doctor'}))});
    T.text_output='__initial__';
  }
  function state(){return JSON.stringify([V.index,V.pronoun,V.NPCList.map(x=>x.intro),T.text_output,T,q.peekLocal(),q.turns,q.prng.pull])}
  for(const [i,[n,pos,phrase,mode]] of spec.cases[side].entries()){
   const actual=texts.get(n).slice(pos,pos+phrase.length);
   if(actual!==phrase){out.mismatch.push(i);continue}
   out.groups[mode]=(out.groups[mode]||0)+1;
   out.count++;if(/[\u3400-\u9fff]/.test(phrase))out.chinese++;
   const en=spec.cases[0][i][2],cn=spec.cases[1][i][2],wrapper=spec.hidden[mode];
   for(const intro of [1,0])for(const g of ['m','f','n','t','i']){
    const setup=()=>{init(intro);V.pronoun=V.NPCList[1].pronoun=g};
    setup();
    const raw=wiki(en,i).textContent,one=state();
    setup();
    const paired=wiki(cn,i).textContent,two=state();
    setup();
    const values=[];
    const expect=en.replace(/<<[a-zA-Z_0-9]+>>/g,t=>{const v=wiki(t,i).textContent;values.push(v);return v});
    values.splice(1,1);
    const expectedOther=cn.replace(wrapper,'').replace(/<<[a-zA-Z_0-9]+>>/g,()=>values.shift());
    const three=state();
    out.states.push([i,intro,V.index,V.pronoun,V.NPCList.map(x=>x.intro),T.text_output]);
    if(one!==two||two!==three||raw!==expect||paired!==expectedOther||values.length)out.bad.push([i,intro,g,one===two,two===three,raw===expect,paired===expectedOther]);
    // Surround the actual installed fragment with a change away from actor 2 and back.
    const calls=x=>x.match(/<<[a-zA-Z_0-9]+>>/g)?.join("|");
    assert(calls(en)===calls(actual.replace(wrapper,"<<"+mode+">>")),"call order");
    const switched=(line)=>{
      init(intro);
      V.NPCList[2].pronoun=g;
      wiki('<<person3>>',i);
      const before=state();
      const body=wiki(line,i).textContent;
      const mid=state();
      const suffix=wiki('<<person2>><<He>>|<<person3>><<He>>',i).textContent;
      return {before,body,mid,suffix,end:state()};
    };
    const base=switched(en), observed=switched(actual);
    const [idx,gender,bits,scratch]=JSON.parse(observed.mid);
    const reference=JSON.parse(one);
    const end=JSON.parse(observed.end);
    init(intro);
    V.NPCList[2].pronoun=g;
    wiki('<<person3>>',i);
    const parts=[];
    en.replace(/<<[a-zA-Z_0-9]+>>/g,t=>{parts.push(wiki(t,i).textContent);return t});
    const separate=state();
    parts.splice(1,1);
    const target=cn.replace(wrapper,'').replace(/<<[a-zA-Z_0-9]+>>/g,()=>parts.shift());
    const pron={m:'他',f:'她',n:'其中一个',t:'他们',i:'它'}[g];
    const tail=(intro?'罗宾':'她')+'|'+(bits[2]?'伊甸':pron);
    const visible=observed.suffix.split('|').map(x=>x.trim()).join('|');
    if(intro===1&&g==='f'){
      const missing=switched(cn.replace(wrapper,''));
      const wrong=switched('<<person1>>'+cn);
      out.faults.push([i,missing.mid!==base.mid,wrong.mid!==base.mid,wrong.body!==target, calls(en)!==calls(cn.replace(wrapper,''))]);
    }
    const ok=base.before===observed.before&&base.mid===observed.mid&&base.end===observed.end
      &&base.suffix===observed.suffix&&idx===2&&gender===g&&bits[1]===intro
      &&bits[2]===reference[2][1]&&scratch===reference[3]&&end[0]===2&&end[1]===g
      &&end[2][1]===0&&end[2][2]===0&&visible===tail&&observed.mid===separate&&!parts.length
      &&observed.body===target&&/[\u3400-\u9fff]/.test(observed.body);
    out.switches.push([i,intro,g,idx,bits[2],end[2][1],end[2][2],ok]);
    if(!ok)out.bad.push({i,intro,g,idx,gender,bits,scratch,suffix:observed.suffix,
        same:base.mid===observed.mid,display:observed.body===target});
   }
  }
  out.guards=0;
  for(const [name,wrapper]of Object.entries(spec.hidden))for(const g of ['invalid',undefined,'m','f','n','t','i']){
    const run=x=>{init(1);V.pronoun=V.NPCList[1].pronoun=g;return [wiki(x,name).textContent,state()]};
    const [original,a]=run('<<'+name+'>>'),[filtered,b]=run(wrapper);
    if(a!==b||!original||filtered!==(!g||g==='invalid'?original:''))out.bad.push([name,g,original,filtered,a===b]);
    out.guards++
  }
 }finally{q.popLocal();restore()}
 out.stable=[V,T].every((o,i)=>Object.keys(o).length===Object.keys(initial[i]).length&&Object.entries(initial[i]).every(([k,d])=>!Object.hasOwn(d,'value')||Object.is(o[k],d.value)))&&q.prng.pull===pull&&q.turns===turn&&local===JSON.stringify(q.peekLocal())&&q.passage==='Start'&&!s.Dialog.isOpen()&&!out.errors.length&&!document.querySelector('.error,.error-view');
 out.summary.groups=out.groups;out.summary.replays=out.states.length;out.summary.errors=out.errors.length;
 return out;
}
