"""One-way AtomVMCPP recipe sync. Only --update creates a proposed lock."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen

from jsonschema import Draft202012Validator

from scripts import atomvm_patches as patches
from scripts.atomvm_patches import canonical, read, require, sha
from scripts.contracts import decode
from tools.download import installation_lock

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://github.com/AtomUI/AtomVMCPP.git"
PAIR = Path("manifests/atomvm")
SOURCE_FILE = "source.json"
LOCK_FILE = "patches.lock.json"
REPORT = "changes.json"


def _git(repo, *args, data=None, fetch=False):
    # Avoid replacement objects, optional writes and lazy object downloads.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_ALLOW_PROTOCOL="https" if fetch else "")
    try:
        result = subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True,
                                env=env, timeout=240, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError(f"git {args[0]} timed out") from None
    if result.returncode:
        # Do not reflect remote output, configured URLs or the caller's credentials.
        raise ValueError(f"git {args[0]} failed with exit {result.returncode}")
    return result.stdout


def _commit(value):
    require(re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", value), "expected a full commit ID")


def _repository(url, revision, mirror, scratch):
    _commit(revision)
    if mirror is None:
        scratch.mkdir()
        fmt = "sha1" if len(revision) == 40 else "sha256"
        _git(scratch, "init", "--bare", "--object-format=" + fmt)
        _git(scratch, "fetch", "--no-tags", "--depth=1", "--no-write-fetch-head", url,
             revision, fetch=True)
        repo = scratch
    else:
        repo = mirror
        # The vcpkg registry object cache may have no named remote. Its object ID
        # is taken from the pinned product, not from any local branch.
        if url == SOURCE:
            origin = _git(repo, "config", "--local", "--get", "remote.origin.url").decode().strip()
            require(origin.removesuffix(".git") == url.removesuffix(".git"), "wrong AtomVMCPP mirror")
    fmt = _git(repo, "rev-parse", "--show-object-format").strip()
    require(len(revision) == {b"sha1": 40, b"sha256": 64}.get(fmt)
            and _git(repo, "cat-file", "-t", revision) == b"commit\n",
            f"expected exact commit object {revision}")
    return repo


def _export(repo, revision, paths, dest):
    """Export regular blobs only, ignoring checkout filters and export attributes."""
    entries = _git(repo, "ls-tree", "-rz", revision, "--", *paths)
    objects = []
    found = set()
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        info, raw = entry.split(b"\t", 1)
        mode, kind, oid = info.split()
        name = raw.decode()
        require(mode in (b"100644", b"100755") and kind == b"blob"
                and all(part not in ("", ".", "..", ".git") and re.fullmatch(r"[\w.+-]+", part)
                        for part in name.split("/")), f"unsupported source entry {name}")
        found.update(p for p in paths if name == p or name.startswith(p + "/"))
        objects.append((name, oid))
    require(found == set(paths), f"commit {revision} missing {sorted(set(paths) - found)}")
    data = _git(repo, "cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid in objects))
    pos = 0
    for name, oid in objects:
        end = data.index(b"\n", pos)
        actual, kind, length = data[pos:end].split()
        pos = end + 1
        size = int(length)
        require(actual == oid and kind == b"blob" and data[pos+size:pos+size+1] == b"\n",
                f"{name}: incomplete Git object")
        target = dest / name
        target.parent.mkdir(exist_ok=True, parents=True)
        with target.open("xb") as stream:
            stream.write(data[pos:pos+size])
        pos += size + 1


def _materialize(args, source, stage, scratch):
    repo = _repository(source["repository"], source["commit"], args.mirror, scratch / "product")
    root = stage / "recipe"
    _export(repo, source["commit"], patches.INPUTS, root)
    registry = patches.registry_config(root)
    reference = registry["baseline"]
    store = _repository(registry["repository"], reference, args.registry_mirror, scratch / "registry")
    _export(store, reference, ["ports/skia"], stage / "registry")
    skia = read(root / patches.PORTS / "skia/atomvm-provenance.json")["skia_source"]
    url = patches.archive_url(skia["ref"])
    target = stage / patches.ARCHIVE
    if args.skia_archive is not None:
        file = args.skia_archive
        require(file.is_file() and not file.is_symlink(), "expected regular Skia archive")
        shutil.copyfile(file, target)
    else:
        with urlopen(url, timeout=120) as response, target.open("xb") as stream:
            require(response.geturl() == url, "unexpected Skia redirect")
            shutil.copyfileobj(response, stream)


def _validate(name, data):
    schema = read(ROOT / "schemas/atomvm" / name)
    error = next(Draft202012Validator(schema).iter_errors(data), None)
    if error is not None:
        raise ValueError(f"{name}: invalid {error.json_path} ({error.validator})")


def _validate_pair(source, lock):
    _validate(SOURCE_FILE, source)
    _validate(LOCK_FILE, lock)
    require(lock["source_sha256"] == sha(canonical(source))
            and all(lock[k] == source[k] for k in ("repository", "commit")),
            "source and patch lock disagree")
    payload = {k: v for k, v in lock.items() if k != "recipe_sha256"}
    require(sha(canonical(payload)) == lock["recipe_sha256"], "recipe digest mismatch")


def _decode_pair(files):
    values = []
    for file, raw in files.items():
        value = decode(raw.decode("utf-8"))
        require(raw == canonical(value), f"{file} must be canonical")
        values.append(value)
    _validate_pair(*values)
    return values


def _committed(factory, builder):
    return {file: _git(factory, "show", f"{builder}:{PAIR.as_posix()}/{file}")
            for file in (SOURCE_FILE, LOCK_FILE)}


def _load_pair(directory, builder=None):
    files = {}
    for file in (SOURCE_FILE, LOCK_FILE):
        path = directory / file
        require(path.is_file() and not path.is_symlink() and path.absolute() == path.resolve(),
                f"missing or linked {file}")
        files[file] = path.read_bytes()
    if builder is not None:
        require(files == _committed(directory.parents[1], builder), "uncommitted source or lock")
    return _decode_pair(files)


def _changes(old, new):
    def changed(before, after):
        return {k: {"before": before.get(k), "after": after.get(k)}
                for k in sorted(before.keys() | after.keys()) if before.get(k) != after.get(k)}

    old_data = old or {}
    fields = ("commit", "repository", "registry", "skia_source", "profiles", "patches",
              "selections", "audit_locks")
    return {"base_sha256": sha(canonical(old)) if old else None,
            "candidate_sha256": sha(canonical(new)),
            "files": changed(old_data.get("files", {}), new["files"]),
            "fields": changed({k: old_data[k] for k in fields if k in old_data},
                              {k: new[k] for k in fields})}


def _check_inventory(path, lock):
    require(path.is_dir(), f"{path.name}: expected snapshot directory, got missing or non-directory")
    actual = patches.inventory(path)
    expected = lock["files"]
    for name in sorted(expected.keys() | actual.keys()):
        if actual.get(name) != expected.get(name):
            raise ValueError(f"{name}: expected {expected.get(name)}, got {actual.get(name)}")


def _verify(path, source, lock):
    require(not path.parent.is_symlink() and not path.parent.is_junction(), "linked cache root")
    _check_inventory(path, lock)
    if os.name != "nt":
        for entry in (path, *path.rglob("*")):
            require(not entry.stat().st_mode & 0o222,
                    f"{entry.relative_to(path)}: expected read-only entry, got writable")
    require(canonical(patches.derive(path, source)) == canonical(lock),
            "snapshot does not reproduce the selected lock")


def _require_replay(lock):
    for name, audit in lock["audit_locks"].items():
        require(audit["matches"], f"{name}: audit mismatch, only candidate verification is allowed")


def retry_snapshot(record, cache, factory=ROOT):
    """Reopen a frozen, trusted --locked run after HEAD has advanced. Never fetch."""
    require(record["candidate"] is False, "expected frozen build input")
    revision = record["builder_commit"]
    _commit(revision)
    source, lock = _decode_pair(_committed(factory, revision))
    key = sha(canonical(lock))
    require(source["commit"] == record["commit"] and key == record["lock_sha256"],
            "retry input differs from frozen builder")
    _require_replay(lock)
    directory = _external(Path(cache), [ROOT, factory]) / "atomvm" / key
    _verify(directory, source, lock)
    return directory


def _publish(stage, dest):
    for entry in stage.rglob("*"):
        entry.chmod(0o555 if entry.is_dir() else 0o444)
    # Darwin requires write permission on the moved directory itself. Its
    # contents are already sealed. Keep the writer lock until the root is sealed.
    if sys.platform != "darwin":
        stage.chmod(0o555)
    stage.rename(dest)
    if sys.platform == "darwin":
        try:
            dest.chmod(0o555)
        except OSError:
            dest.rename(stage)
            raise


def _prepare(args, source, lock):
    """Require a complete snapshot for reads; acquire and publish only on explicit preparation."""
    cold = lock is None
    cache = args.cache / "atomvm"
    require(not cache.is_symlink() and not cache.is_junction(), "linked cache root")
    if not cold:
        key = sha(canonical(lock))
        dest = cache / key
        if args.offline or args.check or os.path.lexists(dest):
            _verify(dest, source, lock)
            return lock, dest, "verified"

    cache.mkdir(parents=True, exist_ok=True)
    # A cold update only knows its final key once all inputs have been hashed.
    # Serialize both modes for a given source before doing any network transfer.
    group = cache / (".writer-" + sha(canonical(source)))
    require(not group.is_symlink() and not group.is_junction(), "linked writer directory")
    group.mkdir(exist_ok=True)
    with installation_lock(group):
        if not cold and os.path.lexists(dest):
            _verify(dest, source, lock)
            return lock, dest, "verified"
        # Keep the same parent so the sealed directory's ".." never changes.
        with tempfile.TemporaryDirectory(dir=cache, prefix=".sync-") as temp:
            stage = Path(temp)
            with tempfile.TemporaryDirectory(dir=cache, prefix=".objects-") as scratch:
                _materialize(args, source, stage, Path(scratch))
            if not cold:
                _check_inventory(stage, lock)
            generated = patches.derive(stage, source)
            _validate_pair(source, generated)
            if cold:
                lock = generated
                dest = cache / sha(canonical(lock))
            require(canonical(generated) == canonical(lock), "downloaded inputs differ from lock")
            if os.path.lexists(dest):
                _verify(dest, source, lock)
                return lock, dest, "verified"
            _publish(stage, dest)
            return lock, dest, "published"


def _external(path, forbidden):
    location = path.resolve()
    inside_checkout = any((p / ".git").exists() for p in (location, *location.parents))
    require(not inside_checkout and location == path.absolute()
            and not any(location.is_relative_to(p) for p in forbidden),
            "expected independent external directory without links")
    return location


def _save_candidate(output, source, lock, changes):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        files = Path(temp) / "candidate"
        files.mkdir()
        for name, doc in ((SOURCE_FILE, source), (LOCK_FILE, lock), (REPORT, changes)):
            (files / name).write_bytes(canonical(doc))
        require(not os.path.lexists(output), "candidate directory already exists")
        files.rename(output)


def sync(args, factory=ROOT):
    factory = factory.resolve()
    builder = _git(factory, "rev-parse", "--verify", "HEAD").decode().strip()
    _commit(builder)
    forbidden = [ROOT, factory]
    for mirror in (args.mirror, args.registry_mirror):
        if mirror:
            forbidden.append(mirror.resolve())
    args.cache = _external(args.cache, forbidden)
    if args.update:
        args.output = _external(args.output, forbidden + [args.cache])
        require(not os.path.lexists(args.output), "candidate directory already exists")

    directory = factory / PAIR
    current = None
    if _git(factory, "ls-tree", "-r", builder, "--",
            *(str((PAIR / f).as_posix()) for f in (SOURCE_FILE, LOCK_FILE))) or any(
            os.path.lexists(directory / f) for f in (SOURCE_FILE, LOCK_FILE)):
        current = _load_pair(directory, builder)
    if args.update:
        source = dict(schema_version=1, repository=args.repository, commit=args.commit)
        _validate(SOURCE_FILE, source)
        # Only a committed pair can identify a cache hit. A candidate directory
        # or another version of the same repository cannot supply that trust.
        lock = current[1] if current and source == current[0] else None
    elif args.input:
        source, lock = _load_pair(args.input.absolute())
    else:
        require(current is not None, "missing committed AtomVMCPP source and lock, prepare --update")
        source, lock = current
        _require_replay(lock)

    try:
        lock, directory, action = _prepare(args, source, lock)
        if args.update or args.input:
            changes = _changes(current[1] if current else None, lock)
            if args.update:
                _save_candidate(args.output, source, lock, changes)
            else:
                report = args.input / REPORT
                require(report.is_file() and not report.is_symlink()
                        and report.read_bytes() == canonical(changes),
                        "stale base or incorrect changes.json")
        return dict(builder_commit=builder, commit=source["commit"], lock_sha256=directory.name,
                    snapshot=str(directory), action=action, candidate=bool(args.input or args.update))
    except (OSError, ValueError) as error:
        key = sha(canonical(lock)) if lock else "pending"
        detail = type(error).__name__ if isinstance(error, OSError) else str(error)
        if isinstance(error, OSError):
            import traceback
            frames = [f for f in traceback.extract_tb(error.__traceback__) if f.filename == __file__]
            if frames:
                detail += f" in {frames[-1].name} at line {frames[-1].lineno} (errno {error.errno})"
        raise ValueError(f"commit {source['commit']} lock {key}: {detail}") from error


def main(argv=None, *, factory=ROOT):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    for operation in ("update", "locked", "check"):
        mode.add_argument("--" + operation, action="store_true")
    cli.add_argument("--cache", type=Path, required=True)
    cli.add_argument("--repository")
    cli.add_argument("--commit")
    for name in ("mirror", "registry-mirror", "skia-archive", "input", "output"):
        cli.add_argument("--" + name, type=Path)
    cli.add_argument("--offline", action="store_true")
    args = cli.parse_args(argv)
    if args.update:
        if not (args.repository and args.commit and args.output):
            cli.error("--update requires --repository, --commit and --output")
    elif any(v is not None for v in (args.repository, args.commit, args.output)):
        cli.error("only --update accepts source or output overrides")
    if (args.input and not args.check) or (args.offline and not args.locked):
        cli.error("--input requires --check and --offline requires --locked")
    if (args.offline or args.check) and any((args.mirror, args.registry_mirror, args.skia_archive)):
        cli.error("read-only modes do not accept download inputs")
    try:
        result = sync(args, factory)
    except (ValueError, OSError, TypeError, KeyError, IndexError, AttributeError, tarfile.TarError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(f"atomvm_sync: {message}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
