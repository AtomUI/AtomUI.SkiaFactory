"""GitHub CLI transport. Only the approved release job may construct a write permit."""

import json
import os
import subprocess
import time

from scripts import release

from . import artifacts
from .common import fingerprint, require, summary, workspace, write


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def policy():
    require(os.environ.get("GH_TOKEN"), "missing read-only policy credential")
    require(artifacts.api("immutable-releases").get("enabled") is True, "immutable releases required")


class GitHub:
    def __init__(self, candidate, operation=None):
        self.candidate = candidate
        self.operation = operation
        self.permit = object() if operation in ("draft", "publish") else None
        inventory = [vars(asset) for asset in candidate.identity[-1]]
        self.marker = "SkiaFactory " + fingerprint([*candidate.identity[:3], inventory])
        self.repo = f"repos/{candidate.repository}"
        self.release_id = None

    def check_authorization(self, candidate, permit):
        if not self.permit or permit is not self.permit or self.candidate.identity != candidate.identity:
            raise PermissionError("no approved write for this candidate")

    def list_all(self, path):
        return [row for page in json.loads(gh("api", "--paginate", "--slurp", f"{self.repo}/{path}")) for row in page]

    def refs(self):
        tag = self.candidate.tag
        return [r for r in self.list_all(f"git/matching-refs/tags/{tag}") if r["ref"] == "refs/tags/" + tag]

    def lookup(self, repository, tag):
        c = self.candidate
        require((repository, tag) == (c.repository, c.tag), "unrelated lookup")
        releases = [r for r in self.list_all("releases?per_page=100") if r["tag_name"] == tag]
        refs = self.refs()
        if not releases:
            require(not refs, "release tag is already occupied")
            return None
        require(len(releases) == 1, "ambiguous draft")
        remote = releases[0]
        require(
            remote["target_commitish"] == c.commit and remote["body"] == self.marker,
            "draft belongs to another candidate",
        )
        if remote["draft"]:
            require(not refs, "tag appeared before publication")
        else:
            require(
                remote["immutable"]
                and len(refs) == 1
                and refs[0]["object"]["type"] == "commit"
                and refs[0]["object"]["sha"] == c.commit,
                "unexpected release tag or mutable publication",
            )
        self.release_id = remote["id"]
        assets = self.list_all(f"releases/{self.release_id}/assets?per_page=100")
        require(
            all(a["state"] == "uploaded" and (a.get("digest") or "").startswith("sha256:") for a in assets),
            "incomplete or unverified remote assets",
        )
        uploaded = tuple(release.Attachment(a["name"], a["size"], a["digest"][7:]) for a in assets)
        return release.Release(*c.identity, assets=uploaded, status="draft" if remote["draft"] else "published")

    def create_draft(self, candidate, permit):
        self.check_authorization(candidate, permit)
        gh(
            "release",
            "create",
            candidate.tag,
            "--repo",
            candidate.repository,
            "--draft",
            "--target",
            candidate.commit,
            "--title",
            candidate.tag,
            "--notes",
            self.marker,
        )
        # The list endpoint can lag a successful creation. Retry only the
        # read, never the creation, and retain all identity and tag checks.
        for delay in (0, 1, 2, 4, 8, 16):
            if delay:
                time.sleep(delay)
            draft = self.lookup(candidate.repository, candidate.tag)
            if draft is not None:
                break
        require(draft and draft.status == "draft" and not draft.assets, "unexpected new draft")
        return draft

    def upload(self, candidate, permit, name, stream):
        self.check_authorization(candidate, permit)
        asset = next(a for a in candidate.assets if a.name == name)
        require(stream.name == str(asset.path), "unexpected attachment source")
        gh("release", "upload", candidate.tag, str(asset.path), "--repo", candidate.repository)

    def finish(self, candidate, permit):
        self.check_authorization(candidate, permit)
        if self.operation == "publish":
            gh("api", "--method", "PATCH", f"{self.repo}/releases/{self.release_id}", "-F", "draft=false")
        remote = self.lookup(candidate.repository, candidate.tag)
        status = "published" if self.operation == "publish" else "draft"
        require(
            remote and remote.status == status and set(remote.assets) == set(remote.expected),
            "remote release differs from approval",
        )
        return remote


def preflight(candidate):
    transport = GitHub(candidate)
    current = transport.lookup(candidate.repository, candidate.tag)
    require(
        not current or current.status == "draft" and set(current.assets) <= set(current.expected),
        "occupied tag or conflicting attachments",
    )
    present = set(current.assets) if current else set()
    summary(
        f"### {candidate.repository} · {candidate.tag}\n\nBuilder {candidate.commit} · "
        f"manifest {os.environ['MANIFEST']}\n"
    )
    for asset in candidate.assets:
        state = "matched" if asset.attachment in present else "to upload or recheck after approval"
        summary(f"- {asset.name} · {asset.attachment.sha256} · {state}")


def publish(candidate, operation):
    require(
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("GITHUB_WORKFLOW_REF", "").startswith(
            f"{candidate.repository}/.github/workflows/publish.yml@refs/heads/"
        ),
        "unexpected release entry",
    )
    require(
        os.environ["GITHUB_REF"] == "refs/heads/" + artifacts.api("")["default_branch"],
        "release requires the default branch",
    )
    transport = GitHub(candidate, operation)
    result = release.publish(transport, candidate, transport.permit)
    summary(f"{candidate.tag} · {result.status} · {len(result.assets)} assets")


def audit(candidate):
    report = {
        "repository": candidate.repository,
        "tag": candidate.tag,
        "commit": candidate.commit,
        "verified": False,
        "assets": {},
    }
    try:
        remote = GitHub(candidate).lookup(candidate.repository, candidate.tag)
        require(
            remote and remote.status == "published" and set(remote.assets) == set(remote.expected),
            "immutable release or asset set mismatch",
        )
        args = ["--repo", candidate.repository]
        gh("release", "verify", candidate.tag, *args)
        directory = workspace() / "readback"
        directory.mkdir()
        gh("release", "download", candidate.tag, "--dir", str(directory), *args)
        for asset in candidate.assets:
            path = directory / asset.name
            observed = release.Asset.from_file(path).attachment
            report["assets"][asset.name] = {"expected": asset.attachment.sha256, "actual": observed.sha256}
            require(observed == asset.attachment, f"changed release attachment: {asset.name}")
            gh("release", "verify-asset", candidate.tag, str(path), *args)
        report["verified"] = True
    finally:
        write(workspace() / "audit.json", report)
    summary(f"{candidate.tag} · channel verified · {len(candidate.assets)} attachments")
