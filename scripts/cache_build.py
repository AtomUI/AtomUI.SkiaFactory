"""Build vcpkg caches in isolated workspaces and audit before sealing."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile

_HASH = re.compile(r"[0-9a-f]{64}")
_REPOSITORY = Path(__file__).resolve().parents[1]
_ENV_FIELDS = frozenset("""
    PATH SYSTEMROOT WINDIR COMSPEC PATHEXT INCLUDE LIB LIBPATH
    CC CXX SDKROOT MACOSX_DEPLOYMENT_TARGET DEVELOPER_DIR
    VSINSTALLDIR VCINSTALLDIR VCTOOLSVERSION VCTOOLSINSTALLDIR WINDOWSSDKDIR WINDOWSSDKVERSION VSCMD_VER WINDOWSSDKVERBINPATH
    VCPKG_FORCE_SYSTEM_BINARIES
    VSCMD_ARG_TGT_ARCH VSCMD_ARG_HOST_ARCH PROGRAMFILES PROGRAMFILES(X86) PROGRAMDATA LOCALAPPDATA APPDATA
""".split())
_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def _sha(stream):
    return hashlib.file_digest(stream, "sha256").hexdigest()


def _file_sha(path):
    with path.open("rb") as stream:
        return _sha(stream)


def _json(path, document):
    path.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _verified_spec(identity):
    from scripts.cache_recipe import _identity

    spec = identity["identity"]
    if identity["input_digest"] != _identity(spec):
        raise ValueError("input digest does not match the selected recipe identity")
    return spec


def _check_recipe_inputs(recipe_root, spec, env, product=None):
    from scripts.cache_recipe import _overlays, _read

    for file, key in (("vcpkg.json", "manifest"), ("vcpkg-configuration.json", "vcpkg_configuration")):
        if _read(recipe_root / file) != spec[key]:
            raise ValueError(f"{file} differs from the selected recipe identity")
    overlays, _ = _overlays(recipe_root, spec["vcpkg_configuration"],
                            (spec["target_triplet"], spec["host_triplet"]),
                            triplet_dir=product.triplet_dir if product else None)
    if overlays != spec["overlay_sha256"]:
        raise ValueError("overlay files differ from the selected recipe identity")
    if "recipe_commit" in spec:
        if _read(product.recipe if product else recipe_root / "recipe.json")["recipe_commit"] != spec["recipe_commit"]:
            raise ValueError("recipe commit differs from the selected identity")
    if "compiler_sha256" in spec:
        compiler = shutil.which(env.get("CXX", ""), path=env.get("PATH", ""))
        if not compiler or _file_sha(Path(compiler)) != spec["compiler_sha256"]:
            raise ValueError("selected CXX differs from verified compiler identity")
    machine = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}
    system = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}
    host = f"{system.get(platform.system())}-{machine.get(platform.machine().lower())}"
    if spec["host"] != host:
        raise ValueError(f"verified recipe host {spec['host']} does not match actual {host}")


def build(recipe_root, tool_root, workspace, identity, *, restore_cache=None, reusable_cache=None,
          environment=None, product=None):
    """Run the selected recipe with an isolated vcpkg instance and workspace.

    The supplied environment carries the caller's selected compiler and SDK.
    This function never uses a default binary source and restore mode only reads
    the supplied cache. The caller owns the workspace after a failure.
    """
    recipe_root, tool_root, workspace = (Path(p).resolve() for p in (recipe_root, tool_root, workspace))
    if (workspace.is_relative_to(tool_root) or workspace.is_relative_to(recipe_root)
            or workspace.is_relative_to(_REPOSITORY) or tool_root.is_relative_to(_REPOSITORY)):
        raise ValueError("workspace must be outside the supplied tool and recipe directories")
    if restore_cache is not None:
        restore_cache = Path(restore_cache).resolve(strict=True)
        if workspace.is_relative_to(restore_cache) or restore_cache.is_relative_to(workspace):
            raise ValueError("restore cache must be outside the workspace")
    if reusable_cache is not None:
        reusable_cache = Path(reusable_cache).resolve(strict=True)
        if (restore_cache is not None or workspace.is_relative_to(reusable_cache)
                or reusable_cache.is_relative_to(workspace)
                or any(c in str(reusable_cache) for c in ",;")):
            raise ValueError("reusable cache must be an independent read-only source in build mode")
    source_env = os.environ if environment is None else environment
    env = {key: value for key, value in source_env.items() if key in _ENV_FIELDS}
    spec = _verified_spec(identity)
    if ("product" in spec) != (product is not None):
        raise ValueError("product build requires its frozen inputs")
    if product:
        if reusable_cache is not None:
            raise ValueError("product ZIP reuse requires a verified restore record")
        env.update(product.environment(recipe_root, identity, source_env, restore_cache))
    _check_recipe_inputs(recipe_root, spec, env, product)
    workspace.mkdir(parents=True, exist_ok=False)
    local_tools = workspace / "tool"
    local_tools.mkdir()
    executable_name = "vcpkg.exe" if os.name == "nt" else "vcpkg"
    executable = local_tools / executable_name
    shutil.copy2(tool_root / executable_name, executable)
    for item in (".vcpkg-root", "vcpkg-bundle.json", "LICENSE.txt", "NOTICE.txt"):
        if (tool_root / item).is_file():
            shutil.copy2(tool_root / item, local_tools / item)
    if not (local_tools / ".vcpkg-root").exists():
        (local_tools / ".vcpkg-root").touch()
    for item in ("scripts", "triplets"):
        if (tool_root / item).is_dir():
            shutil.copytree(tool_root / item, local_tools / item)
    from scripts.cache_recipe import tree_digest

    configured = spec["tool"]
    if (_file_sha(executable) != configured["exe_sha256"]
            or tree_digest(local_tools / "scripts") != configured["scripts_sha256"]):
        raise ValueError("vcpkg executable or scripts differ from the selected identity")
    # The consumer chainload includes the platform toolchain via this variable.
    # Always use the verified job copy, never the runner's ambient installation.
    env["VCPKG_ROOT"] = str(local_tools)
    command = [str(executable), "install", f"--vcpkg-root={local_tools}",
               f"--triplet={spec['target_triplet']}", f"--host-triplet={spec['host_triplet']}",
               f"--x-buildtrees-root={workspace / 'buildtrees'}",
               f"--x-packages-root={workspace / 'packages'}",
               f"--x-install-root={workspace / 'installed'}",
               f"--downloads-root={workspace / 'downloads'}",
               "--x-no-default-features"]
    command += [f"--x-feature={feature}" for feature in identity["features"]]
    if product:
        command.append(f"--overlay-triplets={recipe_root / product.triplet_dir}")
        product.prepare_downloads(workspace, restore_cache)
    cache = restore_cache if restore_cache is not None else workspace / "cache"
    if restore_cache is None:
        cache.mkdir()
    else:
        command += ["--only-binarycaching", "--no-downloads"]
    if any(c in str(cache) for c in ",;"):
        raise ValueError("cache path cannot be encoded in the vcpkg binary source")
    mode = "read" if restore_cache is not None else "readwrite"
    sources = "clear"
    if reusable_cache is not None:
        sources += f";files,{reusable_cache},read"
    command.append(f"--binarysource={sources};files,{cache},{mode}")
    for name in ("home", "temp"):
        (workspace / name).mkdir()
    slots = 1 if product and spec["host"] == "macos-arm64" else 2
    env.update(HOME=str(workspace / "home"), USERPROFILE=str(workspace / "home"),
               TMPDIR=str(workspace / "temp"), TEMP=str(workspace / "temp"),
               TMP=str(workspace / "temp"), VCPKG_MAX_CONCURRENCY=str(slots),
               VCPKG_DISABLE_METRICS="1")
    if product:
        return product.install(command, env, recipe_root, workspace, identity, restore_cache)
    result = subprocess.run(command, cwd=recipe_root, env=env, capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=1800)
    if result.returncode:
        raise ValueError(f"vcpkg install failed ({result.returncode})\n{result.stdout}{result.stderr}")
    (workspace / "install.log").write_text(result.stdout + result.stderr, encoding="utf-8")
    installed = workspace / "installed"
    if reusable_cache is not None:
        for package in _inventory(installed):
            relative = Path(package.abi[:2]) / f"{package.abi}.zip"
            target = cache / relative
            if not target.exists():
                reused = reusable_cache / relative
                if reused.is_symlink() or not reused.is_file():
                    raise ValueError(f"missing reusable cache entry: {package.name}")
                target.parent.mkdir(exist_ok=True)
                shutil.copyfile(reused, target)
    return installed


def _paragraphs(text):
    result = []
    fields = {}
    key = None
    for line in [*text.splitlines(), ""]:
        if not line.strip():
            if fields:
                result.append(fields)
                fields = {}
                key = None
        elif line.startswith((" ", "\t")) and key is not None:
            fields[key] += "\n" + line.strip()
        else:
            key, colon, value = line.partition(":")
            if not colon or key in fields:
                raise ValueError(f"invalid or duplicate vcpkg CONTROL/status field {key}")
            fields[key] = value.strip()
    return result


def _relative(name):
    path = PurePosixPath(name)
    if (not path.parts or path.as_posix() != name or path.is_absolute()
            or ".." in path.parts or "\\" in name or ":" in name or "\x00" in name):
        raise ValueError(f"unsafe package path {name!r}")
    return path


@dataclass
class _Package:
    name: str
    triplet: str
    version: str
    abi: str
    fields: list
    paths: set


def _inventory(installed):
    admin = installed / "vcpkg"
    groups = {}
    entries = _paragraphs((admin / "status").read_text(encoding="utf-8"))
    for fields in entries:
        if fields.pop("Status", None) != "install ok installed":
            raise ValueError("vcpkg status has a package that is not installed")
        name, triplet = fields["Package"], fields["Architecture"]
        if not _NAME.fullmatch(name) or not _NAME.fullmatch(triplet):
            raise ValueError("invalid installed package or triplet")
        group = groups.setdefault((name, triplet), [])
        if any(old.get("Feature") == fields.get("Feature") for old in group):
            raise ValueError(f"duplicate installed package or feature: {name}:{triplet}")
        group.append(fields)
    result = []
    info = admin / "info"
    used_lists, owned = set(), set()
    for (name, triplet), fields in sorted(groups.items()):
        core = next((item for item in fields if "Feature" not in item), None)
        if not core or not _HASH.fullmatch(core.get("Abi", "")):
            raise ValueError(f"missing core or ABI for {name}:{triplet}")
        version = core["Version"]
        if not version or not re.fullmatch(r"[A-Za-z0-9.+_-]+", version):
            raise ValueError(f"invalid installed version for {name}")
        listing = info / f"{name}_{version}_{triplet}.list"
        used_lists.add(listing)
        paths = set()
        for line in listing.read_text(encoding="utf-8").splitlines():
            path = _relative(line.rstrip("/"))
            if path.parts[0] != triplet:
                raise ValueError(f"wrong triplet in inventory for {name}: {path}")
            if line.endswith("/"):
                continue
            if len(path.parts) < 2 or path in owned:
                raise ValueError(f"invalid or multiply-owned installed file {path}")
            owned.add(path)
            paths.add(PurePosixPath(*path.parts[1:]))
        result.append(_Package(name, triplet, version, core["Abi"], fields, paths))
    if not result or set(info.glob("*.list")) != used_lists:
        raise ValueError("missing packages or unexpected inventory lists")
    found = {PurePosixPath(p.relative_to(installed).as_posix())
             for root in installed.iterdir() if root.name != "vcpkg"
             for p in ([root] if not root.is_dir() or root.is_symlink() else root.rglob("*"))
             if not p.is_dir() or p.is_symlink()}
    if found != owned:
        raise ValueError("physical installation does not match package inventories")
    return result


def _control_sort(fields):
    return sorted(fields, key=lambda item: item.get("Feature", ""))


def _audit_zip(package, installed, archive):
    with zipfile.ZipFile(archive) as zipped:
        files = {}
        seen = set()
        for item in zipped.infolist():
            path = _relative(item.filename.rstrip("/"))
            if path in seen:
                raise ValueError(f"duplicate ZIP member {path}")
            seen.add(path)
            if not item.is_dir():
                files[path] = item
        if set(files) != package.paths | {PurePosixPath("CONTROL"), PurePosixPath("BUILD_INFO")}:
            raise ValueError(f"ZIP files differ from installed inventory for {package.name}")
        control = PurePosixPath("CONTROL")
        if stat.S_ISLNK(files[control].external_attr >> 16):
            raise ValueError("ZIP CONTROL is not a regular file")
        if _control_sort(_paragraphs(zipped.read(files[control]).decode("utf-8"))) != _control_sort(package.fields):
            raise ValueError(f"ZIP CONTROL differs from installed status for {package.name}")
        copyright = PurePosixPath("share", package.name, "copyright")
        if copyright not in package.paths and package.name in {"vcpkg-gn", "vcpkg-tool-gn"}:
            # These headerless build helpers ship only a vcpkg-generated SPDX document.
            copyright = PurePosixPath("share", package.name, "vcpkg.spdx.json")
            if copyright in package.paths:
                notice = json.loads(zipped.read(files[copyright]))
                if (notice.get("spdxVersion") != "SPDX-2.3" or
                        not notice.get("name", "").startswith(f"{package.name}:{package.triplet}@")):
                    raise ValueError(f"wrong SPDX metadata for {package.name}")
        if copyright not in package.paths:
            raise ValueError(f"missing license for {package.name}")
        for path in package.paths:
            entry = installed / package.triplet / path
            triplet_root = installed / package.triplet
            if not entry.parent.resolve().is_relative_to(triplet_root):
                raise ValueError(f"installed member traverses a link outside triplet: {path}")
            kind = stat.S_IFMT(files[path].external_attr >> 16)
            if entry.is_symlink():
                if (path == copyright or kind != stat.S_IFLNK
                        or zipped.read(files[path]) != os.fsencode(os.readlink(entry))):
                    raise ValueError(f"ZIP file type or link differs: {path}")
                if not entry.resolve().is_relative_to(triplet_root):
                    raise ValueError(f"link target escapes triplet: {path}")
            elif (not entry.is_file() or kind not in (0, stat.S_IFREG)):
                raise ValueError(f"ZIP file type differs: {path}")
            else:
                with zipped.open(files[path]) as stream:
                    if _sha(stream) != _file_sha(entry):
                        raise ValueError(f"ZIP content differs: {path}")
        return copyright


def seal(installed, cache, destination, identity):
    """Audit a complete cache against actual install state, then seal original ZIPs."""
    installed, cache, destination = (Path(p).resolve() for p in (installed, cache, destination))
    if destination.exists() or destination.is_relative_to(cache) or destination.is_relative_to(installed):
        raise ValueError("sealed destination must be a new directory outside inputs")
    if destination.is_relative_to(_REPOSITORY):
        raise ValueError("sealed destination must be outside the repository")
    spec = _verified_spec(identity)
    allowed_triplets = {spec["target_triplet"], spec["host_triplet"]}
    packages = _inventory(installed)
    unexpected = {p.triplet for p in packages} - allowed_triplets
    if unexpected:
        raise ValueError(f"installed inventory contains unexpected triplets: {sorted(unexpected)}")
    expected = {f"{p.abi[:2]}/{p.abi}.zip" for p in packages}
    if len(expected) != len(packages):
        raise ValueError("package ABI collision")
    found = {p.relative_to(cache).as_posix()
             for p in cache.rglob("*") if p.is_symlink() or not p.is_dir()}
    if expected != found:
        raise ValueError(f"cache ZIP set differs; missing {sorted(expected - found)}, extra {sorted(found - expected)}")
    with tempfile.TemporaryDirectory(prefix=".cache-seal-", dir=destination.parent) as temp:
        stage = Path(temp) / "sealed"
        stage.mkdir()
        assets, components = [], []
        for package in packages:
            path = f"{package.abi[:2]}/{package.abi}.zip"
            original = cache / path
            if original.is_symlink() or not original.is_file():
                raise ValueError(f"invalid cache ZIP path {path}")
            target = stage / path
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(original, target)
            try:
                license_file = _audit_zip(package, installed, target)
            except (OSError, KeyError, zipfile.BadZipFile) as error:
                raise ValueError(f"invalid ZIP {path}: {error}") from error
            item = {"name": package.name, "triplet": package.triplet, "version": package.version,
                    "abi": package.abi, "path": path, "sha256": _file_sha(target),
                    "size": target.stat().st_size}
            assets.append(item)
            components.append({**item, "license_file": str(license_file),
                               "license_sha256": _file_sha(installed / package.triplet / license_file),
                               "control": package.fields})
        header = {"schema_version": 1, "input_digest": identity["input_digest"],
                  "variant": identity["variant"], "features": identity["features"]}
        _json(stage / "dependency-sbom.json", {**header, "packages": components})
        _json(stage / "cache-manifest.json", {**header, "packages": assets,
                                             "sbom_sha256": _file_sha(stage / "dependency-sbom.json")})
        # Serialize writes from cooperating seal calls. Renaming keeps the old
        # destination intact if audit or publication fails.
        lock = destination.with_name(f".{destination.name}.seal-lock")
        lock.mkdir()
        try:
            if destination.exists():
                raise ValueError("sealed destination already exists")
            for file in stage.rglob("*"):
                if file.is_file():
                    file.chmod(0o444)
            for directory in sorted((p for p in stage.rglob("*") if p.is_dir()), reverse=True):
                directory.chmod(0o555)
            stage.rename(destination)
            destination.chmod(0o555)
        finally:
            lock.rmdir()
    return destination
