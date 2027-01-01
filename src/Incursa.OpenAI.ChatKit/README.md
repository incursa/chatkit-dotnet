# Incursa.OpenAI.ChatKit

This package is the core .NET runtime for ChatKit.

It contains the protocol models, request routing, thread and item primitives, streaming event types, store abstractions, and server base classes used to implement a ChatKit-compatible backend in .NET.

## Install

From a .NET 10 console project, install the [core package](https://www.nuget.org/packages/Incursa.OpenAI.ChatKit).

```bash
dotnet add package Incursa.OpenAI.ChatKit
```

## Choose this package when

- you need the ChatKit protocol and server runtime in a non-ASP.NET Core host
- you want to own the HTTP layer yourself
- you are building stores, server logic, or tests against the ChatKit model
- you plan to pair it with [`Incursa.OpenAI.ChatKit.AspNetCore`](../Incursa.OpenAI.ChatKit.AspNetCore/README.md) for HTTP endpoints or Razor UI hosting

If you want ASP.NET Core endpoint mapping or Razor tag helpers, install [`Incursa.OpenAI.ChatKit.AspNetCore`](../Incursa.OpenAI.ChatKit.AspNetCore/README.md) as well.

## What this package includes

- ChatKit request, response, event, item, widget, and primitive models
- [`ChatKitServer<TContext>`](ChatKitServer.cs) for request routing and response generation
- [`ChatKitProcessResult`](ChatKitProcessResult.cs), [`StreamingResult`](ChatKitProcessResult.cs), and [`NonStreamingResult`](ChatKitProcessResult.cs)
- store abstractions and the in-memory implementation
- helper types for widgets and agent integration
- [`WidgetDefinition`](WidgetDefinitions.cs) loaders and `Build(...)` support for exported `.widget` files, their encoded widget payloads, schema validation, and Jinja-backed rendering into [`WidgetRoot`](Widgets.cs)

## Minimal example

Replace `Program.cs` with this example and run `dotnet run`. It lists threads in an empty in-memory store and prints a JSON page with an empty `data` array. No API key is needed.

```csharp
using Incursa.OpenAI.ChatKit;

InMemoryChatKitStore<Dictionary<string, object?>> store = new();
DemoChatKitServer server = new(store);

byte[] requestBytes = ChatKitJson.SerializeToUtf8Bytes<ChatKitRequest>(new ThreadsListRequest());
var result = (NonStreamingResult)await server.ProcessAsync(requestBytes, new Dictionary<string, object?>());
Console.WriteLine(System.Text.Encoding.UTF8.GetString(result.Json));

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

## Interrupted responses and retries

When a user stops a streaming response, cancel the request token and dispose the [stream](ChatKitProcessResult.cs). The [server](ChatKitServer.cs) saves pending assistant messages with nonblank text, including streamed text updates, and appends a hidden cancellation marker for the next turn. Cleanup gets its own ten-second cancellation token so a disconnected request can still finish writing to the store.

To regenerate a response, send [`threads.retry_after_item`](ChatKitRequests.cs) with the ID of the user message to replay. The server deletes later items only after finding that message. A missing ID raises [`NotFoundException`](Store.cs) during enumeration. An item of another type raises `InvalidOperationException`. Both failures preserve the history.

## Structured input

To ask one or more questions, emit a [`ThreadItemDoneEvent`](ChatKitEvents.cs) containing a pending [`StructuredInputItem`](ChatKitItems.cs). Give each freeform or multiple-choice question a stable ID. The client sends [`threads.add_structured_input`](ChatKitRequests.cs) with the thread ID, item ID and answers keyed by question ID.

The server saves the replacement item and streams `thread.item.replaced` before calling [`RespondAsync`](ChatKitServer.cs) with a null user message. Read the updated item from the store to continue. [`SimpleToAgentInput`](Agents.cs) converts the questions and answers into one user message.

## Pairing with ASP.NET Core

For ASP.NET Core hosts:

1. Install [`Incursa.OpenAI.ChatKit.AspNetCore`](../Incursa.OpenAI.ChatKit.AspNetCore/README.md)
2. Register your [`ChatKitServer<TContext>`](ChatKitServer.cs)
3. Map [`MapChatKit<TServer, TContext>(...)`](../Incursa.OpenAI.ChatKit.AspNetCore/ChatKitEndpointRouteBuilderExtensions.cs)

## Compatibility and scope

- Targets `.NET 10`
- Translates the maintained server-side surface from `openai/chatkit-python`
- Keeps the core runtime separate from ASP.NET Core-specific hosting concerns

## Related package

- [`Incursa.OpenAI.ChatKit.AspNetCore`](../Incursa.OpenAI.ChatKit.AspNetCore/README.md): ASP.NET Core endpoint mapping, Razor tag helpers, and packaged browser assets
