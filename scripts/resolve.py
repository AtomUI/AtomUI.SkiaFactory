"""Resolve and verify a pinned Skia source without executing upstream code."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile


def resolve_ref(ref, refs):
    """Read an exact advertised ref, including peeled annotated tags."""
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return ref
    if re.fullmatch(r"[1-9][0-9]*", ref):
        ref = f"refs/heads/chrome/m{ref}"
    keys = [ref] if ref.startswith("refs/") else [f"refs/heads/{ref}", f"refs/tags/{ref}"]
    matches = [refs.get(key + "^{}", refs[key]) for key in keys if key in refs]
    if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{40}", matches[0]):
        raise ValueError(f"missing or ambiguous Skia ref {ref}")
    return matches[0]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_archive_metadata(path, commit):
    """Read only the two upstream data files needed to identify the archive."""
    root = f"skia-{commit}"
    paths = [f"{root}/include/core/SkMilestone.h", f"{root}/DEPS"]
    contents = {}
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            if member.name not in paths:
                continue
            if member.name in contents or not member.isfile() or member.size > 1024 * 1024:
                raise ValueError(f"invalid Skia archive member {member.name}")
            with archive.extractfile(member) as stream:
                contents[member.name] = stream.read().decode("utf-8")
    if set(contents) != set(paths):
        raise ValueError("Skia archive is missing version metadata")
    milestone = re.findall(r"^#define[ \t]+SK_MILESTONE[ \t]+([0-9]+)[ \t]*$", contents[paths[0]], re.M)
    if len(milestone) != 1:
        raise ValueError("missing or ambiguous Skia milestone")
    dawn = re.findall(
        r"""^[ \t]*["']third_party/externals/dawn["'][ \t]*:[ \t]*(.*)$""",
        contents[paths[1]], re.M,
    )
    if len(dawn) != 1:
        raise ValueError("missing or ambiguous Dawn entry in Skia DEPS")
    revision = re.fullmatch(
        r"""["']https://dawn[.]googlesource[.]com/dawn[.]git@([0-9a-f]{40})["'][ \t]*,?[ \t]*""",
        dawn[0],
    )
    if revision is None:
        raise ValueError("invalid Dawn source in Skia DEPS")
    return int(milestone[0]), revision[1]


def verify_archive(path, lock):
    if digest(path) != lock["archive_sha256"]:
        raise ValueError("Skia archive digest mismatch")
    milestone, dawn = read_archive_metadata(path, lock["commit"])
    if milestone != lock["milestone"]:
        raise ValueError("Skia milestone mismatch")
    if dawn != lock.get("dawn_commit"):
        raise ValueError("Dawn revision does not match Skia DEPS")


