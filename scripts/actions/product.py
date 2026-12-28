"""Prepare only the tools and identity required for a locked consumer build in Actions."""

import os
import shlex
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

from scripts import atomvm_build, cache_recipe, fetch, toolchains
from scripts.actions.common import ROOT, digest, read, require, write, workspace
from scripts.atomvm_patches import TRIPLETS


def announce(message):
    print(message, flush=True)


def prepare_pkgconf(root, env):
    # Older pkgconf interprets the consumer's depth=1 as an empty dependency graph.
    spec = read(ROOT / "manifests/atomvm/ci-tools.json")["pkgconf"]
    package = fetch.obtain(spec, root / "assets")
    prefix = root / "pkgconf"
    with tarfile.open(package) as tar:
        tar.extractall(prefix, filter="data")
    source = prefix / ("pkgconf-" + spec["version"])
    for command in (["./configure", "--prefix=" + str(prefix), "--disable-shared", "--enable-static"],
                    ["make", "-j2", "install"]):
        subprocess.run(command, cwd=source, env=env, check=True, stdout=subprocess.DEVNULL, timeout=240)
    exe = prefix / "bin/pkgconf"
    alias = prefix / "bin/pkg-config"
    if not alias.exists():
        alias.symlink_to(exe.name)
    env["PATH"] = str(alias.parent) + os.pathsep + env["PATH"]
    env["PKG_CONFIG"] = str(alias)
    require(subprocess.check_output([alias, "--version"], text=True, env=env).strip() == spec["version"],
            "unapproved pkgconf")
    flags = subprocess.check_output([alias, "--maximum-traverse-depth=1", "--cflags-only-I", "freetype2"],
                                   env=dict(env, PKG_CONFIG_LIBDIR="/usr/lib/x86_64-linux-gnu/pkgconfig"), text=True)
    require("-I/usr/include/freetype2" in flags.split(), "missing direct FreeType headers")


def vcpkg_root(root, policy, bundle):
    """Materialize the approved standalone bundle without changing a runner installation."""
    archive = fetch.obtain(bundle, root / "assets")
    dest = root / "vcpkg-root"
    dest.mkdir()
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter="data")
    config, = dest.rglob("scripts/buildsystems/vcpkg.cmake")
    dest = config.parents[2]
    record = toolchains.prepare_tool(policy, "vcpkg", root / "assets", root)
    shutil.copy2(record["path"], dest / Path(record["path"]).name)
    return dest


