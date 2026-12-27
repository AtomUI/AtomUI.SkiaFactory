"""Stage immutable inputs in one version draft and publish the complete binary set."""

from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import quote
import time

from scripts import contracts
from . import artifacts, cache, channel, matrix
from .common import commit, digest, encode, fingerprint, output, parse_ref, read, require, summary, workspace, write
from .version_release import METADATA, cache_entry, inventory, metadata, notes, sdk_entry


def collect(root, kind, selection, index_ref, run_id, lock, requested):
    """Return the successful subset. A failed matrix member cannot discard another package."""
    require(parse_ref(index_ref)[0] == run_id, "index from another run")
    index = artifacts.fetch(index_ref, "index", root / "index", kind)
    require(index["producer"] == lock["factory_commit"] and parse_ref(index["lock"])[0] == run_id, "foreign batch")
    actual = artifacts.fetch(index["lock"], "lock", root / "lock", kind)
    require(lock == actual, "unexpected batch inputs")
    rows = {r["key"]: r for r in matrix.select(selection, kind)}
    found = [item["key"] for item in index["packages"]] + index["missing"]
    require(set(requested) <= rows.keys() and sorted(found) == sorted(set(requested)), "selection mismatch")
    names = inventory(lock["tag"])
    files = []
    for item in index["packages"]:
        key = item["key"]
        require(parse_ref(item["ref"])[0] == run_id, "package from another run")
        folder = root / key
        r = artifacts.fetch(item["ref"], "package", folder, kind)
        require(r["producer"] == lock["factory_commit"] and r["key"] == key and r["lock"] == index["lock"]
                and r["targets"] == item["targets"] == rows[key]["targets"], f"invalid {key} receipt")
        name = names[kind, key]
        path = folder / name
        if kind == "cache":
            doc, _ = cache.check(folder, rows[key])
            require(doc["builder_commit"] == lock["factory_commit"] and doc["revision"] == lock["revision"]
                    and doc["recipe_commit"] == lock["consumer_commit"]
                    and r["name"] == "release-manifest.json" and r["download"] == name
                    and digest(path) == r["download_sha256"], "cache mismatch")
            primary = folder / "release-manifest.json"
        else:
            require(r["name"] == name and r["tag"] == lock["tag"], "unexpected platform name or tag")
            primary = path
        require(primary.stat().st_size == r["size"] and digest(primary) == r["sha256"] == item["sha256"],
                f"bad archive for {key}")
        if kind == "cache":
            require(cache_entry(path, lock, key)["manifest_sha256"] == r["sha256"],
                    f"cache bundle does not contain the original release manifest: {key}")
        else:
            require(sdk_entry(path, lock, key)["build_info_sha256"] == r["build_info_sha256"],
                    f"wrong SDK metadata for {key}")
        files.append(path)
    return files


def send(repo, endpoint, method, **data):
    response = subprocess.check_output(
        ["gh", "api", "--method", method, f"repos/{repo}/{endpoint}", "--input", "-"],
        input=encode(data).encode())
    return json.loads(response)


def upload(repo, release_id, path):
    """Attach bytes to the checked draft ID, without a second tag lookup or clobber."""
    endpoint = f"/repos/{repo}/releases/{int(release_id)}/assets?name={quote(path.name, safe='')}"
    connection = HTTPSConnection("uploads.github.com", timeout=600)
    try:
        with path.open("rb") as stream:
            connection.request("POST", endpoint, body=stream, headers={
                "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                "User-Agent": "AtomUI.SkiaFactory",
                "Content-Type": "application/octet-stream",
                "Content-Length": str(path.stat().st_size),
            })
            response = connection.getresponse()
            require(response.status == 201, f"upload of {path.name} failed with HTTP {response.status}")
            checked_assets([json.load(response)], {path.name})
    finally:
        connection.close()


