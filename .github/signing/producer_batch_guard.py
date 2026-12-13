"""Read-only producer check for one pinned multi-package ownership record."""
import io
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import producer_guard as guard
from producer_guard import require, sha

# Canonical hashes keep the producer copy scoped to its own repository.
VERSION_INPUTS = {
    "081beaafbe458582c9cccd702485f9a272c345f8c00a72983243e3ef22e614ad": "version",
    "a618a358e7d72ff37b74b2aa02da36b6053d4c25d09eafdee7205c27f69fa682": "version",
    "b5c4f221f1a15d830665e2faba4116cd465e2af9b8eff95eb972779f9f026a8c": "version",
    "588fa26f7adbc61ec4b560cb2b893be1a195af480b8ef95ea3780ea9190c3a79": "package_version",
    "8628c054b3ebc920473ab246e91177921ca9e07dd4c8ee1e8608a6957ed4a5b3": "version",
    "1bbbf1eed6c6c0d45740467d85219ff9433433abcf23ee5b38ab93b17e547518": "package_version",
}


def digest(profile):
    value = sha(json.dumps(profile, sort_keys=True, separators=(",", ":")).encode())
    require(value in VERSION_INPUTS, "Unreviewed batch ownership record")
    return value


def validate_items(profile, manifest, version):
    expected = {p["id"] for p in profile["packages"]}
    for item in manifest["artifacts"]:
        identity = item["metadata"]["packageId"]
        require(identity in expected and item["metadata"] == {"packageId": identity, "packageVersion": version}
                and item["file"] == f"{identity}.{version}.nupkg"
                and re.fullmatch("[a-f0-9]{64}", item["sha256"]), "Unexpected batch item")
        expected.remove(identity)
    require(not expected, "Incomplete batch")


def check_archive(data, profile, version, destination, env):
    require(0 < len(data) <= guard.MAX_BYTES and sha(data) == env["SOURCE_DIGEST"], "Candidate ZIP mismatch")
    packages = {p["id"]: p for p in profile["packages"]}
    expected = [f"{identity}.{version}.nupkg" for identity in packages]
    with ZipFile(io.BytesIO(data)) as archive:
        require(sorted(i.orig_filename for i in archive.infolist()) == sorted(expected + ["release-manifest.json"])
                and sum(i.file_size for i in archive.infolist()) <= guard.MAX_BYTES, "Unexpected request contents")
        manifest = json.loads(archive.read("release-manifest.json"), object_pairs_hook=guard.unique)
        metadata = {} if destination == "sign-only" else {"publicationDestination": destination}
        require(type(manifest["schemaVersion"]) is int and manifest["schemaVersion"] == 1
                and manifest["artifactKind"] == "nuget-packages" and manifest["evidence"] == []
                and manifest["sourceRepository"] == profile["repository"]
                and manifest["sourceCommitSha"] == env["GITHUB_SHA"] and manifest["releaseVersion"] == version
                and manifest["artifactMetadata"] == metadata, "Candidate source or destination mismatch")
        validate_items(profile, manifest, version)
        for item in manifest["artifacts"]:
            identity = item["metadata"]["packageId"]
            payload = archive.read(item["file"])
            require(sha(payload) == item["sha256"], "Wrong package digest")
            frameworks = [m["framework"] for m in packages[identity]["members"]]
            guard.check_package(payload, dict(identity=identity, frameworks=frameworks), version)


def valid_version(version, private):
    suffix = r"(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?" if private else ""
    return len(version) <= 80 and re.fullmatch(guard.VERSION + suffix, version)


def candidate(profile, event, env):
    binding = digest(profile)
    repo = profile["repository"]
    private = repo == "incursa/types"
    source = event["repository"]
    require(env.get("SIGNED_ONLY") == "true" and env["GITHUB_REPOSITORY"] == source["full_name"] == repo
            and env["GITHUB_REPOSITORY_ID"] == str(source["id"]) == str(profile["repository_id"])
            and source["private"] is private and source["fork"] is False and source["default_branch"] == "main",
            "Unexpected batch source or signed-only setting")
    require(env["GITHUB_EVENT_NAME"] == "workflow_dispatch" and env["GITHUB_RUN_ATTEMPT"] == "1"
            and env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_REF_PROTECTED"] == "true"
            and env["GITHUB_WORKFLOW_REF"] == f"{repo}/{profile['workflow']}@refs/heads/main"
            and env["GITHUB_WORKFLOW_SHA"] == env["GITHUB_SHA"] and re.fullmatch("[0-9a-f]{40}", env["GITHUB_SHA"]),
            "Expected first protected main dispatch")
    inputs = event["inputs"]
    mode = (inputs["sign_only"], inputs.get("request_signed_promotion", "false" if private else None))
    require(mode == ("true", "false") or (not private and mode == ("false", "true")), "Invalid batch intent")
    destination = "sign-only" if mode[0] == "true" else "public"
    version = inputs[VERSION_INPUTS[binding]]
    require(valid_version(version, private), "Invalid batch version")
    require(all(re.fullmatch("[1-9][0-9]{0,17}", env[key]) for key in ("GITHUB_RUN_ID", "SOURCE_ARTIFACT"))
            and re.fullmatch("[0-9a-f]{64}", env["SOURCE_DIGEST"]), "Invalid candidate reference")
    run, artifact = env["GITHUB_RUN_ID"], env["SOURCE_ARTIFACT"]
    endpoint = f"repos/{repo}/actions/artifacts/{artifact}"
    record = json.loads(guard.api(endpoint), object_pairs_hook=guard.unique)
    source = record["workflow_run"]
    require(str(record["id"]) == artifact and record["expired"] is False
            and record["name"] == f"candidate-nuget-{run}-1" and 0 < record["size_in_bytes"] <= guard.MAX_BYTES
            and record["digest"] == "sha256:" + env["SOURCE_DIGEST"]
            and str(source["id"]) == run and source["head_sha"] == env["GITHUB_SHA"]
            and source["head_branch"] == "main" and source["repository_id"]
            == source["head_repository_id"] == profile["repository_id"], "Stale or unrelated candidate")
    data = guard.api(endpoint + "/zip")
    require(len(data) == record["size_in_bytes"], "Downloaded candidate size mismatch")
    check_archive(data, profile, version, destination, env)
    return {"mode": "sign-only" if destination == "sign-only" else "request-signed-promotion",
            "destination": destination, "profile": binding, "version": version}


if __name__ == "__main__":
    require(sys.argv[1:] == ["candidate"], "Only candidate handoff is supported")
    profile = json.loads(Path(__file__).with_name("producer-profile.json").read_bytes(), object_pairs_hook=guard.unique)
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes(), object_pairs_hook=guard.unique)
    result = candidate(profile, event, os.environ)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
        for name, value in result.items():
            print(f"{name}={value}", file=out)
