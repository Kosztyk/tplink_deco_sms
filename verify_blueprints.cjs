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
assert.ok(registration.includes('"' + tag + '"'), "Panel tag mismatch");
assert.ok(registration.includes('/panel-' + version + '.js"'), "Panel version mismatch");
console.log("Panel registration matches version", version);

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
