"""Validate two independent catalogues against one trusted vcpkg build."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts import cache_catalog
from scripts.actions.common import digest, fingerprint, read, require, write
from scripts.atomvm_changes import checked_consumer
from tools.download import installation_lock


def consumer_call(checkout, revision, args):
    checked_consumer(checkout,revision)
    result = subprocess.run([sys.executable,"-B","-c",*args],cwd=checkout,
                            env={"PATH":os.environ["PATH"]},capture_output=True,text=True,timeout=600)
    require(not result.returncode,"consumer rejected cache or approval inputs")


def verify_consumer(checkout, revision, directory):
    consumer_call(checkout,revision,[
        "import sys; from pathlib import Path; from tools.dependencies.restore import verify_cache; "
        "verify_cache(Path(sys.argv[1]))", directory])


def generate(checkout, revision, factory, prepared, project, identity, target):
    """Use the producer inventory and original ZIPs, never an installation under review."""
    require(not target.exists() and not target.resolve().is_relative_to(factory.resolve()),"approval path occupied")
    target.parent.mkdir(parents=True,exist_ok=True)
    source = read(identity)
    manifest, entries = cache_catalog.load_metadata(factory/"cache-manifest.json",factory/"dependency-sbom.json")
    require(manifest["packages"] and source["input_digest"],"missing build identity")
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)/"candidate"
        for row in entries.values():
            path = factory/row["path"]
            require(path.resolve().is_relative_to(factory.resolve()) and not path.is_symlink()
                    and digest(path)==row["sha256"],"changed producer ZIP")
            dest = stage/row["path"]
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,dest)
        consumer_call(checkout,revision,[
            "import sys,json; from pathlib import Path; from tools.dependencies.publish import publish_cache; "
            "src,dst,tree,recipe,doc,output=map(Path,sys.argv[1:]); "
            "publish_cache(src,dst,prepared=tree,project_root=recipe,identity=json.loads(doc.read_bytes()),"
            "assets=None,output=output)",stage,target,prepared,project,identity,Path(tmp)/"sbom.json"])
    verify_consumer(checkout,revision,target)


def compare(factory, approved, record, *, expected_record, variant, recipe, patch_lock, dependency_lock):
    """Inputs include the digest from the approved producer, not one derived from a test install."""
    require(factory.resolve()!=approved.resolve() and not factory.is_symlink() and not approved.is_symlink(),
            "mixing metadata directories")
    require(digest(record)==expected_record,"untrusted producer record")
    built=read(record)
    factory_index=factory/"cache-manifest.json"
    manifest, entries=cache_catalog.load_metadata(factory_index,factory/"dependency-sbom.json")
    require(manifest["variant"]==built["variant"]==variant and manifest["input_digest"]==built["factory_input"]
            and manifest["features"]==built["features"] and built["exit"]==0,"wrong build or variant")
    consumer_index=approved/"cache-manifest.json"
    other=read(consumer_index)
    sbom_path=approved/"dependency-sbom.json"
    require(other["sbom_sha256"]==digest(sbom_path) and other["schema_version"]==1, "consumer SBOM digest mismatch")
    sbom=read(sbom_path)
    require(sbom["input_digest"]==built["product_input"] and sbom["schema_version"]==1,"wrong consumer input")
    catalog=other["cache_files"]
    require(catalog=={v["path"]:v["sha256"] for v in entries.values()},"wrong cache file map")
    expected={*catalog, "cache-manifest.json","dependency-sbom.json"}
    for root in (factory,approved):
        actual={f.relative_to(root).as_posix() for f in root.rglob("*") if not f.is_dir() or f.is_symlink()}
        require(actual==expected and all(not (root/n).is_symlink() for n in expected),"extra or missing cache file")
    components=read(factory/"dependency-sbom.json")["packages"]
    controls={row["abi"]:row["control"] for row in components}
    seen=set()
    for row in sbom["packages"]:
        abi=row["abi"]
        require(abi in entries and abi not in seen,"wrong or repeated ABI")
        seen.add(abi)
        pkg=entries[abi]
        key=row["name"]+":"+row["triplet"]
        require(key in built["packages"],"unknown package")
        original=built["packages"][key]
        core,=[entry for entry in controls[abi] if "Feature" not in entry]
        features=sorted(entry["Feature"] for entry in controls[abi] if "Feature" in entry)
        require(all(pkg[k]==row[k] for k in ("name","version","triplet","abi"))
                and core.get("Port-Version","0")==row["port_version"] and original["abi"]==abi
                and features==sorted(row["features"])==original["features"]
                and row["cache_file"]==pkg["path"]
                and row["cache_sha256"]==pkg["sha256"]==original["sha256"],"mismatched package identity")
        for folder in (factory,approved):
            path=folder/pkg["path"]
            require(path.stat().st_size==pkg["size"] and digest(path)==pkg["sha256"],"ZIP bytes differ")
    require(seen==entries.keys() and len(seen)==len(built["packages"]),"incomplete inventory")
    return dict(variant=variant, recipe=recipe, patch_lock=patch_lock, dependency_lock=dependency_lock,
                factory=digest(factory_index),consumer=digest(consumer_index),record=expected_record,
                factory_input=built["factory_input"],product_input=built["product_input"],
                packages={k:e["sha256"] for k,e in entries.items()})


def shared(records):
    assets={}
    for record in records:
        for abi,sha in record["packages"].items():
            require(assets.setdefault(abi,sha)==sha, f"conflicting ZIP for ABI {abi}")
    return assets


def switch(root, approval, approved_digest, restore):
    """Verify a fresh installation before moving a single pointer for all approved inputs."""
    require(fingerprint(approval)==approved_digest,"unapproved rollback combination")
    root.mkdir(exist_ok=True,parents=True)
    with installation_lock(root):
        with TemporaryDirectory(dir=root) as tmp:
            folder=Path(tmp)
            restored=restore(approval,folder/"install")
            require(restored==approval,"restored a different release")
            path=folder/"active.json"
            write(path,approval)
            os.replace(path,root/"active.json")
