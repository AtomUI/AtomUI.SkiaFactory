"""Read back a specific Linux release on its native GitHub runner."""

import os
from pathlib import Path
import subprocess
import sys

from scripts import package, toolchains, verify
from scripts.actions import artifacts
from scripts.actions.common import ROOT, digest, parse_ref, read, require, workspace, write
from scripts.actions.platform import check_linux_objects
from scripts.targets import archive_name, load_platforms
from tools.download import inspect_archive


def fetch_release(root, rid, ref):
    run_id, _, _ = parse_ref(ref)
    index = artifacts.fetch(ref,"index",root/"index","platform")
    require(not index["missing"] and parse_ref(index["lock"])[0] == run_id, "incomplete input set")
    rows = {r["key"]:r for r in index["packages"]}
    require(set(rows) == {"linux-x64","linux-arm64"}, "expected the Linux group")
    tag = f"build-platform-linux-{run_id}"
    remote = artifacts.api("releases/tags/"+tag)
    require(not remote["draft"] and remote["target_commitish"] == index["producer"], "unrelated release")
    lock = artifacts.fetch(index["lock"],"lock",root/"lock","platform")
    name = archive_name(lock["tag"],load_platforms()[rid])
    item, = [a for a in remote["assets"] if a["name"] == name]
    require(item["digest"] == "sha256:" + rows[rid]["sha256"], "different published digest")
    archive = root / name
    subprocess.run(["gh","release","download",tag,"--pattern",name,"--dir",root,
                    "--repo",os.environ["GITHUB_REPOSITORY"]],check=True)
    require(archive.stat().st_size == item["size"] and digest(archive) == rows[rid]["sha256"],
            "downloaded archive changed")
    print(rid,name,item["size"],item["digest"])


def consume(root,rid):
    archive, = root.glob("*.tar.gz")
    observed = package.inspect_archive(archive)
    index = read(root/"index/candidate-index.json")
    lock = read(root/"lock/batch.json")
    require(observed["sha256"] == next(i["sha256"] for i in index["packages"] if i["key"]==rid),
            "unexpected bytes")
    top=archive.name.removesuffix(".tar.gz")
    inspect_archive(archive,top,root,extracting=True)
    sdk=root/"relocated SDK"
    (root/top).rename(sdk)
    info=read(sdk/"build-info.json")
    require(all(info[k]==lock[k] for k in ("factory_commit","sha","tag","recipe_sha256"))
            and info["rid"]==rid and len(info["targets"])==1,"wrong package identity")
    target,=info["targets"]
    for lib in target["usage"]["libraries"]:
        check_linux_objects(sdk/lib,target["target"]["arch"])
    try:
        check_linux_objects(sdk/target["usage"]["libraries"][0],"arm64" if rid=="linux-x64" else "x64")
    except ValueError as e:
        print("Rejected wrong architecture",e)
    else:
        raise ValueError("incorrect object architecture was accepted")
    policy=read(ROOT/"manifests/toolchains.json")
    tools={k:toolchains.prepare_tool(policy,k,root/"assets",root) for k in ("cmake","ninja","llvm")}
    compiler=Path(tools["llvm"]["components"]["clang++"])
    runtime,=(compiler.parent.parent/"lib").glob("*/libc++.so.1")
    selection=verify.Toolchain(Path(tools["cmake"]["path"]),Path(tools["ninja"]["path"]),compiler,
                               ("-stdlib=libc++","-fuse-ld=lld",f"-Wl,-rpath,{runtime.parent}"))
    identity=verify.Identity.from_files(rid,archive,sdk/"build-info.json")
    result=verify.verify_cpu(sdk,root/"build",selection,identity,(0xFF0000FF,0xFF00FF00))
    require(result["results"][0]["status"]=="passed",str(result))
    subprocess.run([root/"build/consumer"],check=True)
    print("Verified",len(target["usage"]["libraries"]),"libraries",identity)
    write(root/"cpu.json",result)


if __name__ == "__main__":
    root = workspace()
    rid = toolchains.host_key()
    if sys.argv[1] == "fetch":
        fetch_release(root,rid,os.environ["INDEX_REF"])
    else:
        consume(root,rid)
