"""Workflow entry points. Dispatch inputs are values, never shell fragments."""

import os
import subprocess
import sys
import unittest

from . import artifacts, matrix
from .common import ROOT, commit, output, parse_ref, require, summary, workspace, write


def checks():
    total = skipped = 0
    for suite in (
        "actions",
        "contracts/targets",
        "contracts/package",
        "contracts/resolve",
        "build",
        "packaging/archive",
        "consumer/browser",
        "release/catalog",
        "release/transport",
        "download",
        "toolchains",
        "cache/patches",
    ):
        tests = unittest.TestLoader().discover(str(ROOT / "tests" / suite))
        result = unittest.TextTestRunner().run(tests)
        executed = result.testsRun - len(result.skipped)
        require(result.wasSuccessful() and executed, f"{suite}: failed or empty suite")
        total += executed
        skipped += len(result.skipped)
    summary(f"Executed {total} checks · {skipped} skipped (external test dependencies)")


def produce(kind, row):
    from . import cache, platform

    missing = matrix.issues(row, kind)
    require(not missing, f"{row['task']} / {row['key']}: missing inputs: {', '.join(missing)}")
    lock = matrix.batch(kind, matrix.revision(os.environ["REVISION"]))
    root = workspace()
    ref = os.environ["LOCK_REF"]
    require(write(root / "batch.json", lock) == parse_ref(ref)[2], "batch lock differs from plan")
    directory = root / "package"
    producer = platform if kind == "platform" else cache
    receipt = producer.produce(row, lock, root / "work", directory)
    receipt.update(key=row["key"], kind=kind, targets=row["targets"], producer=commit(), lock=ref)
    write(directory / "receipt.json", receipt)
    summary(f"{row['key']} · {receipt['name']} · {receipt['size']} bytes · SHA-256 {receipt['sha256']}")


def main(command, *args):
    env = os.environ
    kind = env.get("KIND", "platform")
    require(kind in ("platform", "cache"), "unknown kind")
    if command == "checks":
        checks()
    elif command == "plan":
        matrix.plan(
            kind,
            env.get("SELECTION", "all"),
            env.get("MODE", "plan"),
            env.get("REVISION", "1"),
            env.get("REUSE_LOCK", ""),
        )
    elif command == "index":
        artifacts.index(kind, env["SELECTION"], env["LOCK_REF"])
    elif command == "record":
        (role,) = args
        artifacts.record(role, env.get("TARGET", env.get("KEY", kind)), workspace() / role / artifacts.DOCUMENTS[role])
    elif command == "targets":
        index = artifacts.fetch(env["INDEX_REF"], "index", workspace() / "index", kind)
        output("matrix", artifacts.verification_rows(index, env["SCOPE"]))
    elif command in ("package", "fetch-package", "verify"):
        (row,) = matrix.select(env["KEY"], kind)
        if command == "package":
            produce(kind, row)
        elif command == "fetch-package":
            receipt = artifacts.fetch(env["PACKAGE_REF"], "package", workspace() / "input", kind)
            require(receipt["producer"] == commit(), "verify on the exact builder revision")
        else:
            from . import verification

            verification.run(row, env["TARGET"], env["PACKAGE_REF"], kind)
    elif command == "fetch-patches":
        artifacts.fetch(env["CANDIDATE"], "patches", workspace() / "input", kind)
    elif command == "patches":
        from . import cache

        cache.sync(env["OPERATION"], env["REVISION"], env["CANDIDATE"], env["OFFLINE"] == "true")
    elif command == "candidate":
        from . import candidate

        candidate.assemble_candidate(kind, env["PROFILE"], env["INDEXES"].split(","), env["PROOFS"].split(","))
    elif command in ("preflight", "publish", "audit", "policy"):
        from . import candidate, channel

        if command == "policy":
            channel.policy()
        elif command == "publish":
            channel.publish(candidate.reviewed(kind), env["OPERATION"])
        else:
            getattr(channel, command)(candidate.reviewed(kind))
    else:
        raise ValueError("unknown workflow command")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        summary(f"**Failed · {sys.argv[1]}**  \n{exc}")
        sys.exit(1)
