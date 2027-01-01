# Release queue advisory

Check **Release queue advisory** before merging to main. Open the check details for the observed main revision and the reason for the recommendation.

| Result | Recommended action |
| --- | --- |
| CLEAR | The expected packages, tag and public release agree and no package inputs changed since the tag. Continue normal review. |
| HOLD | Wait for CI, publication or release reconciliation. Keep working on the branch. |
| REVIEW | Inspect the release planner and contact a maintainer about missing, failed, stale or conflicting evidence. Avoid duplicate requests. |

The [workflow](../.github/workflows/release-advisory.yml) refreshes open pull requests when main changes, contributor CI runs, a qualification runs or the existing release workflow reconciles publication. A maintainer can also dispatch a refresh from protected main. A neutral result keeps the recommendation advisory. This check never approves, signs, publishes or merges.

The [reader](../scripts/release_advisory.py) uses public package versions, producer requests, Git tags and published release records. It relies on the existing release workflow to verify signatures before tagging. Private review decisions are not visible. A rejection can look like a pending request until a maintainer checks it. Results describe the observed main commit and may change while a merge is waiting.

Only a protected main job can update the advisory. It reads the trusted checkout and writes check results on pull request commits. It never executes a contributor's code or consumes a triggering run's artifacts. Pull request [tests](../scripts/test_release_advisory.py) run separately with read-only access.

Run `python3 -I -B scripts/test_release_advisory.py` for offline tests. Run `python3 -I -B scripts/release_advisory.py preview` in a full checkout at current main with up-to-date tags for a read-only check. Preview needs GitHub and NuGet.org access.
