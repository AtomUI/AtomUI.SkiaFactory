"""Synchronize a pinned vcpkg cache without invoking the build tool."""

from pathlib import Path
import re
import shutil
import tempfile
from urllib.parse import quote, urlsplit

from scripts.cache_catalog import component, inspect_bundle, load_metadata, validate_release
from scripts.cache_recipe import tree_digest
from scripts.contracts import decode, validate
from scripts.targets import validate_tag
from tools.download import PROJECT, check_base_url, digest, download, installation_lock, verified_file

_HASH = re.compile(r"[0-9a-f]{64}")


def binary_sources(directory):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir() or any(c in str(directory) for c in ",;"):
        raise ValueError("cache directory is not a valid vcpkg files source")
    return f"clear;files,{directory},read"


def _directory(path):
    if path.is_symlink():
        raise ValueError(f"unexpected cache directory link {path.name}")
    path.mkdir(exist_ok=True)
    return path


def _preflight(plan, inputs):
    if plan is None:
        raise ValueError("approved cache has no offline requirements")
    inputs = inputs or {}
    for key, expected in plan.items():
        if key not in inputs:
            raise ValueError(f"missing offline {key}")
        path = Path(inputs[key])
        try:
            actual = tree_digest(path) if expected["kind"] == "tree" else digest(path)
        except (OSError, ValueError) as error:
            raise ValueError(f"missing or invalid offline {key}") from error
        if actual != expected["sha256"]:
            raise ValueError(f"offline {key} digest mismatch")


def _verify_installed(directory, downloads):
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("expected a real installation directory")
    files = {}
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError("cache contains a link")
        if not path.is_dir():
            files[path.relative_to(directory).as_posix()] = path
    if files.keys() != downloads.keys():
        raise ValueError("installed cache file set differs from approved variant")
    for name, path in files.items():
        reference = downloads[name]
        if not path.is_file() or path.stat().st_size != reference.stat().st_size or digest(path) != digest(reference):
            raise ValueError(f"installed cache bytes differ for {name}")


def sync(base_url, approval, root, *, fetch=download, offline=False, local_inputs=None):
    """Synchronize an approved release variant and atomically select it."""
    required = {"repository", "tag", "profile", "variant", "manifest_sha256", "cache_manifest_sha256"}
    unified = str(approval.get("tag", "")).startswith("m")
    if unified:
        required.add("version_manifest_sha256")
    if set(approval) != required:
        raise ValueError("complete approved cache identity required")
    for key in (k for k in required if k.endswith("_sha256")):
        if not _HASH.fullmatch(approval[key]):
            raise ValueError(f"invalid approval digest {key}")
    profile, variant = (component(approval[key]) for key in ("profile", "variant"))
    tag = component(approval["tag"])
    check_base_url(base_url)
    expected_path = f"/{approval['repository']}/releases/download"
    if urlsplit(base_url).path.rstrip("/") != expected_path:
        raise ValueError("release base URL does not match approved repository")
    root = Path(root).resolve()
    if root.is_relative_to(PROJECT) or any(c in str(root) for c in ",;"):
        raise ValueError("cache root must be outside the repository and usable by vcpkg")
    root.mkdir(parents=True, exist_ok=True)
    with installation_lock(root):
        if unified:
            return _sync_version(base_url, tag, profile, variant, approval, root, fetch, offline, local_inputs)
        return _sync(base_url, tag, profile, variant, approval, root, fetch, offline, local_inputs)


