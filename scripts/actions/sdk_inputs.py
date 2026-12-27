"""Read official tool and dependency identities on GitHub-hosted builders."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import os
import re
import subprocess
import tarfile
from urllib.request import urlopen
from zipfile import ZipFile

from scripts import fetch, toolchains
from .common import ROOT, digest, read, workspace
from .source_inputs import dependencies


def pins():
    profile = read(ROOT / "profiles/linux-x64.json")
    for platform in ("mac-amd64", "mac-arm64", "windows-amd64"):
        base = profile["gn_tool"]
        url = base["url"].replace("linux-amd64", platform)
        with urlopen(url, timeout=90) as response:
            raw = response.read()
        with ZipFile(BytesIO(raw)) as z:
            binary = z.read("gn.exe" if platform.startswith("windows") else "gn")
        print("GN", platform, json.dumps(dict(base, url=url, archive_sha256=sha256(raw).hexdigest(),
                                               executable_sha256=sha256(binary).hexdigest())), flush=True)
    root = workspace()
    source = fetch.obtain_skia(profile["skia"], root)
    with tarfile.open(source) as tar:
        def content(name):
            return tar.extractfile("skia-" + profile["skia"]["commit"] + "/" + name).read().decode()

        deps = dependencies(content("DEPS"))
        keys = ["dawn", *re.findall(r"verify_and_get\('([^']+)'\)", content("third_party/dawn/cmake_utils.py"))]
    for key in keys:
        repo, rev = deps[key]
        url = repo + "/+archive/" + rev + ".tar.gz"
        asset = dict(revision=rev, url=url, archive_format="gitiles-tar", sha256="pending")
        out = root / (key + ".tar")
        with fetch.open_asset(asset, lambda u: urlopen(u, timeout=180)) as r, out.open("wb") as file:
            fetch.canonical_gitiles_tar(r, file)
        with tarfile.open(out) as tar:
            licenses = [m.name for m in tar if m.isfile() and re.fullmatch(
                r"(?i)(?:LICENSES/[^/]+|LICENSE(?:[.][^/]+)?|COPYING|NOTICE|LICENSE-[^/]+)", m.name)]
        print("DEP", key, json.dumps(dict(asset, sha256=digest(out), licenses=licenses)), flush=True)
        out.unlink()


if __name__ == "__main__":
    if os.name == "nt":
        vs = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
        for entry in json.loads(subprocess.check_output([vs, "-all", "-products", "*", "-format", "json"])):
            base = Path(entry["installationPath"]) / "VC/Tools/MSVC"
            for version in base.glob("*"):
                print("MSVC", entry["installationVersion"], version.name, [p.name for p in (version/"lib").glob("*")])
        print("SDK", [p.name for p in (vs.parents[2]/"Windows Kits/10/Include").glob("*")])
    elif toolchains.host_key().startswith("macos"):
        print("Xcode", [x.name for x in Path("/Applications").glob("Xcode*.app")])
        for version in ("16.4", "26.6"):
            dev = Path("/Applications") / f"Xcode_{version}.app/Contents/Developer"
            if dev.is_dir():
                subprocess.run(["xcodebuild", "-showsdks"], check=True,
                               env=dict(os.environ, DEVELOPER_DIR=str(dev)))
    else:
        pins()
