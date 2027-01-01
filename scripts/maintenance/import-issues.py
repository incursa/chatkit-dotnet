"""Use Workbench to plan issue imports without synchronizing changes back to GitHub."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess


def workbench(*args):
    result = subprocess.run(
        ["dotnet", "tool", "run", "workbench", "--", "--format", "json", *args],
        stdout=subprocess.PIPE, encoding="utf-8-sig", check=True,
    )
    payload = json.loads(result.stdout)
    if payload["ok"] is not True:
        raise ValueError("Workbench did not complete the requested operation.")
    return payload["data"]


def import_issues(repo, items, destination):
    # Normal sync can edit issues or push branches. Only item import writes local files.
    plan = workbench("sync", "--items", "--import-issues", "--dry-run", "--prefer", "local")
    changes = plan["items"]
    if plan["dryRun"] is not True or changes["dryRun"] is not True or changes["warnings"] or changes["conflicts"]:
        raise ValueError("Workbench could not produce a complete read-only import plan.")

    numbers = set()
    for entry in changes["imported"]:
        issue = entry["issue"]
        number = issue["number"]
        if issue["repo"] != repo or type(number) is not int or number < 1:
            raise ValueError("Expected an issue number in the current repository.")
        numbers.add(number)
    if not numbers:
        return False

    existing = set(items.iterdir())
    for number in sorted(numbers):
        workbench("item", "import", "--issue", str(number))

    created = set(items.iterdir()) - existing
    if len(created) != len(numbers):
        raise ValueError("Expected one new work item per imported issue.")
    destination.mkdir()
    for path in created:
        if path.is_symlink() or not path.is_file() or not re.fullmatch(
                r"(?:BUG|TASK|SPIKE)-[0-9]{4,}-[a-z0-9-]*\.md", path.name):
            raise ValueError("Unexpected file from Workbench issue import.")
        shutil.copyfile(path, destination / path.name)
    return True


if __name__ == "__main__":
    changed = import_issues(
        os.environ["GITHUB_REPOSITORY"], Path("docs/70-work/items"),
        Path(os.environ["RUNNER_TEMP"]) / "imported-work-items",
    )
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"changed={str(changed).lower()}", file=output)