def download(asset, path):
    with path.open("xb") as stream:
        subprocess.run(["gh", "api", "-H", "Accept: application/octet-stream",
                        f"repos/{os.environ['GITHUB_REPOSITORY']}/releases/assets/{int(asset['id'])}"],
                       stdout=stream, check=True)
    require(path.stat().st_size == asset["size"] and "sha256:" + digest(path) == asset["digest"],
            f"Release readback mismatch: {path.name}")


def descriptor(path):
    return {"size": path.stat().st_size, "sha256": digest(path)}


def checked_assets(assets, allowed):
    found = {}
    for asset in assets:
        name = asset["name"]
        require(name in allowed and name not in found and asset["state"] == "uploaded"
                and asset["size"] > 0 and re.fullmatch(r"sha256:[0-9a-f]{64}", asset.get("digest") or ""),
                f"unexpected, repeated or unfinished asset: {name}")
        found[name] = asset
    return found


class VersionDraft:
    """One serialized writer per version. Persist upload intent before transferring bytes."""

    def __init__(self, lock, *, recovery=False):
        self.recovery = recovery
        self.builder = lock["factory_commit"]
        self.restore_tag = False
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.lock = lock
        self.tag = lock["tag"]
        self.title = "Skia " + self.tag
        self.names = inventory(self.tag)
        self.expected = set(self.names.values())
        self.key = fingerprint({k: v for k, v in lock.items() if k != "kind"})
        self.intent = {}
        self.id = None

    def listing(self, path):
        return [item for page in json.loads(channel.gh("api", "--paginate", "--slurp",
                f"repos/{self.repo}/{path}")) for item in page]

    def refs(self):
        return [r for r in self.listing(f"git/matching-refs/tags/{self.tag}")
                if r["ref"] == "refs/tags/" + self.tag]

    def assets(self):
        return checked_assets(self.listing(f"releases/{self.id}/assets?per_page=100"), self.expected | METADATA)

    def body(self):
        marker = encode({"lock": self.key, "files": self.intent})
        return f"<!-- skiafactory {marker} -->\n\n" + notes(self.repo, self.lock, self.intent)

    def open(self, *, create=False, probe=False):
        require(os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
                and os.environ["GITHUB_REF"] == "refs/heads/" + artifacts.api("")["default_branch"]
                and (self.builder == commit() or (self.recovery and not create)), "only a default-branch dispatch can stage downloads")
        versions = [r for r in self.listing("releases?per_page=100") if r["tag_name"] == self.tag or (
            r.get("draft") and r.get("name") == self.title and r["tag_name"].startswith("untagged-"))]
        require(not self.refs(), "published or occupied tag; use the next revision")
        if not versions:
            if probe:
                return {}
            require(create, "version draft missing; restart the build plan")
            new = send(self.repo, "releases", "POST", tag_name=self.tag, name=self.title, draft=True,
                       target_commitish=commit(), body=self.body())
            # gh release upload resolves drafts through the releases list, which can lag the POST.
            for delay in (0, 1, 2, 4, 8, 16):
                if delay:
                    time.sleep(delay)
                versions = [r for r in self.listing("releases?per_page=100") if r["tag_name"] == self.tag]
                if versions:
                    break
            require(len(versions) == 1 and versions[0]["id"] == new["id"], "new draft not visible or ambiguous")
        require(len(versions) == 1, "ambiguous version draft")
        doc, = versions
        self.restore_tag = doc["tag_name"] != self.tag
        require(doc["draft"] and doc["target_commitish"] == self.builder
                and doc["name"] == self.title,
                "occupied version or different builder; use the next revision")
        marker = re.match(r"<!-- skiafactory (.+?) -->", doc.get("body") or "")
        require(marker, "unmanaged draft; refusing to overwrite it")
        state = contracts.decode(marker[1])
        require(state["lock"] == self.key and set(state["files"]) <= self.expected | METADATA,
                "different recipe or unexpected attachment")
        self.intent = state["files"]
        self.id = doc["id"]
        assets = self.assets()
        self.match(assets)
        return assets

    def match(self, assets):
        for name, item in assets.items():
            require(self.intent.get(name) == {"size": item["size"], "sha256": item["digest"][7:]},
                    f"untracked or conflicting attachment: {name}")

    def append(self, paths):
        assets = self.assets()
        self.match(assets)
        additions = {}
        for path in paths:
            name = path.name
            require(name in self.expected | METADATA and name not in additions, f"invalid attachment: {name}")
            entry = descriptor(path)
            require(self.intent.get(name, entry) == entry, f"different bytes for {name}; use the next revision")
            additions[name] = entry
        if self.restore_tag or any(name not in self.intent for name in additions):
            self.intent.update(additions)
            doc = send(self.repo, f"releases/{self.id}", "PATCH", name=self.title, draft=True,
                       tag_name=self.tag, target_commitish=self.builder, body=self.body())
            require(doc["id"] == self.id and doc["draft"] and doc["tag_name"] == self.tag
                    and doc["target_commitish"] == self.builder, "unexpected draft after saving inventory")
            self.restore_tag = False
        for path in paths:
            if path.name not in assets:
                upload(self.repo, self.id, path)
        for delay in (0, 1, 2, 4, 8, 16):
            if delay:
                time.sleep(delay)
            current = self.assets()
            self.match(current)
            if (assets.keys() | additions.keys()) <= current.keys():
                return current
        raise ValueError("uploaded assets not yet visible; rerun this job to resume")

    def finalize(self, assets, root):
        missing = sorted(self.expected - assets.keys())
        if missing:
            summary(f"### {self.title} · draft · {18-len(missing)}/18\n\nMissing packages\n\n"
                    + "\n".join(f"- `{name}`" for name in missing))
            return
        # No archive or SDK from the draft is executed. Verify again even after an interrupted finalize.
        entries = {}
        with TemporaryDirectory(dir=root) as scratch:
            folder = Path(scratch)
            for (kind, key), name in self.names.items():
                path = folder / name
                download(assets[name], path)
                entries[kind, key] = (sdk_entry if kind == "platform" else cache_entry)(path, self.lock, key)
                path.unlink()
            completed = self.append(metadata(folder, self.lock, entries))
        require(completed.keys() == self.expected | METADATA, "incomplete release set")
        latest = artifacts.api(f"releases/{self.id}")
        require(latest["draft"] and latest["tag_name"] == self.tag and latest["target_commitish"] == self.builder
                and latest["body"].splitlines()[0] == self.body().splitlines()[0] and not self.refs(),
                "draft changed during assembly")
        public = send(self.repo, f"releases/{self.id}", "PATCH", draft=False, name=self.title,
                      tag_name=self.tag, target_commitish=self.builder,
                      body=notes(self.repo, self.lock, self.intent))
        require(not public["draft"] and public["tag_name"] == self.tag, "failed to publish version")
        for delay in (0, 1, 2, 4, 8, 16):
            if delay:
                time.sleep(delay)
            final = self.assets()
            self.match(final)
            refs = self.refs()
            if refs and final.keys() == completed.keys():
                break
        require(len(refs) == 1 and refs[0]["object"]["type"] == "commit"
                and refs[0]["object"]["sha"] == self.builder and final.keys() == completed.keys(),
                "published tag or inventory differs")
        summary(f"### [{self.title}]({public['html_url']}) · 18 packages + 2 metadata files")


