"""Install or select a pinned SkiaFactory archive using a local cache."""

import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import tarfile
import tempfile
import time
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

from scripts.contracts import decode, validate, validate_asset

PROJECT = Path(__file__).resolve().parents[1]


def safe_parts(path):
    parts = path.split("/")
    for part in parts:
        if (not part or part in {".", ".."} or part.endswith((".", " "))
                or re.search(r'[\\:<>"|?*\x00-\x1f]', part)
                or re.fullmatch(r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\..*)?", part,
                                re.IGNORECASE)):
            raise ValueError(f"unsafe archive path {path!r}")
    return parts


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_base_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment):
        raise ValueError("the release base must be an HTTPS URL without embedded credentials, query or fragment")


def download(url):
    check_base_url(url)
    response = urlopen(url, timeout=30)
    if (urlsplit(response.geturl()).scheme != "https"
            or urlsplit(response.geturl()).username is not None):
        response.close()
        raise ValueError("the final release URL must use HTTPS")
    return response


def verified_file(path, fetch, url, sha256, size=None, limit=16 * 1024 * 1024):
    if path.is_symlink():
        raise ValueError(f"unexpected cache link {path.name}")
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=path.parent) as directory:
            staged = Path(directory) / "download"
            remaining = size if size is not None else limit
            with fetch(url) as incoming, staged.open("xb") as out:
                while chunk := incoming.read(1024 * 1024):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise ValueError("download exceeds advertised size")
                    out.write(chunk)
            if digest(staged) != sha256 or (size is not None and remaining != 0):
                raise ValueError("incorrect download digest or size")
            staged.replace(path)
    if not path.is_file() or (size is not None and path.stat().st_size != size) or digest(path) != sha256:
        raise ValueError(f"incorrect cached digest or size for {path.name}")


def inspect_archive(archive, top, root, extracting):
    """Check and materialize or recheck the archive's files."""
    seen = set()
    expected = set()
    spellings = {}
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            parts = safe_parts(member.name)
            if parts[0] != top or not (member.isdir() or member.isfile()):
                raise ValueError(f"unexpected archive member {member.name!r}")
            folded = member.name.casefold()
            if folded in seen:
                raise ValueError(f"duplicate archive path {member.name!r}")
            seen.add(folded)
            for i in range(1, len(parts) + 1):
                name = "/".join(parts[:i])
                if spellings.setdefault(name.casefold(), name) != name:
                    raise ValueError(f"conflicting archive path {name!r}")
                expected.add(name)
            if len(parts) == 1 and not member.isdir():
                raise ValueError("archive root must be a directory")
            destination = root.joinpath(*parts)
            if not extracting and any(root.joinpath(*parts[:i]).is_symlink()
                                      for i in range(1, len(parts) + 1)):
                raise ValueError(f"unexpected installed link {member.name!r}")
            if member.isdir():
                if extracting:
                    destination.mkdir(parents=True, exist_ok=True)
                elif destination.is_symlink() or not destination.is_dir():
                    raise ValueError(f"invalid installed directory {member.name!r}")
                continue
            with tar.extractfile(member) as source:
                if extracting:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with destination.open("xb") as out:
                        while data := source.read(1024 * 1024):
                            out.write(data)
                    destination.chmod(0o755 if member.mode & 0o111 else 0o644)
                elif (destination.is_symlink() or not destination.is_file()
                      or destination.stat().st_size != member.size
                      or digest(destination) != hashlib.file_digest(source, "sha256").hexdigest()):
                    raise ValueError(f"invalid installed file {member.name!r}")
    actual = {top}
    actual.update(path.relative_to(root).as_posix() for path in (root / top).rglob("*"))
    if actual != expected or any((root / p).is_symlink() for p in actual):
        raise ValueError("installed directory differs from the verified archive")


@contextmanager
def installation_lock(root):
    lock = root / ".install-lock"
    if lock.is_symlink():
        raise ValueError("unexpected installation lock link")
    with lock.open("a+b") as stream:
        if os.name == "nt":
            import msvcrt

            def lock_file():
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def lock_file():
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + 30
        while True:
            try:
                lock_file()
                break
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise ValueError("cannot acquire the installation lock") from error
                time.sleep(0.05)
        # Closing the descriptor also releases the lock if the process exits.
        yield


