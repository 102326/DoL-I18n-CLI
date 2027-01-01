(() => {
  "use strict";
  const [labels, plan] = /*DATA*/[];
  if ("DolArenaLookup" in window || "DolArenaReceipt" in window) throw Error("duplicate arena");
  const own = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
  for (const table of Object.values(labels)) {
    for (const value of Object.values(table)) if (Array.isArray(value)) Object.freeze(value);
    Object.freeze(table);
  }
  Object.freeze(labels);
  function lookup(domain, key, form, fallback) {
    if (!own(labels, domain) || !own(labels[domain], key)) return fallback;
    const entry = labels[domain][key];
    const text = Array.isArray(entry) ? entry[form] : entry;
    return typeof text === "string" ? text : fallback;
  }
  Object.defineProperty(window, "DolArenaLookup", {value:lookup});
  const report = {};
  for (const [name, [from, to]] of Object.entries(plan)) {
    const targets = document.querySelectorAll('tw-storydata > tw-passagedata[name="'+CSS.escape(name)+'"]');
    if (targets.length !== 1) { report[name] = "target"; continue; }
    const node = targets[0], body = node.textContent, i = body.indexOf(from);
    if (i < 0 || i !== body.lastIndexOf(from)) { report[name] = "anchor"; continue; }
    node.textContent = body.slice(0, i) + to + body.slice(i + from.length);
    report[name] = "applied";
  }
  Object.defineProperty(window, "DolArenaReceipt", {value:Object.freeze(report)});
})();
