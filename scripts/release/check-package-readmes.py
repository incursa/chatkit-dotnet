"""Verify the unsigned ChatKit package pair against the local Release build."""

from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urljoin
from xml.etree import ElementTree
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SOURCE = "https://github.com/incursa/chatkit-dotnet/blob/main/"
CORE = "Incursa.OpenAI.ChatKit"
HOST = CORE + ".AspNetCore"
PACKAGES = {CORE, HOST}
RIO_ICON = "285afd328504cf349935ac7f2f42956dde3c087e1736058356df9b1d19d71b11"
LINK = re.compile(r"\]\(([^)]*)\)")


def check_browser_assets(archive, project):
    for name in ("chatkit.js", "chatkit.css"):
        bundled = archive.read(f"staticwebassets/chatkit/{name}")
        if not bundled or bundled != (project / "wwwroot" / "chatkit" / name).read_bytes():
            raise ValueError(f"Unexpected packaged asset: {name}")


def check_build(archive, package, project, metadata, version, commit):
    # These are the complete reviewed inputs. A new target or asset needs review.
    names = archive.namelist()
    properties, = [name for name in names if re.fullmatch(
        r"package/services/metadata/core-properties/[a-f0-9]{32}\.psmdcp", name)]
    expected = {properties, "_rels/.rels", "[Content_Types].xml", f"{package}.nuspec",
                "README.md", "icon.png", f"lib/net10.0/{package}.dll", f"lib/net10.0/{package}.xml"}
    if package == HOST:
        expected.update({
            "staticwebassets/chatkit/chatkit.css", "staticwebassets/chatkit/chatkit.js",
            "build/Microsoft.AspNetCore.StaticWebAssetEndpoints.props",
            "build/Microsoft.AspNetCore.StaticWebAssets.props",
            f"build/{HOST}.props", f"buildMultiTargeting/{HOST}.props", f"buildTransitive/{HOST}.props",
        })
        dependency, = [d for d in metadata.findall(".//{*}dependency") if d.get("id") == CORE]
        if dependency.get("version") != version:
            raise ValueError("Hosting package must depend on the matching core version")
    if sorted(names) != sorted(expected) or any(not entry.file_size for entry in archive.infolist()):
        raise ValueError(f"Unexpected unsigned package layout for {package}")

    repository, = metadata.findall("{*}repository")
    if (repository.get("url") != "https://github.com/incursa/chatkit-dotnet"
            or repository.get("commit") != commit):
        raise ValueError(f"Wrong repository or commit for {package}")
    for suffix in ("dll", "xml"):
        filename = f"{package}.{suffix}"
        built = project / "bin" / "Release" / "net10.0" / filename
        if archive.read(f"lib/net10.0/{filename}") != built.read_bytes():
            raise ValueError(f"Package differs from the Release output for {filename}")


def check_package(path, version, commit):
    with ZipFile(path) as archive:
        spec, = (name for name in archive.namelist() if name.endswith(".nuspec"))
        metadata, = ElementTree.fromstring(archive.read(spec)).findall("{*}metadata")
        package = metadata.findtext("{*}id")
        if package not in PACKAGES or path.name != f"{package}.{version}.nupkg":
            raise ValueError(f"Unexpected package or version in {path}")
        for field, value in (("id", package), ("version", version), ("authors", "Samuel McAravey"),
                             ("readme", "README.md"), ("icon", "icon.png")):
            if [node.text for node in metadata.findall("{*}" + field)] != [value]:
                raise ValueError(f"Unexpected {field} in {path}")
        project = ROOT / "src" / package
        check_build(archive, package, project, metadata, version, commit)
        icon = archive.read("icon.png")
        if sha256(icon).hexdigest() != RIO_ICON or icon != (ROOT / "NuGet" / "icon.png").read_bytes():
            raise ValueError(f"{package} contains the wrong icon")
        guide = archive.read("README.md").decode("utf-8-sig")
        if package == HOST:
            check_browser_assets(archive, project)

    source = project / "README.md"
    links = LINK.findall(guide)
    expected = [urljoin(f"{SOURCE}src/{package}/", link)
                for link in LINK.findall(source.read_text(encoding="utf-8-sig"))]
    if not links or links != expected:
        raise ValueError(f"{package} must preserve all source links as absolute package links")
    for url in links:
        if not url.startswith("https://"):
            raise ValueError(f"{package} has an invalid link: {url}")
        if url.startswith(SOURCE) and not (ROOT / url.removeprefix(SOURCE)).is_file():
            raise ValueError(f"{package} links to a missing file: {url}")
    if f"dotnet add package {package}" not in guide.splitlines() or "```csharp" not in guide:
        raise ValueError(f"{package} needs an install command and a C# example")
    print(f"{package} verified {len(links)} links, installation and example")
    return package


if __name__ == "__main__":
    if len(sys.argv) == 2:
        configured, = ElementTree.parse(ROOT / "Directory.Build.props").findall("./PropertyGroup/Version")
        version = configured.text
    elif len(sys.argv) == 3 and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:[.](?:0|[1-9][0-9]*)){2}", sys.argv[2]):
        version = sys.argv[2]
    else:
        raise ValueError("Expected a package directory and optional stable release version")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    packages = [check_package(path, version, commit) for path in Path(sys.argv[1]).glob("*.nupkg")
                if not path.name.endswith(".symbols.nupkg")]
    if sorted(packages) != sorted(PACKAGES):
        raise ValueError("Expected one core package and one ASP.NET Core package")