def install(base_url, tag, rid, manifest_sha256, root, *, fetch=download, offline=False):
    """Return the selected package path and atomically update the RID pointer."""
    if (not re.fullmatch(r"m[1-9][0-9]*-[0-9a-f]{10}(?:-r(?:[2-9]|[1-9][0-9]+))?", tag)
            or not re.fullmatch("[0-9a-f]{64}", manifest_sha256)):
        raise ValueError("a fixed release tag and manifest SHA-256 are required")
    safe_parts(rid)
    if "/" in rid:
        raise ValueError("RID must be a single path component")
    check_base_url(base_url)
    root = root.resolve()
    if root.is_relative_to(PROJECT):
        raise ValueError("the installation root must be outside this repository")
    root.mkdir(parents=True, exist_ok=True)
    with installation_lock(root):
        return _install(base_url, tag, rid, manifest_sha256, root, fetch, offline)


def validate_installed_package(manifest, rid, directory):
    raw = (directory / "build-info.json").read_bytes()
    validate_asset(manifest, rid, raw)
    record = decode(raw.decode("utf-8"))

    def required_file(path):
        if not (directory / path).is_file():
            raise ValueError(f"missing package file {path!r}")

    def required_directory(path):
        candidate = directory / path
        if not candidate.is_dir() or not any(item.is_file() for item in candidate.rglob("*")):
            raise ValueError(f"missing or empty package directory {path!r}")

    required_file("README.md")
    required_directory("examples/minimal")
    required_directory("licenses")
    asset = manifest["assets"][rid]
    for entry in record["targets"]:
        target = entry["target"]
        profile = "out/Release-" + record["target_name"]
        if asset.get("xcframework"):
            profile += "/" + target["id"]
        for name in ("args.gn", "defines.txt"):
            required_file(f"{profile}/{name}")
        usage = entry["usage"]
        for path in usage["includes"]:
            required_directory(path)
        for path in usage["libraries"]:
            if path.endswith(".xcframework") and asset.get("xcframework"):
                required_file(path + "/Info.plist")
                if not any(item.is_file() for item in (directory / path).rglob("*.a")):
                    raise ValueError(f"missing XCFramework archive in {path!r}")
            else:
                required_file(path)
        for path in usage["resources"]:
            if (directory / path).is_dir():
                required_directory(path)
            else:
                required_file(path)
        if target["os"] in {"windows", "linux", "macos", "android"}:
            required_file("lib/cmake/SkiaFactory/SkiaFactoryConfig.cmake")
    for dependency in record["dependencies"]:
        required_file(dependency["license"])


def _install(base_url, tag, rid, manifest_sha256, root, fetch, offline):
    def get(url):
        if offline:
            raise ValueError("required release file is absent from the offline cache")
        return fetch(url)

    cache = root / "cache"
    installed = root / "installed"
    for directory in (cache, installed):
        if directory.is_symlink():
            raise ValueError(f"unexpected directory link {directory.name}")
        directory.mkdir(exist_ok=True)
    release_url = base_url.rstrip("/") + "/" + quote(tag)
    manifest_path = cache / f"{manifest_sha256}.json"
    verified_file(manifest_path, get, release_url + "/manifest.json", manifest_sha256)
    manifest = decode(manifest_path.read_text(encoding="utf-8"))
    validate("manifest", manifest)
    if manifest["tag"] != tag or rid not in manifest["assets"]:
        raise ValueError("manifest does not contain the requested version and RID")
    asset = manifest["assets"][rid]
    archive = cache / f"{asset['sha256']}.tar.gz"
    verified_file(archive, get, release_url + "/" + quote(asset["name"]), asset["sha256"], asset["size"])
    top = asset["name"].removesuffix(".tar.gz")
    destination = installed / top
    if destination.is_symlink():
        raise ValueError("unexpected package directory link")
    with tempfile.TemporaryDirectory(dir=installed) as temp:
        staged = Path(temp)
        if destination.exists():
            # The comparison also checks the complete set, including hidden files within the package.
            inspect_archive(archive, top, installed, extracting=False)
            validate_installed_package(manifest, rid, destination)
        else:
            inspect_archive(archive, top, staged, extracting=True)
            validate_installed_package(manifest, rid, staged / top)
            (staged / top).rename(destination)
        pointer = staged / "current"
        pointer.write_text(top + "\n", encoding="utf-8")
        pointer.replace(root / f"current-{rid}")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="release download base ending in /releases/download")
    parser.add_argument("--tag", required=True)
    parser.add_argument("--rid", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--offline", action="store_true", help="select an earlier pinned release from local cache")
    args = parser.parse_args()
    try:
        print(install(args.base_url, args.tag, args.rid, args.manifest_sha256,
                      args.root, offline=args.offline))
    except (OSError, ValueError, KeyError, tarfile.TarError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
