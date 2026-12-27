"""Resolve platform archives and validate their target sets."""

import argparse
import json
from pathlib import Path
import re

CACHES = {
    "linux-x64": ("VC-LNX64", "regular"),
    "linux-x64-tsan": ("VC-TSAN", "tsan"),
    "windows-x64": ("VC-WNX64", "regular"),
    "macos-arm64": ("VC-MCA64", "regular"),
    "macos-x64": ("VC-MCX64", "regular"),
}

_MANIFESTS = Path(__file__).resolve().parents[1] / "manifests"
_TAG = re.compile(r"m[1-9][0-9]*-[0-9a-f]{10}(?:-r(?:[2-9]|[1-9][0-9]+))?")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_object)


def validate_targets(package, ids):
    """Check the exact slice set, reporting omitted, unknown and repeated IDs."""
    expected = {item["id"] for item in package["targets"]}
    seen, duplicates = set(), set()
    for target in ids:
        if target in seen:
            duplicates.add(target)
        seen.add(target)
    problems = (("missing", expected - seen), ("unknown", seen - expected),
                ("duplicate", duplicates))
    detail = ", ".join(f"{label}: {', '.join(sorted(values))}"
                       for label, values in problems if values)
    if detail:
        raise ValueError(f"{package['target_name']}: {detail}")


def load_platforms(path=_MANIFESTS / "platforms.json",
                   toolchains_path=_MANIFESTS / "toolchains.json"):
    """Return the package matrix keyed by RID after checking its contract."""
    document = _read(path)
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ValueError("unsupported platform schema version")
    platforms = document["platforms"]
    groups = _read(toolchains_path)["platform_packages"]["profiles"]
    expected = {}
    for group, profile in groups.items():
        for rid in profile["rids"]:
            if rid in expected:
                raise ValueError(f"duplicate RID {rid!r} in toolchain profiles {expected[rid]!r} and {group!r}")
            expected[rid] = group
    if platforms.keys() != expected.keys():
        raise ValueError(f"platform set mismatch: missing {sorted(expected.keys() - platforms.keys())}, "
                         f"unknown {sorted(platforms.keys() - expected.keys())}")

    for rid, package in platforms.items():
        name = rid.removeprefix("browser-")
        name = name.replace("win-", "windows-", 1) if name.startswith("win-") else name
        name = name.replace("osx-", "macos-", 1) if name.startswith("osx-") else name
        if package["target_name"] != name or package["toolchain_profile"] != expected[rid]:
            raise ValueError(f"{rid}: incorrect target name or toolchain profile")
        if rid in {"ios", "tvos"}:
            expected_ids = [f"{rid}-arm64", f"{rid}-simulator-arm64", f"{rid}-simulator-x64"]
        elif rid == "maccatalyst":
            expected_ids = [f"{rid}-arm64", f"{rid}-x64"]
        else:
            expected_ids = [name]
        validate_targets({"target_name": name, "targets": [{"id": x} for x in expected_ids]},
                         [item["id"] for item in package["targets"]])
        for target in package["targets"]:
            ident = target["id"]
            if rid.startswith("browser-"):
                metadata = ("emscripten", "wasm32", "browser")
            else:
                os, *_, arch = ident.split("-")
                if rid in {"ios", "tvos"}:
                    variant = "simulator" if "-simulator-" in ident else "device"
                else:
                    variant = "catalyst" if rid == "maccatalyst" else "native"
                metadata = (os, arch, variant)
            if tuple(target.get(field) for field in ("os", "arch", "variant")) != metadata:
                raise ValueError(f"{ident}: incorrect platform, architecture or variant")
            minimum = target["minimum"]
            if minimum is not None and (not isinstance(minimum, str)
                                        or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", minimum)):
                raise ValueError(f"{ident}: invalid minimum deployment version")
    if len(platforms) != 13 or sum(len(p["targets"]) for p in platforms.values()) != 18:
        raise ValueError("v1 requires 13 packages and 18 targets")
    return platforms


def validate_tag(tag):
    if not _TAG.fullmatch(tag):
        raise ValueError(f"invalid release tag {tag!r}")


def archive_name(tag, package):
    """Generate the filename from a frozen release tag and a validated package."""
    validate_tag(tag)
    return f"skia-{tag}-{package['target_name']}.tar.gz"


def validate_archive_name(tag, package, name):
    expected = archive_name(tag, package)
    if name != expected:
        raise ValueError(f"expected archive {expected!r}, got {name!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="印出每个 RID 的附件名")
    args = parser.parse_args()
    try:
        platforms = load_platforms()
        result = ({rid: archive_name(args.tag, p) for rid, p in platforms.items()}
                  if args.tag is not None else platforms)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
