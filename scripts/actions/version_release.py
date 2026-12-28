"""The inventory and the rendered download page for one immutable Skia revision."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts import assemble, cache_catalog, contracts, package
from scripts.targets import CACHES, archive_name, load_platforms
from .common import ROOT, digest, read, require, write

METADATA = {"manifest.json", "SHA256SUMS"}
GROUPS = {
    "Desktop": ("win-x64", "win-arm64", "osx-arm64", "osx-x64", "linux-x64", "linux-arm64"),
    "Mobile": ("android-arm64", "android-x64", "ios", "tvos", "maccatalyst"),
    "WebAssembly": ("browser-wasm-emscripten-3.1.56", "browser-wasm-emscripten-6.0.3"),
}
PLATFORMS = {"win": "Windows", "osx": "macOS", "linux": "Linux", "android": "Android",
             "windows": "Windows", "macos": "macOS"}


def cache_name(tag, key):
    require(key in CACHES, "unknown cache configuration")
    return f"vcpkg-{tag}-{key}.tar.gz"


def inventory(tag):
    platforms = load_platforms()
    result = {("platform", key): archive_name(tag, package) for key, package in platforms.items()}
    result.update({("cache", key): cache_name(tag, key) for key in CACHES})
    require(len(set(result.values())) == len(result) == 18, "expected 13 SDKs and 5 caches")
    return result


def description(key):
    if key.startswith("browser-"):
        return "Browser", "wasm32", "WebGL 2 · Emscripten " + key.split("-")[-1]
    if key in ("ios", "tvos"):
        return ("iOS" if key == "ios" else "tvOS"), "arm64 device · arm64 + x64 simulator", "Metal"
    if key == "maccatalyst":
        return "Mac Catalyst", "arm64 + x64", "Metal"
    os_name, arch, *_ = key.split("-")
    backend = {"osx": "Metal", "win": "Dawn · D3D11 / D3D12"}.get(os_name, "Vulkan")
    return PLATFORMS[os_name], arch, backend


def notes(repo, lock, files):
    tag = lock["tag"]
    url = f"https://github.com/{repo}"
    base = f"{url}/releases/download/{tag}"
    names = inventory(tag)
    tools = read(ROOT / "manifests/toolchains.json")["tools"]
    lines = [
        "Prebuilt Skia binaries for native and web applications, built by **AtomUI.SkiaFactory**.",
        "",
        f"Skia milestone **{lock['milestone']}** · [google/skia@{lock['sha'][:10]}]"
        f"(https://github.com/google/skia/commit/{lock['sha']})",
        "",
        "Platform SDKs use the standalone GN recipe. Product caches include the consumer patches. "
        "The tables list build targets. Device validation is recorded separately.",
        "",
        "Moving from a `build-*` snapshot? Pin the new tag and catalog digest, then rebuild against the "
        f"matching m{lock['milestone']} headers and libraries. Cache clients also pin `version_manifest_sha256`.",
        "", "## Downloads",
    ]
    for title, keys in {**GROUPS, "vcpkg Binary Packages": tuple(CACHES)}.items():
        cache = title == "vcpkg Binary Packages"
        column = "Variant" if cache else "Graphics backend"
        lines.extend(["", f"### {title}", ""])
        if cache:
            lines.extend(["Debug and Release dependencies use the consumer patch set. "
                          "Check `caches[profile].toolchain` and `skia_abi` in the manifest before restoring. "
                          "Windows x64 uses the runner’s latest stable Visual Studio. "
                          "Intel Mac uses Xcode’s Apple Clang.", ""])
        lines.extend([f"| Platform | Architecture | {column} | Download | Size |", "|---|---|---|---|---:|"])
        for key in keys:
            name = names["cache" if cache else "platform", key]
            platform, arch, backend = description(key)
            if cache:
                backend = "ThreadSanitizer" if key.endswith("-tsan") else "Standard"
            if name in files:
                short = name.removeprefix(f"skia-{tag}-").replace(f"vcpkg-{tag}-", "vcpkg-")
                link = f"[{short}]({base}/{name})"
                size = f"{files[name]['size'] / 2**20:.1f} MiB"
            else:
                link, size = "Pending", "—"
            lines.append(f"| {platform} | {arch} | {backend} | {link} | {size} |")
    docs = f"{url}/blob/{lock['factory_commit']}"
    lines.extend([
        "", "## Build information", "",
        "| Property | Value |", "|---|---|",
        f"| Desktop SDK LLVM / Clang | {tools['llvm']['exact']} |",
        f"| Android NDK | {tools['android_ndk']['exact']} |",
        f"| Apple SDKs | Xcode {read(ROOT / 'profiles/ios.json')['xcode']} |",
        "| Platform SDK | Release · Static |", "| vcpkg | Debug + Release |",
        f"| Product patches | {lock['patches']} · consumer `{lock['consumer_commit'][:10]}` |",
        f"| Factory | [{lock['factory_commit'][:10]}]({url}/commit/{lock['factory_commit']}) |",
        "| Build system | GN · Ninja · vcpkg · GitHub Actions |",
        "", "## Package contents", "",
        "SDKs include libraries, headers, build settings, licenses and a minimal example. "
        "Each cache contains native vcpkg ZIPs, a dependency SBOM and its own release manifest.",
        "", "## Documentation", "",
        f"[Getting started]({docs}/README.md) · [Architecture]({docs}/docs/architecture.md) · "
        f"[Patch management]({docs}/docs/skia-patch-management.md)",
        "", "## Checksums", "",
        f"[SHA256SUMS]({base}/SHA256SUMS) · [manifest.json]({base}/manifest.json)",
    ])
    return "\n".join(lines)


def sdk_entry(path, lock, rid):
    entry = package.inspect_archive(path)
    raw = assemble._read_build_info(path, path.name.removesuffix(".tar.gz"))
    info = contracts.decode(raw.decode("utf-8"))
    require(info["rid"] == rid and all(info[k] == lock[k] for k in
            ("tag", "sha", "factory_commit", "recipe_sha256", "repository")), f"foreign SDK: {rid}")
    return entry


def cache_entry(path, lock, key):
    with TemporaryDirectory(dir=path.parent) as temp:
        return cache_catalog.inspect_bundle(path, lock, key, os.environ["GITHUB_REPOSITORY"], Path(temp))


def metadata(folder, lock, entries):
    names = inventory(lock["tag"])
    require(set(entries) == set(names), "incomplete version inventory")
    manifest = {name: lock[name] for name in assemble.IDENTITY - {"schema_version"}}
    manifest.update(schema_version=1, assets={}, caches={}, consumer_commit=lock["consumer_commit"])
    sums = {}
    for (kind, key), name in names.items():
        item = entries[kind, key]
        require(item["name"] == name, f"incorrect release filename: {name}")
        manifest["assets" if kind == "platform" else "caches"][key] = item
        sums[name] = item["sha256"]
    contracts.validate("manifest", manifest)
    sums["manifest.json"] = write(folder / "manifest.json", manifest)
    (folder / "SHA256SUMS").write_bytes("".join(f"{sha}  {name}\n" for name, sha in sorted(sums.items())).encode())
    return [folder / "manifest.json", folder / "SHA256SUMS"]
