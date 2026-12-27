"""Build the selected slices in private trees and package actual Ninja outputs."""

import os
import re
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

from scripts import build, fetch, package, resolve, toolchains, wasm, workspace
from scripts.targets import load_platforms, validate_targets

from .common import ROOT, digest, fingerprint, read, require, write


def load_profile(row):
    profile = read(ROOT / row["profile"])
    if "family" in profile:
        from .hosted import expand
        return expand(profile)
    if "shared_profile" not in profile:
        return profile
    require(profile["shared_profile"] == "linux-x64" and row["key"] in {"linux-arm64","android-arm64","android-x64"},
            "invalid shared platform recipe")
    common = read(ROOT / "profiles/linux-x64.json")
    common["settings"]["instruction_set"] = profile.pop("instruction_set")
    common["usage"]["requires"][0] = profile.pop("requirement")
    if profile["target_args"]["target_cpu"] == "arm64":
        common["usage"]["defines"].remove("SK_ENABLE_AVX512_OPTS")
    if row["key"].startswith("android-"):
        common.pop("sysroot")
        # Skia's skia_public GN config sets the red channel shift only for Linux.
        common["usage"]["defines"].remove("SK_R32_SHIFT=16")
        common["usage"]["defines"].append("SK_FONTMGR_ANDROID_NDK_AVAILABLE")
        common["toolchains"]["profile"] = "android"
        common["toolchains"].pop("llvm_version", None)
        common["abi"].update(standard_library="libc++", crt="Bionic")
        common["usage"].update(compile=["-std=c++20"], link=["-landroid","-llog","-ldl","-lm"],
                               requires=[common["usage"]["requires"][0], "NDK "+profile["sdk"], "libc++_shared.so"])
        common["samples"] = {k:v for k,v in common["samples"].items() if k in ("drawing.hpp","main.cpp")}
    return {**common, **profile}


def check_linux_objects(library, arch):
    expected = {"arm64": "AArch64", "x64": "Advanced Micro Devices X86-64"}[arch]
    data = subprocess.check_output(["readelf", "--file-header", "--wide", library],
                                   text=True, env={"PATH":os.environ["PATH"], "LC_ALL":"C"})
    machines = re.findall(r"^\s*Machine:\s*(.+)$", data, re.MULTILINE)
    classes = re.findall(r"^\s*Class:\s*(.+)$", data, re.MULTILINE)
    require(machines and set(machines) == {expected} and len(classes) == len(machines)
            and set(classes) == {"ELF64"}, f"{library.name}: expected ELF64 {expected}, saw {set(machines)}")


def slices(profile):
    return [{**profile, **item} for item in profile.get("slices", [{}])]


def validate_profile(row, profile):
    source = read(ROOT / "manifests/skia.json")
    require(profile["rid"] == row["key"], "wrong RID")
    require(profile["toolchains"]["sha256"] == digest(ROOT / "manifests/toolchains.json"), "toolchain policy changed")
    for field in ("commit", "milestone", "archive_sha256", "archive_url", "patches"):
        require(profile["skia"][field] == source[field], f"Skia {field} mismatch")
    require(profile["samples"] and profile["headers"]["directories"], "missing samples or headers")
    samples = ROOT / "tests/consumer" / profile.get("shared_profile", Path(row["profile"]).stem)
    build.check_sources(samples, profile["samples"])
    if profile.get("common_samples"):
        build.check_sources(ROOT / "tests/consumer", profile["common_samples"])
    if profile.get("gn_patch"):
        require(digest(ROOT / profile["gn_patch"]["path"]) == profile["gn_patch"]["sha256"], "GN patch mismatch")
    require(profile.get("run_note") or row["key"].startswith("linux-"), "missing sample instructions")
    if "run_note" in profile:
        package.validate_run_note(profile["run_note"])
    validate_targets(load_platforms()[row["key"]], [p["target"] for p in slices(profile)])
    for item in slices(profile):
        for key in (
            "settings",
            "libraries",
            "abi",
            "features",
            "usage",
            "common_args",
            "target_args",
            "source_identity",
            "dependencies",
            "gn_tool",
            "host",
            "compiler_family",
        ):
            require(item.get(key), f"missing {key}")
        if item.get("sysroot"):
            expected = {"linux-x64": "amd64", "linux-arm64": "arm64"}.get(item["target"])
            require(
                item["sysroot"]["architecture"] == expected
                and item["sysroot"]["glibc"]
                and item["sysroot"]["packages"],
                "wrong or incomplete sysroot",
            )
        else:
            require(
                item["minimum"]
                and item["triple"]
                and item["sdk"]
                and (item.get("family") or item["sdk_inventory"]["files"])
                and item["gn_sdk_arg"],
                "missing SDK or target",
            )
            if item["compiler_family"] != "llvm" and not item.get("family"):
                require(all(item["sdk_tools"][t]["sha256"] for t in ("cc", "cxx", "ar")), "incomplete SDK tools")
        if item["target"].startswith("wasm-"):
            require(wasm.select_profile(item["sdk"]).target == item["target"], "wrong .NET SDK band")
        if item["features"].get("dawn"):
            require(item["dependencies"]["dawn"]["revision"] == source["dawn_commit"], "wrong Dawn")


