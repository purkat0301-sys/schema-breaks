// stdin: [{old, new, instances:[...]}, ...]; stdout: per pair, a list of [oldValid, newValid] (null = Ajv could not compile)
const Ajv = require("ajv/dist/2020");
const mk = () => new Ajv({ strict: false, validateFormats: false });
const pairs = JSON.parse(require("fs").readFileSync(0, "utf8"));
const out = pairs.map((p) => {
  let vo = null, vn = null;
  try { vo = mk().compile(p.old); } catch (e) {}
  try { vn = mk().compile(p.new); } catch (e) {}
  if (!vo || !vn) return null;
  return p.instances.map((i) => [vo(i), vn(i)]);
});
console.log(JSON.stringify(out));
