"""Exercise the release checks on disposable copies of actual CI packages."""

from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def check_rejections(directory):
    checks = runpy.run_path(str(Path(__file__).with_name("check-package-readmes.py")))
    host = checks["HOST"]
    core = checks["CORE"]
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checks["ROOT"], text=True).strip()
    original, = [p for p in directory.glob(f"{host}.*.nupkg") if not p.name.endswith(".symbols.nupkg")]
    version = original.name.removeprefix(host + ".").removesuffix(".nupkg")
    check = checks["check_package"]
    check(original, version, commit)

    member = f"lib/net10.0/{host}.dll"
    with ZipFile(original) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    with ZipFile(directory / f"{core}.{version}.nupkg") as archive:
        wrong_assembly = archive.read(f"lib/net10.0/{core}.dll")

    cases = {
        "missing assembly": (member, None),
        "wrong assembly": (member, wrong_assembly),
        "unreviewed framework": (f"lib/net8.0/{host}.dll", files[member]),
        "already signed input": (".signature.p7s", b"unexpected"),
        "missing build asset": (f"buildTransitive/{host}.props", None),
        "changed browser asset": ("staticwebassets/chatkit/chatkit.js", b"changed"),
        "changed icon": ("icon.png", b"changed"),
        "wrong source revision": (f"{host}.nuspec", files[f"{host}.nuspec"].replace(
            commit.encode(), b"0" * 40)),
    }
    with TemporaryDirectory() as temp:
        copy = Path(temp) / original.name
        for label, (name, data) in cases.items():
            with ZipFile(copy, "w") as archive:
                for path, content in (files | {name: data}).items():
                    if content is not None:
                        archive.writestr(path, content)
            try:
                check(copy, version, commit)
            except ValueError:
                print(f"Rejected {label}")
            else:
                raise AssertionError(f"Accepted {label}")


if __name__ == "__main__":
    check_rejections(Path(sys.argv[1]))