def resources(root):
    import psutil

    memory = psutil.virtual_memory()
    free = memory.available // 2**20
    disk = shutil.disk_usage(root).free // 2**20
    peak = int(os.environ.get("SF_JOB_MIB", "1536"))
    require(peak > 0, "invalid compiler memory budget")
    # The 7 GiB hosted Apple Silicon machines cannot use the 4 GiB reserve
    # intended for 16 GiB workers. Keep at least 1.25 GiB free and serialize.
    small_mac = toolchains.host_key() == "macos-arm64" and memory.total <= 8 * 2**30
    reserve = 1280 if small_mac else 4096
    jobs = min((free - reserve) // peak, 1 if small_mac else os.cpu_count() or 1,
               int(os.environ.get("SF_JOBS", "2")))
    require(jobs >= 1 and disk >= 8192, f"insufficient resources: {free} MiB RAM, {disk} MiB disk")
    print(f"Available {free} MiB RAM, {disk} MiB disk, {jobs} compiler slots", flush=True)
    return jobs


def sdk_path(item):
    if item["target"].startswith("android-"):
        from .android_inputs import ndk, TRIPLES
        version, folder = ndk()
        arch = item["target_args"]["target_cpu"]
        require(version == item["sdk"] and item["minimum"] == str(item["target_args"]["ndk_api"])
                and item["triple"] == TRIPLES[arch] + item["minimum"], "unexpected NDK or API")
        return folder
    return Path(os.environ["SF_SDK_ROOT"]) / item["target"]


def prepare_sdk(item, root, cache):
    if "family" in item:
        from .hosted import prepare
        return prepare(item, root, cache)
    if "sysroot" not in item:
        sdk = sdk_path(item)
        combination = {
            **item["sdk_inventory"],
            "target": item["target"],
            "host": item["host"],
            "sdk": item["sdk"],
            "path": str(sdk.resolve()),
        }
        return dict(item, sdk_combinations=[combination])
    spec = item["sysroot"]
    sdk = root / "sysroot"
    sdk.mkdir()
    for asset in spec["packages"].values():
        deb = fetch.obtain(asset, cache)
        subprocess.run(["dpkg-deb", "--extract", deb, sdk], check=True)
    for link in sdk.rglob("*"):
        if link.is_symlink():
            value = Path(os.readlink(link))
            if value.is_absolute():
                link.unlink()
                link.symlink_to(os.path.relpath(sdk / value.relative_to("/"), link.parent))
            require(link.resolve().is_relative_to(sdk), f"escaping SDK symlink: {link}")
    for name, value in spec.get("relative_links", {}).items():
        link = sdk / name
        require(
            link.is_symlink() and link.resolve(strict=True) == (link.parent / value).resolve(strict=True),
            f"unexpected SDK link {name}",
        )
    files = {p.relative_to(sdk).as_posix(): digest(p) for p in sdk.rglob("*") if p.is_file() and not p.is_symlink()}
    combo = {
        "target": item["target"],
        "host": item["host"],
        "path": str(sdk),
        "sdk": spec["distribution"],
        "files": files,
        "files_sha256": fingerprint(files),
    }
    triple = {"x64": "x86_64", "arm64": "aarch64"}[item["target"].split("-")[-1]] + "-unknown-linux-gnu"
    return dict(item, sdk=combo["sdk"], sdk_combinations=[combo], minimum=spec["glibc"], triple=triple)


