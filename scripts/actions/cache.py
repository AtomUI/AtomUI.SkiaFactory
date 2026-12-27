"""Use only the consumer snapshot selected by PAT-01, including for independent restores."""

import argparse
import os
import shutil
import tarfile
from dataclasses import replace
from pathlib import Path

from scripts import atomvm_sync, cache_build, cache_catalog

from .common import ROOT, digest, read, require, summary, workspace, write


def sync(operation, revision="", candidate="", offline=False):
    require(operation in {"check", "update", "locked"}, "unknown sync operation")
    require(bool(revision) == (operation == "update"), "only update requires a full source commit")
    require(not offline or operation == "locked", "only locked supports offline mode")
    require(not candidate or operation == "check", "only check accepts a candidate pair")
    update = operation == "update"
    args = argparse.Namespace(
        update=update,
        locked=operation == "locked",
        check=operation == "check",
        offline=offline,
        cache=Path(os.environ["SF_PATCH_CACHE"]),
        mirror=None,
        registry_mirror=None,
        skia_archive=None,
        input=workspace() / "input" if candidate else None,
        output=workspace() / "patches" if update else None,
        commit=revision or None,
        repository=atomvm_sync.SOURCE if update else None,
    )
    if operation != "check" and not offline:
        for name in ("mirror", "registry_mirror", "skia_archive"):
            if value := os.environ.get("SF_" + name.upper()):
                setattr(args, name, Path(value))
    result = atomvm_sync.sync(args)
    summary(f"Consumer {result['commit']} · {result['action']} · {result['lock_sha256']}")
    return result


def inputs(row, root):
    result = sync("locked", offline=os.environ.get("SF_OFFLINE") == "1")
    from .product import prepare
    return prepare(row, root, result)


def produce(row, batch, root, destination):
    from .platform import resources

    root.mkdir()
    resources(root)
    recipe, tools, identity, product, env = inputs(row, root)
    installed = cache_build.build(recipe, tools, root / "work", identity, product=product, environment=env)
    record = root / "work/build-record.json"
    facts = read(record)
    summary(f"vcpkg built {len(facts['packages'])} packages and applied {len(facts['patches'])} Skia patches")
    sealed = cache_build.seal(installed, root / "work/cache", root / "sealed", identity)
    manifest, files = cache_catalog.assemble(
        os.environ["GITHUB_REPOSITORY"],
        identity["identity"]["recipe_commit"],
        batch["factory_commit"],
        row["key"],
        batch["revision"],
        {row["variant"]: (sealed, identity)},
    )
    destination.mkdir()
    for name, path in files.items():
        shutil.copyfile(path, destination / name)
    name = "release-manifest.json"
    sha = write(destination / name, manifest)
    from scripts.atomvm_verify import bindings

    observed = bindings(installed, facts)
    shutil.copyfile(record, destination / record.name)
    from .version_release import cache_name
    bundle = destination / cache_name(batch["tag"], row["key"])
    with tarfile.open(bundle, "w:gz", compresslevel=1) as tar:
        for item in sorted(sealed.rglob("*")):
            if item.is_file():
                tar.add(item, arcname=item.relative_to(sealed).as_posix())
        tar.add(destination / name, arcname=name)
    return {"name": name, "tag": manifest["tag"], "sha256": sha, "size": (destination / name).stat().st_size,
            "recipe_commit": manifest["recipe_commit"], **observed, "download": bundle.name, "download_sha256": digest(bundle), "record_sha256": digest(record)}


def check(directory, row):
    manifest = read(directory / "release-manifest.json")
    cache_catalog.validate_release(manifest)
    require(
        manifest["profile"] == row["key"]
        and list(manifest["variants"]) == [row["variant"]]
        and manifest["repository"] == os.environ["GITHUB_REPOSITORY"],
        "wrong cache scope",
    )
    variant = manifest["variants"][row["variant"]]
    assets = [variant["cache_manifest"], variant["sbom"], *manifest["assets"].values()]
    for asset in assets:
        path = directory / asset["name"]
        require(
            digest(path) == asset["sha256"] and path.stat().st_size == asset["size"],
            f"cache attachment mismatch: {asset['name']}",
        )
    return manifest, [a["name"] for a in assets]


def restore(row, root, directory):
    manifest, _ = check(directory, row)
    require(digest(directory/"build-record.json") == read(directory/"receipt.json")["record_sha256"],
            "cache build evidence mismatch")
    variant = manifest["variants"][row["variant"]]
    recipe, tools, identity, product, env = inputs(row, root)
    require(
        variant["input_digest"] == identity["input_digest"] and variant["features"] == identity["features"],
        "cache input mismatch",
    )
    cache = root / "readonly"
    for name, abi in variant["packages"].items():
        path = cache / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(directory / (abi + ".zip"), path)
    installed = cache_build.build(recipe, tools, root / "restore", identity, restore_cache=cache, environment=env, product=replace(product, previous=directory / "build-record.json"))
    audited = cache_build.seal(installed, cache, root / "audit", identity)
    for name, item in (("cache-manifest.json", "cache_manifest"), ("dependency-sbom.json", "sbom")):
        require(digest(audited / name) == variant[item]["sha256"], f"restored {name} differs")
    return installed
