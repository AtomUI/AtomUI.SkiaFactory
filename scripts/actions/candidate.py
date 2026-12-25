"""Reassemble reviewed original bytes. The progress ledger is strictly read-only."""

import os

from scripts import assemble, contracts, release
from scripts.targets import archive_name, load_platforms
from tools import progress

from . import artifacts, cache, verification
from .common import commit, digest, read, require, summary, workspace, write
from .matrix import select


def signed(tasks, task, sha):
    require(tasks[task]["state"] == "完成", f"{task}: independent review is missing")
    result = read(progress.ROOT / "results" / f"{task}.json")
    require(result["target"] == sha, f"{task}: signature belongs to another candidate")


def gather(kind, profile, indexes, proofs, root):
    require((not profile if kind == "platform" else profile and profile != "all"), "invalid profile")
    selected = {row["key"]: row for row in select(profile or "all", kind)}
    packages, observations = {}, {}
    common = None
    for n, ref in enumerate(indexes):
        ref = ref.strip()
        index = artifacts.fetch(ref, "index", root / f"index-{n}", kind)
        lock = artifacts.fetch(index["lock"], "lock", root / f"batch-{n}", kind)
        require(
            index["producer"] == lock["factory_commit"] and (common is None or common == lock),
            "incompatible source, recipe, builder or revision",
        )
        common = lock
        for item in index["packages"]:
            key = item["key"]
            if key not in selected and kind == "cache":
                continue
            require(key in selected and key not in packages, f"unexpected or duplicate package {key}")
            row = selected[key]
            require(item["targets"] == row["targets"], f"{key}: wrong target set")
            packages[key] = (row, item, index["lock"])
    require(packages.keys() == selected.keys(), f"missing packages {sorted(selected.keys() - packages.keys())}")
    for n, ref in enumerate(proofs):
        proof = artifacts.fetch(ref.strip(), "verification", root / f"proof-{n}", kind)
        target = proof["key"]
        require(target not in observations, f"duplicate proof for {target}")
        observations[target] = proof
    expected = {target for row in selected.values() for target in row["targets"]}
    require(observations.keys() == expected, f"verification target differences: {expected ^ observations.keys()}")
    return common, packages, observations


def assemble_candidate(kind, profile, indexes, proofs):
    root = workspace()
    tasks = progress.load(progress.ROOT)
    batch, packages, observations = gather(kind, profile, indexes, proofs, root)
    output = root / "candidate"
    output.mkdir()
    results = []
    for key, (row, item, lock) in packages.items():
        signed(tasks, row["task"], item["sha256"])
        directory = root / key
        receipt = artifacts.fetch(item["ref"], "package", directory, kind)
        require(
            receipt["key"] == key
            and receipt["targets"] == row["targets"]
            and receipt["producer"] == batch["factory_commit"]
            and receipt["lock"] == lock
            and receipt["sha256"] == item["sha256"],
            f"{key}: receipt differs from batch",
        )
        for target in row["targets"]:
            proof = observations[target]
            require(proof["package"] == item["ref"], f"{target}: verification used different bytes")
            verification.validate(receipt, target, proof["results"])
            results.extend(proof["results"])
        if kind == "cache":
            manifest, names = cache.check(directory, row)
            name = "release-manifest.json"
            require(
                manifest["builder_commit"] == batch["factory_commit"] and manifest["revision"] == batch["revision"],
                "wrong cache batch",
            )
            for attachment in names:
                os.link(directory / attachment, output / attachment)
        else:
            name = archive_name(batch["tag"], load_platforms()[key])
        path = directory / name
        require(
            receipt["name"] == name and digest(path) == receipt["sha256"] and path.stat().st_size == receipt["size"],
            f"{key}: original attachment differs",
        )
        os.link(path, output / name)

    repository = os.environ["GITHUB_REPOSITORY"]
    if kind == "platform":
        identity = dict(schema_version=1, **{k: batch[k] for k in assemble.IDENTITY - {"schema_version"}})
        manifest = assemble.assemble(output, identity, results)
        for name, text in assemble.output_files(manifest, base_url(repository)).items():
            (output / name).write_bytes(text.encode())
        # The second pass performs the same recomputation and byte comparison as assemble --check.
        require(assemble.assemble(output, identity, results) == manifest, "catalog changed during recheck")
    name = "manifest.json" if kind == "platform" else "release-manifest.json"
    sha = digest(output / name)
    document = {
        "producer": commit(),
        "kind": kind,
        "repository": repository,
        "tag": manifest["tag"],
        "manifest": sha,
        "builder": batch["factory_commit"],
        "indexes": indexes,
        "proofs": proofs,
    }
    write(output / "candidate.json", document)
    materialize(output, document, tasks, final=False)
    summary(f"**{repository} · {manifest['tag']}**\n\nBuilder {batch['factory_commit']} · {name} SHA-256 {sha}")


def base_url(repository):
    return f"https://github.com/{repository}/releases/download"


def materialize(directory, doc, tasks, *, final=True):
    """Derive every permissible release attachment from the signed manifest alone."""
    kind = doc["kind"]
    repo = doc["repository"]
    require(repo == os.environ["GITHUB_REPOSITORY"], "wrong destination repository")
    if kind == "platform":
        manifest = read(directory / "manifest.json")
        contracts.validate("manifest", manifest)
        expected = assemble.output_files(manifest, base_url(repo))
        for name, content in expected.items():
            require((directory / name).read_bytes() == content.encode(), f"catalog changed: {name}")
        names = list(expected)
        for row in select():
            asset = manifest["assets"][row["key"]]
            signed(tasks, row["task"], asset["sha256"])
            path = directory / asset["name"]
            require(
                asset["sha256"] == digest(path) and asset["size"] == path.stat().st_size,
                f"changed attachment: {path.name}",
            )
            names.append(path.name)
        sha = digest(directory / "manifest.json")
        if final:
            signed(tasks, "REL-04", sha)
        builder = manifest["factory_commit"]
    else:
        require(kind == "cache", "unknown candidate type")
        path = directory / "release-manifest.json"
        (row,) = select(read(path)["profile"], kind)
        sha = digest(path)
        signed(tasks, row["task"], sha)
        manifest, names = cache.check(directory, row)
        names.append(path.name)
        builder = manifest["builder_commit"]
    require(
        sha == doc["manifest"] and manifest["tag"] == doc["tag"] and builder == doc["builder"],
        "unexpected manifest, tag or builder",
    )
    require({p.name for p in directory.iterdir()} == {*names, "candidate.json"}, "incorrect attachment set")
    return release.Candidate(
        repo, manifest["tag"], builder, tuple(release.Asset.from_file(directory / name) for name in sorted(names))
    )


def reviewed(kind):
    directory = workspace() / "input"
    doc = artifacts.fetch(os.environ["CANDIDATE"], "candidate", directory, kind)
    for key in ("repository", "tag", "manifest"):
        require(doc[key] == os.environ[key.upper()], f"unexpected {key}")
    return materialize(directory, doc, progress.load(progress.ROOT))
