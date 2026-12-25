"""Bind an external recipe and a verified consumer identity to the original vcpkg project."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from scripts import cache_build, cache_recipe
from scripts.atomvm_patches import PORTS, REGISTRY, TRIPLETS
from scripts.resolve import digest

read = cache_recipe._read
fingerprint = cache_recipe._identity


def require(value, message):
    if not value:
        raise ValueError(message)


def consumer_digest(doc):
    # The consumer includes spaces between JSON fields, unlike the factory lock.
    data = {k: v for k, v in doc.items() if k != "input_digest"}
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def host_identity(report):
    data = {
        "os": report["os"], "glibc": report["glibc"]["version"],
        "packages": {k: v["version"] for k, v in report["packages"].items() if v.get("vcpkg_consumers")},
    }
    require(fingerprint(data) == report["identity_sha256"], "host report version mismatch")
    return dict(data, identity_sha256=report["identity_sha256"])


def file_map(root):
    result = {}
    for path in root.rglob("*"):
        require(not path.is_symlink(), f"linked product input: {path.name}")
        if path.is_file():
            result[path.relative_to(root).as_posix()] = digest(path)
    return result


def collect_patches(work, triplet, patches, log, status):
    """Read the pinned vcpkg helper's ordered application output and per-patch git logs."""
    directory = work / "buildtrees/skia"
    expected = [p["path"].removeprefix(PORTS + "/skia/") for p in patches]
    lines = re.findall(r"^-- Applying patch (.+)$", log, re.MULTILINE)
    names = [Path(s).as_posix() for s in lines if Path(s).name in {Path(x).name for x in expected}]
    records = []
    for i, (patch, name) in enumerate(zip(patches, expected)):
        path = directory / f"patch-{triplet}-{i}-err.log"
        actual = names[i] if i < len(names) else "missing"
        details = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        changes = re.findall(r"^Applied patch (.+?) cleanly\.$", details, re.MULTILINE)
        if actual != name or not changes or re.search(r"(?im)^(error:|skipped patch|reversed patch)", details):
            raise ValueError(f"skia:{triplet} patch {i+1} {patch['path']} expected {name} applied once, "
                             f"got {actual}, changed {len(changes)}, vcpkg exit {status}")
        records.append(dict(order=i+1, path=patch["path"], sha256=patch["sha256"], files=changes, exit=0))
    require(names == expected, f"skia:{triplet} duplicate or reordered patches")
    require(len(list(directory.glob(f"patch-{triplet}-*-err.log"))) == len(expected),
            "unexpected number of patch logs")
    return records


