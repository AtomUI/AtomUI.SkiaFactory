"""Link a packaged browser sample against only its matching .NET workload on Actions."""
import os
from pathlib import Path
import subprocess
import sys

from scripts import package, wasm
from scripts.targets import archive_name, load_platforms
from tools.download import inspect_archive
from . import artifacts, matrix, platform
from .common import digest, parse_ref, read, require, workspace
from .web_sdk import prepare_web


def fetch(root, rid, ref):
    run = parse_ref(ref)[0]
    require(artifacts.api(f"actions/runs/{run}")["head_branch"] == artifacts.api("")["default_branch"],
            "expected main-branch artifacts")
    index = artifacts.fetch(ref, "index", root / "index", "platform")
    entry, = [pkg for pkg in index["packages"] if pkg["key"] == rid]
    require(parse_ref(entry["ref"])[0] == run and parse_ref(index["lock"])[0] == run, "mixed runs")
    lock = artifacts.fetch(index["lock"], "lock", root / "lock", "platform")
    receipt = artifacts.fetch(entry["ref"], "package", root / "input", "platform")
    expected = archive_name(lock["tag"], load_platforms()[rid])
    archive = root / "input" / expected
    require(receipt["lock"] == index["lock"] and receipt["key"] == rid and receipt["name"] == expected
            and receipt["sha256"] == entry["sha256"] == digest(archive), "foreign WebAssembly package")


def link(root, rid):
    row, = matrix.select(rid)
    spec = platform.load_profile(row)
    platform.validate_profile(row, spec)
    archive, = (root / "input").glob("*.tar.gz")
    info = package.inspect_archive(archive)
    require(info["sha256"] == read(root / "input/receipt.json")["sha256"], "archive changed")
    top = archive.name.removesuffix(".tar.gz")
    inspect_archive(archive, top, root, extracting=True)
    sample = root / top / "examples/minimal"
    expected = {**spec["samples"], **{Path(name).name: sha for name, sha in spec["common_samples"].items()}}
    for name, sha in expected.items():
        require(digest(sample / name) == sha, f"sample input differs: {name}")
    item = prepare_web(spec, root, root / "downloads")
    sdk = root / "emsdk"
    wasm.plan(wasm.select_profile(spec["sdk"]), sdk, root / "probe")
    env = {**item["build_env"], "HOME": str(root)}
    env["PATH"] = str(sdk / "upstream/emscripten") + os.pathsep + env["PATH"]
    subprocess.run(["bash", "build.sh"], cwd=sample, env=env, check=True, timeout=600)
    require((sample / "drawing.js").stat().st_size and (sample / "drawing.wasm").read_bytes()[:4] == b"\0asm",
            "sample did not produce a WebAssembly application")
    print(f"{rid} linked with the original {info['sha256']} archive")


if __name__ == "__main__":
    root = workspace()
    rid = "browser-wasm-emscripten-" + os.environ["VERSION"]
    if sys.argv[1] == "fetch":
        fetch(root, rid, os.environ["INDEX_REF"])
    else:
        link(root, rid)
