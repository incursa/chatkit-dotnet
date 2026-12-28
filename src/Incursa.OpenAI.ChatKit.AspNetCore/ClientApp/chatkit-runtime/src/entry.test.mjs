import test from "node:test";
import assert from "node:assert/strict";

import { buildOptions, mountAll, renderHost } from "./runtimeHost.js";

class FakeElement {
  constructor(tagName) {
    this.tagName = tagName;
    this.className = "";
    this.style = {};
    this.dataset = {};
    this.textContent = "";
    this.children = [];
    this.optionsSet = [];
    this.listeners = new Map();
  }

  append(child) {
    this.children.push(child);
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  addEventListener(type, listener) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type, listener) {
    const listeners = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      listeners.filter((registered) => registered !== listener)
    );
  }

  dispatchEvent(event) {
    const listeners = this.listeners.get(event.type) ?? [];
    for (const listener of listeners) {
      if (typeof listener === "function") {
        listener.call(this, event);
        continue;
      }

      listener.handleEvent?.(event);
    }

    return !event.defaultPrevented;
  }

  setOptions(options) {
    this.optionsSet.push(options);
  }
}

test("buildOptions preserves serializable config and wires callbacks without React", () => {
  const globalScope = {
    chatkit: {
      headerActions: {
        openHistory() {
          globalScope.headerActionCalls = (globalScope.headerActionCalls ?? 0) + 1;
        }
      },
      clientTools: {
        lookup() {
          return { ok: true };
        }
      }
    }
  };

  const options = buildOptions(
    {
      apiUrl: "/api/chatkit",
      domainKey: "domain-key",
      locale: "en",
      uploadStrategy: {
        type: "direct",
        uploadUrl: "/files"
      },
      clientToolHandlers: "chatkit.clientTools",
      theme: {
        colorScheme: "dark",
        typography: {
          baseSize: 16,
          fontFamily: "Inter",
          fontFamilyMono: "IBM Plex Mono",
          fontSources: [
            {
              family: "Inter",
              src: "/fonts/inter.woff2",
              display: "swap"
            }
          ]
        },
        color: {
          grayscale: {
            hue: 210,
            tint: 4,
            shade: -2
          },
          accent: {
            primary: "#8B5CF6",
            level: 2
          },
          surface: {
            background: "#111111",
            foreground: "#F5F5F5"
          }
        }
      },
      header: {
        enabled: true,
        leftAction: {
          icon: "history",
          onClickHandler: "chatkit.headerActions.openHistory"
        },
        title: {
          enabled: false,
          text: "Assistant"
        }
      },
      composer: {
        attachments: {
          enabled: true,
          maxSize: {
            "image/*": 1048576,
            "*": 524288
          },
          maxCount: 3,
          accept: {
            "application/pdf": [".pdf"]
          }
        },
        tools: [
          {
            id: "summarize",
            label: "Summarize",
            icon: "book-open"
          }
        ],
        models: [
          {
            id: "gpt-4.1",
            label: "Quality",
            description: "All rounder",
            default: true
          }
        ],
        dictation: {
          enabled: true
        }
      },
      thread: {
        autoScroll: true
      }
    },
    globalScope
  );

  assert.equal(options.api.url, "/api/chatkit");
  assert.equal(options.api.domainKey, "domain-key");
  assert.equal(options.api.uploadStrategy.type, "direct");
  assert.equal(options.api.uploadStrategy.uploadUrl, "/files");
  assert.equal(options.locale, "en");
  assert.equal(options.theme.colorScheme, "dark");
  assert.equal(options.theme.typography.baseSize, 16);
  assert.equal(options.theme.typography.fontFamily, "Inter");
  assert.equal(options.theme.typography.fontFamilyMono, "IBM Plex Mono");
  assert.equal(options.theme.typography.fontSources[0].family, "Inter");
  assert.equal(options.theme.color.grayscale.hue, 210);
  assert.equal(options.theme.color.accent.primary, "#8B5CF6");
  assert.equal(options.theme.color.surface.background, "#111111");
  assert.equal(options.header.enabled, true);
  assert.equal(options.header.leftAction.icon, "history");
  assert.equal(options.header.title.enabled, false);
  assert.equal(options.header.title.text, "Assistant");
  options.header.leftAction.onClick();
  assert.equal(globalScope.headerActionCalls, 1);
  assert.equal(options.composer.attachments.enabled, true);
  assert.deepEqual(options.composer.attachments.maxSize, {
    "image/*": 1048576,
    "*": 524288
  });
  assert.equal(options.composer.attachments.maxCount, 3);
  assert.deepEqual(options.composer.attachments.accept, {
    "application/pdf": [".pdf"]
  });
  assert.equal(options.composer.tools[0].id, "summarize");
  assert.equal(options.composer.models[0].default, true);
  assert.equal(options.composer.dictation.enabled, true);
  assert.equal(options.thread.autoScroll, true);
  assert.equal(typeof options.onClientTool, "function");
});