def provision(root, consumer, profile_id, settings):
    policy = read(ROOT / "manifests/toolchains.json")
    manifest = read(consumer / "tools/dev_env/manifest.json")
    profile = manifest["profiles"][profile_id]
    if profile["os"] == "windows":
        require(os.environ.get("VSCMD_VER") == profile["vs"],
                f"required Visual Studio {profile['vs']}, got {os.environ.get('VSCMD_VER')}")
    source = manifest["sources"]["vcpkg_bundle"]
    version = policy["tools"]["vcpkg"]["exact"]
    require(source["version"] == version, "consumer vcpkg version mismatch")
    bundle = dict(url=f"https://github.com/microsoft/vcpkg-tool/releases/download/{version}/"
                      + source["assets"][profile_id], sha256=source["sha256"])
    tools = vcpkg_root(root, policy, bundle)
    announce("Verified vcpkg binary and standalone bundle")
    intel = settings["profile"] == "macos-x64"
    names = ("ninja", "cmake") if intel else ("ninja", "cmake", "llvm")
    paths = {name: Path(toolchains.prepare_tool(policy, name, root / "assets", root)["path"]) for name in names}
    actual = {}
    if intel:
        from .cache_toolchains import intel_xcode
        require(settings["toolchain"] == {"compiler": "apple-clang", "source": "selected-xcode",
                                         "architecture": "x86_64"}, "unexpected Intel toolchain")
        paths["llvm"], actual = intel_xcode(profile)
    llvm_bin = paths["llvm"].parent
    env = {"PATH": os.pathsep.join([*(str(path.parent) for path in paths.values()), os.environ["PATH"]]),
           "CC": str(llvm_bin / "clang"), "CXX": str(llvm_bin / "clang++"),
           "CMAKE_CXX_COMPILER": str(llvm_bin / "clang++"), "CMAKE_MAKE_PROGRAM": str(paths["ninja"]),
           "CXXFLAGS": "-stdlib=libc++", "LDFLAGS": "-stdlib=libc++ -fuse-ld=lld",
           "VCPKG_DISABLE_METRICS": "1", "VCPKG_ROOT": str(tools), "HOME": str(root)}
    if profile["os"] == "linux":
        runtime, = (llvm_bin.parent / "lib").glob("*/libc++.so.1")
        env["LD_LIBRARY_PATH"] = str(runtime.parent)
        prepare_pkgconf(root, env)
    elif profile["os"] == "macos":
        expected = profile["xcode"]
        developer = Path(f"/Applications/Xcode_{expected}.app/Contents/Developer")
        require(developer.is_dir(), f"required Xcode {expected} is absent on this runner")
        env["DEVELOPER_DIR"] = str(developer)
        def xcrun(*args):
            return subprocess.check_output(["xcrun", "--sdk", "macosx", *args], env=env,text=True).strip()
        require(xcrun("--show-sdk-version") == profile["sdk"], "macOS SDK differs from consumer lock")
        sdk = Path(xcrun("--show-sdk-path"))
        env.update(SDKROOT=str(sdk), MACOSX_DEPLOYMENT_TARGET=profile["deployment_target"],
                   CXXFLAGS=("" if intel else "--no-default-config ") + "-nostdinc++ -isystem " + shlex.quote(str(sdk/"usr/include/c++/v1")),
                   LDFLAGS="-fuse-ld="+shlex.quote(xcrun("--find","ld")))
    elif profile["os"] == "windows":
        from scripts.cache_build import _ENV_FIELDS
        keys = {k.upper() for k in _ENV_FIELDS} | {"VSCMD_VER","WINDOWSSDKVERBINPATH"}
        env.update({k:v for k,v in os.environ.items() if k.upper() in keys and k.upper()!="PATH"})
        env.pop("CMAKE_CXX_COMPILER")
        env.pop("LDFLAGS")
        env.pop("CXXFLAGS")
        env.update(CC=str(paths["llvm"]), CXX=str(paths["llvm"]), ATOMVM_CLANG_CL_ROOT=str(llvm_bin.parent))
        require(env.get("VSCMD_VER")==profile["vs"], f"required Visual Studio {profile['vs']}, got {env.get('VSCMD_VER')}")
    else:
        raise ValueError("unsupported product host")
    return env, tools, paths["cmake"], actual