@dataclass(frozen=True)
class Product:
    recipe: Path
    identity: Path
    host_report: Path | None = None
    clang_cl_root: Path | None = None
    archive: Path | None = None
    previous: Path | None = None
    triplet_dir = TRIPLETS

    def bind(self, root, spec, variant, features):
        require(not self.recipe.resolve().is_relative_to(root) and not (root/"recipe.json").exists(),
                "product recipe must stay outside the consumer project")
        doc = read(self.identity)
        require(consumer_digest(doc) == doc["input_digest"], "consumer identity mismatch")
        derived = read(self.recipe)
        require(digest(self.identity) == derived["identity_sha256"], "identity bytes changed")
        require(doc["profile_id"] == derived["profile_id"] and doc["project"]["kind"] == "root",
                "wrong consumer profile")
        require(variant in derived["variants"] and sorted(features) == sorted(derived["variants"][variant]),
                "unexpected product features")
        config = spec["vcpkg_configuration"]
        require(doc["registry"] == config["default-registry"]
                and doc["registry"]["repository"] == REGISTRY and not config.get("registries")
                and config["overlay-ports"] == [PORTS], "unexpected registry or overlay")
        require(doc["triplet"] == spec["target_triplet"] and doc["host_triplet"] == spec["host_triplet"],
                "product triplet mismatch")
        require(doc["tool"]["sha256"] == spec["tool"]["exe_sha256"]
                and doc["tool"]["revision"] == spec["tool"]["revision"], "unapproved product vcpkg")
        require(doc["project"]["ports"] == file_map(root / PORTS), "product port files changed")
        inputs = doc["inputs"]
        mandatory = {"vcpkg.json", "vcpkg-configuration.json", "cmake/toolchains/native.cmake",
                     f"{TRIPLETS}/{doc['triplet']}.cmake", f"{TRIPLETS}/{doc['host_triplet']}.cmake"}
        mandatory.update(f"{TRIPLETS}/{p.name}" for p in (root/TRIPLETS).glob("AtomVM*.cmake"))
        if doc["profile_id"].startswith("linux-"):
            mandatory.add("cmake/toolchains/linux-clang.cmake")
        if doc["profile_id"].startswith("windows-"):
            mandatory.update("cmake/toolchains/"+x for x in ("windows-msvc.cmake", "windows-msvc-pins.cmake"))
        require(mandatory <= inputs.keys(), "missing chainload or triplet input")
        for name, sha in inputs.items():
            file = root / name
            require(file.resolve().is_relative_to(root) and file.resolve() == file and digest(file) == sha,
                    f"changed product input {name}")
            if name.endswith(".cmake"):
                require("VCPKG_DISABLE_COMPILER_TRACKING" not in file.read_text(encoding="utf-8"),
                        f"compiler tracking disabled in {name}")
        for name in ("vcpkg.json", "vcpkg-configuration.json"):
            require(doc["project"]["files"][name] == inputs[name], f"{name} differs from consumer")
        for name, item in doc["tools"].items():
            require(digest(Path(item["path"])) == item["sha256"], f"tool changed: {name}")
        require(doc["tools"]["CXX"]["sha256"] == spec["compiler_sha256"], "wrong compiler")
        extra = {}
        if doc["profile_id"].startswith("linux-"):
            require(self.host_report and not self.host_report.is_symlink()
                    and digest(self.host_report) == derived["report_sha256"]
                    and host_identity(read(self.host_report)) == doc["host_system"], "wrong host report")
            extra["report"] = derived["report_sha256"]
        elif doc["profile_id"].startswith("windows-"):
            require(self.clang_cl_root and self.clang_cl_root.is_dir()
                    and Path(doc["tools"]["CXX"]["path"]).resolve().is_relative_to(self.clang_cl_root.resolve()),
                    "wrong clang-cl root")
        return dict(input_digest=doc["input_digest"], lock_sha256=derived["lock_sha256"],
                    recipe_sha256=digest(self.recipe), **extra)

    def environment(self, root, identity, env, restore):
        spec = identity["identity"]
        variant = identity["variant"]
        require(self.bind(root, spec, variant, identity["features"]) == spec["product"],
                "product identity drift")
        doc = read(self.identity)
        require(restore is None or self.previous, "restore requires original build record")
        result = {"ATOMVM_DEPENDENCY_IDENTITY": str(self.identity)}
        for name, sha in read(self.recipe).get("host_tools", {}).items():
            require(name in ("CMAKE_MAKE_PROGRAM", "PKG_CONFIG") and name in env
                    and digest(Path(env[name])) == sha, f"wrong host tool: {name}")
            result[name] = env[name]
        if doc["profile_id"].startswith("linux-"):
            result["ATOMVM_HOST_SYSTEM_REPORT"] = str(self.host_report)
            if "libc++" in doc["tools"]:
                result["LD_LIBRARY_PATH"] = str(Path(doc["tools"]["libc++"]["path"]).parent)
        elif doc["profile_id"].startswith("windows-"):
            result["ATOMVM_CLANG_CL_ROOT"] = str(self.clang_cl_root)
        for key in ("CC", "CXX", "CMAKE_CXX_COMPILER", "CMAKE_CXX_COMPILER_CLANG_SCAN_DEPS",
                    "CFLAGS", "CXXFLAGS", "LDFLAGS", "SDKROOT", "MACOSX_DEPLOYMENT_TARGET"):
            expected = doc["environment"].get(key, "")
            require(env.get(key, "") == expected, f"product flag or tool drift: {key}")
            if expected:
                result[key] = expected
        return result

    def prepare_downloads(self, work, restore):
        if self.archive and restore is None:
            source = read(self.recipe)["skia_source"]
            require(digest(self.archive) == source["archive_sha256"], "changed Skia archive")
            downloads = work / "downloads"
            downloads.mkdir()
            shutil.copyfile(self.archive, downloads / f"google-skia-{source['commit']}.tar.gz")

    def install(self, command, env, root, work, identity, restore):
        spec = identity["identity"]
        triplet = spec["target_triplet"]
        patches = (spec["skia_source"] or {}).get("patches", [])
        log_path = work / "install.log"
        try:
            with log_path.open("w", encoding="utf-8") as log:
                result = subprocess.run(command, cwd=root, env=env, stdout=log,
                                        stderr=subprocess.STDOUT, timeout=18000)
            output = log_path.read_text(encoding="utf-8", errors="replace")
            if result.returncode:
                failed = re.findall(r"^error: building ([a-z0-9-]+)(?:\[.*?\])?:",output,re.MULTILINE)
                if failed and failed[-1] == "vulkan-loader":
                    # The public registry loader has no consumer patch sources.
                    logs = (work/"buildtrees/vulkan-loader").glob("*.log")
                    for file in sorted(logs):
                        details = file.read_text(encoding="utf-8", errors="replace")
                        if re.search(r"(?i)error:|fatal error|not found|failed:|missing:|cmake error",details):
                            print(file.name, details[-2800:], flush=True)
                for line in output.splitlines():
                    if line.startswith(("error:", "CMake Error", "Building ", "See logs for more information at:",
                                        "  Command failed:", "  Error code:", "  Failed to download")):
                        print(line[:300], flush=True)
                if not re.search(r"^Building skia(\[.*\])?:", output, re.MULTILINE):
                    raise ValueError(f"vcpkg install {triplet} exited {result.returncode} before Skia")
            observed = []
            if patches and restore is None:
                observed = collect_patches(work, triplet, patches, output, result.returncode)
                require("-- Extracting source " in output, f"{triplet}: missing fresh source extraction")
            require(result.returncode == 0, f"vcpkg install {triplet} exited {result.returncode}")
            installed = work / "installed"
            packages = cache_build._inventory(installed)
            entries = {}
            for package in packages:
                folder = restore or work / "cache"
                archive = folder / package.abi[:2] / (package.abi + ".zip")
                entries[package.name + ":" + package.triplet] = {
                    "abi": package.abi, "sha256": digest(archive),
                    "features": sorted(x["Feature"] for x in package.fields if "Feature" in x),
                }
            record = dict(factory_input=identity["input_digest"], product_input=spec["product"]["input_digest"],
                          variant=identity["variant"], features=identity["features"], packages=entries,
                          patches=observed, exit=result.returncode)
            if restore is not None:
                original = read(self.previous)
                require(all(record[k] == original[k] for k in record if k != "patches"),
                        "cache has no matching original ABI and build record")
                require([{k:p[k] for k in ("path","sha256")} for p in original["patches"]] == patches,
                        "restored ZIP patch identity mismatch")
                record.update(patches=original["patches"], restored_from=digest(self.previous))
            cache_build._json(work / "build-record.json", record)
            return installed
        except (ValueError, OSError, subprocess.SubprocessError):
            (work / "FAILED").touch()
            raise
