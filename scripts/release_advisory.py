"""Report public release evidence without changing the release or merge decision."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.request import urlopen

NAME = "Release queue advisory"
KEY = "release-queue-v1"
PRODUCER = "publish-nuget-packages.yml"
STABLE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA = re.compile("[0-9a-f]{40}")
INPUTS = ("src", "NuGet", "Directory.*", "global.json", "eng", "packages")


def require(ok):
    if not ok:
        raise ValueError("Incomplete or inconsistent release evidence")


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=30).strip()


def read(url):
    with urlopen(url, timeout=20) as stream:
        return json.load(stream)


def version(text):
    return tuple(map(int, STABLE.fullmatch(text).groups()))


def latest(package):
    data = read(f"https://api.nuget.org/v3-flatcontainer/{package.lower()}/index.json")
    return max(filter(STABLE.fullmatch, data["versions"]), key=version)


def decide(runs, tagged, published, released, changed, since_tag, now):
    """Use the same package inputs and release marker as the release planner."""
    pending = []
    for run in runs:
        if run["head_sha"] not in since_tag:
            continue
        title = run["display_title"]
        if title.startswith(("Sign ", "Qualify ")):
            continue
        target = title.removeprefix("Publish ")
        require(target != title and STABLE.fullmatch(target))
        if version(target) <= version(tagged):
            continue
        if run["run_attempt"] != 1 or (run["status"] == "completed" and run["conclusion"] != "success"):
            return "REVIEW", f"Qualification for {target} failed, was cancelled or was rerun."
        created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
        if now - created > timedelta(hours=24):
            return "REVIEW", f"Check the outstanding request for {target} with a maintainer."
        pending.append(target)
    if len(pending) > 1:
        return "REVIEW", "Multiple publication requests are outstanding."
    if pending:
        return "HOLD", f"Waiting for publication, tag and release of {pending[0]}."
    if len(set(published)) != 1 or any(version(v) < version(tagged) for v in published):
        return "REVIEW", "The package versions and Git tags disagree."
    if published[0] != tagged or not released:
        return "HOLD", "Waiting for the matching public tag and release."
    if changed:
        return "HOLD", "Package inputs changed. Check main CI and the release planner."
    return "CLEAR", f"Release v{tagged} is listed and no package inputs changed since its tag."


def inspect(get, profile, head):
    packages = [p["id"] for p in profile["packages"]]
    require(0 < len(packages) == len(set(p.lower() for p in packages)) <= 16
            and all(re.fullmatch("[A-Za-z0-9_.-]+", p) for p in packages))
    tags = git("tag", "--list", "v*").splitlines()
    tagged = max((s[1:] for s in tags if STABLE.fullmatch(s[1:])), key=version)
    tag = "v" + tagged
    ref = "refs/tags/" + tag
    base = git("rev-parse", ref + "^{commit}")
    require(git("cat-file", "-t", ref) == "tag"
            and git("for-each-ref", "--format=%(contents:subject)", ref) == "Verified NuGet release " + tag)
    history = git("rev-list", "--first-parent", head).splitlines()
    require(base in history)
    relevant = set(history[:history.index(base) + 1])
    changed = bool(git("diff", "--name-only", base, head, "--", *INPUTS))
    published = [latest(p) for p in packages]
    releases = get("releases?per_page=100")
    released = any(r["tag_name"] == tag and r["draft"] is False and r["prerelease"] is False
                   and r["published_at"] for r in releases)
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = get(f"actions/workflows/{PRODUCER}/runs?branch=main&event=workflow_dispatch&created=%3E%3D{start}&per_page=100")
    runs = data["workflow_runs"]
    require(data["total_count"] == len(runs) <= 100)
    for run in runs:
        require(run["repository"]["id"] == run["head_repository"]["id"] == profile["repository_id"]
                and run["path"] == ".github/workflows/" + PRODUCER and run["head_branch"] == "main"
                and run["event"] == "workflow_dispatch" and SHA.fullmatch(run["head_sha"]))
    return decide(runs, tagged, published, released, changed, relevant, now)


def api(repo, path, method="GET", payload=None):
    args = ["gh", "api", "--hostname", "github.com", "--method", method, f"repos/{repo}/{path}"]
    if payload:
        args.extend(["--input", "-"])
    return json.loads(subprocess.check_output(args, input=json.dumps(payload).encode() if payload else None, timeout=30))


def heads(get):
    targets = set()
    for page in range(1, 11):
        rows = get(f"pulls?base=main&state=open&per_page=100&page={page}")
        for row in rows:
            sha = row["head"]["sha"]
            require(SHA.fullmatch(sha))
            targets.add(sha)
        if len(rows) < 100:
            return sorted(targets)
    raise ValueError("Incomplete pull request listing")


def report(call, sha, status, message, main):
    require(SHA.fullmatch(sha) and SHA.fullmatch(main) and status in {"CLEAR", "HOLD", "REVIEW"})
    key = KEY + ":" + sha
    title = f"{status} · {message}"
    summary = f"Protected main at {main}. Advisory only. Check the release record before merging."
    conclusion = "success" if status == "CLEAR" else "neutral"
    data = call(f"commits/{sha}/check-runs?check_name=Release%20queue%20advisory&filter=all&per_page=100")
    own = [r for r in data["check_runs"] if r["name"] == NAME and r["app"]["slug"] == "github-actions"
           and r["external_id"] == key and r["head_sha"] == sha]
    payload = dict(name=NAME, status="completed", conclusion=conclusion, output=dict(title=title, summary=summary))
    if own:
        current = max(own, key=lambda r: r["id"])
        if (current["conclusion"] == conclusion and current["output"]["title"] == title
                and current["output"]["summary"] == summary):
            return
        require(type(current["id"]) is int and current["id"] > 0)
        call(f"check-runs/{current['id']}", "PATCH", payload)
    else:
        call("check-runs", "POST", dict(payload, head_sha=sha, external_id=key))


def run(preview):
    profile = json.loads(Path(".github/signing/producer-profile.json").read_text(encoding="utf-8-sig"))
    repo = profile["repository"]
    require(re.fullmatch("incursa/[a-z0-9-]+", repo))
    head = git("rev-parse", "HEAD")
    if not preview:
        env = os.environ
        require(repo == env["GITHUB_REPOSITORY"] and str(profile["repository_id"]) == env["GITHUB_REPOSITORY_ID"]
                and env["GITHUB_REPOSITORY_OWNER_ID"] == "248544364" and env["GITHUB_SHA"] == head
                and env["GITHUB_REF"] == "refs/heads/main" and env["GITHUB_REF_PROTECTED"] == "true"
                and env["GITHUB_WORKFLOW_REF"] == repo + "/.github/workflows/release-advisory.yml@refs/heads/main"
                and env["GITHUB_EVENT_NAME"] in {"workflow_run", "workflow_dispatch", "push"}
                and env["GITHUB_RUN_ATTEMPT"] == "1")

    def call(path, method="GET", payload=None):
        if preview:
            require(method == "GET")
            return read(f"https://api.github.com/repos/{repo}/{path}")
        return api(repo, path, method, payload)

    def current():
        branch = call("branches/main")
        return branch["protected"] is True and branch["commit"]["sha"] == head

    require(current())
    targets = [] if preview else heads(call)
    try:
        status, message = inspect(call, profile, head)
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError):
        status, message = "REVIEW", "Unable to confirm release evidence. Inspect the release planner."
    print(status, message)
    if not preview:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            print(f"**{status}** {message}", file=out)
        require(current())
        for sha in targets:
            report(call, sha, status, message, head)


if __name__ == "__main__":
    if sys.argv[1:] not in (["preview"], ["report"]):
        raise SystemExit("Expected preview or report")
    run(sys.argv[1] == "preview")