def tools_for(item, root, cache):
    manifest = read(ROOT / "manifests/toolchains.json")
    gn = item["gn_tool"]
    spec = {"exact": gn["version"], "revision": gn["revision"], "sha256": gn["executable_sha256"]}
    exe = "gn.exe" if os.name == "nt" else "gn"
    binary = shutil.which(exe)
    if not binary:
        binary = root / exe
        with zipfile.ZipFile(fetch.obtain({"url": gn["url"], "sha256": gn["archive_sha256"]}, cache)) as z:
            binary.write_bytes(z.read(exe))
        binary.chmod(0o755)
    table = {
        "gn": toolchains.inspect_tool(binary, "gn", spec, item["host"]),
        "ninja": toolchains.prepare_tool(manifest, "ninja", cache, root),
    }
    if item["compiler_family"] == "llvm":
        llvm = toolchains.prepare_tool(manifest, "llvm", cache, root)
        table = build.native_tool_table(binary, spec, table["ninja"]["path"], llvm["path"])
        if item.get("family") == "macos":
            table["ar"] = item["native_tools"]["ar"]
        return table
    if item.get("native_tools"):
        return {**table, **item["native_tools"]}
    for key in ("cc", "cxx", "ar"):
        entry = item["sdk_tools"][key]
        base = Path(item["sdk_combinations"][0]["path"])
        path = base / entry["path"]
        require(path.resolve(strict=True).is_relative_to(base) and digest(path) == entry["sha256"], f"incorrect SDK {key}")
        table[key] = dict(entry, path=str(path))
    return table


def compile_slices(row, profile, batch, root):
    jobs = resources(root)
    cache = Path(os.environ.get("SF_ASSET_CACHE", root / "cache"))
    prepared = []
    records = {}
    for item in slices(profile):
        target = item["target"]
        folder = root / target
        folder.mkdir()
        item = prepare_sdk(item, folder, cache)
        tools = tools_for(item, folder, cache)
        if target.startswith("wasm-"):
            sdk = Path(item["sdk_combinations"][0]["path"])
            profile_sdk = wasm.select_profile(item["sdk"])
            wasm.plan(profile_sdk, sdk, folder / "preflight")
            require(tools["cc"]["version"] == profile_sdk.version, "wrong Emscripten compiler")
        if item.get("family") == "windows":
            from .windows_sdk import configure
            configure(item, tools, folder, cache)
        prepared.append((item, tools, folder))
    source_lock = read(ROOT / "manifests/skia.json")
    archive = fetch.obtain_skia(source_lock, cache)
    lock = resolve.freeze(source_lock, archive, ROOT, batch["factory_commit"])
    if profile.get("gn_patch"):
        lock["patches"] = [*lock["patches"], profile["gn_patch"]]
        lock["recipe_sha256"] = resolve.recipe_digest(lock)
    source = workspace.prepare_source(archive, lock, ROOT, root)
    for name, asset in profile["dependencies"].items():
        require(Path(name).name == name and name not in (".", ".."), "invalid dependency")
        folder = source / "third_party/externals" / name
        folder.mkdir(parents=True)
        with tarfile.open(fetch.obtain(asset, cache)) as dep:
            dep.extractall(folder, filter="data")
    for item, tools, folder in prepared:
        target = item["target"]
        record = build.build(item, source, folder / "build", tools, jobs=jobs, compile_timeout=18000)
        if record["target"]["os"] in ("linux", "android"):
            for library in item["libraries"]:
                check_linux_objects(folder / "build" / library, record["target"]["arch"])
        record["target"].update(
            triple=item["triple"],
            minimum=item["minimum"],
            toolchain={
                "host": item["host"],
                "sdk": item["sdk"],
                **{name: v["version"] for name, v in record["tools"].items()},
                **{name + "_sha256": v["sha256"] for name, v in record["tools"].items()},
            },
        )
        if target.startswith("wasm-"):
            record["target"]["toolchain"]["emscripten"] = tools["cc"]["version"]
        if item.get("family"):
            record["target"]["toolchain"]["sdk_sha256"] = item["sdk_combinations"][0]["files_sha256"]
            if item.get("xcode"):
                record["target"]["toolchain"]["xcode"] = item["xcode"]
            if item["family"] == "windows":
                from .windows_sdk import check_objects
                check_objects(item, folder / "build", record)
            elif item["family"] == "macos":
                for name in item["libraries"]:
                    arch = subprocess.check_output(["xcrun", "lipo", "-archs", folder/"build"/name], text=True)
                    require(arch.strip() == item["triple"].split("-")[0], f"wrong macOS architecture: {name}")
        records[target] = record
        write(folder / "build-record.json", record)
    return source, records


