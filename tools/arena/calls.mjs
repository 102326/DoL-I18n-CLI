// CDP call breakpoints only during the two actor expressions. No game function rewrites.
export async function observe(page,spec,route) {
  const c=await page.context().newCDPSession(page);
  const calls=[],seen=new Set();
  let error;
  c.on('Debugger.paused',async event=>{
    try {
      const {result}=await c.send('Debugger.evaluateOnCallFrame',{callFrameId:event.callFrames[0].callFrameId,
        expression:'this.name',returnByValue:true,throwOnSideEffect:true});
      calls.push(result.value??'?');
    }catch(e){error=e.message;}
    finally{await c.send('Debugger.resume').catch(()=>{});}
  });
  try{
    await c.send('Debugger.enable');
    for(const name of ['he','his','person','persons']){
      const {result}=await c.send('Runtime.evaluate',{expression:'SugarCube.Macro.get("'+name+'").handler'});
      if(result.type!=='function')throw Error('no widget handler '+name);
      try {
        const {breakpointId}=await c.send('Debugger.setBreakpointOnFunctionCall',{objectId:result.objectId});
        seen.add(breakpointId);
      } catch(e) {if(!e.message.includes('already exists'))throw e;}
    }
    const state=await page.evaluate(({plan,base})=>{
      const {State:q,Story,Wikifier}=window.SugarCube;
      const V=q.variables,T=q.temporary,orig=[V,T].map(o=>Object.getOwnPropertyDescriptors(o));
      const body=Story.get('Passout Gwylan Hot Cold').text, sentence=plan[base?0:1];
      if(body.split(sentence).length!==2)throw Error('sentence not applied');
      q.pushLocal();
      try {
        V.NPCList=[{type:'human',intro:1}]; V.index=0; V.npc_named=0; V.npcadult=1;
        V.description='quiet'; V.role='normal'; V.pronoun='m';
        const el=document.createElement('div');
        new Wikifier(el,sentence);
        const after=T.text_output;
        new Wikifier(el,'<<persons>>');
        return [after,T.text_output,V.NPCList[0].intro,el.querySelectorAll('.error').length];
      } finally {
        q.popLocal();
        for(const[i,o]of [V,T].entries()){
          for(const k of Object.keys(o))if(!Object.hasOwn(orig[i],k))delete o[k];
          Object.defineProperties(o,orig[i]);
        }
      }
    },{plan:spec.changes[route==='base'?'typeb':route]['Passout Gwylan Hot Cold'],base:route==='base'});
    return {calls,state,breakpoints:seen.size,error};
  } finally {
    await c.send('Debugger.disable').catch(()=>{});
    await c.detach();
  }
}