def _sync_version(base_url, tag, profile, variant, approval, root, fetch, offline, local_inputs):
    """Materialize one approved cache, without requesting private per-ABI release URLs."""
    validate_tag(tag)
    base = base_url.rstrip("/") + "/" + tag + "/"
    blobs = _directory(root / "blobs")

    def obtain(name, sha, size=None):
        def get(url):
            if offline:
                raise ValueError("required attachment is missing from offline cache")
            return fetch(url)

        target = blobs / (sha + ".blob")
        verified_file(target, get, base + name, sha, size)
        return target

    catalog = obtain("manifest.json", approval["version_manifest_sha256"])
    doc = decode(catalog.read_text(encoding="utf-8"))
    validate("manifest", doc)
    if doc["tag"] != tag or profile not in doc.get("caches", {}):
        raise ValueError("version does not contain approved cache")
    entry = doc["caches"][profile]
    if entry["manifest_sha256"] != approval["manifest_sha256"] or entry["variant"] != variant:
        raise ValueError("unexpected cache manifest or variant")
    archive = obtain(entry["name"], entry["sha256"], entry["size"])
    revision = int(tag.rsplit("-r", 1)[1]) if "-r" in tag else 1
    with tempfile.TemporaryDirectory(dir=root) as temp:
        folder = Path(temp)
        observed = inspect_bundle(archive, dict(doc, revision=revision), profile, approval["repository"], folder)
        if entry != observed:
            raise ValueError("cache bundle differs from approved version")
        manifest = decode((folder / "release-manifest.json").read_text(encoding="utf-8"))
        return _sync(base_url, manifest["tag"], profile, variant, approval, root, fetch, offline,
                     local_inputs, embedded=folder)


def _sync(base_url, tag, profile, variant, approval, root, fetch, offline, local_inputs, *, embedded=None):
    blob_root = _directory(root / "blobs")
    installed = _directory(root / "installed")
    active = _directory(root / "active")
    base = base_url.rstrip("/") + "/" + quote(tag) + "/"

    def get(url):
        if offline:
            raise ValueError("required attachment is missing from offline cache")
        return fetch(url)

    def fetch_blob(asset):
        if embedded is not None:
            name = asset["name"].removeprefix(variant + "-")
            path = embedded / name
            if path.parent != embedded or digest(path) != asset["sha256"] or (
                    "size" in asset and path.stat().st_size != asset["size"]):
                raise ValueError("cache member differs from approval")
            return path
        target = blob_root / (asset["sha256"] + ".blob")
        verified_file(target, get, base + quote(asset["name"]), asset["sha256"], asset.get("size"))
        return target

    manifest_path = fetch_blob({"name": "release-manifest.json", "sha256": approval["manifest_sha256"]})
    release = decode(manifest_path.read_text(encoding="utf-8"))
    validate_release(release)
    if ((release["repository"], release["tag"], release["profile"])
            != (approval["repository"], tag, profile) or variant not in release["variants"]):
        raise ValueError("release does not contain approved cache identity")
    selected = release["variants"][variant]
    if selected["cache_manifest"]["sha256"] != approval["cache_manifest_sha256"]:
        raise ValueError("approved cache manifest digest differs")
    if offline:
        _preflight(selected.get("offline_inputs"), local_inputs)
    cache_manifest = fetch_blob(selected["cache_manifest"])
    sbom = fetch_blob(selected["sbom"])
    lock, packages = load_metadata(cache_manifest, sbom)
    if (lock["variant"] != variant or lock["features"] != selected["features"]
            or lock["input_digest"] != selected["input_digest"]):
        raise ValueError("release variant does not match sealed metadata")
    if {p["path"]: abi for abi, p in packages.items()} != selected["packages"]:
        raise ValueError("release package map does not match sealed metadata")
    downloads = {"cache-manifest.json": cache_manifest, "dependency-sbom.json": sbom}
    for abi, item in packages.items():
        asset = release["assets"][abi]
        if (asset["sha256"], asset["size"]) != (item["sha256"], item["size"]):
            raise ValueError(f"release bytes differ from sealed metadata for ABI {abi}")
        downloads[item["path"]] = fetch_blob(asset)
    destination = installed / f"{tag}.{variant}.{approval['manifest_sha256']}"
    pointer = active / f"{profile}.{variant}"
    if destination.is_symlink() or pointer.is_symlink():
        raise ValueError("cache publication path is a link")

    with tempfile.TemporaryDirectory(prefix=".stage-", dir=installed) as temp:
        staged = Path(temp)
        if destination.exists():
            _verify_installed(destination, downloads)
        else:
            ready = staged / "ready"
            ready.mkdir()
            for name, source in downloads.items():
                target = ready / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
                target.chmod(0o444)
            _verify_installed(ready, downloads)
            for child in ready.iterdir():
                if child.is_dir():
                    child.chmod(0o555)
            ready.rename(destination)
            destination.chmod(0o555)
        update = staged / "pointer"
        update.write_text(destination.name + "\n", encoding="utf-8")
        update.replace(pointer)
    return destination
