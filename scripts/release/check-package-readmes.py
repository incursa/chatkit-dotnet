"""Check the consumer documentation in the actual NuGet archives."""

from pathlib import Path
import re
import sys
from urllib.parse import urljoin
from xml.etree import ElementTree
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
SOURCE = "https://github.com/incursa/chatkit-dotnet/blob/main/"
PACKAGES = {"Incursa.OpenAI.ChatKit", "Incursa.OpenAI.ChatKit.AspNetCore"}
LINK = re.compile(r"\]\(([^)]*)\)")


def check_package(path):
    with ZipFile(path) as archive:
        spec, = (name for name in archive.namelist() if name.endswith(".nuspec"))
        metadata = ElementTree.fromstring(archive.read(spec)).find("{*}metadata")
        package = metadata.findtext("{*}id")
        if package not in PACKAGES or metadata.findtext("{*}readme") != "README.md":
            raise ValueError(f"Unexpected package or README declaration in {path}")
        guide = archive.read("README.md").decode("utf-8-sig")

    source = ROOT / "src" / package / "README.md"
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
    packages = [check_package(path) for path in Path(sys.argv[1]).glob("*.nupkg")
                if not path.name.endswith(".symbols.nupkg")]
    if sorted(packages) != sorted(PACKAGES):
        raise ValueError("Expected one core package and one ASP.NET Core package")
