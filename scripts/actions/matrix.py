"""Derive scheduling and immutable batch identities from the checked-out factory."""

import os
import re

from scripts.targets import CACHES, load_platforms
from tools import progress

from .common import (
    ROOT,
    commit,
    digest,
    fingerprint,
    output,
    read,
    require,
    summary,
    workspace,
    write,
)

GROUPS = {"linux": "linux", "windows": "windows", "macos": "macos", "android": "android", "wasm": "browser"}


def revision(value):
    require(re.fullmatch(r"[1-9][0-9]*", value), "revision must be a positive integer")
    return int(value)


def select(target="all", kind="platform"):
    require(kind in ("platform", "cache"), "unknown package kind")
    if kind == "cache":
        require(target in ("all", *CACHES), "unknown cache profile")
        return [
            {
                "key": k,
                "task": task,
                "variant": variant,
                "targets": [k],
                "host": k.split("-")[0],
                "tools": ["vcpkg"],
                "profile": f"profiles/cache/{k}.json",
            }
            for k, (task, variant) in CACHES.items()
            if target in (k, "all")
        ]
    platforms = load_platforms()
    require(target in ("all", *GROUPS, *platforms), "unknown platform selection")
    tasks = {t["scope"]: key for key, t in progress.load(progress.ROOT).items() if key.startswith("PKG-")}
    require(tasks.keys() == platforms.keys(), "task scopes differ from RID catalog")
    policy = read(ROOT / "manifests/toolchains.json")["platform_packages"]
    rows = []
    for rid, package in platforms.items():
        group = package["toolchain_profile"]
        if target not in ("all", rid) and GROUPS.get(target) != group:
            continue
        host = {"apple_mobile": "macos", "android": "linux", "browser": "linux"}.get(group, group)
        rows.append(
            {
                "key": rid,
                "task": tasks[rid],
                "host": host,
                "tools": policy["common"] + policy["profiles"][group]["tools"],
                "profile": f"profiles/{package['target_name']}.json",
                "targets": [t["id"] for t in package["targets"]],
            }
        )
    require(rows, "empty platform selection")
    return rows


def issues(row, kind):
    profile = ROOT / row["profile"]
    paths = [row["profile"]]
    if kind == "platform":
        paths.append("tests/consumer/" + profile.stem)
    else:
        paths.extend(["manifests/atomvm/source.json", "manifests/atomvm/patches.lock.json"])
    missing = [path for path in paths if not (ROOT / path).exists()]
    if profile.is_file():
        try:
            if kind == "platform":
                from .platform import load_profile, validate_profile

                validate_profile(row, load_profile(row))
            else:
                spec = read(profile)
                require(
                    spec["variant"] == row["variant"]
                    and spec["profile"] == row["key"]
                    and spec["recipe"]["milestone"] == baseline()[0]["milestone"]
                    and spec["lock_sha256"] == digest(ROOT / "manifests/atomvm/patches.lock.json"),
                    "cache profile/variant mismatch",
                )
        except (KeyError, TypeError, ValueError) as exc:
            missing.append(f"{profile.name} ({exc})")
    return missing


def baseline():
    from scripts.resolve import recipe_digest
    source = read(ROOT / "manifests/skia.json")
    consumer = read(ROOT / "manifests/atomvm/source.json")
    lock = read(ROOT / "manifests/atomvm/patches.lock.json")
    upstream = lock["skia_source"]
    for key in ("milestone", "commit", "archive_url", "archive_sha256", "dawn_commit"):
        require(source[key] == upstream[key], f"platform and consumer Skia {key} differ")
    require(source["repository"].removesuffix(".git") == upstream["repository"].removesuffix(".git")
            and source["recipe_sha256"] == recipe_digest(source)
            and source["recipe"] == "manifests/toolchains.json"
            and source["recipe_file_sha256"] == digest(ROOT / source["recipe"]),
            "changed Skia source or recipe")
    require(all(lock[key] == consumer[key] for key in ("repository", "commit"))
            and lock["source_sha256"] == digest(ROOT / "manifests/atomvm/source.json"),
            "mismatched consumer source")
    return source, lock


