// Exercise the generated probe with a minimal in-memory host. No ModLoader needed.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const { webcrypto } = require("node:crypto");

async function test({probe, dictionary, units, version, mode, game, startConfig}) {
  let output = "";
  const matches = new Map();
  const input = dictionary.typeB.TypeBInputStoryScript.map(r => ({
    from:r.f, to:r.t, pos:r.pos, passageName:r.pN, fileName:r.fileName
  }));
  const scripts = dictionary.typeB.TypeBOutputText.map(r => ({
    from:r.f, to:r.t, pos:r.pos, js:r.js, fileName:r.fileName
  }));
  if (mode === "stale") input[0].to = "old";
  for (const row of input.concat(scripts)) {
    const name = row.passageName || row.fileName;
    if (!matches.has(name)) matches.set(name, []);
    matches.get(name).push(row);
  }
  function replace(s, name) {
    if (mode === "skip") return s;
    for (const r of (matches.get(name)||[]).slice().sort((a,b)=>b.pos-a.pos)) {
      if (s.startsWith(r.from, r.pos)) s=s.slice(0,r.pos)+r.to+s.slice(r.pos+r.from.length);
    }
    return s;
  }
  const matcher = {InputStoryScript:input, OutputText:scripts, replaceInputStoryScript:replace, replaceJs:replace};
  const runtime = {
    typeB:matcher,
    async I18NGetFromIDB() {return mode==="hot" ? {} : null;},
    async startReplace() {
      if (mode === "throw") throw new Error("mock host error");
      for (const item of units) {
        const body = item.body + (mode==="drift" ? "!" : "");
        if (item.kind === "passage") matcher.replaceInputStoryScript(body,item.name);
        if (item.kind === "js") matcher.replaceJs(body,item.name);
      }
      return 7;
    }
  };
  const original = runtime.startReplace;
  const getCache = runtime.I18NGetFromIDB;
  let loading=true;
  const window = {
    modI18N:mode==="unsupported" ? {} : runtime,
    modUtils:{
      version:"2.101.1",
      getModAndFromInfo:()=>({from:mode==="other-source" ? "IndexDB" : "Local"}),
      getModListNameNoAlias:()=>loading ? [] : mode==="duplicate"?["ModI18N","ModI18N"]:["ModI18N"],
      getMod:()=>({version})
    },
    modSC2DataManager:{
      getDependenceChecker:()=>mode==="no-checker" ? undefined : { check:()=>mode!=="bad-dependency" },
      getModLoader:()=>({getModByNameOne:()=>({mod:{version:mode==="swapped"?"wrong":version}})}),getSC2DataInfoCache:()=>({
      passageDataItems:{map:new Map(game ? [["Version",{content:'"v'+game+'"'}]] : [])}
    })}
  };
  await vm.runInNewContext(probe,{window, TextEncoder, crypto:webcrypto});
  if (mode!=="unsupported" && mode!=="version-gate") {
    const v = await runtime.I18NGetFromIDB();
    assert.equal(Boolean(v),mode==="hot");
    if (mode === "throw") await assert.rejects(runtime.startReplace(),/mock host/);
    else assert.equal(await runtime.startReplace(),7);
    assert.equal(runtime.startReplace,original);
    assert.equal(runtime.I18NGetFromIDB,getCache);
    assert.equal(matcher.replaceInputStoryScript,replace);
    assert.equal(matcher.replaceJs,replace);
  }
  loading=false;
  // The game only publishes StartConfig after earlyload and startReplace.
  if (startConfig !== undefined) window.StartConfig = {version:startConfig};
  return window.dolI18nProbe.report();
}
test(JSON.parse(fs.readFileSync(0, "utf8"))).then(
  v=>process.stdout.write(JSON.stringify(v)),
  e=>{console.error(e);process.exitCode=1;}
);
