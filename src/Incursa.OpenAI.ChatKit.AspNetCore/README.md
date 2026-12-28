# Incursa.OpenAI.ChatKit.AspNetCore

This package is the ASP.NET Core integration package for [`Incursa.OpenAI.ChatKit`](../Incursa.OpenAI.ChatKit/README.md).

It adds:

- [`MapChatKit<TServer, TContext>(...)`](ChatKitEndpointRouteBuilderExtensions.cs) for HTTP and SSE endpoint handling
- [`AddOpenAIChatKitApi(...)`](ChatKitAspNetCoreServiceCollectionExtensions.cs) and [`AddOpenAIChatKitHosted(...)`](ChatKitAspNetCoreServiceCollectionExtensions.cs) for explicit frontend hosting modes
- Razor tag helpers for mounting the ChatKit frontend from MVC or Razor views
- packaged CSS and JavaScript assets under `_content/Incursa.OpenAI.ChatKit.AspNetCore/chatkit`
- a thin vanilla-JS bootstrap around the upstream `<openai-chatkit>` web component
- options for shared UI defaults across a site or application

## Install

In a .NET 10 ASP.NET Core project, install the [hosting package](https://www.nuget.org/packages/Incursa.OpenAI.ChatKit.AspNetCore). It brings in the matching core runtime as a dependency.

```bash
dotnet add package Incursa.OpenAI.ChatKit.AspNetCore
```

## What this package is for

- exposing a ChatKit-compatible endpoint from ASP.NET Core
- rendering the ChatKit frontend from Razor layouts, pages, or views
- shipping a repo-managed browser runtime without hand-written page bootstrapping

## What this package is not for

- replacing the core [`Incursa.OpenAI.ChatKit`](../Incursa.OpenAI.ChatKit/README.md) runtime
- generating ChatKit UI assets during normal `dotnet build`
- forcing a specific MVC or Razor Pages structure on your app

## Endpoint mapping

Replace `Program.cs` in an empty ASP.NET Core project with this local example. The server uses a single in-memory store and replies with a fixed greeting. In production, authenticate requests, isolate each user’s data and use durable storage.

```csharp
using Incursa.OpenAI.ChatKit;
using Incursa.OpenAI.ChatKit.AspNetCore;

WebApplicationBuilder builder = WebApplication.CreateBuilder(args);
builder.Services.AddSingleton<InMemoryChatKitStore<Dictionary<string, object?>>>();
builder.Services.AddSingleton<DemoChatKitServer>();

WebApplication app = builder.Build();
app.MapChatKit<DemoChatKitServer, Dictionary<string, object?>>(
    "/api/chatkit",
    _ => new Dictionary<string, object?>());

app.Run();

public sealed class DemoChatKitServer : ChatKitServer<Dictionary<string, object?>>
{
    public DemoChatKitServer(InMemoryChatKitStore<Dictionary<string, object?>> store)
        : base(store)
    {
    }

    public override async IAsyncEnumerable<ThreadStreamEvent> RespondAsync(
        ThreadMetadata thread,
        UserMessageItem? inputUserMessage,
        Dictionary<string, object?> context,
        [System.Runtime.CompilerServices.EnumeratorCancellation] CancellationToken cancellationToken = default)
    {
        yield return new ThreadItemDoneEvent
        {
            Item = new AssistantMessageItem
            {
                Id = $"msg_{Guid.NewGuid():N}",
                ThreadId = thread.Id,
                CreatedAt = ChatKitClock.Now(),
                Content = [new AssistantMessageContent { Text = "Hello from ChatKit." }],
            },
        };

        await Task.CompletedTask;
    }
}
```

Run `dotnet run --no-launch-profile --urls http://127.0.0.1:5080`. In another shell, list the threads. A fresh store returns a JSON page with an empty `data` array.

```bash
curl -H 'Content-Type: application/json' -d '{"type":"threads.list","params":{}}' http://127.0.0.1:5080/api/chatkit
```

## Razor UI wrapper

Register shared UI defaults for a custom ChatKit API endpoint:

```csharp
builder.Services.AddOpenAIChatKitApi("/api/chatkit", "contoso-domain-key", configure: options =>
{
    options.DefaultHeight = "760px";
    options.StartScreen.Greeting = "How can I help today?";
    options.Theme.ColorScheme = "dark";
    options.Theme.Typography.BaseSize = 16;
    options.Theme.Color.Accent.Primary = "#8B5CF6";
    options.Header.LeftAction = new ChatKitHeaderActionOptions
    {
        Icon = "sidebar-left",
        OnClickHandler = "window.chatkit.onHeaderAction",
    };
    options.Disclaimer.Text = "AI may make mistakes. Verify important details.";
    options.Disclaimer.HighContrast = true;
    options.EntityHandlers = "window.chatkitEntities";
    options.Entities.ShowComposerMenu = true;
});
```

Then use the tag helpers from a layout or view:

```cshtml
@addTagHelper *, Incursa.OpenAI.ChatKit.AspNetCore

<incursa-chatkit-assets />

<incursa-chatkit-api
    id="workspace-assistant"
    class="chatkit-page"
    api-url="/api/chatkit"
    domain-key="contoso-domain-key"
    theme-base-size="16"
    theme-color-accent-primary="#8B5CF6"
    header-left-action-icon="sidebar-left"
    header-left-action-handler="window.chatkit.onHeaderAction"
    disclaimer-text="AI may make mistakes. Verify important details."
    disclaimer-high-contrast="true">
</incursa-chatkit-api>
```

Use [`<incursa-chatkit-api>`](../../docs/30-contracts/chatkit-tag-helper.md) when your application maps a custom ChatKit endpoint with [`MapChatKit(...)`](ChatKitEndpointRouteBuilderExtensions.cs). This is the explicit wrapper for self-hosted or custom API integrations.

For example, if your app maps a protected ChatKit endpoint at `/api/chatkit`, keep that route on the server side:

```csharp
app.MapChatKit<MyChatKitServer, MyChatKitContext>(
    "/api/chatkit",
    MyChatKitContext.FromHttpContext)
    .RequireAuthorization();
```

Then point the Razor host at that API endpoint:

```cshtml
<incursa-chatkit-api
    api-url="/api/chatkit"
    domain-key="contoso-domain-key" />
```

Direct API mode requires a domain key. Configure it either in [`AddOpenAIChatKitApi(...)`](ChatKitAspNetCoreServiceCollectionExtensions.cs) or on the [`<incursa-chatkit-api>`](../../docs/30-contracts/chatkit-tag-helper.md) tag helper.

The wrapper also mirrors the richer upstream theme and header options:

- `theme-base-size`, `theme-font-family`, and `theme-font-family-mono`
- `theme-color-grayscale-*`, `theme-color-accent-*`, and `theme-color-surface-*`
- `header-left-action-*` and `header-right-action-*` for callback-backed header buttons

For start-screen prompts, the wrapper accepts either plain text or rich `UserMessageContent[]` values through the .NET options model.

## Browser host control and events

The rendered Razor host remains a `div`, but once the packaged runtime mounts it behaves like the wrapped `<openai-chatkit>` element for browser integration purposes. That means you can listen for the upstream `chatkit.*` events and call the mirrored control methods directly on the rendered host element:

```html
<script>
  const host = document.getElementById("workspace-assistant");

  host.addEventListener("chatkit.thread.change", (event) => {
    localStorage.setItem("chatkit.threadId", event.detail.threadId ?? "");
  });

  host.addEventListener("chatkit.deeplink", (event) => {
    console.log("deeplink", event.detail.name, event.detail.data);
  });

  void host.focusComposer();
</script>
```

Mirrored control methods:

- `setOptions(...)`
- `focusComposer()`
- `setThreadId(...)`
- `sendUserMessage(...)`
- `setComposerValue(...)`
- `fetchUpdates()`
- `sendCustomAction(...)`
- `showHistory()`
- `hideHistory()`

Mirrored events:

- `chatkit.ready`
- `chatkit.error`
- `chatkit.effect`
- `chatkit.deeplink`
- `chatkit.response.start`
- `chatkit.response.end`
- `chatkit.history.open`
- `chatkit.history.close`
- `chatkit.thread.change`
- `chatkit.thread.load.start`
- `chatkit.thread.load.end`
- `chatkit.tool.change`
- `chatkit.log`

## Client tool handlers

To expose ChatKit `onClientTool` through the Razor wrapper, register a browser-side object whose keys match your server-side `ClientToolCall.name` values, then point the tag helper at that object:

```html
<script>
  window.chatkitClientTools = {
    async get_selected_canvas_nodes({ name, params }) {
      const nodes = myCanvas.getSelectedNodes(params.project);
      return {
        nodes: nodes.map((node) => ({ id: node.id, kind: node.type }))
      };
    }
  };
</script>
```

```cshtml
<incursa-chatkit-assets />
<incursa-chatkit-api
    api-url="/api/chatkit"
    domain-key="contoso-domain-key"
    client-tool-handlers="window.chatkitClientTools">
</incursa-chatkit-api>
```

`client-tool-handlers` accepts a dotted browser lookup path such as `window.chatkitClientTools` or `app.chatkit.clientTools`. Each resolved handler receives the upstream ChatKit tool-call object `{ name, params }` and must return JSON-compatible data. If the lookup path or named tool handler is missing, the packaged runtime throws a clear browser error instead of silently ignoring the tool call.

## Composer configuration

The wrapper can also project ChatKit composer attachments, tool pickers, model pickers, dictation, and custom upload strategies from [`AddOpenAIChatKitApi(...)`](ChatKitAspNetCoreServiceCollectionExtensions.cs) or [`AddOpenAIChatKitHosted(...)`](ChatKitAspNetCoreServiceCollectionExtensions.cs):

```csharp
builder.Services.AddOpenAIChatKitApi("/api/chatkit", "contoso-domain-key", options =>
{
    options.Composer.Attachments.Enabled = true;
    options.Composer.Attachments.MaxCount = 10;
    options.Composer.Attachments.MaxSize = 100 * 1024 * 1024;
    options.Composer.Tools.Add(new ChatKitComposerTool
    {
        Id = "summarize",
        Label = "Summarize",
        Icon = "book-open",
    });
    options.Composer.Models.Add(new ChatKitComposerModel
    {
        Id = "gpt-4.1",
        Label = "Quality",
        Description = "Higher-quality responses",
        Default = true,
    });
    options.Composer.Dictation.Enabled = true;
    options.UploadStrategy.Type = "direct";
    options.UploadStrategy.UploadUrl = "/files";
});
```

```cshtml
<incursa-chatkit-api
    api-url="/api/chatkit"
    domain-key="contoso-domain-key"
    composer-attachments-enabled="true"
    composer-attachments-max-count="10"
    composer-dictation-enabled="true"
    upload-strategy-type="direct"
    upload-strategy-upload-url="/files">
</incursa-chatkit-api>
```

`composer.attachments` is omitted unless attachments are configured. When enabled, the runtime forwards the attachment limits and accepted file type map into `useChatKit(...)`. `composer.tools`, `composer.models`, and `composer.dictation` are serialized from the .NET options model without any browser-side patching.

## Composer commands

Set `commands-enabled="true"` on either host to enable the `/` menu with built-in actions. For custom commands, register a browser object before the host mounts and point `command-handlers` at it. Providing handlers enables the menu unless you explicitly disable it. You can also set `Commands.Enabled` and `CommandHandlers` on [`ChatKitAspNetCoreOptions`](ChatKitAspNetCoreOptions.cs).

```cshtml
<script>
  window.chatkitCommands = {
    async onSearch(query) {
      const commands = [{ id: "guide", label: "Guide", group: "Documents" }];
      return commands.filter(command => command.label.toLowerCase().includes(query.toLowerCase()));
    },
    async onSelect(command) {
      return { type: "entity", entity: { id: command.id, title: command.label } };
    }
  };
</script>
<incursa-chatkit-assets />
<incursa-chatkit-api
    api-url="/api/chatkit"
    domain-key="contoso-domain-key"
    commands-enabled="true"
    command-handlers="window.chatkitCommands">
</incursa-chatkit-api>
```

Both callbacks are optional. Each command requires `id` and `label` and can include `description`, `icon`, and `group`. Return an entity selection to insert a tag, return `{ type: "menu", commands: [...] }` to show another menu, or return nothing after performing an action.

## Entity handlers

To expose ChatKit `entities` through the Razor wrapper, register a browser-side object with the upstream callback names and point the tag helper at that registry:

```html
<script>
  window.chatkitEntities = {
    async onTagSearch(query) {
      return searchDocuments(query).map((document) => ({
        id: document.id,
        title: document.title,
        group: "Documents",
        icon: "document",
        interactive: true,
        data: {
          source: "document"
        }
      }));
    },
    onClick(entity) {
      openDocument(entity.id);
    },
    async onRequestPreview(entity) {
      return {
        preview: buildEntityPreview(entity)
      };
    }
  };
</script>
```

```cshtml
<incursa-chatkit-assets />
<incursa-chatkit-api
    api-url="/api/chatkit"
    domain-key="contoso-domain-key"
    entity-handlers="window.chatkitEntities"
    entity-show-composer-menu="true">
</incursa-chatkit-api>
```

`entity-handlers` accepts a dotted browser lookup path such as `window.chatkitEntities` or `app.chatkit.entityHandlers`. The runtime looks for optional `onTagSearch(query)`, `onClick(entity)`, and `onRequestPreview(entity)` functions on that object and validates the returned entity list and preview payload shape before passing them to ChatKit.

When the user submits tagged content, the core server receives [`UserMessageTagContent`](../Incursa.OpenAI.ChatKit/ChatKitPrimitives.cs) entries alongside regular text content. That lets you convert upstream `@` tags directly into your server-side domain model:

```csharp
using System.Text.Json.Nodes;
using Incursa.OpenAI.ChatKit;

IReadOnlyList<UserMessageTagContent> tags = input.Content
    .OfType<UserMessageTagContent>()
    .ToList();

foreach (UserMessageTagContent tag in tags)
{
    string? source = tag.Data.TryGetValue("source", out JsonNode? value)
        ? value?.GetValue<string>()
        : null;

    // Map the submitted entity tag into your own search, retrieval, or routing flow.
}
```

## Header title

The header title area can be disabled independently from the header itself:

```csharp
builder.Services.AddOpenAIChatKitHosted(options =>
{
    options.Header.Enabled = true;
    options.Header.TitleEnabled = false;
    options.Header.TitleText = "Assistant";
});
```

```cshtml
<incursa-chatkit-hosted
    session-endpoint="/api/chatkit/session"
    action-endpoint="/api/chatkit/action"
    header-title-enabled="false"
    header-title="Assistant">
</incursa-chatkit-hosted>
```

Use `header-title-enabled="false"` when you want the header shell to remain visible but the title slot to be hidden.

## OpenAI-hosted mode

If the frontend should use OpenAI-hosted ChatKit through local session and action endpoints, register hosted mode explicitly and use [`<incursa-chatkit-hosted>`](../../docs/30-contracts/chatkit-tag-helper.md):

```csharp
builder.Services.AddOpenAIChatKitHosted(options =>
{
    options.SessionEndpoint = "/api/chatkit/session";
    options.ActionEndpoint = "/api/chatkit/action";
});
```

```cshtml
<incursa-chatkit-assets />
<incursa-chatkit-hosted
    session-endpoint="/api/chatkit/session"
    action-endpoint="/api/chatkit/action">
</incursa-chatkit-hosted>
```

[`<incursa-chatkit-hosted>`](../../docs/30-contracts/chatkit-tag-helper.md) is the explicit wrapper for the hosted `getClientSecret` flow. Use it when your app issues the browser a ChatKit client secret instead of exposing a custom ChatKit API endpoint directly.

## Widget actions

To expose upstream `widgets.onAction` through the Razor wrapper, register a browser-side function and point the tag helper at that lookup path:

```html
<script>
  window.chatkitOnWidgetAction = async (action, widgetItem) => {
    if (action.type !== "save_profile") {
      return;
    }

    await saveProfile(action.payload, widgetItem.id);
  };
</script>
```

```cshtml
<incursa-chatkit-assets />
<incursa-chatkit-hosted
    session-endpoint="/api/chatkit/session"
    widget-action-handler="window.chatkitOnWidgetAction"
    forward-widget-actions="false">
</incursa-chatkit-hosted>
```

`widget-action-handler` accepts a dotted browser lookup path such as `window.chatkitOnWidgetAction` or `app.chatkit.widgets.onAction`. The runtime resolves that function each time a widget action fires and passes the upstream `(action, widgetItem)` arguments unchanged.

Supported patterns:

- Server-only: omit `widget-action-handler` and keep widget forwarding enabled so actions post to `action-endpoint`.
- Client-only: set `widget-action-handler` and disable forwarding with `forward-widget-actions="false"`.
- Client-then-server: set both `widget-action-handler` and `action-endpoint`. The runtime invokes the client callback first and forwards the same action to the endpoint only if the client callback succeeds.

In direct API mode ([`<incursa-chatkit-api>`](../../docs/30-contracts/chatkit-tag-helper.md)), `widget-action-handler` still works for client-handled widget actions. Local `action-endpoint` forwarding remains unavailable in that mode.

## Updating packaged UI assets

### Source vs generated files

The JavaScript pieces in this package fall into two buckets:

- Handwritten source:
  - [`ClientApp/chatkit-runtime/src/entry.js`](ClientApp/chatkit-runtime/src/entry.js)
  - [`ClientApp/chatkit-runtime/src/runtimeHost.js`](ClientApp/chatkit-runtime/src/runtimeHost.js)
  - [`ClientApp/chatkit-runtime/src/clientToolHandlers.js`](ClientApp/chatkit-runtime/src/clientToolHandlers.js)
  - [`ClientApp/chatkit-runtime/src/commandHandlers.js`](ClientApp/chatkit-runtime/src/commandHandlers.js)
  - [`ClientApp/chatkit-runtime/src/entityHandlers.js`](ClientApp/chatkit-runtime/src/entityHandlers.js)
  - [`ClientApp/chatkit-runtime/src/handlerRegistry.js`](ClientApp/chatkit-runtime/src/handlerRegistry.js)
  - [`ClientApp/chatkit-runtime/src/widgetActionHandlers.js`](ClientApp/chatkit-runtime/src/widgetActionHandlers.js)
  - [`ClientApp/chatkit-runtime/src/runtime.css`](ClientApp/chatkit-runtime/src/runtime.css)
- Generated bundle:
  - [`wwwroot/chatkit/chatkit.js`](wwwroot/chatkit/chatkit.js)
  - [`wwwroot/chatkit/chatkit.css`](wwwroot/chatkit/chatkit.css)

The browser startup flow is:

1. `<incursa-chatkit-assets />` renders the upstream CDN script and the local module bundle.
2. The CDN script defines the upstream `<openai-chatkit>` custom element.
3. The local bundle finds each `data-incursa-chatkit-host` element rendered by the Razor tag helper.
4. The local bundle parses `data-incursa-chatkit-config`, creates `<openai-chatkit>`, and calls `setOptions(...)`.
5. The local bundle mirrors the wrapped element's supported control methods and `chatkit.*` events on the outer Razor host.
6. Optional browser callback registries such as `client-tool-handlers`, `command-handlers`, `entity-handlers`, and `widget-action-handler` are resolved from dotted lookup paths like `window.chatkit.clientTools`.

Use Node.js 20 and npm from the repository root to verify the runtime.
`npm ci` restores the exact dependencies in [`package-lock.json`](ClientApp/chatkit-runtime/package-lock.json).

```bash
cd src/Incursa.OpenAI.ChatKit.AspNetCore/ClientApp/chatkit-runtime
npm ci
npm test
npm run build
```

Edit the [runtime source](ClientApp/chatkit-runtime/src/entry.js) and regenerate the JavaScript and CSS with the build command above. Commit the generated files listed above with the source changes. CI compares a clean build with the checked-in bundle.

Reserve `npm install` for intentional dependency updates. Review and commit the changes to [`package.json`](ClientApp/chatkit-runtime/package.json) and the lockfile alongside any regenerated assets after repeating the verification steps.

## Related package

- [`Incursa.OpenAI.ChatKit`](../Incursa.OpenAI.ChatKit/README.md): core ChatKit models, routing, stores, and server runtime
