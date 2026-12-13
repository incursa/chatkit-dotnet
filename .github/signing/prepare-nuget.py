"""Prepare a flat, content-addressed signing request from a qualified build."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import producer_batch_guard as batch

ENV = os.environ
MANIFEST = "release-manifest.json"
FILE = r"[A-Za-z0-9][A-Za-z0-9._+-]{0,180}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(folder, limit):
    """Use only the named artifact from the first attempt of this run."""
    run = ENV["GITHUB_RUN_ID"]
    repo = ENV["GITHUB_REPOSITORY"]
    name = ENV["BUILD_ARTIFACT"]
    require(ENV["GITHUB_RUN_ATTEMPT"] == "1" and name == "qualified-packages"
            and re.fullmatch("[1-9][0-9]{0,17}", ENV["BUILD_ID"])
            and re.fullmatch("[0-9a-f]{64}", ENV["BUILD_DIGEST"]), "Fresh build required")
    base = f"repos/{repo}/actions"
    data = json.loads(subprocess.check_output([
        "gh", "api", f"{base}/runs/{run}/artifacts?per_page=100"
    ]))
    require(data["total_count"] <= 100, "Unexpected artifact count")
    [item] = [a for a in data["artifacts"] if a["name"] == name]
    source = item["workflow_run"]
    require(str(item["id"]) == ENV["BUILD_ID"] and item["digest"] == "sha256:" + ENV["BUILD_DIGEST"]
            and item["expired"] is False and str(source["id"]) == run
            and source["head_sha"] == ENV["GITHUB_SHA"] and source["head_branch"] == "main"
            and str(source["repository_id"]) == ENV["GITHUB_REPOSITORY_ID"]
            and source["head_repository_id"] == source["repository_id"]
            and 0 < item["size_in_bytes"] <= limit, "Wrong source or size")
    archive = folder / "build.zip"
    with archive.open("xb") as stream:
        subprocess.run(["gh", "api", f"{base}/artifacts/{item['id']}/zip"], stdout=stream, check=True)
    require(archive.stat().st_size == item["size_in_bytes"]
            and "sha256:" + digest(archive) == item["digest"], "Build archive digest mismatch")
    return archive


def unpack(archive, folder, limit):
    seen = set()
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        require(len(members) <= 256 and sum(m.file_size for m in members) <= limit,
                "Build archive exceeds limits")
        for member in members:
            name = member.orig_filename
            require(re.fullmatch(FILE, name) and name.casefold() not in seen
                    and not stat.S_ISLNK(member.external_attr >> 16), "Unsafe build member")
            seen.add(name.casefold())
            with (folder / name).open("xb") as target, bundle.open(member) as source:
                while block := source.read(1024 * 1024):
                    target.write(block)


def prepare(source, target, profile, limit):
    requested = ENV["REQUESTED_VERSION"]
    packages = {f"{p['id']}.{requested}.nupkg": p for p in profile["packages"]}
    require(len(packages) == 2 and {path.name for path in source.iterdir()} == packages.keys(),
            "Expected only the complete qualified pair")
    target.mkdir()
    items = []
    for name, package in packages.items():
        path = source / name
        identity = package["id"]
        frameworks = [member["framework"] for member in package["members"]]
        with zipfile.ZipFile(path) as archive:
            spec, = [e for e in archive.infolist() if e.filename.lower().endswith(".nuspec")]
            require(spec.filename == f"{identity}.nuspec" and spec.file_size < 1024 ** 2, "Invalid nuspec")
        batch.guard.check_package(path.read_bytes(), dict(identity=identity, frameworks=frameworks), requested)
        metadata = {"packageId": identity, "packageVersion": requested}
        items.append({"file": name, "metadata": metadata, "sha256": digest(path)})
        path.rename(target / name)
    manifest = {
        "schemaVersion": 1, "artifactKind": ENV["PROFILE"], "releaseVersion": requested,
        "sourceRepository": ENV["GITHUB_REPOSITORY"], "sourceCommitSha": ENV["GITHUB_SHA"],
        "createdAt": datetime.now(timezone.utc).isoformat(), "artifacts": items,
        "artifactMetadata": {}, "evidence": [],
    }
    if ENV.get("PROMOTION") == "true":
        manifest["artifactMetadata"]["publicationDestination"] = "public"
    (target / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    require(sum(p.stat().st_size for p in target.iterdir()) <= limit, "Candidate exceeds size limit")


def main():
    profile = json.loads(Path(__file__).with_name("producer-profile.json").read_bytes(),
                         object_pairs_hook=batch.guard.unique)
    require(batch.digest(profile) == "a618a358e7d72ff37b74b2aa02da36b6053d4c25d09eafdee7205c27f69fa682"
            and ENV["PROFILE"] == "nuget-packages" and ENV["GITHUB_REPOSITORY"] == profile["repository"]
            and ENV["GITHUB_REPOSITORY_ID"] == str(profile["repository_id"])
            and ENV["GITHUB_JOB"] == profile["job"], "Unexpected signing profile")
    require(ENV.get("SIGNED_ONLY") == "true" and (ENV.get("SIGN_ONLY"), ENV.get("PROMOTION"))
            in {("true", "false"), ("false", "true")}, "Choose one signed-only request mode")
    require(batch.valid_version(ENV["REQUESTED_VERSION"], False), "Stable release version required")
    limit = batch.guard.MAX_BYTES
    with TemporaryDirectory(dir=ENV["RUNNER_TEMP"]) as tmp:
        root = Path(tmp)
        archive = download(root, limit)
        source = root / "payload"
        source.mkdir()
        unpack(archive, source, limit)
        prepare(source, Path(ENV["RUNNER_TEMP"]) / "candidate", profile, limit)


if __name__ == "__main__":
    main()
