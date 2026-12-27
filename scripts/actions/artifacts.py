"""Read immutable Actions artifacts. An index can represent a partial run."""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import zipfile
from tempfile import TemporaryFile

from .common import (
    digest,
    output,
    parse_ref,
    read,
    reference,
    require,
    summary,
    workspace,
    write,
)
from .matrix import select

DOCUMENTS = {
    "lock": "batch.json",
    "package": "receipt.json",
    "index": "candidate-index.json",
    "verification": "verification.json",
    "candidate": "candidate.json",
    "patches": "patches.lock.json",
}


def api(path):
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}".rstrip("/")
    return json.loads(subprocess.check_output(["gh", "api", endpoint]))


def unpack(stream, directory):
    # All handoffs use flat files. Never extract paths supplied by an artifact.
    directory.mkdir(parents=True, exist_ok=False)
    seen = set()
    with zipfile.ZipFile(stream) as bundle:
        for item in bundle.infolist():
            name = item.filename
            require(
                re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", name)
                and name.casefold() not in seen
                and not name.endswith(".")
                and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG),
                "invalid or duplicate artifact member",
            )
            seen.add(name.casefold())
            with bundle.open(item) as src, (directory / name).open("xb") as dst:
                shutil.copyfileobj(src, dst)


def fetch(ref, role, directory, kind):
    run_id, artifact_id, expected = parse_ref(ref)
    run = api(f"actions/runs/{run_id}")
    meta = api(f"actions/artifacts/{artifact_id}")
    source = {"candidate": "candidate", "verification": "verify", "patches": "patches"}.get(role, kind)
    workflows = {source, kind} if role == "verification" else {source}
    if kind == "cache" and role in ("lock", "package", "index", "verification"):
        workflows.add("platform")  # The all-platform dispatch also builds caches.
    if role == "lock":
        workflows = {"platform", "cache"}
    require(
        run["event"] == "workflow_dispatch"
        and str(run["id"]) == run_id
        and run["path"] in {f".github/workflows/{name}.yml" for name in workflows}
        and run["head_repository"]["full_name"] == os.environ["GITHUB_REPOSITORY"]
        and str(meta["id"]) == artifact_id
        and not meta["expired"]
        and str(meta["workflow_run"]["id"]) == run_id
        and meta["workflow_run"]["head_sha"] == run["head_sha"],
        "unexpected producer, expired artifact or run mismatch",
    )
    if role == "candidate":
        require(run["head_branch"] == api("")["default_branch"], "candidate must come from the default branch")
    match = re.fullmatch(rf"skia-{role}-(.+)-{run_id}-([1-9][0-9]*)", meta["name"])
    require(match and int(match[2]) <= run["run_attempt"], f"unexpected {role} artifact name")
    with TemporaryFile(dir=directory.parent) as stream:
        url = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts/{artifact_id}/zip"
        subprocess.run(["gh", "api", url], stdout=stream, check=True)
        stream.seek(0)
        require(
            "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() == meta["digest"],
            "artifact container digest mismatch",
        )
        stream.seek(0)
        unpack(stream, directory)
    path = directory / DOCUMENTS[role]
    require(digest(path) == expected, f"{role} digest mismatch")
    data = read(path)
    if role != "patches":
        if role == "lock":
            require(data["kind"] in ("platform","cache"), "unexpected lock family")
            kind = data["kind"]
        suffix = data.get("key", kind)
        if role in ("package", "verification"):
            suffix = f"{kind}-{suffix}"
        require(
            data["kind"] == kind and data["producer"] == run["head_sha"] and match[1] == suffix,
            "artifact kind, name or producer mismatch",
        )
    return data


def record(role, key, path):
    ref = reference(os.environ["ARTIFACT_ID"], digest(path))
    output("ref", ref)
    summary(f"**{role} · {key}**  \n`{ref}`")
    if role == "package":
        receipt = read(path)
        write(
            workspace() / f"links/{key}.json",
            {
                "key": key,
                "ref": ref,
                "sha256": receipt["sha256"],
                "targets": receipt["targets"],
                "container": os.environ["ARTIFACT_DIGEST"],
            },
        )


def index(kind, target, lock):
    root = workspace()
    links, missing = [], []
    requested = os.environ.get("REQUESTED")
    rows = select(target, kind)
    if requested:
        keys = json.loads(requested)
        rows = [r for r in rows if r["key"] in keys]
        require(keys == [r["key"] for r in rows], "invalid pending selection")
    for row in rows:
        key = row["key"]
        path = root / f"links/{key}.json"
        if not path.exists():
            missing.append(key)
            summary(f"- **{key}** — no package. See the failing job for this target.")
            continue
        item = read(path)
        run, artifact_id, _ = parse_ref(item["ref"])
        require(
            run == os.environ["GITHUB_RUN_ID"] and key == item["key"] and item["targets"] == row["targets"],
            "invalid package pointer",
        )
        url = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{run}/artifacts/{artifact_id}"
        summary(f"- [{key}]({url}) · {', '.join(row['targets'])} · SHA-256 `{item['sha256']}`  \n  `{item['ref']}`")
        links.append(item)
    output("count", len(links))
    write(
        root / "index/candidate-index.json",
        {"kind": kind, "producer": os.environ["GITHUB_SHA"], "lock": lock, "packages": links, "missing": missing},
    )


def verification_rows(index, scope="all"):
    rows = []
    for item in index["packages"]:
        (row,) = select(item["key"], index["kind"])
        parse_ref(item["ref"])
        require(item["targets"] == row["targets"], "unexpected target set")
        for target in row["targets"]:
            if scope in ("all", target, row["key"]):
                rows.append(
                    {
                        "key": row["key"],
                        "target": target,
                        "ref": item["ref"],
                        "runner": f"skia-verify-{index['kind']}-{target}",
                    }
                )
    require(rows and len({row["target"] for row in rows}) == len(rows), "empty or duplicate verification targets")
    return {"include": rows}
