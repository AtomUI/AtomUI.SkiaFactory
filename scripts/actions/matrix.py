"""Derive scheduling and immutable batch identities from the checked-out factory."""

import re

from scripts.targets import load_platforms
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
CACHES = {
    "linux-x64": ("VC-LNX64", "regular"),
    "linux-x64-tsan": ("VC-TSAN", "tsan"),
    "windows-x64": ("VC-WNX64", "regular"),
    "macos-arm64": ("VC-MCA64", "regular"),
    "macos-x64": ("VC-MCX64", "regular"),
}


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
                    and spec["recipe"]
                    and spec["lock_sha256"],
                    "cache profile/variant mismatch",
                )
        except (KeyError, TypeError, ValueError) as exc:
            missing.append(f"{profile.name} ({exc})")
    return missing


def batch(kind, rev):
    # Hash every reviewed recipe, even for a single selection. No SDK or source downloads here.
    files = ["manifests/toolchains.json"]
    if kind == "platform":
        files.extend(["manifests/platforms.json", "manifests/skia.json"])
    if kind == "cache":
        files.extend(["manifests/atomvm/source.json", "manifests/atomvm/patches.lock.json", "manifests/atomvm/ci-tools.json"])
    files.extend(row["profile"] for row in select(kind=kind))
    inventory = {p: digest(ROOT / p) if (ROOT / p).is_file() else None for p in files}
    builder = commit()
    result = {
        "kind": kind,
        "producer": builder,
        "factory_commit": builder,
        "revision": rev,
        "inputs": inventory,
        "recipe_sha256": fingerprint(inventory),
    }
    if kind == "platform":
        source = read(ROOT / "manifests/skia.json")
        suffix = f"-r{rev}" if rev > 1 else ""
        result.update(
            tag=f"m{source['milestone']}-{source['commit'][:10]}{suffix}",
            sha=source["commit"],
            milestone=source["milestone"],
            repository=source["repository"],
        )
    return result


def plan(kind, target, mode, rev, reuse=""):
    require(mode in ("plan", "package", "verify"), "unknown mode")
    rows = select(target, kind)
    lock = batch(kind, revision(rev))
    if reuse:
        from .artifacts import fetch

        prior = fetch(reuse, "lock", workspace() / "previous", kind)
        require(lock == prior, "batch differs from original factory, source, recipe or revision")
    summary(
        f"## {kind} · {target} · {mode} · {len(rows)} packages · "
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
