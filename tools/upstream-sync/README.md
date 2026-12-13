# Upstream Sync Watcher

This folder hosts a PowerShell watcher that polls the local `chatkit-js` clone, generates Codex-driven translations of new upstream commits, validates them locally, and pushes or creates PRs for the translated changes.

The same folder also hosts a separate npm sync script for the packaged ChatKit runtime assets. The JS contract review flow and the npm dependency flow are intentionally split so each upstream source can be updated independently.

## Requirements

- PowerShell 7
- `git`, `gh`, `codex`, and `dotnet` must be on `PATH`
- A clean [`Incursa.OpenAI.ChatKit`](../../src/Incursa.OpenAI.ChatKit/README.md) working tree (unless overridden with `-AllowDirty`)
- For JS contract checks and translation, a local clone of [ChatKit JS](https://github.com/openai/chatkit-js). The npm runtime update runs independently.

## State files

- [`state.json`](state.json) (tracked): stores the upstream metadata together with the last reviewed SHA and the last translated SHA recorded by the automation.
- The watcher creates `state.local.json` for the last attempted SHA, run timestamp and bootstrap SHAs. Keep this file [ignored](../../.gitignore).

If there is no previous review or translation, the first translation run records the upstream SHA locally and exits. Later runs compare against that starting point.

## Running

Run the examples from the repository root. For a sibling checkout, set the path once per PowerShell session.

```powershell
$env:CHATKIT_JS_PATH = (Resolve-Path ../chatkit-js).Path
```

An explicit `-UpstreamPath` overrides the environment variable in check-only and translation modes. Relative paths resolve from the calling directory. A missing path or invalid Git checkout stops the watcher before it initializes state or starts translation.

- One-shot mode:
  ```
  pwsh tools/upstream-sync/Invoke-UpstreamSync.ps1 -Once
  ```

- Loop mode (runs every 5 minutes by default):
  ```
  pwsh tools/upstream-sync/Invoke-UpstreamSync.ps1 -Loop -IntervalMinutes 5
  ```

- Force translation from a specific SHA:
  ```
  pwsh tools/upstream-sync/Invoke-UpstreamSync.ps1 -Once -ForceFromSha <sha>
  ```

- Check whether the JS upstream has moved without translating it:
  ```
  pwsh tools/upstream-sync/Invoke-UpstreamSync.ps1 -CheckOnly -UpstreamPath ../chatkit-js
  ```

  In GitHub Actions, the daily JS check uses this mode to open a standardized issue when new upstream commits are detected. If Copilot coding agent is enabled for the repository, the workflow also attempts to assign the issue to Copilot so the translation work can start automatically.

- Update the packaged ChatKit runtime from the latest `@openai/chatkit` release:
  ```
  pwsh tools/upstream-sync/Invoke-UpstreamChatKitRuntimeSync.ps1
  ```

- Skip steps when desired:
  - `-SkipBuild`, `-SkipTests` disable the respective `dotnet` commands.
  - `-SkipPush` avoids pushing the sync branch (also prevents PR creation).
  - `-SkipPr` stops PR creation after a push.
  - `-AllowDirty` lets the watcher run even if the repo already has uncommitted changes (use with care).

## Codex invocation

The watcher builds a prompt that includes:

- the upstream commit range and summaries
- the unified diff (truncated if very large)
- the list of changed files
- the guidance from [`AGENTS.md`](../../AGENTS.md) and the helper notes in [`CODEX_TRANSLATION_NOTES.md`](CODEX_TRANSLATION_NOTES.md)

Codex is run via `codex exec --dangerously-bypass-approvals-and-sandbox` from the repository root with the upstream clone added via `--add-dir`.

## Post-sync state

Successful syncs commit the translated files plus the updated [`state.json`](state.json), push a `sync/chatkit-upstream-<shortsha>` branch, and call `gh pr create` with a title/body that references the upstream range and commits. Failed runs leave the branch and working tree intact for inspection; [`state.json`](state.json) is only updated when both translation and validation succeed.

The npm runtime sync updates [`src/Incursa.OpenAI.ChatKit.AspNetCore/ClientApp/chatkit-runtime/package.json`](../../src/Incursa.OpenAI.ChatKit.AspNetCore/ClientApp/chatkit-runtime/package.json), `package-lock.json`, and the generated `wwwroot/chatkit` bundle when a newer `@openai/chatkit` release is available.
