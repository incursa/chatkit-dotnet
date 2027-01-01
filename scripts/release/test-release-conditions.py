"""Exercise the checked-in Actions conditions offline, without running any workflow steps."""
import ast
import json
from pathlib import Path
import re
import unittest

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
REPO = "incursa/chatkit-dotnet"
HEAD = "a" * 40
RUN = "github.event.workflow_run."
PROFILE = "a618a358e7d72ff37b74b2aa02da36b6053d4c25d09eafdee7205c27f69fa682"


def condition(file, job):
    text = (WORKFLOWS / file).read_text(encoding="utf-8")
    start = "        id: comparison\n" if job == "comparison" else f"  {job}:\n"
    section = text.split(start, 1)[1]
    indent = " " * (len(start) - len(start.lstrip()) + (0 if job == "comparison" else 2))
    block = section.split(f"{indent}if: >-\n", 1)[1]
    return " ".join(re.match(rf"(?:^{indent}  .+\n)+", block, re.M).group().split())


# Only the simple logical operators used in these conditions are accepted.
# Never execute the contents of a workflow as code.
def matches(expression, fields):
    def substitute(match):
        value = fields.get(match[2])
        return repr(json.dumps(value) if match[1] else ("" if value is None else value))

    def read(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.BoolOp):
            return (all if isinstance(node.op, ast.And) else any)(read(n) for n in node.values)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not read(node.operand)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
            return (read(node.left) == read(node.comparators[0])) == isinstance(node.ops[0], ast.Eq)
        raise ValueError("Unexpected condition syntax")

    expression = re.sub(r"(toJSON\()?((?:github|needs|inputs|vars)\.[\w.-]+)(?(1)\))", substitute, expression)
    expression = expression.replace("&&", " and ").replace("||", " or ").replace("!(", " not (")
    return read(ast.parse(expression, mode="eval").body)


def context(event):
    fields = {
        "github.repository": REPO, "github.repository_id": "1185429770", "github.repository_owner": "incursa",
        "github.ref": "refs/heads/main", "github.ref_protected": True, "github.run_attempt": "1",
        "github.sha": HEAD, "github.workflow_sha": HEAD, "github.event_name": event,
        "inputs.expected_commit": HEAD, "inputs.version": "1.2.3", "inputs.sign_only": False,
        "inputs.request_signed_promotion": True, "vars.SIGNED_RELEASES_ONLY": "true",
        "needs.publish.result": "success", "needs.publish.outputs.qualified_id": "7",
        "needs.publish.outputs.qualified_digest": "b" * 64, "needs.construct-nuget.result": "success",
        "needs.construct-nuget.outputs.mode": "request-signed-promotion",
        "needs.construct-nuget.outputs.destination": "public",
        "needs.construct-nuget.outputs.version": "1.2.3", "needs.construct-nuget.outputs.profile": PROFILE,
        "needs.release.result": "success", "needs.release.outputs.action": "tag",
        "needs.release.outputs.version": "1.2.3", "needs.release.outputs.commit": "c" * 40,
    }
    repository = dict(id=1185429770, full_name=REPO, fork=False, private=False, visibility="public")
    fields.update({"github.event.repository." + key: value for key, value in repository.items()})
    if event == "workflow_run":
        fields["github.event.action"] = "completed"
        run = dict(name="CI", path=".github/workflows/ci.yml", event="push", conclusion="success",
                   run_attempt=1, head_branch="main", head_sha=HEAD)
        fields.update({RUN + key: value for key, value in run.items()})
        fields.update({RUN + "head_repository." + key: value for key, value in repository.items()})
    return fields


AUTO = {name: condition("automatic-release.yml", name) for name in ("release", "tag")}
PRODUCER = {name: condition("publish-nuget-packages.yml", name)
            for name in ("publish", "construct-nuget", "request-signed-promotion")}
CI = condition("ci.yml", "comparison")


class ReleaseConditions(unittest.TestCase):
    def test_forks_and_noncanonical_contexts_are_excluded(self):
        for name, expression in (AUTO | PRODUCER | {"comparison": CI}).items():
            fields = context("push" if name == "comparison" else "workflow_dispatch")
            self.assertTrue(matches(expression, fields), name)
            changes = {
                "github.repository": "other/chatkit-dotnet", "github.repository_id": "42",
                "github.repository_owner": "other", "github.event.repository.id": "1185429770",
                "github.event.repository.full_name": "incursa/other", "github.event.repository.fork": True,
                "github.event.repository.private": True, "github.event.repository.visibility": "internal",
                "github.ref": "refs/tags/v1.2.3", "github.ref_protected": False, "github.workflow_sha": "d" * 40,
                "github.event_name": "pull_request",
            }
            if name != "comparison":
                changes["github.run_attempt"] = "2"
            for key, value in changes.items():
                for invalid in (value, None, "false"):
                    with self.subTest(job=name, key=key, invalid=invalid):
                        self.assertFalse(matches(expression, fields | {key: invalid}))

    def test_only_current_successful_ci_push_or_explicit_reconciliation(self):
        for job, expression in AUTO.items():
            for event in ("workflow_run", "workflow_dispatch", "schedule"):
                self.assertTrue(matches(expression, context(event)), (job, event))
            for change in ({"event": "pull_request"}, {"conclusion": "failure"}, {"head_branch": "other"},
                           {"run_attempt": 2}, {"head_sha": "b" * 40}, {"name": "Other"}, {"path": "ci.yml"},
                           {"head_repository.id": 42}, {"head_repository.fork": True},
                           {"head_repository.private": True}, {"head_repository.full_name": "other/chatkit-dotnet"}):
                key, value = next(iter(change.items()))
                for invalid in (value, None):
                    with self.subTest(job=job, key=key, invalid=invalid):
                        self.assertFalse(matches(expression, context("workflow_run") | {RUN + key: invalid}))

    def test_tag_and_promotion_require_matching_outputs(self):
        fields = context("workflow_dispatch")
        self.assertTrue(matches(AUTO["tag"], fields | {"needs.release.outputs.action": "notes"}))
        for key in ("result", "outputs.action", "outputs.commit", "outputs.version"):
            self.assertFalse(matches(AUTO["tag"], fields | {"needs.release." + key: ""}))
        for key in ("result", "outputs.mode", "outputs.destination", "outputs.version", "outputs.profile"):
            self.assertFalse(matches(PRODUCER["request-signed-promotion"], fields | {"needs.construct-nuget." + key: ""}))
        for expression in PRODUCER.values():
            for event in ("schedule", "workflow_run", "push"):
                self.assertFalse(matches(expression, context(event)))
            self.assertFalse(matches(expression, fields | {"inputs.expected_commit": "b" * 40}))
        sign_only = fields | {"inputs.sign_only": True, "inputs.request_signed_promotion": False}
        self.assertTrue(matches(PRODUCER["construct-nuget"], sign_only))
        self.assertFalse(matches(PRODUCER["request-signed-promotion"], sign_only))

    def test_ci_remains_read_only_and_can_refresh_comparison_packages(self):
        text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("permissions:\n  contents: read", text)
        self.assertNotIn(": write", text)
        self.assertNotIn("secrets.", text)
        self.assertIn("if: steps.comparison.outputs.eligible == 'true'", text)
        self.assertTrue(matches(CI, context("push") | {"github.run_attempt": "2"}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
