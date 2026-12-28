import test from "node:test";
import assert from "node:assert/strict";

import { buildCommandsOption } from "./commandHandlers.js";

const command = {
  id: "docs",
  label: "Documents",
  description: "Choose a document",
  icon: "document",
  group: "Resources"
};

test("commands are optional and support built-in actions without handlers", () => {
  assert.equal(buildCommandsOption({}), undefined);
  assert.deepEqual(buildCommandsOption({}, undefined, { enabled: true }), { enabled: true });
  assert.deepEqual(buildCommandsOption({ handlers: {} }, "handlers", { enabled: false }), { enabled: false });
  assert.throws(() => buildCommandsOption({}, undefined, {}), /boolean/);
  assert.throws(() => buildCommandsOption({}, undefined, { enabled: "false" }), /boolean/);
});

test("command handlers support nested menus, entity insertion and effects", async () => {
  const entity = { id: "doc", title: "Guide", data: { format: "pdf" } };
  const submenu = [{ id: "guide", label: "Guide" }];
  const calls = [];
  const handlers = {
    async onSearch(query) {
      calls.push(query);
      return [command];
    },
    async onSelect(selected) {
      calls.push(selected);
      if (selected.id === "docs") {
        return { type: "menu", commands: submenu };
      }
      if (selected.id === "guide") {
        return { type: "entity", entity };
      }
    }
  };
  const option = buildCommandsOption({ app: { handlers } }, "globalThis.app.handlers");
  assert.equal(option.enabled, true);
  assert.deepEqual(await option.onSearch("do"), [command]);
  assert.deepEqual(await option.onSelect(command), { type: "menu", commands: submenu });
  assert.deepEqual(await option.onSelect(submenu[0]), { type: "entity", entity });
  const effect = { id: "help", label: "Help" };
  assert.equal(await option.onSelect(effect), undefined);
  assert.deepEqual(calls, ["do", command, submenu[0], effect]);
});

test("command registries must resolve to objects with optional functions", () => {
  assert.throws(() => buildCommandsOption({}, "missing"), /command handlers .*not found/);
  assert.throws(() => buildCommandsOption({ handlers: [] }, "handlers"), /object map/);
  for (const name of ["onSearch", "onSelect"]) {
    assert.throws(() => buildCommandsOption({ handlers: { [name]: 42 } }, "handlers"), /function/);
  }
});

test("invalid search results, selected commands and selections are rejected", async () => {
  let result;
  const option = buildCommandsOption({
    handlers: { onSearch: () => result, onSelect: () => result }
  }, "handlers");

  await assert.rejects(option.onSearch(""), /array/);
  for (const invalid of [null, { id: "" }, { id: "doc" }, { ...command, icon: 1 }]) {
    result = [invalid];
    await assert.rejects(option.onSearch(""), /index 0/);
    await assert.rejects(option.onSelect(invalid), /selected command/);
    result = { type: "menu", commands: [invalid] };
    await assert.rejects(option.onSelect(command), /menu at index 0/);
  }
  result = { type: "entity", entity: { id: "doc" } };
  await assert.rejects(option.onSelect(command), /title/);
  result = { type: "unknown" };
  await assert.rejects(option.onSelect(command), /onSelect/);
});