def prepare(row, root, result):
    """Run the pinned consumer checker separately from credentialed source acquisition."""
    snapshot = Path(result["snapshot"])
    lock = read(ROOT / "manifests/atomvm/patches.lock.json")
    settings = read(ROOT / row["profile"])
    require(result["candidate"] is False and settings["profile"] == row["key"]
            and settings["variant"] == row["variant"] and settings["lock_sha256"] == result["lock_sha256"],
            "unexpected product or patch lock")
    require(lock["skia_source"]["milestone"] == settings["recipe"]["milestone"], "wrong Skia milestone")
    consumer = Path(os.environ["SF_MIRROR"]).resolve(strict=True)
    require(subprocess.check_output(["git", "-C", consumer, "rev-parse", "HEAD"], text=True).strip()
            == result["commit"], "checker revision mismatch")
    require(not subprocess.check_output(["git", "-C", consumer, "status", "--porcelain", "--untracked-files=all"]),
            "consumer checkout has unreviewed changes")
    profile_id = settings["profile_id"]
    profile = lock["profiles"][row["key"]]
    require(profile["variant"] == row["variant"], "variant mismatch")
    require(row["key"].removesuffix("-tsan") == toolchains.host_key(), "product host architecture mismatch")
    recipe = snapshot / "recipe"
    actual = {}
    if row["key"] == "windows-x64":
        from .cache_toolchains import windows_recipe
        consumer, actual = windows_recipe(consumer, recipe, root, settings)
        recipe = consumer
    env, tools, cmake, mac = provision(root, consumer, profile_id, settings)
    actual.update(mac)
    if actual:
        announce(f"Selected {row['key']} cache toolchain: {actual}")
    env.update(VCPKG_HOST_TRIPLET=profile["host_triplet"], VCPKG_TARGET_TRIPLET=profile["target_triplet"])
    identity, report = root / "consumer.json", root / "host.json"
    announce("Checking consumer tool, registry, triplets, compiler, ABI and host versions")
    command = [sys.executable, "-B", "-m", "tools.dependencies.dependencies", "check-inputs",
               "--root", consumer, "--tool", tools / ("vcpkg.exe" if os.name == "nt" else "vcpkg"), "--scripts-root", tools, "--cmake", cmake,
               "--profile", profile_id, "--overlay-triplets", consumer / TRIPLETS,
               "--output", identity, "--host-report", report]
    proc = subprocess.run(command, cwd=consumer, env=env, text=True, capture_output=True, timeout=240)
    if proc.returncode:
        # The checkout is private. Keep source code and full diagnostics off the public log.
        lines = [line[:250] for line in (proc.stderr+proc.stdout).splitlines()
                 if "ATOMVM_" in line or "Error:" in line or "error " in line.lower()]
        raise ValueError(f"consumer check failed ({proc.returncode}): " + " ".join(lines[:5]))
    doc = read(identity)
    host = atomvm_build.host_identity(read(report)) if profile_id.startswith("linux-") else None
    require(host == doc["host_system"], "host system projection differs")
    observed = dict(sdk=profile_id, toolset=doc["cmake_tool"]["version"], crt=host["glibc"] if host else ("MSVC" if os.name=="nt" else "Darwin"),
                    stdlib="msvc-stl" if os.name=="nt" else "libc++",
                    system_dependencies=host["packages"] if host else {})
    if row["key"] == "windows-x64":
        verified = doc["windows_toolchain"]
        require(verified["visual_studio"]["version"] == actual["vs"]
                and verified["toolset"]["version"] == actual["toolset"]
                and verified["sdk"] == {"version": actual["sdk"], "servicing": actual["servicing"]},
                "effective Windows SDK or compiler differs from the isolated recipe")
        actual.update(compiler="clang-cl " + verified["llvm"]["version"], arch="x64")
    if actual:
        actual["compiler_sha256"] = digest(Path(env["CXX"]))
        observed["hosted_toolchain"] = actual
    patches = [dict(path=p["path"], sha256=p["sha256"]) for p in lock["patches"]["skia"]]
    require([p["path"] for p in patches] == lock["selections"]["product"], "wrong patch order")
    recipe_file = root / "recipe.json"
    write(recipe_file, dict(schema_version=1, recipe_commit=lock["commit"], profile_id=profile_id,
          host_tools={key:digest(Path(env[key])) for key in ("CMAKE_MAKE_PROGRAM","PKG_CONFIG") if key in env},
          host_triplet=profile["host_triplet"], target_triplet=profile["target_triplet"],
          compiler_sha256=digest(Path(env["CXX"])), tool_scripts_sha256=cache_recipe.tree_digest(tools/"scripts"),
          environment=observed, system_dependencies={name:"system" for name in observed["system_dependencies"]},
          variants={row["variant"]:profile["features"]}, skia_source=dict(lock["skia_source"], patches=patches),
          lock_sha256=result["lock_sha256"], report_sha256=digest(report) if host else None, identity_sha256=digest(identity)))
    product = atomvm_build.Product(recipe_file, identity, host_report=report if host else None,
             clang_cl_root=Path(env["ATOMVM_CLANG_CL_ROOT"]) if "ATOMVM_CLANG_CL_ROOT" in env else None,
             archive=snapshot / "skia.tar.gz")
    frozen = cache_recipe.freeze(recipe, tools, row["variant"], observed, compiler=env["CXX"],
                                 host=toolchains.host_key(), skia_archive=product.archive, product=product)
    announce(f"Prepared m{lock['skia_source']['milestone']} with {len(patches)} ordered Skia patches")
    return recipe, tools, frozen, product, env


if __name__ == "__main__":
    root = workspace()
    metadata = read(ROOT / "manifests/toolchains.json")
    bundle = read(ROOT / "manifests/atomvm/ci-tools.json")
    tools = vcpkg_root(root, metadata, bundle)
    print(f"SKIAFACTORY_VCPKG_ROOT={tools}")
