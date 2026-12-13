<picture>
  <source media="(prefers-color-scheme: dark)" srcset="./assets/incursa-white.svg">
  <source media="(prefers-color-scheme: light)" srcset="./assets/incursa-primary.svg">
  <img src="./assets/incursa-primary.svg" alt="Incursa" width="280">
</picture>

# Incursa.OpenAI.ChatKit

[![CI](https://github.com/incursa/chatkit-dotnet/actions/workflows/ci.yml/badge.svg)](https://github.com/incursa/chatkit-dotnet/actions/workflows/ci.yml)
[![Quality](https://github.com/incursa/chatkit-dotnet/actions/workflows/library-fast-quality.yml/badge.svg)](https://github.com/incursa/chatkit-dotnet/actions/workflows/library-fast-quality.yml)
[![Docs](https://github.com/incursa/chatkit-dotnet/actions/workflows/testdocs.yml/badge.svg)](https://github.com/incursa/chatkit-dotnet/actions/workflows/testdocs.yml)
[![NuGet Core](https://img.shields.io/nuget/v/Incursa.OpenAI.ChatKit.svg)](https://www.nuget.org/packages/Incursa.OpenAI.ChatKit/)
[![NuGet ASP.NET Core](https://img.shields.io/nuget/v/Incursa.OpenAI.ChatKit.AspNetCore.svg)](https://www.nuget.org/packages/Incursa.OpenAI.ChatKit.AspNetCore/)
[![License](https://img.shields.io/github/license/incursa/chatkit-dotnet)](LICENSE)

[`Incursa.OpenAI.ChatKit`](src/Incursa.OpenAI.ChatKit/README.md) is a `.NET 10` translation of the included ChatKit protocol and hosting surface from `openai/chatkit-js`, with an ASP.NET Core extension package for endpoint hosting and Razor-based UI wrapping.

Upstream source of truth: [openai/chatkit-js](https://github.com/openai/chatkit-js).

## Packages

- [`Incursa.OpenAI.ChatKit`](src/Incursa.OpenAI.ChatKit/README.md): core ChatKit models, request routing, store abstractions, widget diff helpers, and agent integration helpers.
- [`Incursa.OpenAI.ChatKit.AspNetCore`](src/Incursa.OpenAI.ChatKit.AspNetCore/README.md): ASP.NET Core endpoint mapping, Razor tag helpers, and packaged browser assets for ChatKit hosts.

## Scope

- Includes exact wire-shape ChatKit request and event handling for the currently translated surface.
- Includes a runnable ASP.NET Core quickstart sample, a Razor UI wrapper package, and repo-managed quality tooling.
- Reuses `Incursa.OpenAI.Agents` where ChatKit needs agent-side interop instead of duplicating that runtime here.
- Includes dedicated mutation configs, SharpFuzz harnesses, and BenchmarkDotNet suites for selected core boundaries and hot paths.
- Excludes unrelated agent orchestration features that belong in the agents repo rather than ChatKit.

## Quickstart

Restore and build the repo:

```bash
dotnet restore
dotnet build Incursa.OpenAI.ChatKit.slnx -c Release
dotnet test Incursa.OpenAI.ChatKit.slnx -c Release
```

Run the sample server:

```bash
dotnet run --project samples/Incursa.OpenAI.ChatKit.QuickstartSample/Incursa.OpenAI.ChatKit.QuickstartSample.csproj
```

The sample maps `/chatkit` and returns a simple assistant message through the ChatKit server pipeline.

To validate ChatKit against a local checkout of `openai-agents-dotnet` instead of the configured NuGet source, set:

```powershell
$Env:USE_LOCAL_INCURSA_AGENTS_PROJECT = "true"
$Env:LOCAL_INCURSA_AGENTS_REPO_ROOT = "<path-to-openai-agents-dotnet>"
```

## Repository layout

- [`src/Incursa.OpenAI.ChatKit`](src/Incursa.OpenAI.ChatKit/README.md)
- [`src/Incursa.OpenAI.ChatKit.AspNetCore`](src/Incursa.OpenAI.ChatKit.AspNetCore/README.md)
- [`tests/Incursa.OpenAI.ChatKit.Tests`](tests/Incursa.OpenAI.ChatKit.Tests)
- [`tests/Incursa.OpenAI.ChatKit.AspNetCore.Tests`](tests/Incursa.OpenAI.ChatKit.AspNetCore.Tests)
- [`tests`](tests/README.md)
- [`benchmarks`](benchmarks/README.md)
- [`fuzz`](fuzz/README.md)
- [`samples/Incursa.OpenAI.ChatKit.QuickstartSample`](samples/Incursa.OpenAI.ChatKit.QuickstartSample)
- [`tools/upstream-sync`](tools/upstream-sync/README.md)

## Tooling and quality

The repo carries forward the same hardened development model used in the agents translation:

- `.editorconfig`, `.gitattributes`, `.githooks`, and `.pre-commit-config.yaml`
- local dotnet tools for Stryker, SharpFuzz, Workbench, and Incursa Test Docs
- smoke, blocking, observational, advisory, coverage, and mutation scripts under [`scripts/quality`](scripts/quality/README.md)
- Workbench quality contracts under [`docs/30-contracts`](docs/30-contracts/README.md)
- traceability specs under [`specs/libraries`](specs/libraries)
- dedicated benchmark and fuzz entrypoints under [`benchmarks`](benchmarks/README.md) and [`fuzz`](fuzz/README.md)

Useful commands:

```bash
dotnet tool restore
pwsh -File scripts/quality/run-smoke-tests.ps1
pwsh -File scripts/quality/run-blocking-tests.ps1
pwsh -File scripts/quality/run-quality-evidence.ps1
pwsh -File scripts/quality/validate-library-traceability.ps1
```

## Upstream sync automation

[`tools/upstream-sync/Invoke-UpstreamSync.ps1`](tools/upstream-sync/Invoke-UpstreamSync.ps1) watches a local clone of `chatkit-js`, builds a Codex translation prompt from the upstream commit range, validates the result locally, and prepares a sync branch/PR flow.

[`tools/upstream-sync/Invoke-UpstreamChatKitRuntimeSync.ps1`](tools/upstream-sync/Invoke-UpstreamChatKitRuntimeSync.ps1) watches the packaged ChatKit wrapper dependency surface, checks for a newer `@openai/chatkit` release, and regenerates the wrapper assets under [`src/Incursa.OpenAI.ChatKit.AspNetCore/ClientApp/chatkit-runtime`](src/Incursa.OpenAI.ChatKit.AspNetCore/ClientApp/chatkit-runtime) and [`src/Incursa.OpenAI.ChatKit.AspNetCore/wwwroot/chatkit`](src/Incursa.OpenAI.ChatKit.AspNetCore/wwwroot/chatkit).

GitHub Actions runs a daily JS upstream check from [`.github/workflows/chatkit-js-upstream-check.yml`](.github/workflows/chatkit-js-upstream-check.yml) and the runtime sync daily from [`.github/workflows/chatkit-runtime-upstream-sync.yml`](.github/workflows/chatkit-runtime-upstream-sync.yml). The JS check creates a GitHub issue when it detects new upstream commits so the translation can be run manually afterward.

For local upstream checks, pass `-UpstreamPath` or set `CHATKIT_JS_PATH` to the root of a local ChatKit JS clone. See the [watcher instructions](tools/upstream-sync/README.md#running).

## Documentation

- [Quickstart](docs/quickstart.md)
- [ASP.NET Core hosting](docs/extensions.md)
- [Parity manifest](docs/parity/manifest.md)
- [Maintenance checklist](docs/parity/maintenance-checklist.md)
- [Quality contracts](docs/30-contracts/README.md)
- [Testing docs](docs/testing/README.md)
