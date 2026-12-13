---
workbench:
  type: doc
  workItems: []
  codeRefs: []
  pathHistory: []
  path: /docs/testing-operating-model.md
---

# Testing Operating Model

The [quality scripts](../scripts/quality/README.md) implement four test lanes.

- `smoke`: fast curated checks tagged with `Category=Smoke`
- `blocking`: required non-Docker validation over the maintained solution
- `observational`: visible `Category=KnownIssue` regressions that do not block the lane
- `advisory`: blocking tests plus package coverage, then Workbench normalization

Docker-backed integration testing is unavailable. Run the four lanes from the repository root in the order above.

```powershell
pwsh -File scripts/quality/run-smoke-tests.ps1
pwsh -File scripts/quality/run-blocking-tests.ps1
pwsh -File scripts/quality/run-observational-tests.ps1
pwsh -File scripts/quality/run-quality-evidence.ps1
```

The [CI workflow](../.github/workflows/ci.yml) also runs the [browser runtime tests and build](../src/Incursa.OpenAI.ChatKit.AspNetCore/README.md#updating-packaged-ui-assets) and checks the packaged assets.

## Traceability

- [Library specifications](../specs/libraries)
- [`specs/libraries/library-conformance-matrix.md`](../specs/libraries/library-conformance-matrix.md)
- [`scripts/quality/validate-library-traceability.ps1`](../scripts/quality/validate-library-traceability.ps1)
- `src/*/PublicAPI.Shipped.txt`

A public API row in the conformance matrix requires both analyzer baseline files and automated tests for the corresponding `LIB-*` scenario.
