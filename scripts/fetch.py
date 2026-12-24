"""Fetch verified immutable source or tool archives to an external cache."""

import hashlib
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from urllib.request import urlopen


REPOSITORY = Path(__file__).resolve().parents[1]


def verify(path, asset):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"asset is not a regular file: {path}")
    if "bytes" in asset and path.stat().st_size != asset["bytes"]:
        raise ValueError(f"asset size mismatch: {path}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != asset["sha256"]:
            raise ValueError(f"asset digest mismatch: {path}")


def obtain(asset, cache, *, offline=False, opener=None):
    """Publish only verified bytes, leaving prior entries untouched on failure."""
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
        with opener(asset["url"]) as source, candidate.open("xb") as output:
            if hasattr(source, "geturl") and urlsplit(source.geturl()).scheme != "https":
                raise ValueError("asset redirected away from HTTPS")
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
