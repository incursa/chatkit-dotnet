"""Exercise both producer intents offline with the actual Release packages."""

import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SIGNING = ROOT / ".github/signing"
prepare = runpy.run_path(str(SIGNING / "prepare-nuget.py"))
batch = prepare["batch"]
profile = json.loads((SIGNING / "producer-profile.json").read_bytes())
repo = "incursa/chatkit-dotnet"
owner = 1185429770
binding = "a618a358e7d72ff37b74b2aa02da36b6053d4c25d09eafdee7205c27f69fa682"
manifest_name = "release-manifest.json"


def archive(files):
    stream = io.BytesIO()
    with ZipFile(stream, "w") as bundle:
        for name, data in files.items():
            bundle.writestr(name, data)
    return stream.getvalue()


class Handoff(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packages = {p.name: p.read_bytes() for p in directory.glob("*.nupkg")
                        if not p.name.endswith(".symbols.nupkg")}
        host = "Incursa.OpenAI.ChatKit.AspNetCore."
        name, = [n for n in cls.packages if n.startswith(host)]
        cls.version = name.removeprefix(host).removesuffix(".nupkg")
        cls.sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()

    def setUp(self):
        self.env = dict(GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_ID=str(owner), GITHUB_SHA=self.sha,
                        GITHUB_JOB="construct-nuget", GITHUB_EVENT_NAME="workflow_dispatch",
                        GITHUB_RUN_ATTEMPT="1", GITHUB_RUN_ID="101", GITHUB_REF="refs/heads/main",
                        GITHUB_REF_PROTECTED="true", GITHUB_WORKFLOW_SHA=self.sha,
                        GITHUB_WORKFLOW_REF=f"{repo}/.github/workflows/publish-nuget-packages.yml@refs/heads/main",
                        PROFILE="nuget-packages", SIGNED_ONLY="true", REQUESTED_VERSION=self.version,
                        BUILD_ARTIFACT="qualified-packages", BUILD_ID="202")
        self.source = dict(id=101, head_sha=self.sha, head_branch="main", repository_id=owner,
                           head_repository_id=owner)
        self.event = dict(repository=dict(full_name=repo, id=owner, private=False, fork=False,
                                          default_branch="main"))
        self.intent(False)

    def intent(self, public):
        sign, promote = ("false", "true") if public else ("true", "false")
        self.env.update(SIGN_ONLY=sign, PROMOTION=promote)
        self.event["inputs"] = dict(sign_only=sign, request_signed_promotion=promote, version=self.version)

    def construct(self, packages=None, **changes):
        blob = archive(self.packages if packages is None else packages)
        digest = batch.sha(blob)
        record = dict(id=202, name="qualified-packages", expired=False, digest="sha256:" + digest,
                      size_in_bytes=len(blob), workflow_run=self.source)
        record.update(changes)

        def download(command, *, stdout, check):
            self.assertEqual(command, ["gh", "api", f"repos/{repo}/actions/artifacts/202/zip"])
            self.assertTrue(check)
            stdout.write(blob)

        listing = json.dumps(dict(total_count=1, artifacts=[record]))
        with TemporaryDirectory() as temp, patch.dict(os.environ, self.env, clear=True), \
                patch.object(subprocess, "check_output", return_value=listing) as api, \
                patch.object(subprocess, "run", side_effect=download):
            os.environ.update(RUNNER_TEMP=temp, BUILD_DIGEST=digest)
            prepare["main"]()
            api.assert_called_once_with(["gh", "api", f"repos/{repo}/actions/runs/101/artifacts?per_page=100"])
            return {p.name: p.read_bytes() for p in (Path(temp) / "candidate").iterdir()}

    def verify(self, files, **changes):
        blob = archive(files)
        digest = batch.sha(blob)
        env = dict(self.env, SOURCE_ARTIFACT="303", SOURCE_DIGEST=digest)
        record = dict(id=303, name="candidate-nuget-101-1", expired=False, digest="sha256:" + digest,
                      size_in_bytes=len(blob), workflow_run=self.source)
        record.update(changes)
        endpoint = f"repos/{repo}/actions/artifacts/303"
        responses = {endpoint: json.dumps(record), endpoint + "/zip": blob}
        with patch.object(batch.guard, "api", side_effect=responses.__getitem__):
            return batch.candidate(profile, self.event, env)

    def test_both_intents_preserve_the_exact_pair(self):
        for public in (False, True):
            with self.subTest(public=public):
                self.intent(public)
                files = self.construct()
                self.assertEqual(self.verify(files), dict(
                    mode="request-signed-promotion" if public else "sign-only",
                    destination="public" if public else "sign-only", profile=binding, version=self.version))
                manifest = json.loads(files.pop(manifest_name))
                self.assertEqual(files, self.packages)
                self.assertEqual(len(files), 2)
                self.assertEqual(manifest["artifactMetadata"], {"publicationDestination": "public"} if public else {})

    def test_build_identity_and_inventory(self):
        for change in (dict(id=204), dict(expired=True), dict(digest="sha256:" + "0" * 64),
                       dict(workflow_run=dict(self.source, head_repository_id=1))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.construct(**change)
        for name in self.packages:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                self.construct({k: v for k, v in self.packages.items() if k != name})
        for extra in ("extra.symbols.nupkg", manifest_name, "../other.nupkg"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.construct(self.packages | {extra: b"unexpected"})

    def test_invalid_requests_fail_before_upload(self):
        for change in (dict(SIGNED_ONLY="false"), dict(SIGN_ONLY="false"), dict(PROMOTION="true"),
                       dict(REQUESTED_VERSION=self.version + "-rc"), dict(REQUESTED_VERSION="0.0.0.1"),
                       dict(GITHUB_JOB="publish"), dict(GITHUB_RUN_ATTEMPT="2")):
            with self.subTest(change=change), patch.dict(self.env, change), self.assertRaises(ValueError):
                self.construct()

    def test_both_packages_require_their_own_assembly_and_unsigned_input(self):
        for name, data in self.packages.items():
            with ZipFile(io.BytesIO(data)) as package:
                entries = {p: package.read(p) for p in package.namelist()}
            dll, = [p for p in entries if p.endswith(".dll")]
            for change, members in (
                ("missing assembly", {p: b for p, b in entries.items() if p != dll}),
                ("additional assembly", entries | {"lib/net10.0/extra.dll": entries[dll]}),
                ("package signature", entries | {".signature.p7s": b"unexpected"}),
            ):
                with self.subTest(name=name, change=change), self.assertRaises(ValueError):
                    self.construct(self.packages | {name: archive(members)})

    def test_untrusted_dispatch_or_artifact(self):
        files = self.construct()
        for change in (dict(GITHUB_REF_PROTECTED="false"), dict(GITHUB_RUN_ATTEMPT="2"),
                       dict(GITHUB_REF="refs/heads/other"), dict(GITHUB_WORKFLOW_SHA="0" * 40),
                       dict(SIGNED_ONLY="false"), dict(GITHUB_EVENT_NAME="push")):
            with self.subTest(change=change), patch.dict(self.env, change), self.assertRaises(ValueError):
                self.verify(files)
        for change in (dict(id=304), dict(expired=True), dict(digest="sha256:" + "0" * 64),
                       dict(workflow_run=dict(self.source, head_sha="0" * 40))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.verify(files, **change)
        with patch.dict(profile, authors="other"), self.assertRaises(ValueError):
            self.verify(files)

    def test_cannot_promote_sign_only_or_substitute_payloads(self):
        files = self.construct()
        self.intent(True)
        with self.assertRaises(ValueError):
            self.verify(files)
        files = self.construct()
        for name in self.packages:
            with self.subTest(changed=name), self.assertRaises(ValueError):
                self.verify(files | {name: files[name] + b"changed"})
        manifest = json.loads(files[manifest_name])
        manifest["artifacts"][1] = manifest["artifacts"][0]
        with self.assertRaises(ValueError):
            self.verify(files | {manifest_name: json.dumps(manifest).encode()})


if __name__ == "__main__":
    directory = Path(sys.argv.pop(1))
    unittest.main(verbosity=2)