def batch(kind, rev):
    """Freeze both families so separate dispatches have the same version identity."""
    require(kind in ("platform", "cache") and type(rev) is int and rev > 0, "invalid batch")
    source, lock = baseline()
    files = ["manifests/toolchains.json", "manifests/platforms.json", "manifests/skia.json",
             "manifests/atomvm/source.json", "manifests/atomvm/patches.lock.json", "manifests/atomvm/ci-tools.json"]
    files.extend(["profiles/hosted.json", *sorted(p.relative_to(ROOT).as_posix()
                                                   for p in (ROOT / "profiles/gn").glob("*.patch"))])
    files.extend(row["profile"] for family in ("platform", "cache") for row in select(kind=family))
    inventory = {p: digest(ROOT / p) if (ROOT / p).is_file() else None for p in files}
    builder = commit()
    suffix = f"-r{rev}" if rev > 1 else ""
    return dict(kind=kind, producer=builder, factory_commit=builder, revision=rev, inputs=inventory,
                recipe_sha256=fingerprint(inventory), tag=f"m{source['milestone']}-{source['commit'][:10]}{suffix}",
                sha=source["commit"], milestone=source["milestone"], repository=source["repository"],
                consumer_commit=lock["commit"], patches=len(lock["patches"]["skia"]))


def plan(kind, target, mode, rev, reuse=""):
    require(mode in ("plan", "package", "verify", "artifacts"), "unknown mode")
    rows = select(target, kind)
    lock = batch(kind, revision(rev))
    output("tag", lock["tag"])
    if reuse:
        from .artifacts import fetch

        prior = fetch(reuse, "lock", workspace() / "previous", kind)
        require(lock == dict(prior, kind=kind), "batch differs from original factory, source, recipe or revision")
    summary(
        f"## {kind} · {target} · {mode} · {lock['tag']} · {len(rows)} packages · "
        f"{sum(len(r['targets']) for r in rows)} targets\n\n"
        "| Task | Package | Targets | Runner | Tools | Profile | Missing inputs |\n"
        "| --- | --- | --- | --- | --- | --- | --- |"
    )
    for row in rows:
        missing = issues(row, kind)
        runner = f"skia-build-{row['host']}"
        if row["key"] in ("linux-x64", "linux-x64-tsan", "android-arm64", "android-x64"):
            runner = "ubuntu-24.04"
        elif row["key"] == "linux-arm64":
            runner = "ubuntu-24.04-arm"
        elif kind == "cache":
            runner = {"macos-arm64":"macos-26", "macos-x64":"macos-26-intel",
                      "windows-x64":"windows-2025-vs2026"}[row["key"]]
            key = "SKIA_CACHE_" + row["key"].replace("-", "_").upper()
            if label := os.environ.get(key):
                require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", label), "invalid cache runner label")
                require(os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" and
                        os.environ.get("GITHUB_REF") == "refs/heads/" + os.environ.get("DEFAULT_BRANCH", ""),
                        "custom cache runner requires the default branch")
                runner = label
        elif row["host"] == "macos":
            runner = "macos-15-intel" if not missing and read(ROOT / row["profile"])["host"] == "macos-x64" else "macos-15"
        elif row["host"] == "windows":
            runner = "windows-2025-vs2026"
        elif row["key"].startswith("browser-"):
            runner = "ubuntu-24.04"
        summary(
            f"| {row['task']} | {row['key']} | {', '.join(row['targets'])} | {runner} "
            f"| {', '.join(row['tools'])} | {row['profile']} | {', '.join(missing) or '—'} |"
        )
        # Fail missing profiles immediately on a hosted runner, without waiting for private hardware.
        row["runner"] = "ubuntu-latest" if missing else runner
        row["ready"] = not missing
    output("matrix", {"include": rows})
    if mode != "plan":
        output("digest", write(workspace() / "lock/batch.json", lock))
    return rows
