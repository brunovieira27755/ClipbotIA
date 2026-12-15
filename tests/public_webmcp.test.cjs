const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");
const { test } = require("node:test");
const assert = require("node:assert/strict");
const source = readFileSync("static/public-webmcp.js", "utf8");

test("registers one public read-only tool in modern and legacy implementations", async () => {
  for (const surface of ["document", "navigator"]) {
    let tool;
    const scope = { document: {}, navigator: {}, fetch: async (path, opt) => {
      assert.equal(path, "/agent-info.json");
      assert.equal(opt.credentials, "omit");
      return { ok: true, json: async () => ({ name: "Rabbit Design" }) };
    } };
    scope[surface].modelContext = { registerTool(t) { tool = t; } };
    runInNewContext(source, scope);
    assert.equal(tool.name, "rabbit_public_info");
    assert.equal(tool.annotations.readOnlyHint, true);
    assert.equal(tool.inputSchema.additionalProperties, false);
    assert.equal(JSON.parse((await tool.execute({})).content[0].text).name, "Rabbit Design");
  }
});
test("browser without WebMCP loads normally", () => {
  assert.doesNotThrow(() => runInNewContext(source, {document: {}, navigator: {}}));
});
