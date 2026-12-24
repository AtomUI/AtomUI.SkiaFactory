"""Offline Git-object fixtures for PAT-01. All repositories are disposable."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

from scripts import atomvm_patches as facts, atomvm_sync as sync
from scripts.atomvm_patches import COMPAT, PORTS, TRIPLETS, LOCKS, canonical, read, sha
from scripts.atomvm_sync import LOCK_FILE, SOURCE_FILE, PAIR, REPORT
from scripts.workspace import prepare_source

HEADER = "patches/002-graphite.patch"
REFUSAL = "patches/016-graphite-refuse-inline-compile.patch"
EXTRA = "patches/021-extra.patch"
SKIA = "a" * 40
DAWN = "b" * 40


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=Fixture",
                                    "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
                                    *args], text=True).strip()


def commit(repo):
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "isolated fixture", "--allow-empty")
    return git(repo, "rev-parse", "HEAD")


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        value = value.encode()
    path.write_bytes(value if isinstance(value, bytes) else canonical(value))


def fingerprint(root):
    return {p.relative_to(root): (p.stat().st_mode, p.stat().st_mtime_ns, sha(p.read_bytes()))
            for p in root.rglob("*") if p.is_file() and ".git" not in p.parts}


def patch_file(before, after):
    return ("--- a/one.cpp\n+++ b/one.cpp\n@@ -1,4 +1,4 @@\n int one()\n {\n"
            f"-    return {before};\n+    return {after};\n }}\n")


class SyncTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="sf-sync-")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.cache = self.root / "cache"
        self.factory = self.root / "factory"
        self.vm = self.root / "upstream"
        self.registry = self.root / "registry"
        self.archive = self.root / "archive"
        for repo in (self.factory, self.vm, self.registry):
            repo.mkdir()
            git(repo, "init", "-q")
        commit(self.factory)
        git(self.vm, "remote", "add", "origin", sync.SOURCE)
        put(self.registry / "ports/skia" / Path(HEADER).name, patch_file(1, 2))
        self.reg = commit(self.registry)
        self.registry_config = dict(kind="git", reference=self.reg, baseline=self.reg,
                                    repository=facts.REGISTRY)
        self.populate()
        self.a = commit(self.vm)

    def populate(self):
        vm = self.vm
        with tarfile.open(self.archive, "w:gz") as tf:
            data = {"include/core/SkMilestone.h": "#define SK_MILESTONE 148\n",
                    "DEPS": f'"third_party/externals/dawn": "https://dawn.googlesource.com/dawn.git@{DAWN}",\n'}
            for name, value in data.items():
                item = tarfile.TarInfo("skia-" + SKIA + "/" + name)
                item.size = len(value)
                tf.addfile(item, io.BytesIO(value.encode()))
            tf.add(sync.ROOT / "tests/build/fixture", arcname="skia-" + SKIA)
        for name in facts.INPUTS:
            if name not in (PORTS, TRIPLETS, "cmake/toolchains"):
                put(vm / name, {})
        put(vm / "vcpkg.json", dict(name="atomvmcpp", dependencies=[{"name": "skia"}],
                                    features={"skia-tsan": {}}))
        put(vm / "vcpkg-configuration.json", {"overlay-ports": [PORTS],
                                               "default-registry": self.registry_config})
        put(vm / facts.ENV, {"project": dict(registry_reference=self.reg, registry_baseline=self.reg),
                              "profiles": {"linux-x64-clang": {"arch": "x86_64"}}})
        put(vm / "CMakePresets.json", {"configurePresets": [dict(name="linux-x64-bootstrap-debug",
            cacheVariables=dict(VCPKG_TARGET_TRIPLET="x64-linux", VCPKG_HOST_TRIPLET="x64-linux"))]})
        put(vm / TRIPLETS / "x64-linux.cmake", "# fixture")
        put(vm / "cmake/toolchains/native.cmake", "# fixture")
        self.port("skia", {HEADER: patch_file(1, 2), REFUSAL: patch_file(2, 3),
                           EXTRA: patch_file(3, 4)})
        self.port(COMPAT, {"patches/001-test.patch": patch_file(4, 5)})
        self.port("icu", {"patches/icu.patch": "icu"})
        self.port("dawn", {"patches/dawn.patch": "dawn"})
        self.audit()

    def port(self, name, files):
        folder = self.vm / PORTS / name
        if folder.exists():
            shutil.rmtree(folder)
        put(folder / "vcpkg.json", dict(name=name, version="148"))
        meta = dict(schema_version=1, upstream=dict(port=name, registry=self.registry_config), patches=[])
        for i, (p, content) in enumerate(files.items(), 1):
            put(folder / p, content)
            uri = f"{facts.REGISTRY}/tree/{self.reg}/ports/skia/{Path(p).name}" if p == HEADER else "local"
            meta["patches"].append(dict(order=i, file=p, sha256=sha(content.encode()),
                                        reason="fixture", impact="fixture", upstream=uri))
        if name == "skia":
            meta["gn_patches"] = list(files)
        if name == "icu":
            text = 'vcpkg_download_distfile(ARCHIVE)\nvcpkg_extract_source_archive(SOURCE_PATH PATCHES '
        else:
            repo = "google/dawn" if name == "dawn" else "google/skia"
            rev = DAWN if name == "dawn" else SKIA
            digest = hashlib.sha512(self.archive.read_bytes()).hexdigest()
            if name != COMPAT:
                meta[name + "_source"] = dict(repository="https://github.com/" + repo, ref=rev, sha512=digest)
            text = (f"vcpkg_from_github(OUT_SOURCE_PATH SOURCE_PATH REPO {repo} "
                    f"REF {rev} SHA512 {digest} PATCHES ")
        put(folder / "portfile.cmake", text + " ".join(files) + ")\n")
        if name == "skia":
            meta["file_differences"] = [dict(path=path, sha256=entry["sha256"], upstream_sha256=None)
                                        for path, entry in facts.inventory(folder).items() if path != HEADER]
        put(folder / "atomvm-provenance.json", meta)

    def audit(self):
        meta = read(self.vm / PORTS / "skia/atomvm-provenance.json")
        for i, lock in enumerate(LOCKS):
            pkg = dict(name="skia", features=["tsan"] if i else [], abi=str(i+1)*64,
                       patches=meta["patches"], upstream=dict(revision=SKIA,
                       archive_sha512=meta["skia_source"]["sha512"]),
                       source=dict(port_files=facts.inventory_hashes(self.vm / PORTS, "skia")))
            put(self.vm / lock, dict(generated_by=dict(registry=self.registry_config), packages=[pkg]))

    def options(self):
        return ["--mirror", self.vm, "--registry-mirror", self.registry, "--skia-archive", self.archive]

    def run_cli(self, *args, fail=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = sync.main([str(a) for a in ("--cache", self.cache, *args)], factory=self.factory)
            except SystemExit as exc:
                rc = exc.code
        if fail is not None:
            self.assertNotEqual(rc, 0, out.getvalue())
            self.assertIn(fail, err.getvalue())
            return err.getvalue()
        self.assertEqual(rc, 0, err.getvalue())
        return json.loads(out.getvalue())

    def update(self, name="A", revision=None, fail=None):
        return self.run_cli("--update", "--repository", sync.SOURCE, "--commit", revision or self.a,
                            "--output", self.root / name, *self.options(), fail=fail)

    def approve(self, name="A"):
        for f in (SOURCE_FILE, LOCK_FILE):
            put(self.factory / PAIR / f, (self.root / name / f).read_bytes())
        return commit(self.factory)

    def test_01_06_exact_commit_no_source_or_reference_writes(self):
        put(self.vm / "vcpkg.json", "broken working copy")
        git(self.vm, "add", ".")
        before = fingerprint(self.vm), fingerprint(self.factory)
        refs = git(self.vm, "show-ref"), git(self.factory, "show-ref")
        first = self.update()
        self.assertEqual(first["commit"], self.a)
        self.assertEqual(first["builder_commit"], git(self.factory, "rev-parse", "HEAD"))
        self.assertEqual(before, (fingerprint(self.vm), fingerprint(self.factory)))
        self.assertEqual(refs, (git(self.vm, "show-ref"), git(self.factory, "show-ref")))
        self.assertFalse((self.factory / PAIR).exists())
        commit(self.vm)
        retry = self.update("again")
        self.assertEqual(first["lock_sha256"], retry["lock_sha256"])
        for rev in ("HEAD", "branch", "refs/tags/X", self.a[:12], "c" * 40):
            self.update("invalid", rev, fail="atomvm_sync")
        git(self.vm, "remote", "set-url", "origin", "https://fixture-password@invalid.test/vm")
        self.assertNotIn("fixture-password", self.update("invalid", fail="wrong AtomVMCPP mirror"))
        self.run_cli("--locked", fail="missing committed")

    def test_02_source_archive_dawn_and_milestone_drift(self):
        original = self.archive.read_bytes()
        put(self.archive, original + b"bad")
        self.update(fail="SHA512")
        put(self.archive, original)
        for name, old, new in [("skia", SKIA, "c"*40), ("dawn", DAWN, "c"*40),
                               ("skia", "google/skia", "wrong/skia")]:
            file = self.vm / PORTS / name / "portfile.cmake"
            text = file.read_text()
            put(file, text.replace(old, new))
            self.update(revision=commit(self.vm), fail="differs from provenance")
            put(file, text)
        manifest = self.vm / PORTS / "skia/vcpkg.json"
        provenance = manifest.with_name("atomvm-provenance.json")
        original = read(provenance)
        changed = read(provenance)
        put(manifest, dict(name="skia", version="160"))
        next(p for p in changed["file_differences"] if p["path"] == "vcpkg.json")["sha256"] = facts.digest(manifest)
        put(provenance, changed)
        self.update(revision=commit(self.vm), fail="milestone mismatch")
        put(manifest, dict(name="skia", version="148"))
        put(provenance, original)
        for p in ("portfile.cmake", "atomvm-provenance.json"):
            file = self.vm / PORTS / "dawn" / p
            put(file, file.read_text().replace(DAWN, "c"*40))
        self.update(revision=commit(self.vm), fail="Dawn mismatch")

    def test_03_port_diff_rejected_before_application(self):
        folder = self.vm / PORTS / "skia"
        port = folder / "portfile.cmake"
        original = port.read_text()
        for altered, error in [(original.replace(REFUSAL, ""), "#2"),
                               (original.replace(HEADER+" "+REFUSAL, REFUSAL+" "+HEADER), "#1"),
                               (original.replace(EXTRA, HEADER), "repeated"),
                               (original.replace(EXTRA, "patches/../21.patch"), "nonliteral"),
                               (original.replace(EXTRA, "${extra}"), "nonliteral")]:
            put(port, altered)
            self.update(revision=commit(self.vm), fail=error)
        put(port, original)
        put(folder / EXTRA, "tampered")
        self.update(revision=commit(self.vm), fail="digest mismatch")
        put(folder / EXTRA, patch_file(3, 4))
        put(folder / "patches/extra.patch", "undeclared")
        self.update(revision=commit(self.vm), fail="unregistered")
        (folder / "patches/extra.patch").unlink()
        prov = folder / "atomvm-provenance.json"
        doc = read(prov)
        doc["patches"][0]["order"] = 3
        put(prov, doc)
        self.update(revision=commit(self.vm), fail="invalid order")

    def test_04_05_registry_and_selection_boundaries(self):
        result = self.update()
        lock = read(self.root / "A" / LOCK_FILE)
        self.assertTrue(all(m["matches"] for m in lock["audit_locks"].values()))
        self.assertEqual(set(lock["patches"]), {"icu", "dawn", COMPAT, "skia"})
        for tools, expected in ((False, 4), (True, 5)):
            work = self.root / str(tools)
            work.mkdir()
            snap = Path(result["snapshot"])
            tree = prepare_source(snap / facts.ARCHIVE, facts.gn_lock(lock, tools=tools),
                                  snap / "recipe", work)
            self.assertIn(f"return {expected};", (tree / "one.cpp").read_text())
        self.assertFalse(any(COMPAT in f for f in lock["selections"]["product"]))
        prov = self.vm / PORTS / "skia/atomvm-provenance.json"
        changed = read(prov)
        changed["gn_patches"].remove(HEADER)
        put(prov, changed)
        self.update("reject", revision=commit(self.vm), fail="016 requires")
        self.port("skia", {HEADER: "altered", REFUSAL: patch_file(2, 3)})
        self.update("reject", revision=commit(self.vm), fail="registry originals")
        self.port("skia", {HEADER: patch_file(1, 2), REFUSAL: patch_file(2, 3)})
        put(self.vm / "vcpkg.json", dict(name="atomvmcpp", dependencies=[{"name": COMPAT}]))
        self.update("reject", revision=commit(self.vm), fail="GM/DM")

    def test_03_undeclared_port_helper(self):
        put(self.vm / PORTS / "skia/extra.cmake", "unknown")
        self.update(revision=commit(self.vm), fail="extra.cmake")

    def test_05_reject_test_patch_renamed_into_product(self):
        self.port("skia", {HEADER: patch_file(1, 2), REFUSAL: patch_file(2, 3),
                           "patches/renamed.patch": patch_file(4, 5)})
        self.update(revision=commit(self.vm), fail="GM/DM")

    def test_06_external_writes_only(self):
        with mock.patch.object(sync, "_materialize", side_effect=AssertionError("unexpected fetch")):
            self.run_cli("--update", "--repository", sync.SOURCE, "--commit", self.a,
                         "--output", self.vm / "candidate", fail="external")
        self.assertFalse((self.vm / "candidate").exists())
        self.assertFalse(self.cache.exists())

    def test_06_do_not_export_host_or_credential_fields(self):
        dev = self.vm / facts.ENV
        env = read(dev)
        env["profiles"]["linux-x64-clang"]["token"] = "fixture-password"
        put(dev, env)
        error = self.update(revision=commit(self.vm), fail="profile")
        self.assertNotIn("fixture-password", error)
        self.assertFalse((self.root / "A").exists())

    def test_04_unmatched_audit_cannot_be_used_for_restore(self):
        self.update()
        self.approve()
        self.port("skia", {HEADER: patch_file(1, 2), REFUSAL: patch_file(2, 7)})
        self.update("B", commit(self.vm))
        self.assertFalse(read(self.root / "B" / LOCK_FILE)["audit_locks"][LOCKS[0]]["matches"])
        self.run_cli("--check", "--input", self.root / "B")
        self.approve("B")
        self.run_cli("--locked", fail="audit")

    def test_05_gn_build_in_fresh_workspace(self):
        from scripts.build import build
        from scripts.toolchains import host_key

        pins = os.environ.get("SKIAFACTORY_BUILD_TEST_TOOLS")
        if not pins:
            self.skipTest("requires verified GN/Ninja/Clang tool table")
        result = self.update()
        lock = read(self.root / "A" / LOCK_FILE)
        work = self.root / "build"
        work.mkdir()
        snapshot = Path(result["snapshot"])
        tree = prepare_source(snapshot / facts.ARCHIVE, facts.gn_lock(lock), snapshot / "recipe", work)
        tools = read(Path(pins))
        profile = {"rid": "linux-x64", "target": "linux-x64", "host": host_key(), "compiler_family": "llvm",
                   "common_args": {"cpu_profile": "generic"},
                   "target_args": {"cxx": tools["cxx"]["path"], "ar": tools["ar"]["path"]},
                   "libraries": ["libone.a", "libtwo.a"],
                   "settings": {"optimization": "per-library", "instruction_set": "x64",
                                "pic": False, "lto": False, "sanitizers": []}}
        profile["source_identity"] = {k: v["sha256"] for k, v in facts.inventory(tree).items()}
        self.assertIn("return 4;", (tree / "one.cpp").read_text())
        build(profile, tree, work / "out", tools)
        self.assertGreater((work / "out/libone.a").stat().st_size, 0)

    def test_07_reproducible_bytes_and_independent_digests(self):
        first = self.update()
        self.cache = self.root / "second cache"
        other = self.update("second")
        self.assertEqual(first["lock_sha256"], other["lock_sha256"])
        for f in (SOURCE_FILE, LOCK_FILE):
            self.assertEqual((self.root / "A" / f).read_bytes(), (self.root / "second" / f).read_bytes())
        snap = Path(first["snapshot"])
        lock = read(self.root / "A" / LOCK_FILE)
        self.assertEqual(lock["source_sha256"], sha((self.root / "A" / SOURCE_FILE).read_bytes()))
        self.assertEqual(first["lock_sha256"], sha((self.root / "A" / LOCK_FILE).read_bytes()))
        expected = lock.pop("recipe_sha256")
        payload = json.dumps(lock, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
        self.assertEqual(expected, hashlib.sha256(payload.encode()).hexdigest())
        for f, entry in lock["files"].items():
            raw = (snap / f).read_bytes()
            self.assertEqual(entry, {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()})
        self.assertEqual(lock["registry"], self.registry_config)
        self.assertEqual(lock["skia_source"]["dawn_commit"], DAWN)
        self.assertEqual(lock["profiles"]["linux-x64-tsan"]["features"], ["skia-tsan"])
        self.assertEqual(lock["profiles"]["linux-x64"]["target_triplet"], "x64-linux")
        self.assertEqual(set(read(self.root / "A" / REPORT)["files"]), set(lock["files"]))
        self.approve()
        self.update("same")
        report = read(self.root / "same" / REPORT)
        self.assertEqual((report["files"], report["fields"]), ({}, {}))

    def test_08_pair_checks_and_mode_boundaries(self):
        self.update()
        folder = self.root / "A"
        args = ("--check", "--input", folder)
        before = fingerprint(self.root)
        self.run_cli(*args)
        self.assertEqual(before, fingerprint(self.root))
        for invalid in [(), ("--update", "--locked"), ("--locked", "--commit", self.a),
                        ("--update", "--offline"), ("--locked", "--input", folder),
                        ("--check", "--mirror", self.vm)]:
            self.run_cli(*invalid, fail="error:")
        source = folder / SOURCE_FILE
        lock = folder / LOCK_FILE
        old = lock.read_bytes()
        lock.unlink()
        self.run_cli(*args, fail="missing")
        put(lock, old)
        doc = read(lock)
        for key, value in (("schema_version", 2), ("source_sha256", "0"*64),
                           ("commit", "b"*40), ("recipe_sha256", "a"*64)):
            put(lock, {**doc, key: value})
            self.run_cli(*args, fail="atomvm_sync")
        # Even replacing the cached directory name and recomputing digests
        # cannot make a fabricated selection match the inspected port.
        forged = {**doc, "selections": {**doc["selections"], "gn": ["missing.patch"]}}
        del forged["recipe_sha256"]
        forged["recipe_sha256"] = sha(canonical(forged))
        put(lock, forged)
        snapshots = self.cache / "atomvm"
        shutil.copytree(snapshots / sha(old), snapshots / sha(canonical(forged)))
        self.run_cli(*args, fail="does not reproduce")
        put(lock, b'{"schema_version":1,' + old[1:])
        self.run_cli(*args, fail="duplicate")
        put(lock, old)
        put(source, {**read(source), "commit": "0"*40})
        self.run_cli(*args, fail="disagree")
        put(source, {**read(source), "commit": self.a})
        self.approve()
        put(self.factory / PAIR / LOCK_FILE, old+b"\n")
        self.run_cli("--check", fail="uncommitted")
        (self.factory / PAIR / SOURCE_FILE).unlink()
        self.run_cli("--locked", fail="missing")

    def process(self, *args):
        # Audit socket attempts, network-capable Git and any calls to the downloader.
        code = """
