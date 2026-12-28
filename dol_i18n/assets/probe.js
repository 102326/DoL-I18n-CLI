(async () => {
  "use strict";
  // The loader awaits this expression before the original earlyload entry.
  // Record hashes of what the live matcher actually saw. No text, storage or network.
  const w = window;
  if (w.dolI18nProbe) return;
  const state = {
    schema: "dol-i18n/probe-2", dictionary: "__DOL_DICTIONARY_HASH__",
    phase: "armed", cache: "unknown", version: "", order: [], targets: [],
    startedAt: Date.now(), protocol: w.location?.protocol || "unknown",
    game: "", errors: [], calls: 0, runs: 0
  };
  let pending = Promise.resolve();
  const fail = code => {
    if (!state.errors.includes(code)) state.errors.push(code);
  };
  async function hash(s) {
    const bytes = new TextEncoder().encode(s);
    const data = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(data), x => x.toString(16).padStart(2,"0")).join("");
  }
  function readGame(observation) {
    // StartConfig is published by the game's scripts, after ModI18N earlyload.
    // Keep the old passage observation even if the loader has since cleared its cache.
    observation.gameSource = observation.game ? "Version" : "";
    let live;
    try { live = w.StartConfig?.version; }
    catch { observation.errors.push("game_version_unavailable"); return; }
    if (live === undefined) return;
    const version = typeof live === "string" &&
      live.trim().match(/^[vV]?(\d+(?:\.\w+){1,6}(?:[-+][\w.-]+)?)$/)?.[1];
    if (!version) {
      observation.errors.push("game_version_invalid");
      return;
    }
    if (observation.game && observation.game !== version) {
      observation.errors.push("game_version_conflict");
      return;
    }
    observation.gameSource = observation.game ? "Version+StartConfig.version" : "StartConfig.version";
    observation.game = version;
  }
  async function report() {
    await pending;
    // readZipStream can return at the version gate before startReplace ever runs.
    if (state.phase === "armed" || state.phase === "unsupported") describe();
    // The normal ModLoader cache is empty *during* earlyload. Read final order at export.
    const observation = JSON.parse(JSON.stringify(state));
    observation.capturedAt = Date.now();
    readGame(observation);
    // An apparently complete replacement can still have missing or late dependencies.
    // Query the loader at manual export, never change its checks or its selection.
    observation.dependencies = null;
    observation.loader = "";
    observation.source = "";
    try {
      observation.loader = String(w.modUtils.version ?? "");
      const selected = w.modUtils.getModAndFromInfo?.("ModI18N");
      observation.source = String(selected?.from ?? "");
      const result = w.modSC2DataManager.getDependenceChecker?.()?.check?.();
      if (typeof result === "boolean") observation.dependencies = result;
    } catch { observation.errors.push("loader_check_unavailable"); }
    try {
      observation.order = Array.from(w.modUtils.getModListNameNoAlias(), name => {
        const mod = w.modUtils.getMod(name);
        return {name, version:String(mod?.version ?? mod?.bootJson?.version ?? "")};
      });
      if (!observation.version)
        observation.version = observation.order.find(m => m.name === "ModI18N")?.version || "";
    } catch { observation.errors.push("mod_order_unavailable"); }
    return observation;
  }
  w.dolI18nProbe = Object.freeze({
    report,
    async save() {
      const obj = await report();
      if (obj.phase === "replacing") throw new Error("Replacement in progress. Retry after loading.");
      const link = document.createElement("a");
      const url = URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], {type:"application/json"}));
      link.href = url;
      link.download = "dol-i18n-" + obj.dictionary.slice(0,12) + "-" + obj.capturedAt + "-" + obj.cache + ".json";
      try { link.click(); } finally { setTimeout(() => URL.revokeObjectURL(url), 2000); }
      return {phase:obj.phase, cache:obj.cache, targets:obj.targets.length, errors:obj.errors,
              requested:link.download};
    }
  });
  // A real click per page keeps the two exports explicit. Never download on load.
  // The removable control belongs to the diagnostic copy, outside tw-storydata.
  let exportButton;
  function refreshButton() {
    if (!exportButton) return;
    exportButton.disabled = state.phase === "replacing";
    exportButton.textContent = exportButton.disabled ? "正在替换…" : "导出诊断 · " + state.cache;
  }
  function showControl() {
    try {
      const d = w.document;
      if (!d?.body || exportButton) return;
      const host = d.createElement("div");
      host.id = "dol-i18n-probe-control";
      host.style.cssText = "all:initial;position:fixed;right:12px;bottom:12px;z-index:2147483646";
      const panel = host.attachShadow({mode:"open"});
      exportButton = d.createElement("button");
      const close = d.createElement("button");
      for (const b of [exportButton, close]) {
        b.type = "button";
        b.style.cssText = "background:#182536;color:white;font:14px system-ui;padding:6px 10px;" +
                          "border:1px solid #a4b6cf;border-radius:6px;cursor:pointer";
        panel.appendChild(b);
      }
      close.textContent = "×";
      close.setAttribute("aria-label", "隐藏诊断按钮");
      close.onclick = () => host.remove();
      exportButton.title = "下载本次启动的本地诊断文件，完成后请检查下载目录";
      exportButton.onclick = async () => {
        const button = exportButton;
        button.disabled = true;
        try {
          const result = await w.dolI18nProbe.save();
          button.textContent = "请核对下载 · " + result.cache;
          button.title = result.requested;
        } catch {
          button.textContent = "未能导出，请检查加载状态";
        } finally {
          button.disabled = false;
        }
      };
      refreshButton();
      d.body.appendChild(host);
    } catch { /* The manual reporting API works independently of the control. */ }
  }
  if (w.document?.readyState === "complete") showControl();
  else w.addEventListener?.("load", showControl, {once:true});

  function describe() {
    try {
      const now = w.modSC2DataManager?.getModLoader?.()?.getModByNameOne?.("ModI18N")?.mod;
      state.version = String(now?.version ?? now?.bootJson?.version ?? "");
    } catch { /* final order is collected at export */ }
    try {
      const s = w.modSC2DataManager.getSC2DataInfoCache().passageDataItems.map.get("Version")?.content;
      state.game = s?.match(/"[vV](\d+(?:\.\w+){1,6}(?:[-+][\w.-]+)?)"/)?.[1] || "";
    } catch { /* optional: the host may not expose the Version passage */ }
  }
  function queue(key, pairs, before, after) {
    const action = async () => {
      const [target, signature, first, last] = await Promise.all(
        [key, JSON.stringify(pairs), before, after].map(hash)
      );
      state.targets.push({target, count:pairs.length, signature, before:first, after:last});
    };
    pending = pending.then(action).catch(() => fail("hash_unavailable"));
  }
  function attach(matcher, cleanup) {
    const groups = new Map();
    for (const [rows, story] of [[matcher.InputStoryScript, true], [matcher.OutputText, false]]) {
      if (!Array.isArray(rows)) { fail("matcher_schema"); continue; }
      for (const r of rows) {
        const kind = story ? "passage" : r.js ? "js" : r.css ? "css" : "unknown";
        const key = JSON.stringify([kind, story ? r.passageName : r.fileName]);
        if (!groups.has(key)) groups.set(key, []);
        groups.get(key).push([r.pos, r.from, r.to]);
      }
    }
    for (const rows of groups.values()) rows.sort((a,b) => a[0]-b[0]);
    for (const [kind, method] of [["passage","replaceInputStoryScript"],["js","replaceJs"],["css","replaceCss"]]) {
      const original = matcher[method];
      if (typeof original !== "function") continue;
      function wrapper(...args) {
        const after = original.apply(this, args);
        try {
          state.calls++;
          const key = JSON.stringify([kind, args[1]]);
          const rows = groups.get(key);
          if (rows) queue(key, rows, args[0], after);
        } catch { fail("capture_failed"); }
        return after;
      }
      patch(matcher, method, wrapper, cleanup);
    }
    state.groups = groups.size;
  }
  function patch(object, key, fn, cleanup) {
    const own = Object.getOwnPropertyDescriptor(object, key);
    object[key] = fn;
    cleanup.push(() => {
      if (object[key] !== fn) return;
      if (own) Object.defineProperty(object, key, own);
      else delete object[key];
    });
  }
  const runtime = w.modI18N;
  const start = runtime?.startReplace;
  if (typeof start !== "function") {
    state.phase = "unsupported";
    fail("startReplace_unavailable");
    return;
  }
  const cleanup = [];
  function restore(list) {
    for (const fn of list.reverse()) {
      try { fn(); } catch { fail("restore_failed"); }
    }
  }
  try {
    const cached = runtime.I18NGetFromIDB;
    if (typeof cached === "function") {
      patch(runtime, "I18NGetFromIDB", async function (...args) {
        const item = await cached.apply(this,args);
        state.cache = item ? "hit" : "miss";
        return item;
      }, cleanup);
    }
    patch(runtime, "startReplace", async function (...args) {
      state.phase = "replacing";
      refreshButton();
      state.runs++;
      describe();
      const local = [];
      try { attach(this.typeB, local); } catch { fail("matcher_unavailable"); }
      try {
        const result = await start.apply(this, args);
        state.phase = "replaced";
        return result;
      } catch (e) {
        state.phase = "failed";
        throw e;
      } finally {
        restore(local);
        restore(cleanup);
        refreshButton();
      }
    }, cleanup);
  } catch {
    restore(cleanup);
    state.phase = "unsupported";
    fail("hook_unavailable");
  }
})()
