const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(process.argv[2] || ".");
const integration = path.join(root, "custom_components", "tplink_deco_sms");
const read = (file) => fs.readFileSync(path.join(integration, file), "utf8");
const {version} = JSON.parse(read("manifest.json"));
const panel = read("panel.js");
const registration = read("panel.py");
const tag = panel.match(/const TAG = "(tplink-deco-sms-panel-[a-z0-9-]+)"/)[1];
assert.equal(tag, "tplink-deco-sms-panel-v" + version.replaceAll(".", ""));
assert.ok(registration.includes('"' + tag + '"'), "Panel tag mismatch");
const asset = registration.match(/^_SCRIPT = "\/tplink_deco_sms_static\/panel-([0-9.]+(?:b[0-9]+)?)(?:-r[1-9][0-9]*)?\.js"$/m);
assert.equal(asset?.[1], version, "Panel version mismatch");
console.log("Panel registration matches version", version);

// Each old tag must upgrade in place, even when another version is already present.
const definitions = new Map();
const existing = class {};
definitions.set("tplink-deco-sms-panel-v014", existing);
const customElements = {
    get: name => definitions.get(name),
    define(name, klass) {
        assert.ok(!definitions.has(name), name + " registered twice");
        assert.ok(![...definitions.values()].includes(klass), "Constructor reused");
        definitions.set(name, klass);
    },
};
const context = { customElements, HTMLElement: class {} };
for (let i = 0; i < 2; i++) vm.runInNewContext(panel, context, {timeout: 1000});
const main = definitions.get(tag);
assert.ok(main);
for (const suffix of ["012", "013", "014", "015", "016", "017"]) {
    const klass = definitions.get("tplink-deco-sms-panel-v" + suffix);
    if (suffix === "014") assert.equal(klass, existing);
    else assert.ok(klass?.prototype instanceof main, "Missing alias for " + suffix);
}
console.log("Previous panel names, existing definitions and repeat loading passed");

const source = panel.split("const blueprints = ")[1].split(";\n  const routerLabels =")[0];
const embedded = vm.runInNewContext("(" + source + ")", {}, {timeout: 1000});
const directory = path.join(root, "blueprints", "automation", "tplink_deco_sms");
const names = ["entity_state.yaml", "incoming.yaml", "persistent_notification.yaml"];
assert.deepEqual(Object.keys(embedded).sort(), names);
for (const name of names) {
    assert.equal(fs.readFileSync(path.join(directory, name), "utf8"), embedded[name]);
    console.log(name, "identical");
}
assert.match(embedded["entity_state.yaml"], /hold_seconds:\n +name: [^\n]+\n +default: 15\n/);
console.log("Offline automation defaults to 15 seconds");
