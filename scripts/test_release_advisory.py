"""Offline merge advisory and check-run fixtures."""
import ast
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import release_advisory as advisory

HEAD, OLD = "a" * 40, "b" * 40
NOW = datetime.now(timezone.utc)


def accepts(expression, fields):
    """Evaluate only conjunctions, disjunctions and equality in the actual job guard."""
    def substitute(match):
        value = fields.get(match[2])
        return repr(json.dumps(value) if match[1] else value)

    def read(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BoolOp):
            return (all if isinstance(node.op, ast.And) else any)(read(n) for n in node.values)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
            return read(node.left) == read(node.comparators[0])
        raise ValueError("Unexpected condition syntax")

    expression = re.sub(r"(toJSON\()?(github\.[\w.-]+)(?(1)\))", substitute, expression)
    return read(ast.parse(expression.replace("&&", " and ").replace("||", " or "), mode="eval").body)


class Advisory(unittest.TestCase):
    def test_refresh_guard_before_checkout(self):
        root = Path(__file__).resolve().parents[1] / ".github"
        profile = json.loads((root / "signing/producer-profile.json").read_text(encoding="utf-8-sig"))
        repo, rid = profile["repository"], profile["repository_id"]
        path = "workflows/release-advisory.yml"
        job = (root / path).read_text(encoding="utf-8").split("\n  refresh:\n    if: >-\n", 1)[1]
        expression = " ".join(job.split("\n    runs-on:", 1)[0].split())
        run = "github.event.workflow_run."
        main = {
            "github.repository": repo, "github.repository_id": str(rid), "github.repository_owner_id": "248544364",
            "github.event.repository.fork": False, "github.event.repository.private": False,
            "github.ref": "refs/heads/main", "github.ref_protected": True, "github.run_attempt": "1",
            "github.sha": HEAD, "github.workflow_sha": HEAD, "github.event_name": "workflow_run",
            "github.workflow_ref": f"{repo}/.github/{path}@refs/heads/main",
            run + "head_branch": "main", run + "head_repository.id": rid, run + "event": "push",
        }
        contributor = {run + "event": "pull_request", run + "head_branch": "topic", run + "head_repository.id": 8}
        for trigger in ({}, contributor, {"github.event_name": "push"}, {"github.event_name": "workflow_dispatch"}):
            fields = main | trigger
            self.assertTrue(accepts(expression, fields), trigger)
            for key, value in {
                "github.event_name": "pull_request", "github.event.repository.fork": True,
                "github.repository_id": "8", "github.repository_owner_id": "9", "github.event.repository.private": True,
                "github.ref": "refs/pull/7/merge", "github.ref_protected": False,
                "github.workflow_sha": OLD, "github.workflow_ref": "another", "github.run_attempt": "2",
            }.items():
                with self.subTest(trigger=trigger, field=key):
                    self.assertFalse(accepts(expression, fields | {key: value}))
        self.assertFalse(accepts(expression, main | {run + "head_repository.id": 8}))
        self.assertFalse(accepts(expression, main | {run + "head_branch": "topic"}))

    def decide(self, requests=(), *, released=True, versions=("1.0.0", "1.0.0"), changed=False):
        return advisory.decide(requests, "1.0.0", versions, released, changed, {HEAD}, NOW)[0]

    def request(self, **changes):
        run = dict(head_sha=HEAD, display_title="Publish 1.0.1", status="completed",
                   conclusion="success", run_attempt=1, created_at=NOW.isoformat())
        return dict(run, **changes)

    def test_documentation_only_and_completed_release(self):
        self.assertEqual(self.decide(), "CLEAR")
        self.assertEqual(self.decide([self.request(display_title="Publish 1.0.0")]), "CLEAR")

    def test_new_inputs_or_qualification(self):
        self.assertEqual(self.decide(changed=True), "HOLD")
        self.assertEqual(self.decide([self.request(status="in_progress")]), "HOLD")
        self.assertEqual(self.decide([self.request()]), "HOLD")

    def test_incomplete_publication(self):
        self.assertEqual(self.decide(released=False), "HOLD")
        self.assertEqual(self.decide(versions=("1.0.1", "1.0.1")), "HOLD")
        self.assertEqual(self.decide(versions=("1.0.0", "1.0.1")), "REVIEW")

    def test_earlier_commits_and_sign_only_do_not_block(self):
        self.assertEqual(self.decide([self.request(head_sha=OLD, display_title="Publish 3.0.0"),
                                      self.request(display_title="Sign 1.0.1")]), "CLEAR")

    def test_failed_expired_duplicate_and_retried_requests(self):
        for req in (self.request(conclusion="failure"), self.request(conclusion="cancelled"),
                    self.request(run_attempt=2), self.request(created_at=(NOW-timedelta(days=2)).isoformat())):
            self.assertEqual(self.decide([req]), "REVIEW")
        self.assertEqual(self.decide([self.request(), self.request()]), "REVIEW")

    def test_foreign_or_incomplete_history(self):
        bad = {"repository": {"id": 5}, "head_repository": {"id": 12}}
        def get(path):
            return [] if path.startswith("releases") else dict(total_count=1, workflow_runs=[bad])
        profile = {"packages": [{"id": "Example"}], "repository_id": 5}
        with patch.object(advisory, "latest", return_value="1.0.0"), patch.object(
            advisory, "git", side_effect=["v1.0.0", HEAD, "tag", "Verified NuGet release v1.0.0", HEAD, ""]
        ), self.assertRaises(ValueError):
            advisory.inspect(get, profile, HEAD)

    def test_unique_targets(self):
        self.assertEqual(advisory.heads(lambda _: [{"head": {"sha": HEAD}}]*2), [HEAD])

    def test_transition_is_neutral_then_success_and_unchanged_is_silent(self):
        writes = []
        checks = [dict(id=19, name=advisory.NAME, external_id=advisory.KEY+":"+HEAD, head_sha=HEAD,
                       app={"slug": "another-app"})]

        def call(path, method="GET", payload=None):
            if method == "GET":
                return {"check_runs": checks}
            writes.append((method, path, payload["conclusion"]))
            if method == "POST":
                checks.append(dict(payload, id=31, app={"slug": "github-actions"}))
            else:
                checks[-1].update(payload)

        for state in ("HOLD", "HOLD", "REVIEW", "CLEAR", "CLEAR"):
            advisory.report(call, HEAD, state, "Check release", OLD)
        self.assertEqual(writes, [("POST", "check-runs", "neutral"), ("PATCH", "check-runs/31", "neutral"),
                                  ("PATCH", "check-runs/31", "success")])

    def test_contributor_events_cannot_write(self):
        profile = advisory.json.loads(Path(".github/signing/producer-profile.json").read_text(encoding="utf-8-sig"))
        repo = profile["repository"]
        env = dict(GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_ID=str(profile["repository_id"]),
                   GITHUB_REPOSITORY_OWNER_ID="248544364", GITHUB_SHA=HEAD, GITHUB_REF="refs/heads/main",
                   GITHUB_REF_PROTECTED="true", GITHUB_EVENT_NAME="pull_request", GITHUB_RUN_ATTEMPT="1",
                   GITHUB_WORKFLOW_REF=repo + "/.github/workflows/release-advisory.yml@refs/heads/main")
        with patch.dict(advisory.os.environ, env), patch.object(advisory, "git", return_value=HEAD), \
                patch.object(advisory, "api") as api, self.assertRaises(ValueError):
            advisory.run(False)
        api.assert_not_called()

    def test_workflow_privilege_boundary(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/release-advisory.yml"
        tests, refresh = path.read_text(encoding="utf-8").split("\n  refresh:\n")
        self.assertNotIn(": write", tests)
        self.assertEqual(refresh.count(": write"), 1)
        self.assertIn("checks: write", refresh)
        self.assertIn("ref: $"+"{{ github.sha }}", refresh)
        self.assertNotIn("secrets.", refresh)
        self.assertNotIn("download-artifact", refresh)
        self.assertIn("github.ref_protected", refresh)
        self.assertIn("Release signed packages", tests)


if __name__ == "__main__":
    unittest.main()