import sys
from pathlib import Path
from scripts import atomvm_sync as sync
def guard(event, args):
    if event.startswith('socket.') or event == 'urllib.Request':
        raise AssertionError(event)
    if event == 'subprocess.Popen':
        assert 'fetch' not in args[1] and args[3]['GIT_ALLOW_PROTOCOL'] == ''
        assert args[3]['GIT_NO_LAZY_FETCH'] == '1'
sys.addaudithook(guard)
sys.exit(sync.main(sys.argv[2:], factory=Path(sys.argv[1])))
"""
        return subprocess.Popen([sys.executable, "-B", "-c", code, str(self.factory),
                                 "--cache", str(self.cache), *map(str, args)],
                                cwd=sync.ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def finish(self, child, success=True):
        out, err = child.communicate(timeout=60)
        self.assertNotIn("AssertionError", err)
        self.assertEqual(child.returncode, 0 if success else 1, err)
        return json.loads(out) if success else err

    def test_09_cold_restore_then_disconnect(self):
        initial = self.update()
        self.approve()
        self.cache = self.root / "cold"
        restored = self.finish(self.process("--locked", *self.options()))
        self.assertEqual(restored["action"], "published")
        self.assertEqual(restored["lock_sha256"], initial["lock_sha256"])
        for p in (self.vm, self.registry, self.archive):
            p.rename(p.with_suffix(".hidden"))
        self.cache = self.cache.rename(self.root / "relocated")
        before = fingerprint(self.cache)
        for args in (("--locked",), ("--locked", "--offline"), ("--check",)):
            result = self.finish(self.process(*args))
            self.assertEqual(result["action"], "verified")
            self.assertEqual(result["lock_sha256"], restored["lock_sha256"])
        self.assertEqual(before, fingerprint(self.cache))

    def test_07_09_same_update_reuses_only_the_committed_snapshot(self):
        first = self.update()
        self.approve()
        for p in (self.vm, self.registry, self.archive):
            p.rename(p.with_suffix(".hidden"))
        before = fingerprint(self.cache)
        result = self.finish(self.process("--update", "--repository", sync.SOURCE,
                                          "--commit", self.a, "--output", self.root / "repeat"))
        self.assertEqual(result["action"], "verified")
        self.assertEqual(result["lock_sha256"], first["lock_sha256"])
        self.assertEqual(before, fingerprint(self.cache))
        report = read(self.root / "repeat" / REPORT)
        self.assertEqual((report["files"], report["fields"]), ({}, {}))
        self.assertEqual(report["base_sha256"], report["candidate_sha256"])

    def test_10_damaged_cache_no_repair_or_fallback(self):
        self.update()
        self.approve()
        for fault in ("missing", "changed", "mixed", "linked", "added"):
            self.cache = self.root / fault
            info = self.run_cli("--locked", *self.options())
            snap = Path(info["snapshot"])
            relative = f"recipe/{PORTS}/skia/{EXTRA}"
            file = snap / relative
            file.parent.chmod(0o755)
            file.chmod(0o644)
            if fault == "missing":
                file.unlink()
            elif fault == "linked":
                file.unlink()
                file.symlink_to(self.archive)
            elif fault == "added":
                relative = "recipe/" + PORTS + "/skia/patches/forged.patch"
                put(snap / relative, "unexpected")
            else:
                put(file, "wrong" if fault == "changed" else patch_file(3, 5))
            err = self.finish(self.process("--locked", "--offline"), False)
            for marker in (self.a, info["lock_sha256"], relative, "expected"):
                self.assertIn(marker, err)
            self.run_cli("--check", fail=relative)
            snap.rename(snap.with_suffix(".quarantine"))
            self.run_cli("--locked", *self.options())
            self.run_cli("--locked", "--offline")

    @unittest.skipIf(os.name == "nt", "POSIX directory permissions")
    def test_10_writable_snapshot_is_not_a_read_only_input(self):
        info = self.update()
        self.approve()
        (Path(info["snapshot"]) / "recipe/vcpkg.json").chmod(0o644)
        self.run_cli("--locked", "--offline", fail="writable")

    def test_11_one_publisher_and_interrupted_retry(self):
        self.update()
        self.approve()
        self.cache = self.root / "concurrent"
        children = [self.process("--locked", *self.options()) for _ in range(2)]
        reports = [self.finish(p) for p in children]
        self.assertEqual(sorted(r["action"] for r in reports), ["published", "verified"])
        self.assertEqual(reports[0]["snapshot"], reports[1]["snapshot"])
        old = Path(reports[0]["snapshot"])
        before = fingerprint(old)
        self.assertFalse(any(f.stat().st_mode & 0o222 for f in old.rglob("*")))
        def interrupt_transfer(args, source, stage, scratch):
            put(stage / "recipe/vcpkg.json", "incomplete")
            raise OSError("transfer interrupted")

        for method, error in (("_materialize", interrupt_transfer), ("_publish", OSError("interrupted"))):
            self.cache = self.root / method
            with mock.patch.object(sync, method, side_effect=error):
                self.run_cli("--locked", *self.options(), fail="OSError")
            self.assertFalse(list((self.cache / "atomvm").glob(".sync-*")))
            self.assertFalse((self.cache / "atomvm" / old.name).exists())
            self.assertEqual(self.run_cli("--locked", *self.options())["action"], "published")
        self.assertEqual(fingerprint(old), before)

    def test_12_13_update_stale_base_rollback_and_retention(self):
        a = self.update()
        self.approve()
        self.port("skia", {"patches/new.patch": patch_file(2, 6).replace("one", "two"),
                           HEADER: patch_file(1, 2), REFUSAL: patch_file(2, 7)})
        put(self.vm / TRIPLETS / "x64-linux.cmake", "# changed")
        self.audit()
        self.update("bad", "0"*40, fail="atomvm_sync")
        self.assertEqual(self.run_cli("--check")["lock_sha256"], a["lock_sha256"])
        b = self.update("B", commit(self.vm))
        self.assertNotEqual(a["lock_sha256"], b["lock_sha256"])
        changes = read(self.root / "B" / REPORT)
        self.assertEqual(changes["base_sha256"], a["lock_sha256"])
        self.assertEqual(changes["candidate_sha256"], b["lock_sha256"])
        self.assertEqual(changes["files"][f"recipe/{PORTS}/skia/{EXTRA}"]["after"], None)
        self.assertIn("recipe/"+TRIPLETS+"/x64-linux.cmake", changes["files"])
        self.assertEqual(changes["fields"]["selections"]["after"]["gn"][0].split("/")[-1], "new.patch")
        self.assertIn("patches", changes["fields"])
        self.run_cli("--check", "--input", self.root / "B")
        self.assertEqual(self.run_cli("--locked")["lock_sha256"], a["lock_sha256"])
        frozen = self.run_cli("--locked", "--offline")
        rollback = Path(a["snapshot"])
        old = fingerprint(rollback)
        unknown = rollback.parent / ".sync-foreign" / "active"
        put(unknown, "external")
        self.approve("B")
        self.run_cli("--check", "--input", self.root / "B", fail="stale")
        self.assertEqual(self.run_cli("--locked")["lock_sha256"], b["lock_sha256"])
        self.assertEqual(sync.retry_snapshot(frozen, self.cache, self.factory), rollback)
        with self.assertRaises(ValueError):
            sync.retry_snapshot(dict(frozen, lock_sha256=b["lock_sha256"]), self.cache, self.factory)
        self.update("B-again", b["commit"])
        self.assertEqual(unknown.read_text(), "external")
        self.assertEqual(old, fingerprint(rollback))
        self.approve("A")
        result = self.finish(self.process("--locked", "--offline"))
        self.assertEqual(result["snapshot"], a["snapshot"])
        self.assertEqual(fingerprint(rollback), old)