def audit(tag, trusted, root):
    """Read every public attachment, independent of Actions artifact retention."""
    repo = os.environ["GITHUB_REPOSITORY"]
    names = inventory(tag)
    expected = set(names.values()) | METADATA
    report = dict(repository=repo, tag=tag, verified=False, assets={})
    try:
        public = artifacts.api(f"releases/tags/{tag}")
        ref = artifacts.api(f"git/ref/tags/{tag}")["object"]
        require(not public["draft"] and public["tag_name"] == tag and public["name"] == "Skia " + tag
                and ref["type"] == "commit" and ref["sha"] == public["target_commitish"],
                "unexpected version or tag")
        report.update(commit=ref["sha"], immutable=public.get("immutable", False))
        if report["immutable"]:
            channel.gh("release", "verify", tag, "--repo", repo)
        assets = checked_assets(public["assets"], expected)
        require(assets.keys() == expected, "incomplete release")
        sums = {}
        for name in ["manifest.json", "SHA256SUMS", *names.values()]:
            path = root / name
            download(assets[name], path)
            if report["immutable"]:
                channel.gh("release", "verify-asset", tag, str(path), "--repo", repo)
            entry = descriptor(path)
            report["assets"][name] = entry
            if name == "manifest.json":
                require(not trusted or trusted == entry["sha256"], "unexpected manifest digest")
                doc = read(path)
                contracts.validate("manifest", doc)
                require(doc["tag"] == tag and doc["factory_commit"] == ref["sha"] and "caches" in doc,
                        "manifest differs from version")
                rows = {r["name"]: r for group in ("assets", "caches") for r in doc[group].values()}
            elif name != "SHA256SUMS":
                require(all(rows[name][k] == v for k, v in entry.items()), f"manifest differs for {name}")
                path.unlink()
            if name != "SHA256SUMS":
                sums[name] = entry["sha256"]
        expected_bytes = "".join(f"{sha}  {name}\n" for name, sha in sorted(sums.items())).encode()
        require((root / "SHA256SUMS").read_bytes() == expected_bytes, "incorrect SHA256SUMS")
        report["verified"] = True
    finally:
        write(root / "audit.json", report)
    summary(f"### Skia {tag} · {len(expected)} assets verified · immutable={report['immutable']}")


