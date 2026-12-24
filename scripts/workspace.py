"""Isolate and clean up build-instance directories and source preparation."""

from contextlib import contextmanager
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile

from scripts.resolve import digest, recipe_digest, verify_archive

REPOSITORY = Path(__file__).resolve().parents[1]


@contextmanager
def workspace(root, target, configuration, variant):
    """Allocate an exclusive work directory and remove only this instance."""
    names = (target, configuration, variant)
    if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) for name in names):
        raise ValueError("invalid workspace label")
    parent = Path(root).resolve()
    if parent.is_relative_to(REPOSITORY):
        raise ValueError("workspace must be outside the repository")
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="-".join(names) + "-", dir=parent) as temporary:
        yield Path(temporary)


def prepare_source(archive, lock, repository, workdir):
    """Extract source and apply ordered verified patches in the private workdir."""
    archive, repository, workdir = map(lambda p: Path(p).resolve(), (archive, repository, workdir))
    if workdir.is_relative_to(REPOSITORY):
        raise ValueError("source workspace must be outside the repository")
    if recipe_digest(lock) != lock["recipe_sha256"]:
        raise ValueError("patch order does not match frozen recipe")
    recipe = (repository / lock["recipe"]).resolve()
    if Path(lock["recipe"]).is_absolute() or not recipe.is_relative_to(repository):
        raise ValueError("invalid recipe path")
    if digest(recipe) != lock["recipe_file_sha256"]:
        raise ValueError("recipe file digest mismatch")
    verify_archive(archive, lock)
    source = workdir / "source"
    source.mkdir()
    with tarfile.open(archive, "r:gz") as package:
        package.extractall(source, filter="data")
    tree = source / f"skia-{lock['commit']}"
    for patch in lock["patches"]:
        path = (repository / patch["path"]).resolve()
        if not path.is_relative_to(repository) or digest(path) != patch["sha256"]:
            raise ValueError("patch path or digest mismatch")
        result = subprocess.run(["git", "apply", "--", str(path)], cwd=tree,
                                capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f"patch application failed for {patch['path']}: {result.stderr.strip()}")
    return tree
