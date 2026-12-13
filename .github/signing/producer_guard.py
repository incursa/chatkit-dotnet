"""Check an attested NuGet candidate reference. Never authorize a local upload."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.etree import ElementTree
from zipfile import ZipFile


# Only distribute the caller's own profile with this standalone script.
PROFILE_HASHES = {
    "72d8a2be9f4b8e0c9f851f11fa74a9712c3f8017a75a21c868f327f4ebf530f6",
    "68b15ac25071e5a5fd09f18d9b44a1971008d6adfdb3492071e3ec4daf5eb25f",
}
MAX_BYTES = 128 * 1024**2
VERSION = r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Duplicate JSON key")
    return dict(pairs)


def read_profile(path):
    data = path.read_text(encoding="utf-8").strip().encode()
    require(sha(data) in PROFILE_HASHES, "Unreviewed signing profile")
    return json.loads(data, object_pairs_hook=unique)


def dispatch(policy, event, env):
    repo = policy["repository"]
    source = event["repository"]
    require(env.get("SIGNED_ONLY") == "true", "SIGNED_RELEASES_ONLY must be true")
    require(env["GITHUB_REPOSITORY"] == source["full_name"] == repo
            and env["GITHUB_REPOSITORY_ID"] == str(source["id"]) == policy["repository_id"]
            and source["private"] is (policy["destination"] == "private")
            and source["fork"] is False and source["default_branch"] == "main",
            "Unexpected source repository")
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_RUN_ATTEMPT"] == "1"
            and env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_REF_PROTECTED"] == "true"
            and env["GITHUB_WORKFLOW_REF"] == f"{repo}/{policy['workflow']}@refs/heads/main"
            and env["GITHUB_WORKFLOW_SHA"] == env["GITHUB_SHA"]
            and re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]), "Expected first protected main dispatch")
    inputs = event["inputs"]
    mode = (inputs["sign_only"], inputs["request_signed_promotion"])
    require(mode in {("true", "false"), ("false", "true")}, "Choose one explicit signing mode")
    version = inputs[policy["version_input"]]
    suffix = "" if policy["destination"] == "public" else r"-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*"
    require(len(version) <= 80 and re.fullmatch(VERSION + suffix, version), "Invalid release version")
    for key in ("GITHUB_RUN_ID", "SOURCE_ARTIFACT"):
        require(re.fullmatch("[1-9][0-9]{0,17}", env[key]), "Invalid candidate reference")
    require(re.fullmatch("[0-9a-f]{64}", env["SOURCE_DIGEST"]), "Invalid candidate digest")
    destination = "sign-only" if mode[0] == "true" else policy["destination"]
    return version, destination


def check_package(data, policy, version):
    identity = policy["identity"]
    with ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        names = z.namelist()
        require(1 <= len(entries) <= 512 and sum(i.file_size for i in entries) <= MAX_BYTES
                and len({name.casefold() for name in names}) == len(entries)
                and all(name.casefold() != ".signature.p7s" for name in names), "Unexpected package layout")
        targets = {f"lib/{tfm}/{identity}.dll" for tfm in policy["frameworks"]}
        require({n for n in names if n.lower().endswith(".dll")} == targets
                and all(z.getinfo(n).file_size > 0 for n in targets), "Missing or unexpected assembly")
        spec, = [i for i in entries if i.filename.lower().endswith(".nuspec")]
        require(spec.file_size <= 1024**2, "Oversize NuGet metadata")
        xml = z.read(spec)
        require(b"\0" not in xml and b"<!DOCTYPE" not in xml.upper(), "Invalid NuGet XML")
        node, = ElementTree.fromstring(xml).findall("{*}metadata")
        for key, expected in (("id", identity), ("version", version)):
            field, = node.findall("{*}" + key)
            require(field.text == expected, "Embedded release identity mismatch")


def check_archive(data, policy, version, destination, env):
    require(0 < len(data) <= MAX_BYTES and sha(data) == env["SOURCE_DIGEST"], "Candidate ZIP mismatch")
    filename = f"{policy['identity']}.{version}.nupkg"
    with ZipFile(io.BytesIO(data)) as z:
        require(sorted(i.orig_filename for i in z.infolist()) == sorted([filename, "release-manifest.json"])
                and sum(i.file_size for i in z.infolist()) <= MAX_BYTES, "Unexpected request contents")
        manifest = json.loads(z.read("release-manifest.json"), object_pairs_hook=unique)
        payload = z.read(filename)
    metadata = {} if destination == "sign-only" else {"publicationDestination": destination}
    require(manifest["schemaVersion"] == 1 and manifest["artifactKind"] == "nuget-packages"
            and manifest["sourceRepository"] == policy["repository"]
            and manifest["sourceCommitSha"] == env["GITHUB_SHA"] and manifest["releaseVersion"] == version
            and manifest["artifactMetadata"] == metadata, "Candidate source or destination mismatch")
    item, = manifest["artifacts"]
    require(item["file"] == filename and item["sha256"] == sha(payload)
            and item["metadata"]["packageId"] == policy["identity"]
            and item["metadata"]["packageVersion"] == version, "Package identity or digest mismatch")
    check_package(payload, policy, version)


def api(path):
    return subprocess.check_output(["gh", "api", path], timeout=120)


def candidate(policy, event, env):
    version, destination = dispatch(policy, event, env)
    repo = policy["repository"]
    run = env["GITHUB_RUN_ID"]
    artifact = env["SOURCE_ARTIFACT"]
    endpoint = f"repos/{repo}/actions/artifacts/{artifact}"
    record = json.loads(api(endpoint))
    source = record["workflow_run"]
    require(str(record["id"]) == artifact and record["expired"] is False
            and record["name"] == f"candidate-nuget-{run}-1" and 0 < record["size_in_bytes"] <= MAX_BYTES
            and record["digest"] == "sha256:" + env["SOURCE_DIGEST"]
            and str(source["id"]) == run and source["head_sha"] == env["GITHUB_SHA"]
            and source["head_branch"] == "main" and str(source["repository_id"])
            == str(source["head_repository_id"]) == policy["repository_id"], "Stale or unrelated candidate")
    data = api(endpoint + "/zip")
    require(len(data) == record["size_in_bytes"], "Downloaded candidate size mismatch")
    check_archive(data, policy, version, destination, env)
    return {"mode": "sign-only" if destination == "sign-only" else "request-signed-promotion",
            "destination": destination, "profile": policy["profile"], "version": version}


if __name__ == "__main__":
    require(sys.argv[1:] == ["candidate"], "Only candidate handoff is supported")
    profile = read_profile(Path(__file__).with_name("producer-profile.json"))
    result = candidate(profile, json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes()), os.environ)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for name, value in result.items():
            print(f"{name}={value}", file=out)
    print("Candidate matches the reviewed profile. Separate central verification and approvals are required.")
