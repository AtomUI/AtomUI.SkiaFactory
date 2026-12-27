"""The inventory and the rendered download page for one immutable Skia revision."""
import hashlib
import re
import tarfile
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
        "", "## Downloads",
    ]
    for title, keys in {**GROUPS, "vcpkg Binary Packages": tuple(CACHES)}.items():
        cache = title == "vcpkg Binary Packages"
        column = "Variant" if cache else "Graphics backend"
        lines.extend(["", f"### {title}", ""])
        if cache:
            lines.extend(["Debug and Release dependencies built with the consumer patch set.", ""])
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
        f"| LLVM / Clang | {tools['llvm']['exact']} |",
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
    """Inspect embedded metadata and hash the original ZIPs without extracting executable content."""
    with TemporaryDirectory(dir=path.parent) as temp, tarfile.open(path, "r:gz") as tar:
        folder = Path(temp)
        meta = {"release-manifest.json", "cache-manifest.json", "dependency-sbom.json"}
        zips = {}
        seen = set()
        for item in tar:
            name = item.name
            require(item.isfile() and name not in seen, f"invalid cache member: {name}")
            seen.add(name)
            with tar.extractfile(item) as stream:
                if name in meta:
                    require(item.size <= 32 * 1024 * 1024, "oversized cache metadata")
                    (folder / name).write_bytes(stream.read())
                else:
                    require(re.fullmatch("[a-f0-9]{2}/[a-f0-9]{64}[.]zip", name), "unexpected cache payload")
                    zips[name] = (item.size, hashlib.file_digest(stream, "sha256").hexdigest())
        require(meta <= seen, "missing cache metadata")
        release_path = folder / "release-manifest.json"
        doc = read(release_path)
        cache_catalog.validate_release(doc)
        variant = CACHES[key][1]
        require(doc["profile"] == key and list(doc["variants"]) == [variant]
                and doc["recipe_commit"] == lock["consumer_commit"] and doc["builder_commit"] == lock["factory_commit"]
                and doc["revision"] == lock["revision"], f"foreign cache: {key}")
        group = doc["variants"][variant]
        for field, name in (("cache_manifest", "cache-manifest.json"), ("sbom", "dependency-sbom.json")):
            require(digest(folder / name) == group[field]["sha256"]
                    and (folder / name).stat().st_size == group[field]["size"], "cache metadata differs")
        manifest, packages = cache_catalog.load_metadata(folder / "cache-manifest.json", folder / "dependency-sbom.json")
        require(manifest["variant"] == variant and manifest["input_digest"] == group["input_digest"]
                and manifest["features"] == group["features"], "cache identity mismatch")
        require(zips == {row["path"]: (row["size"], row["sha256"]) for row in packages.values()}
                == {name: (doc["assets"][abi]["size"], doc["assets"][abi]["sha256"])
                    for name, abi in group["packages"].items()}, "cache ZIP set or bytes differ")
        skia, = [row for row in packages.values() if row["name"] == "skia"]
        require(skia["version"] == str(lock["milestone"]), "wrong cached Skia milestone")
        return dict(name=path.name, size=path.stat().st_size, sha256=digest(path), variant=variant,
                    manifest_sha256=digest(release_path), skia_abi=skia["abi"])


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
