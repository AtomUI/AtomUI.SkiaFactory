"""Provision the exact .NET wasm-tools workload archives in an isolated SDK tree."""
from pathlib import Path
import os
import shutil
from zipfile import ZipFile

from scripts import fetch, wasm
from .common import digest, require
from .hosted import freeze_sdk


def prepare_web(item, root, cache):
    sdk = root / "emsdk"
    profile = wasm.select_profile(item["sdk"])
    tools = sdk / "upstream"
    em = tools / "emscripten"
    for key, asset in item["packs"].items():
        folder = sdk / key
        with ZipFile(fetch.obtain(asset, cache)) as package:
            for member in package.infolist():
                if not member.filename.startswith("tools/") or member.is_dir():
                    continue
                path = folder / member.filename
                require(path.resolve().is_relative_to(folder), "unexpected tool path")
                path.parent.mkdir(parents=True, exist_ok=True)
                with package.open(member) as source, path.open("xb") as out:
                    shutil.copyfileobj(source, out)
    (sdk / "sdk/tools").rename(tools)
    node = sdk / "node/tools/bin/node"
    sysroot, = (sdk / "cache").rglob("sysroot/include/stdio.h")
    em_cache = sysroot.parents[2]
    for path in [*list((tools / "bin").iterdir()), *list(em.iterdir()), node]:
        if path.is_file():
            path.chmod(0o755)
    config = sdk / ".emscripten"
    config.write_text(f"LLVM_ROOT = '{tools}/bin'\nBINARYEN_ROOT = '{tools}'\nNODE_JS = '{node}'\n")
    version = (em / "emscripten-version.txt").read_text().strip().strip('"')
    require(version == profile.version, "wrong workload compiler")
    paths = {"cc": em / "emcc", "cxx": em / "em++", "ar": em / "emar"}
    native = {key: dict(path=str(path), version=version, sha256=digest(path)) for key, path in paths.items()}
    files = [*paths.values(), tools / "bin/clang", node, sysroot, em / "emscripten-version.txt"]
    env = dict(EM_CACHE=str(em_cache), EM_CONFIG=str(config), EMCC_CORES="1",
               PATH=str(node.parent) + os.pathsep + os.environ["PATH"])
    return freeze_sdk(item, sdk, files, native_tools=native, build_env=env)
