// stdin: [[old, new, doc], ...]  (old/new are schemas; true is allowed)
// stdout: [{old: bool, new: bool}, ...] -- validity of doc under each, by Ajv (draft 2020-12)
const Ajv = require("ajv/dist/2020");
const mk = () => new Ajv({ strict: false, allErrors: false, validateFormats: false });
const items = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = items.map(([o, n, doc]) => {
  const r = { old: null, new: null };
  for (const [k, s] of [["old", o], ["new", n]]) {
    try { r[k] = mk().compile(s)(doc); } catch (e) { r[k] = null; }
  }
  return r;
});
console.log(JSON.stringify(out));
