"""Fetch verified immutable source or tool archives to an external cache."""

import hashlib
import os
import re
import socket
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

REPOSITORY = Path(__file__).resolve().parents[1]


def open_asset(asset, opener):
    """Retry transient responses only, using the same origin and frozen digest."""
    for delay in (2, 5, 12, None):
        try:
            return opener(asset["url"])
        except HTTPError as error:
            if delay is None or error.code not in {429, 502, 503, 504}:
                raise
            error.close()
            print(f"HTTP {error.code} for asset {asset['sha256']}, retrying in {delay}s", flush=True)
        except (URLError, ConnectionError, TimeoutError) as error:
            reason = getattr(error, "reason", error)
            if delay is None or not isinstance(reason, (socket.gaierror, ConnectionError, TimeoutError)):
                raise
            print(f"{type(reason).__name__} at {urlsplit(asset['url']).hostname} "
                  f"for asset {asset['sha256']}, retrying in {delay}s", flush=True)
        time.sleep(delay)


def verify(path, asset):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"asset is not a regular file: {path}")
    if "bytes" in asset and path.stat().st_size != asset["bytes"]:
        raise ValueError(f"asset size mismatch: {path}")
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != asset["sha256"]:
            raise ValueError(f"asset digest mismatch: expected {asset['sha256']}, got {actual}")


def canonical_gitiles_tar(source, output):
    """Gitiles stamps entries at download time. Pin the uncompressed tar with zero mtimes."""
    with tarfile.open(fileobj=source, mode="r|gz") as archive, tarfile.open(
        fileobj=output, mode="w|", format=tarfile.PAX_FORMAT
    ) as result:
        for item in archive:
            if not (item.isfile() or item.isdir() or item.issym()):
                raise ValueError(f"unsupported Gitiles entry: {item.name}")
            item.mtime = 0
            item.pax_headers.pop("mtime", None)
            result.addfile(item, archive.extractfile(item) if item.isfile() else None)


def obtain(asset, cache, *, offline=False, opener=None):
    """Publish only verified bytes, leaving prior entries untouched on failure."""
    format_name = asset.get("archive_format", "raw")
    if format_name == "gitiles-tar":
        revision = asset.get("revision", "")
        if (not re.fullmatch("[0-9a-f]{40}", revision)
                or not re.fullmatch(r"https://[a-z0-9-]+\.googlesource\.com/.+/\+archive/" +
                                    revision + r"\.tar\.gz", asset["url"])):
            raise ValueError("expected a Gitiles URL with the locked revision")
    elif format_name != "raw":
        raise ValueError("unknown asset archive format")
    fingerprint = asset["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", fingerprint):
        raise ValueError("invalid asset SHA-256")
    destination = Path(cache).resolve() / fingerprint
    if destination.is_relative_to(REPOSITORY):
        raise ValueError("asset cache must be outside the repository")
    if destination.exists() or destination.is_symlink():
        verify(destination, asset)
        return destination
    if offline:
        raise ValueError(f"offline cache miss: {fingerprint}")
    uri = urlsplit(asset["url"])
    if uri.scheme != "https" or not uri.hostname or uri.username is not None:
        raise ValueError("asset URL must use HTTPS without credentials")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if opener is None:
        def opener(url):
            return urlopen(url, timeout=30)
    with tempfile.TemporaryDirectory(prefix=".download-", dir=destination.parent) as temporary:
        candidate = Path(temporary) / "asset"
        with open_asset(asset, opener) as source, candidate.open("xb") as output:
            if hasattr(source, "geturl") and urlsplit(source.geturl()).scheme != "https":
                raise ValueError("asset redirected away from HTTPS")
            if format_name == "gitiles-tar":
                canonical_gitiles_tar(source, output)
            else:
                size = 0
                while chunk := source.read(1024 * 1024):
                    size += len(chunk)
                    if "bytes" in asset and size > asset["bytes"]:
                        raise ValueError("asset exceeds declared size")
                    output.write(chunk)
        verify(candidate, asset)
        candidate.chmod(0o444)
        try:
            os.link(candidate, destination)
        except FileExistsError:
            verify(destination, asset)
    return destination


def obtain_skia(lock, cache, *, offline=False, opener=None):
    """Use the locked archive URL and digest chosen by the revision resolver."""
    return obtain({"url": lock["archive_url"], "sha256": lock["archive_sha256"]},
                  cache, offline=offline, opener=opener)