def public_headers(source, headers):
    folders = headers["directories"] + [f"modules/{name}/include" for name in headers["modules"]]
    entries = set(headers.get("other", []))
    for folder in folders:
        for path in (source / folder).rglob("*"):
            name = path.relative_to(source).as_posix()
            if (
                path.suffix in {".h", ".hpp", ".inc", ".inl"}
                and not name.startswith(tuple(headers.get("excluded_directories", [])))
                and path.name not in headers.get("excluded_files", [])
            ):
                entries.add(name)
    require(set(headers.get("required", [])) <= entries, "incomplete public header set")
    # Some public module headers include private implementation headers by relative path.
    todo = list(entries)
    while todo:
        path = source / todo.pop()
        for include in re.findall(rb'^\s*#\s*include\s*"([^"]+)"', path.read_bytes(), re.MULTILINE):
            for base in (path.parent, source):
                dep = (base / include.decode()).resolve()
                if dep.is_relative_to(source) and dep.is_file():
                    name = dep.relative_to(source).as_posix()
                    if name not in entries:
                        entries.add(name)
                        todo.append(name)
                    break
    return sorted(entries)


def inventory(source, profile, root, info, add):
    add("licenses/skia.txt", source / "LICENSE")
    for name, dep in profile["dependencies"].items():
        for license_file in dep["licenses"]:
            add(f"licenses/{name}/{license_file}", source / "third_party/externals" / name / license_file)
        info["dependencies"].append(
            {
                "name": name,
                "version": dep["revision"],
                "source": dep["url"],
                "license": f"licenses/{name}/{dep['licenses'][0]}",
            }
        )
    headers = profile["headers"]
    for name in public_headers(source, headers):
        add(headers["root"] + "/" + name, source / name)
    if "modules/skcms/skcms.h" in headers.get("other", []):
        # At m148 skcms ships inside Skia, with a BSD notice and upstream revision.
        module = source / "modules/skcms"
        add("licenses/skcms/README.chromium", module / "README.chromium")
        info["dependencies"].append({
            "name": "skcms", "version": (module / "version.sha1").read_text().strip(),
            "source": profile["skia"]["archive_url"], "license": "licenses/skia.txt",
        })
    if "vulkan_license" in profile:
        license_spec = profile["vulkan_license"]
        revision = re.search(r"/([a-f0-9]{40})\.tar\.gz$", license_spec["source"])
        require(revision, "missing Vulkan-Headers revision")
        asset = {
            "url": f"https://raw.githubusercontent.com/KhronosGroup/Vulkan-Headers/{revision[1]}/LICENSES/Apache-2.0.txt",
            "sha256": license_spec["sha256"],
        }
        path = fetch.obtain(asset, os.environ.get("SF_ASSET_CACHE", root / "cache"))
        shutil.copyfile(path, root / "Apache-2.0.txt")
        add("licenses/vulkan-headers/Apache-2.0.txt", root / "Apache-2.0.txt")
        add("licenses/vulkan-headers/LICENSE", source / headers["vulkan"] / "LICENSE")
        info["dependencies"].append(
            {
                "name": "vulkan-headers",
                "version": headers["vulkan_version"],
                "source": license_spec["source"],
                "license": "licenses/vulkan-headers/LICENSE",
            }
        )
    samples = ROOT / "tests/consumer" / profile.get("shared_profile", info["target_name"])
    build.check_sources(samples, profile["samples"])
    if profile.get("common_samples"):
        shared = ROOT / "tests/consumer"
        build.check_sources(shared, profile["common_samples"])
        for name in profile["common_samples"]:
            if name.endswith(".in"):
                continue
            target = root / "samples" / Path(name).name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(shared / name, target)
            add("examples/minimal/" + target.name, target)
    for name in profile["samples"]:
        dest = "vulkan/vulkan.cpp" if name == "vulkan.cpp" else name
        path = root / "samples" / dest
        path.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(samples / name, path)
        add("examples/minimal/" + dest, path)


