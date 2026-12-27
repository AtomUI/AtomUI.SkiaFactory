"""Propose GN source pins from the consumer's immutable upstream archive, without editing the lock."""

import hashlib
import json
import re
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from scripts import fetch, resolve
from .common import ROOT, digest, read, require, workspace


def dependencies(text):
    return {name: (url.removesuffix(".git"), rev) for name, url, rev in re.findall(
        r"""['"]third_party/externals/([^'"]+)['"]\s*:\s*['"](https://[^'"]+)@([a-f0-9]{40})['"]""", text)}


def propose():
    root = workspace()
    pin = read(ROOT / "manifests/atomvm/patches.lock.json")["skia_source"]
    archive = fetch.obtain_skia(pin, root / "cache")
    resolve.verify_archive(archive, pin)
    profile = read(ROOT / "profiles/linux-x64.json")
    prefix = "skia-" + pin["commit"] + "/"
    with tarfile.open(archive) as source:
        def member(name):
            with source.extractfile(prefix + name) as stream:
                return stream.read()

        hashes = {key: hashlib.sha256(member(key)).hexdigest() for key in profile["source_identity"]}
        deps = dependencies(member("DEPS").decode())
        require(profile["gn_tool"]["revision"].encode() in member("bin/fetch-gn"), "review GN revision")
        core = member("include/third_party/vulkan/vulkan/vulkan_core.h").decode()
        vulkan = re.search(r"#define VK_HEADER_VERSION (\d+)", core)[1]
        print("SOURCE-PINS", json.dumps(hashes))
        print("VULKAN-PIN", deps["vulkan-headers"][1], vulkan)
        for name in profile["headers"]["required"] + profile["headers"]["other"]:
            if prefix + name not in source.getnames():
                print("HEADER-REVIEW", name)

    for key, asset in profile["dependencies"].items():
        repo, rev = deps[key]
        url = repo + "/+archive/" + rev + ".tar.gz"
        if rev == asset["revision"] and url == asset["url"]:
            continue
        require(re.fullmatch(r"https://[a-z0-9-]+\.googlesource\.com/.+", repo), "unexpected Gitiles origin")
        with tempfile.NamedTemporaryFile(dir=root) as output:
            with fetch.open_asset(asset | {"url": url}, lambda u: urlopen(u, timeout=90)) as response:
                fetch.canonical_gitiles_tar(response, output)
            output.flush()
            with tarfile.open(output.name) as archive:
                names = set(archive.getnames())
                licenses = [path for path in asset["licenses"] if path in names]
                require(licenses, f"missing license for {key}")
                print("DEPENDENCY-PIN", key, json.dumps(dict(url=url, revision=rev, licenses=licenses,
                                                           sha256=digest(Path(output.name)))))


if __name__ == "__main__":
    propose()