def recover(root, kind, ref, revision):
    """Recover bytes from a trusted run, preserving both the original builder and recipe."""
    run_id = parse_ref(ref)[0]
    run = artifacts.api(f"actions/runs/{run_id}")
    default = artifacts.api("")["default_branch"]
    require(run["head_branch"] == default and run["event"] == "workflow_dispatch"
            and run["head_repository"]["full_name"] == os.environ["GITHUB_REPOSITORY"],
            "recovery requires a default-branch run in this repository")
    builder = run["head_sha"]
    require(re.fullmatch("[0-9a-f]{40}([0-9a-f]{24})?", builder), "invalid builder commit")
    lock = dict(matrix.batch(kind, revision), factory_commit=builder, producer=builder)
    index = artifacts.fetch(ref, "index", root / "source-index", kind)
    keys = [row["key"] for row in index["packages"]] + index["missing"]
    paths = collect(root, kind, "all", ref, run_id, lock, keys)
    require(paths, "no original packages to restore")
    draft = VersionDraft(lock, recovery=True)
    draft.open()
    draft.finalize(draft.append(paths), root)


def main():
    env = os.environ
    if env["STAGE"] == "audit":
        return audit(env["TAG"], env.get("MANIFEST", ""), workspace())
    kind = env["KIND"]
    if env["STAGE"] == "recover":
        return recover(workspace(), kind, env["INDEX_REF"], matrix.revision(env["REVISION"]))
    lock = matrix.batch(kind, matrix.revision(env["REVISION"]))
    draft = VersionDraft(lock)
    root = workspace()
    if env["STAGE"] == "reserve":
        existing = draft.open(probe=True)
        rows = json.loads(env["PLAN_MATRIX"])["include"]
        pending = [row for row in rows if draft.names[kind, row["key"]] not in existing]
        output("matrix", {"include": pending})
        output("count", len(pending))
        output("requested", [row["key"] for row in pending])
        summary(f"### {draft.title} · {len(existing.keys() & draft.expected)}/18 staged · {len(pending)} selected")
        if not pending:
            draft.finalize(existing, root)
    else:
        require(env["STAGE"] == "append", "unknown release stage")
        files = collect(root, kind, env["SELECTION"], env["INDEX_REF"], env["GITHUB_RUN_ID"],
                        lock, json.loads(env["REQUESTED"]))
        draft.open(create=True)
        draft.finalize(draft.append(files), root)


if __name__ == "__main__":
    main()
