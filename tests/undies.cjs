// Synthetic inventory. No widget interpreter, game code, or external inputs.
const assert = require("node:assert/strict");

const names = {under_lower: "Blue box", genitals: "Red box"};
const labels = {under_lower: "蓝盒", genitals: "红盒"};
const slots = Object.keys(names);
const original = item => item.name;
const local = item => (typeof item.cn_name_cap === "string" && item.cn_name_cap) || item.name;

// The caller chooses the branch. This fixture makes no assumption about which
// slot a real widget prefers. Reading an inactive object or printing early fails.
function simulate(active, provider, field, pick, repair) {
  const state = {index: repair ? -1 : 0, draws: 0, seed: 13, writes: 0, printed: [], log: []};
  const worn = {};
  for (const slot of slots) {
    const item = {name: names[slot]};
    if (provider.has(slot)) Object.assign(item, slot === active ? field : {cn_name_cap: labels[slot]});
    Object.defineProperty(worn, slot, {get() {
      assert.equal(state.index, 0);
      assert.equal(slot, active);
      state.log.push(slot);
      return Object.freeze(item);
    }});
  }
  function outfitChecks() {
    state.log.push("check");
    if (state.index < 0) {
      state.index = 0;
      state.log.push("repair");
    }
  }
  function describe() {
    state.log.push("describe");
    ++state.draws;
    state.seed = (state.seed * 17 + 3) % 101;
    return ["round", "square"][state.seed % 2];
  }
  function assign(text) {
    assert.deepEqual(state.printed, []);
    state.log.push("assign");
    ++state.writes;
    state._text_output = text;
  }
  outfitChecks();
  if (active === "under_lower") assign(pick(worn.under_lower));
  else if (active === "genitals") assign(pick(worn.genitals));
  else assign(describe());
  state.log.push("display");
  state.printed.push(state._text_output);
  return state;
}

let cases = 0;
for (const active of [...slots, null]) {
  for (const repair of [false, true]) {
    for (const provider of [[], [slots[0]], [slots[1]], slots].map(a => new Set(a))) {
      const fields = active ? [{cn_name_cap: labels[active]}, {},
        ...["", null, 0, 42, false, true, [], {}].map(cn_name_cap => ({cn_name_cap}))] : [{}];
      for (const field of fields) {
        const before = simulate(active, provider, field, original, repair);
        const after = simulate(active, provider, field, local, repair);
        const expected = active && provider.has(active) && field.cn_name_cap === labels[active]
          ? labels[active] : before._text_output;
        assert.equal(before._text_output, active ? names[active] : "round");
        assert.equal(after.draws, active ? 0 : 1);
        assert.equal(after.writes, 1);
        assert.deepEqual(after.log, ["check", ...(repair ? ["repair"] : []),
          active ?? "describe", "assign", "display"]);
        assert.deepEqual(after, {...before, _text_output: expected, printed: [expected]});
        ++cases;
      }
    }
  }
}
console.log(JSON.stringify({cases}));