test("buildOptions combines command settings and browser callbacks", async () => {
  const scope = {
    chatkit: {
      commands: {
        async onSearch(query) {
          return [{ id: "doc", label: query }];
        },
        async onSelect(command) {
          return { type: "entity", entity: { id: command.id, title: command.label } };
        }
      }
    }
  };
  const { commands } = buildOptions({
    commandHandlers: "window.chatkit.commands",
    commands: { enabled: true }
  }, scope);

  assert.equal(commands.enabled, true);
  const results = await commands.onSearch("Document");
  assert.deepEqual(results, [{ id: "doc", label: "Document" }]);
  assert.deepEqual(await commands.onSelect(results[0]), {
    type: "entity",
    entity: { id: "doc", title: "Document" }
  });
});

test("buildOptions forwards entities config and wires entity handler callbacks", async () => {
  const calls = [];
  const globalScope = {
    chatkit: {
      entities: {
        async onTagSearch(query) {
          calls.push(["search", query]);
          return [{ id: "doc-1", title: "Document" }];
        },
        onClick(entity) {
          calls.push(["click", entity.id]);
        },
        async onRequestPreview(entity) {
          calls.push(["preview", entity.id]);
          return { preview: { type: "root", children: [] } };
        }
      }
    }
  };

  const options = buildOptions(
    {
      sessionEndpoint: "/api/chatkit/session",
      entityHandlers: "chatkit.entities",
      entities: {
        showComposerMenu: true
      }
    },
    globalScope
  );

  assert.equal(options.entities.showComposerMenu, true);
  assert.ok(typeof options.entities.onTagSearch === "function");
  assert.ok(typeof options.entities.onClick === "function");
  assert.ok(typeof options.entities.onRequestPreview === "function");

  const searchResults = await options.entities.onTagSearch("doc");
  options.entities.onClick({ id: "doc-1", title: "Document" });
  const previewResult = await options.entities.onRequestPreview({ id: "doc-1", title: "Document" });

  assert.deepEqual(searchResults, [{ id: "doc-1", title: "Document" }]);
  assert.deepEqual(previewResult, { preview: { type: "root", children: [] } });
  assert.deepEqual(calls, [
    ["search", "doc"],
    ["click", "doc-1"],
    ["preview", "doc-1"]
  ]);
});

test("buildOptions rejects direct API mode without a domain key", () => {
  assert.throws(
    () =>
      buildOptions({
        apiUrl: "/api/chatkit"
      }, {}),
    /ChatKit direct API mode requires a domainKey\./
  );
});

test("buildOptions wires widgets.onAction for client handler in API mode", async () => {
  const calls = [];
  const globalScope = {
    chatkit: {
      async onWidgetAction(action, widgetItem) {
        calls.push([action.type, widgetItem.id]);
      }
    }
  };

  const options = buildOptions(
    {
      apiUrl: "/api/chatkit",
      domainKey: "domain-key",
      widgetActionHandler: "chatkit.onWidgetAction"
    },
    globalScope
  );

  assert.equal(typeof options.widgets?.onAction, "function");
  await options.widgets.onAction({ type: "save_profile" }, { id: "widget-1", widget: { type: "card" } });
  assert.deepEqual(calls, [["save_profile", "widget-1"]]);
});

test("buildOptions wires widgets.onAction for client-only handler in hosted mode", async () => {
  const calls = [];
  const globalScope = {
    chatkit: {
      async onWidgetAction(action, widgetItem) {
        calls.push([action.type, widgetItem.id]);
      }
    }
  };

  const options = buildOptions(
    {
      sessionEndpoint: "/api/chatkit/session",
      widgetActionHandler: "chatkit.onWidgetAction",
      widgetActions: { forwardToEndpoint: false }
    },
    globalScope
  );

  assert.equal(typeof options.widgets?.onAction, "function");
  await options.widgets.onAction({ type: "save_profile" }, { id: "widget-1", widget: { type: "card" } });
  assert.deepEqual(calls, [["save_profile", "widget-1"]]);
});

