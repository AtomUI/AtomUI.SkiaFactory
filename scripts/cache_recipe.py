"""Verify fixed vcpkg inputs before building or recovering binary packages."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

from scripts.resolve import unique_fields, verify_archive

TOOLCHAINS = Path(__file__).resolve().parents[1] / "manifests/toolchains.json"
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_NAME = re.compile(r"[a-z][a-z0-9-]*")


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read {path.name}: {error}") from error


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _identity(doc):
    return hashlib.sha256(json.dumps(doc, separators=(",", ":"), sort_keys=True,
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def tree_digest(path):
    """Hash relative names and actual file content, independent of installation path."""
    path = Path(path)
    if not path.is_dir() or path.is_symlink():
        raise ValueError(f"missing real directory {path.name}")
    entries = {}
    for entry in sorted(path.rglob("*")):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError(f"unsupported tree entry {entry.relative_to(path)}")
        if entry.is_file():
            entries[entry.relative_to(path).as_posix()] = _digest(entry)
    if not entries:
        raise ValueError(f"empty tree {path.name}")
    return _identity(entries)


def _required(doc, field, pattern=None):
    value = doc.get(field)
    if not isinstance(value, str) or not value.strip() or (pattern and not pattern.fullmatch(value)):
        raise ValueError(f"missing or invalid {field}")
    return value


def _version(tool_root, host, toolchains_path, scripts_sha256):
    tools = _read(toolchains_path)
    if tools["binary_cache"]["require_compiler_tracking"] is not True:
        raise ValueError("vcpkg compiler tracking is mandatory")
    spec = tools["tools"]["vcpkg"]
    key = host if host in spec["binaries"] else "macos-universal" if host.startswith("macos-") else host
    asset = spec["binaries"].get(key)
    if not asset:
        raise ValueError(f"vcpkg binary is unavailable for host {host}")
    binary = tool_root / ("vcpkg.exe" if host.startswith("windows-") else "vcpkg")
    actual = _digest(binary)
    if actual != asset["sha256"]:
        raise ValueError("vcpkg executable digest mismatch")
    if tree_digest(tool_root / "scripts") != scripts_sha256:
        raise ValueError("vcpkg scripts tree digest mismatch")
    output = subprocess.run([str(binary), "version"], cwd=tool_root, capture_output=True,
                            text=True, encoding="utf-8", timeout=15, check=False)
    version = _required(spec, "exact")
    revision = _required(spec, "revision", _COMMIT)
    lines = output.stdout.splitlines()
    if output.returncode != 0 or not lines or not lines[0].endswith(f"version {version}-{revision}"):
        raise ValueError("vcpkg version or revision mismatch")
    return {"version": version, "revision": revision, "exe_sha256": actual, "scripts_sha256": scripts_sha256}


def _registries(config):
    registries = [config.get("default-registry"), *config.get("registries", [])]
    covered = set()
    for i, registry in enumerate(registries):
        if not isinstance(registry, dict) or registry.get("kind") != "git":
            raise ValueError("an explicit locked Git default-registry and Git registries are required")
        _required(registry, "repository")
        for key in ("reference", "baseline"):
            _required(registry, key, _COMMIT)
        packages = registry.get("packages", [])
        if i and not packages:
            raise ValueError("named registry must declare explicit package ownership")
        for package in packages:
            if not _NAME.fullmatch(package) or package in covered:
                raise ValueError(f"registry ownership conflict or invalid package {package}")
            covered.add(package)


def _relative_directory(root, name):
    path = Path(name)
    resolved = (root / path).resolve()
    if not name or path.is_absolute() or ".." in path.parts or not resolved.is_relative_to(root) or resolved == root:
        raise ValueError(f"invalid overlay directory {name}")
    if resolved != root / path:
        raise ValueError(f"overlay directory must not traverse links: {name}")
    return resolved


def _overlays(root, config, trips, *, triplet_dir=None):
    result = {}
    if triplet_dir:
        if config.get("overlay-triplets") or triplet_dir != "cmake/dependencies/triplets":
            raise ValueError("ambiguous or unsupported external triplet selection")
        config = {**config, "overlay-triplets": [triplet_dir]}
    ports = {}
    triplet_files = set()
    for key in ("overlay-ports", "overlay-triplets"):
        paths = config.get(key, [])
        if not isinstance(paths, list) or len(set(paths)) != len(paths):
            raise ValueError(f"invalid or duplicate {key}")
        group = result[key] = {}
        for path in paths:
            directory = _relative_directory(root, path)
            group[path] = tree_digest(directory)
            if key == "overlay-triplets":
                for helper in directory.rglob("*.cmake"):
                    if "VCPKG_DISABLE_COMPILER_TRACKING" in helper.read_text(encoding="utf-8"):
                        raise ValueError(f"{helper.name}: VCPKG_DISABLE_COMPILER_TRACKING is reserved")
                for item in directory.glob("*.cmake"):
                    if item.stem in triplet_files:
                        raise ValueError(f"duplicate triplet {item.stem}")
                    triplet_files.add(item.stem)
            else:
                roots = [directory] if (directory / "portfile.cmake").is_file() else sorted(directory.iterdir())
                for port in roots:
                    if not (port / "portfile.cmake").is_file():
                        continue
                    document = _read(port / "vcpkg.json")
                    name = _required(document, "name", _NAME)
                    if name in ports:
                        raise ValueError(f"duplicate overlay port {name}")
                    ports[name] = document
    for triplet in trips:
        if triplet not in triplet_files:
            raise ValueError(f"explicit triplet is missing: {triplet}")
    return result, ports


def _dependency_names(manifest):
    scopes = [manifest, *manifest.get("features", {}).values()]
    return {item if isinstance(item, str) else _required(item, "name", _NAME)
            for scope in scopes for item in scope.get("dependencies", [])}


def freeze(recipe_root, tool_root, variant, observed_environment, *, compiler, host,
           toolchains_path=TOOLCHAINS, skia_archive=None, product=None):
    """Verify a versioned recipe against actual tools and an observed SDK/ABI profile.

    Return a shared input digest plus the selected variant and root features.
    The digest is a preflight identity. vcpkg retains its own compiler and ABI checks.
    """
    try:
        return _freeze(Path(recipe_root).resolve(), Path(tool_root).resolve(), variant,
                       observed_environment, Path(compiler), host, Path(toolchains_path), skia_archive, product)
    except (KeyError, OSError, TypeError, AttributeError, subprocess.TimeoutExpired, tarfile.TarError) as error:
        raise ValueError(f"invalid or unavailable recipe input: {error}") from error


def _freeze(root, tool_root, variant, observed, compiler, host, toolchains_path, skia_archive, product):
    lock = _read(product.recipe if product else root / "recipe.json")
    manifest = _read(root / "vcpkg.json")
    config = _read(root / "vcpkg-configuration.json")
    if type(lock.get("schema_version")) is not int or lock["schema_version"] != 1:
        raise ValueError("invalid recipe schema_version")
    if "builtin-baseline" in manifest or "vcpkg-configuration" in manifest:
        raise ValueError("vcpkg.json conflicts with explicit vcpkg-configuration.json")
    commit = _required(lock, "recipe_commit", _COMMIT)
    trips = {key: _required(lock, key, _NAME) for key in ("target_triplet", "host_triplet")}
    _registries(config)
    overlays, ports = _overlays(root, config, trips.values(),
                                triplet_dir=product.triplet_dir if product else None)
    system = lock["system_dependencies"]
    deps = _dependency_names(manifest) | ports.keys()
    for port in ports.values():
        deps.update(_dependency_names(port))
    if not isinstance(system, dict):
        raise ValueError("system dependency sources must be a mapping")
    for name, source in system.items():
        if (not name.strip() or not isinstance(source, str)
                or source not in {"system", "vcpkg"} or (source == "system" and name in deps)):
            raise ValueError(f"system dependency source conflict: {name}")
    environment = lock["environment"]
    for label, profile in (("locked", environment), ("observed", observed)):
        if not isinstance(profile, dict):
            raise ValueError(f"{label} environment must be an object")
        versions = profile.get("system_dependencies")
        if not isinstance(versions, dict) or any(
            not name.strip() or not isinstance(version, str) or not version.strip()
            for name, version in versions.items()
        ):
            raise ValueError(f"{label} environment has invalid system_dependencies")
    for field in ("sdk", "crt", "stdlib", "toolset"):
        if _required(environment, field) != observed.get(field):
            raise ValueError(f"environment mismatch: {field}")
    locked_system = environment["system_dependencies"]
    if locked_system.keys() != {name for name, source in system.items() if source == "system"}:
        raise ValueError("system dependency versions do not match declared sources")
    for field in sorted(environment.keys() | observed.keys()):
        if environment.get(field) != observed.get(field):
            raise ValueError(f"environment mismatch: {field}")
    actual_compiler = _digest(compiler)
    if actual_compiler != _required(lock, "compiler_sha256", _SHA256):
        raise ValueError("compiler digest mismatch")

    features = lock["variants"].get(variant)
    if (not isinstance(features, list) or len(set(features)) != len(features)
            or not set(features) <= manifest.get("features", {}).keys()):
        raise ValueError(f"invalid or unknown variant {variant}")
    if ({"skia", "dawn"} & deps) or "skia_source" in lock:
        source = dict(lock["skia_source"])
        for field in ("commit", "dawn_commit"):
            _required(source, field, _COMMIT)
        _required(source, "archive_sha256", _SHA256)
        if type(source.get("milestone")) is not int or source["milestone"] <= 0:
            raise ValueError("invalid Skia milestone")
        if skia_archive is None:
            raise ValueError("Skia source needs a verified archive for the Dawn DEPS check")
        verify_archive(Path(skia_archive), source)
        patches = source["patches"]
        patch_paths = set()
        for patch in patches:
            name = _required(patch, "path")
            file = (root / name).resolve()
            if (Path(name).is_absolute() or not file.is_relative_to(root)
                    or file in patch_paths or _digest(file) != _required(patch, "sha256", _SHA256)):
                raise ValueError(f"invalid, repeated or modified Skia patch {name}")
            patch_paths.add(file)
        source = {key: source[key] for key in ("commit", "dawn_commit", "archive_sha256", "milestone", "patches")}
    else:
        source = None

    tool = _version(tool_root, host, toolchains_path, _required(lock, "tool_scripts_sha256", _SHA256))
    data = {"recipe_commit": commit, "manifest": manifest, "vcpkg_configuration": config,
            **trips, "overlay_sha256": overlays, "environment": environment, "system_dependencies": system,
            "skia_source": source, "tool": tool, "compiler_sha256": actual_compiler, "host": host}
    if product:
        data["product"] = product.bind(root, data, variant, features)
    return {"schema_version": 1, "input_digest": _identity(data), "variant": variant,
            "features": sorted(features), "identity": data}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("recipe-root", "tool-root", "variant", "environment", "compiler", "host"):
        parser.add_argument("--" + field, required=True)
    parser.add_argument("--skia-archive", type=Path)
    args = parser.parse_args()
    try:
        result = freeze(args.recipe_root, args.tool_root, args.variant, _read(Path(args.environment)),
                        compiler=args.compiler, host=args.host, skia_archive=args.skia_archive)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
