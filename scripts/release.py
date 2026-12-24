"""Publish verified attachments through a supplied transport.

LocalReleaseService is an in-process simulator for exercising release behavior
with small fixtures. Authorization objects belong to that simulator instance.
"""

from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import re


@dataclass(frozen=True)
class Attachment:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Asset:
    path: Path
    attachment: Attachment

    @property
    def name(self):
        return self.attachment.name

    @classmethod
    def from_file(cls, path):
        path = Path(path).resolve()
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            size = stream.tell()
        return cls(path, Attachment(path.name, size, digest))


@dataclass(frozen=True)
class Candidate:
    repository: str
    tag: str
    commit: str
    assets: tuple[Asset, ...]

    @property
    def identity(self):
        return (self.repository, self.tag, self.commit,
                tuple(sorted((a.attachment for a in self.assets), key=lambda a: a.name)))

    def __post_init__(self):
        if not self.repository or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", self.tag):
            raise ValueError("release requires a repository and valid tag")
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", self.commit):
            raise ValueError("release requires a complete builder commit")
        names = set()
        for asset in self.assets:
            a = asset.attachment
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", a.name)
                    or a.name in names or a.size < 0 or not re.fullmatch(r"[0-9a-f]{64}", a.sha256)):
                raise ValueError("invalid or duplicate attachment metadata")
            names.add(a.name)
        if not names:
            raise ValueError("release requires verified attachments")


@dataclass(frozen=True)
class Release:
    repository: str
    tag: str
    commit: str
    expected: tuple[Attachment, ...]
    assets: tuple[Attachment, ...] = ()
    status: str = "draft"

    @property
    def identity(self):
        return self.repository, self.tag, self.commit, self.expected


class LocalReleaseService:
    """Simulate authenticated writes and immutable published assets locally."""

    def __init__(self):
        self._permits = {}
        self._releases = {}
        self._contents = {}
        self._events = []

    @property
    def events(self):
        return tuple(self._events)

    def authorize(self, candidate):
        permit = object()
        self._permits[permit] = candidate.identity
        return permit

    def check_authorization(self, candidate, permit):
        if self._permits.get(permit) != candidate.identity:
            raise PermissionError("write authorization does not cover this candidate")

    def lookup(self, repository, tag):
        return self._releases.get((repository, tag))

    def _current(self, candidate, permit, status):
        self.check_authorization(candidate, permit)
        release = self.lookup(candidate.repository, candidate.tag)
        if release is None or release.identity != candidate.identity:
            raise ValueError("tag belongs to a different candidate")
        if release.status != status:
            raise ValueError(f"cannot change an immutable {release.status} release")
        return release

    def create_draft(self, candidate, permit):
        self.check_authorization(candidate, permit)
        key = candidate.repository, candidate.tag
        if self.lookup(*key) is not None:
            raise ValueError("release tag is occupied")
        release = Release(*candidate.identity)
        self._releases[key] = release
        self._events.append(("draft", candidate.tag))
        return release

    def upload(self, candidate, permit, name, stream):
        release = self._current(candidate, permit, "draft")
        expected = next((a for a in release.expected if a.name == name), None)
        if expected is None or any(a.name == name for a in release.assets):
            raise ValueError(f"unexpected or occupied attachment {name}")
        content = stream.read()
        observed = Attachment(name, len(content), hashlib.sha256(content).hexdigest())
        if observed != expected:
            raise ValueError(f"attachment {name} differs from verified bytes")
        self._contents[candidate.repository, candidate.tag, name] = content
        key = candidate.repository, candidate.tag
        self._releases[key] = replace(release, assets=release.assets + (observed,))
        self._events.append(("upload", candidate.tag, name))

    def finish(self, candidate, permit):
        release = self._current(candidate, permit, "draft")
        if set(release.assets) != set(release.expected):
            raise ValueError("draft is missing verified attachments")
        complete = replace(release, status="published")
        self._releases[candidate.repository, candidate.tag] = complete
        self._events.append(("publish", candidate.tag))
        return complete

    def withdraw(self, candidate, permit):
        release = self._current(candidate, permit, "published")
        self._releases[candidate.repository, candidate.tag] = replace(release, status="withdrawn")
        self._events.append(("withdraw", candidate.tag))

    def read_asset(self, repository, tag, name):
        return self._contents[repository, tag, name]


def _existing(transport, candidate):
    release = transport.lookup(candidate.repository, candidate.tag)
    if release is None:
        return None
    if release.identity != candidate.identity:
        raise ValueError("tag belongs to a different candidate")
    if release.status != "draft":
        raise ValueError("release tag is occupied")
    if not set(release.assets) <= set(release.expected) or len({a.name for a in release.assets}) != len(release.assets):
        raise ValueError("draft attachments differ from verified inventory")
    return release


def publish(transport, candidate, permit):
    """Upload an already verified candidate, resume an identical draft, and publish."""
    transport.check_authorization(candidate, permit)
    release = _existing(transport, candidate)
    for asset in candidate.assets:
        if Asset.from_file(asset.path).attachment != asset.attachment:
            raise ValueError(f"attachment {asset.name} differs from verified bytes")
    if release is None:
        release = transport.create_draft(candidate, permit)
    uploaded = {a.name for a in release.assets}
    for asset in candidate.assets:
        if asset.name not in uploaded:
            with asset.path.open("rb") as stream:
                transport.upload(candidate, permit, asset.name, stream)
    release = _existing(transport, candidate)
    if release is None or set(release.assets) != set(release.expected):
        raise ValueError("draft is missing verified attachments")
    return transport.finish(candidate, permit)


def choose_approved(transport, approved):
    """Select the first still-published entry matching the caller's approval."""
    for expected in approved:
        current = transport.lookup(expected.repository, expected.tag)
        if (current and current.status == "published"
                and current.identity == expected.identity
                and set(current.assets) == set(expected.assets) == set(current.expected)):
            return current
    raise ValueError("no matching approved release available")