test("buildOptions composes widgets.onAction with client handler running before endpoint forwarding", async () => {
  const calls = [];
  const globalScope = {
    chatkit: {
      async onWidgetAction(action, widgetItem) {
        calls.push(["client", action.type, widgetItem.id]);
      }
    }
  };

  const originalFetch = globalThis.fetch;
  const forwardCalls = [];
  globalThis.fetch = async (url, init) => {
    forwardCalls.push(url);
    return { ok: true };
  };

  try {
    const options = buildOptions(
      {
        sessionEndpoint: "/api/chatkit/session",
        actionEndpoint: "/api/chatkit/action",
        widgetActionHandler: "chatkit.onWidgetAction",
        widgetActions: { forwardToEndpoint: true }
      },
      globalScope
    );

    assert.equal(typeof options.widgets?.onAction, "function");
    await options.widgets.onAction({ type: "save_profile" }, { id: "widget-1", widget: { type: "card" } });
    assert.deepEqual(calls, [["client", "save_profile", "widget-1"]]);
    assert.equal(forwardCalls.length, 1);
    assert.equal(forwardCalls[0], "/api/chatkit/action");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("renderHost creates a direct openai-chatkit element and applies options immediately", () => {
  const host = new FakeElement("div");
  host.dataset.incursaChatkitConfig = JSON.stringify({
    apiUrl: "/api/chatkit",
    domainKey: "domain-key",
    height: "720px"
  });

  const created = [];
  const documentScope = {
    createElement(tagName) {
      const element = new FakeElement(tagName);
      created.push(element);
      return element;
    }
  };
  const registry = {
    get(name) {
      return name === "openai-chatkit" ? {} : undefined;
    },
    whenDefined() {
      return Promise.resolve();
    }
  };

  renderHost(host, {}, documentScope, registry);

  const [root, chatkit] = created;
  assert.equal(root.className, "incursa-chatkit-root");
  assert.equal(root.style.height, "720px");
  assert.equal(root.style.minHeight, "720px");
  assert.equal(chatkit.tagName, "openai-chatkit");
  assert.equal(chatkit.className, "incursa-chatkit-element");
  assert.equal(root.children[0], chatkit);
  assert.equal(host.children[0], root);
  assert.equal(chatkit.optionsSet.length, 1);
  assert.equal(chatkit.optionsSet[0].api.url, "/api/chatkit");
});

test("renderHost mirrors the upstream imperative methods on the outer host", async () => {
  const host = new FakeElement("div");
  host.dataset.incursaChatkitConfig = JSON.stringify({
    apiUrl: "/api/chatkit",
    domainKey: "domain-key"
  });

  const created = [];
  const calls = [];
  const documentScope = {
    createElement(tagName) {
      const element = new FakeElement(tagName);
      if (tagName === "openai-chatkit") {
        element.focusComposer = async () => {
          calls.push(["focusComposer"]);
          return "focused";
        };
        element.setThreadId = async (threadId) => {
          calls.push(["setThreadId", threadId]);
        };
        element.sendUserMessage = async (params) => {
          calls.push(["sendUserMessage", params]);
        };
        element.setComposerValue = async (params) => {
          calls.push(["setComposerValue", params]);
        };
        element.fetchUpdates = async () => {
          calls.push(["fetchUpdates"]);
        };
        element.sendCustomAction = async (action, itemId) => {
          calls.push(["sendCustomAction", action, itemId]);
        };
        element.showHistory = async () => {
          calls.push(["showHistory"]);
        };
        element.hideHistory = async () => {
          calls.push(["hideHistory"]);
        };
      }

      created.push(element);
      return element;
    }
  };
  const registry = {
    get(name) {
      return name === "openai-chatkit" ? {} : undefined;
    },
    whenDefined() {
      return Promise.resolve();
    }
  };

  renderHost(host, {}, documentScope, registry);

  const overrideOptions = {
    api: {
      url: "/api/override",
      domainKey: "override-domain-key"
    }
  };

  assert.equal(await host.focusComposer(), "focused");
  await host.setThreadId("thread-123");
  await host.sendUserMessage({ text: "Hello" });
  await host.setComposerValue({
    text: "Draft",
    selectedToolId: null,
    selectedModelId: "gpt-4.1"
  });
  await host.fetchUpdates();
  await host.sendCustomAction({ type: "save_profile" }, "widget-1");
  await host.showHistory();
  await host.hideHistory();
  host.setOptions(overrideOptions);

  assert.deepEqual(calls, [
    ["focusComposer"],
    ["setThreadId", "thread-123"],
    ["sendUserMessage", { text: "Hello" }],
    [
      "setComposerValue",
      {
        text: "Draft",
        selectedToolId: null,
        selectedModelId: "gpt-4.1"
      }
    ],
    ["fetchUpdates"],
    ["sendCustomAction", { type: "save_profile" }, "widget-1"],
    ["showHistory"],
    ["hideHistory"]
  ]);

  const chatkit = created[1];
  assert.equal(chatkit.optionsSet.length, 2);
  assert.equal(chatkit.optionsSet[1], overrideOptions);
});

test("renderHost re-dispatches upstream chatkit events on the outer host", () => {
  const host = new FakeElement("div");
  host.dataset.incursaChatkitConfig = JSON.stringify({
    sessionEndpoint: "/api/chatkit/session"
  });

  const created = [];
  const received = [];
  const documentScope = {
    createElement(tagName) {
      const element = new FakeElement(tagName);
      created.push(element);
      return element;
    }
  };
  const registry = {
    get(name) {
      return name === "openai-chatkit" ? {} : undefined;
    },
    whenDefined() {
      return Promise.resolve();
    }
  };

  renderHost(host, {}, documentScope, registry);

  const eventPayloads = new Map([
    ["chatkit.ready", null],
    ["chatkit.error", { error: new Error("boom") }],
    ["chatkit.effect", { name: "copy_to_clipboard", data: { id: "1" } }],
    ["chatkit.deeplink", { name: "open_thread", data: { threadId: "thread-1" } }],
    ["chatkit.response.start", null],
    ["chatkit.response.end", null],
    ["chatkit.history.open", null],
    ["chatkit.history.close", null],
    ["chatkit.thread.change", { threadId: "thread-1" }],
    ["chatkit.thread.load.start", { threadId: "thread-1" }],
    ["chatkit.thread.load.end", { threadId: "thread-1" }],
    ["chatkit.tool.change", { toolId: "summarize" }],
    ["chatkit.log", { name: "debug", data: { source: "test" } }]
  ]);

  for (const [eventName, detail] of eventPayloads) {
    host.addEventListener(eventName, (event) => {
      received.push([event.type, event.detail]);
    });
  }

  const chatkit = created[1];
  for (const [eventName, detail] of eventPayloads) {
    chatkit.dispatchEvent(new CustomEvent(eventName, { detail, bubbles: true, composed: true }));
  }

  assert.deepEqual(received, Array.from(eventPayloads.entries()));
});

test("renderHost waits for custom element definition before invoking proxied methods", async () => {
  const host = new FakeElement("div");
  host.dataset.incursaChatkitConfig = JSON.stringify({
    sessionEndpoint: "/api/chatkit/session"
  });

  const created = [];
  const calls = [];
  const documentScope = {
    createElement(tagName) {
      const element = new FakeElement(tagName);
      if (tagName === "openai-chatkit") {
        element.focusComposer = async () => {
          calls.push("focusComposer");
        };
      }

      created.push(element);
      return element;
    }
  };

  let resolveDefinition;
  const definitionPromise = new Promise((resolve) => {
    resolveDefinition = resolve;
  });
  const registry = {
    get() {
      return undefined;
    },
    whenDefined(name) {
      assert.equal(name, "openai-chatkit");
      return definitionPromise;
    }
  };

  renderHost(host, {}, documentScope, registry);

  const focusPromise = host.focusComposer();
  assert.deepEqual(calls, []);

  resolveDefinition();
  await focusPromise;

  assert.deepEqual(calls, ["focusComposer"]);
  const chatkit = created[1];
  assert.equal(chatkit.optionsSet.length, 1);
});

test("mountAll waits for the custom element definition before applying options", async () => {
  const host = new FakeElement("div");
  host.dataset.incursaChatkitConfig = JSON.stringify({
    sessionEndpoint: "/api/chatkit/session"
  });

  const documentScope = {
    querySelectorAll() {
      return [host];
    },
    createElement(tagName) {
      return new FakeElement(tagName);
    }
  };

  let resolveDefinition;
  const registry = {
    get() {
      return undefined;
    },
    whenDefined(name) {
      assert.equal(name, "openai-chatkit");
      return new Promise((resolve) => {
        resolveDefinition = resolve;
      });
    }
  };

  mountAll(documentScope, {}, registry);

  const root = host.children[0];
  const chatkit = root.children[0];
  assert.equal(host.dataset.incursaChatkitMounted, "true");
  assert.equal(chatkit.optionsSet.length, 0);

  resolveDefinition();
  await Promise.resolve();
  await Promise.resolve();

  assert.equal(chatkit.optionsSet.length, 1);
  assert.equal(typeof chatkit.optionsSet[0].api.getClientSecret, "function");
});