def recipe_digest(lock):
    recipe = {key: lock[key] for key in ("recipe", "recipe_file_sha256", "patches")}
    data = json.dumps(recipe, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


def unique_fields(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate JSON field {name}")
        result[name] = value
    return result


def prepare_lock(root, archive, commit, recipe, patches, expected_milestone=None, dawn_commit=None):
    def locked_file(path):
        candidate = (root / path).resolve()
        if Path(path).is_absolute() or not candidate.is_relative_to(root):
            raise ValueError(f"invalid recipe or patch path {path}")
        return digest(candidate)

    milestone, dawn = read_archive_metadata(archive, commit)
    if expected_milestone is not None and milestone != expected_milestone:
        raise ValueError("Skia milestone mismatch")
    if dawn_commit is not None and dawn != dawn_commit:
        raise ValueError("Dawn revision does not match Skia DEPS")
    if len(patches) != len(set(patches)):
        raise ValueError("duplicate patch path")
    lock = {
        "schema_version": 1,
        "repository": "https://github.com/google/skia.git",
        "commit": commit,
        "milestone": milestone,
        "archive_url": f"https://codeload.github.com/google/skia/tar.gz/{commit}",
        "archive_sha256": digest(archive),
        "recipe": recipe,
        "recipe_file_sha256": locked_file(recipe),
        "patches": [{"path": patch, "sha256": locked_file(patch)} for patch in patches],
        "dawn_commit": dawn,
    }
    lock["recipe_sha256"] = recipe_digest(lock)
    return lock


def freeze(lock, archive, root, builder_commit, refs=None, ref=None, *, preparing=False):
    if lock["repository"] != "https://github.com/google/skia.git":
        raise ValueError("unsupported Skia repository")
    if type(lock["schema_version"]) is not int or lock["schema_version"] != 1 or not re.fullmatch(r"[0-9a-f]{40}", lock["commit"]):
        raise ValueError("invalid source lock")
    if type(lock["milestone"]) is not int or lock["milestone"] < 1:
        raise ValueError("invalid milestone")
    if lock["archive_url"] != f"https://codeload.github.com/google/skia/tar.gz/{lock['commit']}":
        raise ValueError("archive URL does not match the frozen commit")
    if ref is not None:
        milestone_ref = re.fullmatch(r"(?:(?:refs/heads/)?chrome/m)?([1-9][0-9]*)", ref)
        if milestone_ref and len(ref) != 40 and int(milestone_ref[1]) != lock["milestone"]:
            raise ValueError("requested milestone does not match the frozen milestone")
    if ref is not None and resolve_ref(ref, refs) != lock["commit"]:
        raise ValueError("resolved ref differs from frozen commit")
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", builder_commit):
        raise ValueError("missing or invalid builder commit")
    identity = {"builder_commit": builder_commit, "resolver_sha256": digest(Path(__file__))}
    template = lock.get("purpose") in {"development_reference", "release_baseline"} and identity.keys().isdisjoint(lock)
    if not (preparing or template) and not identity.keys() <= lock.keys():
        raise ValueError("frozen record is missing builder identity")
    for name, actual in identity.items():
        if lock.get(name, actual) != actual:
            raise ValueError(f"frozen {name} does not match")
    if recipe_digest(lock) != lock["recipe_sha256"]:
        raise ValueError("recipe or ordered patch identity mismatch")
    ordered_paths = [lock["recipe"], *(patch["path"] for patch in lock["patches"])]
    if len(ordered_paths) != len(set(ordered_paths)):
        raise ValueError("duplicate recipe or patch path")
    for path, expected in [(lock["recipe"], lock["recipe_file_sha256"]),
                           *((patch["path"], patch["sha256"]) for patch in lock["patches"])]:
        local = (root / path).resolve()
        if Path(path).is_absolute() or not local.is_relative_to(root):
            raise ValueError(f"invalid recipe or patch path {path}")
        if digest(local) != expected:
            raise ValueError(f"recipe or patch digest mismatch {path}")
    verify_archive(archive, lock)
    return {**lock, **identity, "purpose": "frozen"}


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", type=Path, default=root / "manifests/skia.json")
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--ref", help="verify this upstream revision against the frozen lock")
    parser.add_argument("--prepare", metavar="RECIPE", help="preview a new lock for this repository-relative recipe")
    parser.add_argument("--patch", action="append", default=[])
    parser.add_argument("--dawn-commit")
    options = parser.parse_args()
    if options.prepare and not options.ref:
        parser.error("--prepare requires --ref")
    if not options.prepare and (options.patch or options.dawn_commit):
        parser.error("--patch and --dawn-commit require --prepare")
    try:
        refs = {}
        if options.ref is not None and not re.fullmatch(r"[0-9a-f]{40}", options.ref):
            output = subprocess.check_output(
                ["git", "ls-remote", "https://github.com/google/skia.git"], text=True, timeout=30
            )
            refs = {key: oid for oid, key in (line.split() for line in output.splitlines())}
        commit = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD^{commit}"], text=True
        ).strip()
        if options.prepare:
            ref = resolve_ref(options.ref, refs)
            expected = int(options.ref) if options.ref.isdecimal() else None
            lock = prepare_lock(root, options.archive, ref, options.prepare,
                                options.patch, expected, options.dawn_commit)
        else:
            lock = json.loads(options.lock.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        print(json.dumps(freeze(lock, options.archive, root, commit, refs, options.ref, preparing=bool(options.prepare)), indent=2, sort_keys=True))
    except (ValueError, TypeError, KeyError, OSError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
