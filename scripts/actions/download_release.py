"""Publish only the packages from the selected run. Never rebuild or replace assets."""

import os

from scripts import release
from scripts.targets import archive_name, load_platforms

from . import artifacts, cache, channel, matrix
from .common import commit, digest, parse_ref, require, summary, workspace


def collect(root, kind, selection, index_ref, run_id):
    require(parse_ref(index_ref)[0] == run_id, "index from another run")
    index = artifacts.fetch(index_ref, "index", root / "index", kind)
    require(index["producer"] == commit() and not index["missing"], "incomplete or foreign batch")
    require(parse_ref(index["lock"])[0] == run_id, "unexpected lock run")
    lock = artifacts.fetch(index["lock"], "lock", root / "lock", kind)
    require(lock == matrix.batch(kind, lock["revision"]), "unexpected batch inputs")
    rows = matrix.select(selection, kind)
    require([item["key"] for item in index["packages"]] == [r["key"] for r in rows], "selection mismatch")
    files = []
    for row, item in zip(rows, index["packages"]):
        key = row["key"]
        require(parse_ref(item["ref"])[0] == run_id, "package from another run")
        folder = root / key
        r = artifacts.fetch(item["ref"], "package", folder, kind)
        require(
            r["producer"] == commit() and r["key"] == key and r["lock"] == index["lock"]
            and r["targets"] == item["targets"] == row["targets"],
            f"invalid {key} receipt",
        )
        if kind == "platform":
            name = archive_name(lock["tag"], load_platforms()[key])
        else:
            name = "release-manifest.json"
            doc, _ = cache.check(folder, row)
            require(doc["builder_commit"] == commit() and doc["revision"] == lock["revision"], "cache mismatch")
        path = folder / name
        require(r["name"] == name and path.stat().st_size == r["size"]
                and digest(path) == r["sha256"] == item["sha256"], f"bad archive for {key}")
        if kind == "cache":
            path = folder / (doc["tag"] + ".tar.gz")
            require(path.name == r["download"] and digest(path) == r["download_sha256"], "cache download mismatch")
        files.append(path)
    return files


def publish(files, label):
    """Create a distinct build release, confirm GitHub's inventory, then make it visible."""
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ["GITHUB_RUN_ID"]
    require(os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch"
            and os.environ["GITHUB_REF"] == "refs/heads/" + artifacts.api("")["default_branch"],
            "only a default-branch dispatch can publish downloads")
    tag = f"build-{label}-{run_id}"
    package = release.Candidate(repo, tag, commit(), tuple(release.Asset.from_file(p) for p in files))
    require(len(package.assets) > 0, "empty build")
    transport = channel.GitHub(package, "draft")
    transport.marker = (
        f"GitHub Actions [#{run_id}](https://github.com/{repo}/actions/runs/{run_id}) · {commit()}\n\n"
        + "\n".join(f"- `{a.name}` · SHA-256 `{a.attachment.sha256}`" for a in package.assets)
    )
    result = release.publish(transport, package, transport.permit)
    require(result.status == "draft" and set(result.assets) == set(result.expected), "incomplete draft")
    require(not transport.refs(), "tag already exists")
    channel.gh("api", "--method", "PATCH", f"repos/{repo}/releases/{transport.release_id}",
               "-F", "draft=false", "-f", "make_latest=false")
    current = artifacts.api(f"releases/{transport.release_id}")
    refs = transport.refs()
    require(current["tag_name"] == tag and not current["draft"] and len(refs) == 1
            and refs[0]["object"]["sha"] == commit(), "release tag or commit mismatch")
    assets = transport.list_all(f"releases/{transport.release_id}/assets?per_page=100")
    require(len(assets) == len(package.assets) and
            {(a["name"], a["size"], a["digest"]) for a in assets} ==
            {(a.name, a.attachment.size, "sha256:" + a.attachment.sha256) for a in package.assets},
            "release attachment mismatch")
    summary(f"### [GitHub Release]({current['html_url']})")
    for asset in assets:
        summary(f"- [{asset['name']}]({asset['browser_download_url']})")


def main():
    kind = os.environ["KIND"]
    key = os.environ["SELECTION"]
    files = collect(workspace(), kind, key, os.environ["INDEX_REF"], os.environ["GITHUB_RUN_ID"])
    publish(files, f"{kind}-{key}")


if __name__ == "__main__":
    main()