def make_spec(profile, batch, root, source, records):
    rid = profile["rid"]
    catalog = load_platforms()[rid]
    validate_targets(catalog, records)
    info = {k: batch[k] for k in ("tag", "sha", "factory_commit", "recipe_sha256", "repository")}
    info.update(
        schema_version=1,
        rid=rid,
        target_name=catalog["target_name"],
        dependencies=[],
        patches=profile["skia"]["patches"] + ([profile["gn_patch"]] if profile.get("gn_patch") else []),
        targets=[],
    )
    files = {}

    def add(dest, path):
        require(dest not in files, f"duplicate destination {dest}")
        files[dest] = {"source": path.relative_to(root).as_posix(), "sha256": digest(path)}

    inventory(source, profile, root, info, add)
    prefix = "out/Release-" + info["target_name"]
    items = slices(profile)
    if len(items) > 1:
        from scripts.package_apple import frameworks

        libraries = frameworks(root, items, records, prefix, add)
    else:
        libraries = [prefix + "/" + name for name in profile["libraries"]]
        for name, dest in zip(profile["libraries"], libraries):
            add(dest, root / profile["target"] / "build" / name)
    if profile.get("family") == "windows":
        from .windows_sdk import add_dawn_headers
        build_dir = root / profile["target"] / "build"
        add_dawn_headers(source, build_dir, add)
        add("resources/icudtl.dat", build_dir / "icudtl.dat")
        libraries.append(prefix + "/dawn_combined.lib")
        add(libraries[-1], build_dir / "dawn_combined.lib")
    for item in items:
        target = item["target"]
        record = records[target]
        entry = {
            "target": record["target"],
            "build": record["build"],
            "abi": item["abi"],
            "features": item["features"],
            "usage": dict(item["usage"], libraries=libraries),
        }
        info["targets"].append(entry)
    # All slice names must be known before deriving even the first output path.
    for item, entry in zip(items, info["targets"], strict=True):
        target = item["target"]
        folder = root / target
        args = folder / "portable.gn"
        if item.get("xcode"):
            sdk = Path(os.environ["DEVELOPER_DIR"])
        elif item.get("family"):
            sdk = folder
        else:
            sdk = folder / "sysroot" if "sysroot" in item else sdk_path(item)
        roots = {"$SDK": sdk.resolve(), "$SOURCE": source, "$BUILD": folder / "build"}
        if rid == "maccatalyst":
            from .hosted import catalyst_roots
            roots.update(catalyst_roots(Path(os.environ["SDKROOT"])))
        lines = []
        for line in (folder / "build/args.gn").read_text(encoding="utf-8").splitlines():
            key = line.partition(" = ")[0]
            if key in {"ar", "cc", "cxx", "win_vc", "win_sdk", "clang_win", "xcode_sysroot", "skia_emsdk_dir"}:
                line = f'{key} = "$TOOL_{key.upper()}"'
            lines.append(build.scrub(line, roots))
        args.write_text("\n".join(lines) + "\n", encoding="utf-8")
        add(package.output_directory(info, entry) + "/args.gn", args)
    if profile.get("family") == "apple_mobile":
        from scripts.package_apple import sample_project
        template = (ROOT / "tests/consumer/apple/project.pbxproj.in").read_text(encoding="utf-8")
        project = root / "samples/project.pbxproj"
        project.write_text(sample_project(template, info["targets"][0]["usage"]), encoding="utf-8")
        add("examples/minimal/Drawing.xcodeproj/project.pbxproj", project)
    note = profile.get("run_note")
    if not note and rid.startswith("linux-"):
        note = (
            "## Setup\n\nUse the declared LLVM toolchain. Set CC=clang, CXX=clang++ and "
            'CXXFLAGS="-stdlib=libc++ -fuse-ld=lld" before configuring the example. '
            "Make the matching libc++, libc++abi and libunwind available to the loader. "
            "The CPU example reads blue and green pixels and exits with code 0."
        )
    return {"build_info": info, "build_records": records, "files": files, "run_note": note}


def produce(row, batch, root, destination):
    profile = load_profile(row)
    validate_profile(row, profile)
    root.mkdir()
    source, records = compile_slices(row, profile, batch, root)
    spec = make_spec(profile, batch, root, source, records)
    receipt = package.assemble(root, spec, destination)
    (destination / "SHA256SUMS").write_bytes(f"{receipt['sha256']}  {receipt['name']}\n".encode())
    return {
        "name": receipt["name"],
        "sha256": receipt["sha256"],
        "size": receipt["size"],
        "build_info_sha256": receipt["build_info_sha256"],
        "tag": batch["tag"],
    }
