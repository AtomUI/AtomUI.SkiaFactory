"""Use only the consumer snapshot selected by PAT-01, including for independent restores."""

import argparse
import os
import shutil
from pathlib import Path

from scripts import atomvm_sync, cache_build, cache_catalog, cache_recipe, toolchains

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
    snapshot = Path(result["snapshot"])
    lock = read(ROOT / "manifests/atomvm/patches.lock.json")
    settings = read(ROOT / row["profile"])
    require(
        settings["profile"] == row["key"]
        and settings["variant"] == row["variant"]
        and settings["lock_sha256"] == result["lock_sha256"],
        "unexpected cache recipe or lock",
    )
    selection = lock["profiles"][row["key"]]
    require(selection["variant"] == row["variant"], "wrong consumer variant")
    recipe = root / "recipe"
    shutil.copytree(snapshot / "recipe", recipe)
    recipe.chmod(0o700)  # The snapshot is read-only. Only the job-local copy gets recipe.json.
    patches = [{"path": p["path"], "sha256": p["sha256"]} for p in lock["patches"]["skia"]]
    require([p["path"] for p in patches] == lock["selections"]["product"], "wrong patch order")
    spec = dict(
        settings["recipe"],
        schema_version=1,
        recipe_commit=result["commit"],
        host_triplet=selection["host_triplet"],
        target_triplet=selection["target_triplet"],
        skia_source=dict(lock["skia_source"], patches=patches),
        variants={row["variant"]: selection["features"]},
    )
    write(recipe / "recipe.json", spec)
    tools = Path(os.environ["SKIAFACTORY_VCPKG_ROOT"])
    identity = cache_recipe.freeze(
        recipe,
        tools,
        row["variant"],
        read(os.environ["SF_OBSERVED_ENV"]),
        compiler=os.environ["CXX"],
        host=toolchains.host_key(),
        skia_archive=snapshot / "skia.tar.gz",
    )
    return recipe, tools, identity


def produce(row, batch, root, destination):
    from .platform import resources

    root.mkdir()
    resources(root)
    recipe, tools, identity = inputs(row, root)
    installed = cache_build.build(recipe, tools, root / "work", identity)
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
    return {"name": name, "tag": manifest["tag"], "sha256": sha, "size": (destination / name).stat().st_size}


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
    variant = manifest["variants"][row["variant"]]
    recipe, tools, identity = inputs(row, root)
    require(
        variant["input_digest"] == identity["input_digest"] and variant["features"] == identity["features"],
        "cache input mismatch",
    )
    cache = root / "readonly"
    for name, abi in variant["packages"].items():
        path = cache / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(directory / (abi + ".zip"), path)
    installed = cache_build.build(recipe, tools, root / "restore", identity, restore_cache=cache)
    audited = cache_build.seal(installed, cache, root / "audit", identity)
    for name, item in (("cache-manifest.json", "cache_manifest"), ("dependency-sbom.json", "sbom")):
        require(digest(audited / name) == variant[item]["sha256"], f"restored {name} differs")
    return installed
