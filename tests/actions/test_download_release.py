"""Exercise the version lifecycle with local fixtures and a simulated Releases API."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import runpy
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from scripts import cache_catalog, package
from scripts.actions import download_release as downloads, matrix
from scripts.actions.common import digest, fingerprint, read, write


class ReleaseSelectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sha = "a"*64
        self.lock_ref = "3/42/"+"b"*64
        self.index_ref = "3/43/"+"c"*64
        self.key = "linux-x64"
        self.lock = matrix.batch("platform", 1)
        self.sha = self.lock["factory_commit"]
        self.archive = self.root / self.key / downloads.inventory(self.lock["tag"])["platform", self.key]
        self.archive.parent.mkdir()
        self.archive.write_bytes(b"exact original package")
        self.item = {"key": self.key, "targets": [self.key], "ref": "3/44/"+"e"*64, "sha256": digest(self.archive)}
        self.inputs = {
            "index": {"producer": self.sha, "lock": self.lock_ref, "packages": [self.item], "missing": []},
            "lock": self.lock,
            "package": dict(self.item, producer=self.sha, lock=self.lock_ref, tag=self.lock["tag"],
                            name=self.archive.name, size=self.archive.stat().st_size, build_info_sha256="a"*64),
        }

    def collect(self, selection, requested=None):
        with patch.object(downloads.artifacts, "fetch", side_effect=lambda _, kind, *args: self.inputs[kind]), \
             patch.object(downloads, "sdk_entry", return_value={"build_info_sha256": "a"*64}), \
             patch.object(downloads, "commit", return_value=self.sha):
            return downloads.collect(self.root, "platform", selection, self.index_ref, "3", self.lock,
                                     requested or [self.key])

    def test_single_and_partial(self):
        self.assertEqual(self.collect(self.key), [self.archive])
        self.assertEqual(self.collect("all"), [self.archive])  # A single missing package on retry.
        with self.assertRaisesRegex(ValueError, "selection mismatch"):
            self.collect("linux-arm64")
        self.inputs["index"]["missing"] = ["linux-arm64"]
        self.assertEqual(self.collect("linux", [self.key, "linux-arm64"]), [self.archive])
        with self.assertRaisesRegex(ValueError, "selection mismatch"):
            self.collect(self.key)

    def test_changed_archives_and_cross_run_refs(self):
        self.archive.write_bytes(b"EXACT original package")
        with self.assertRaisesRegex(ValueError, "bad archive"):
            self.collect(self.key)
        self.item["ref"] = "44/55/"+"b"*64
        with self.assertRaisesRegex(ValueError, "another run"):
            self.collect(self.key)

    def test_no_writes_on_branch_or_push(self):
        for event, ref in (("workflow_dispatch", "refs/heads/feature"), ("push", "refs/heads/main")):
            with patch.dict(os.environ, GITHUB_EVENT_NAME=event, GITHUB_REF=ref,
                            GITHUB_REPOSITORY="example/project"), \
                 patch.object(downloads.artifacts, "api", return_value={"default_branch": "main"}), \
                 patch.object(downloads, "send") as send:
                with self.assertRaisesRegex(ValueError, "default-branch"):
                    downloads.VersionDraft(self.lock).open(create=True)
                send.assert_not_called()


def sdk_fixture(path, raw, lock):
    info = json.loads(raw)
    info.update({k: lock[k] for k in ("factory_commit", "tag", "sha", "recipe_sha256", "repository")})
    files = package.render(info, "Run the example.")
    files.update({"licenses/skia.txt": b"BSD", "include/skia.h": b"// fixture", "lib/skia.a": b"library"})
    for item in info["targets"]:
        files[package.output_directory(info, item) + "/args.gn"] = b"is_debug=false"
    for sample in ("main.cpp", "Fixture.xcodeproj/project.pbxproj", "build.sh", "index.html"):
        files["examples/minimal/" + sample] = b"sample"
    with tarfile.open(path, "w:gz") as tar:
        for name, data in files.items():
            item = tarfile.TarInfo(path.name.removesuffix(".tar.gz") + "/" + name)
            item.size = len(data)
            tar.addfile(item, BytesIO(data))


def cache_fixture(path, key, lock):
    variant = matrix.CACHES[key][1]
    base = path.parent / ("sealed-" + key)
    abi = fingerprint(key)
    archive = base / abi[:2] / (abi + ".zip")
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("share/skia/copyright", "fixture")
    row = dict(name="skia", version=str(lock["milestone"]), triplet=key, abi=abi,
               path=archive.relative_to(base).as_posix(), **downloads.descriptor(archive))
    identity = dict(recipe_commit=lock["consumer_commit"], target_triplet=key, host_triplet=key)
    if key == "windows-x64":
        identity["environment"] = {"hosted_toolchain": dict(
            compiler="clang-cl 23.1.5", arch="x64", compiler_sha256="f"*64, vs="18.13.0", toolset="14.52.37025",
            sdk="10.0.26100.0", servicing="10.0.26100.1234", pins_sha256="a"*64)}
    common = dict(schema_version=1, variant=variant, features=[], input_digest=fingerprint(identity))
    component = dict(row, license_file="copyright", license_sha256="d"*64, control=[{"Package": "skia"}])
    sbom = write(base / "dependency-sbom.json", dict(common, packages=[component]))
    write(base / "cache-manifest.json", dict(common, packages=[row], sbom_sha256=sbom))
    doc, _ = cache_catalog.assemble("example/project", lock["consumer_commit"], lock["factory_commit"],
                                    key, lock["revision"], {variant: (base, dict(common, identity=identity))})
    write(base / "release-manifest.json", doc)
    with tarfile.open(path, "w:gz") as tar:
        for member in base.rglob("*"):
            if member.is_file():
                tar.add(member, arcname=member.relative_to(base).as_posix())


class VersionLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = matrix.batch("platform", 1)
        self.tag = self.lock["tag"]
        self.doc = {}
        self.files = {}
        self.creates = 0
        self.uploads = 0
        for mock in (
            patch.dict(os.environ, GITHUB_REPOSITORY="example/project", GITHUB_EVENT_NAME="workflow_dispatch",
                       GITHUB_REF="refs/heads/main", GITHUB_STEP_SUMMARY=""),
            patch.object(downloads.VersionDraft, "listing", side_effect=self.listing),
            patch.object(downloads.artifacts, "api", side_effect=self.api),
            patch.object(downloads, "upload", side_effect=self.upload),
            patch.object(downloads, "download", side_effect=self.download),
            patch.object(downloads, "send", side_effect=self.send),
            patch.object(downloads, "summary"),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        self.draft = downloads.VersionDraft(self.lock)

    def listing(self, path):
        if path.startswith("git/"):
            if self.doc.get("draft", True):
                return []
            return [{"ref": "refs/tags/" + self.tag,
                     "object": {"type": "commit", "sha": self.lock["factory_commit"]}}]
        if path.startswith("releases?"):
            return [self.doc] if self.doc else []
        return [dict(name=name, state="uploaded", size=len(data), digest="sha256:" + sha256(data).hexdigest())
                for name, data in self.files.items()]

    def api(self, path):
        if not path:
            return {"default_branch": "main"}
        if path.startswith("git/"):
            return self.listing(path)[0]
        return dict(self.doc, assets=self.listing("assets"))

    def send(self, repo, path, method, **data):
        if method == "POST":
            self.creates += 1
            self.assertFalse(self.doc)
            self.doc.update(id=1, html_url="https://example.org/release")
        else:
            self.assertEqual(data["tag_name"], self.tag)
            self.assertEqual(data["target_commitish"], self.lock["factory_commit"])
            self.assertEqual(path, "releases/1")
            self.assertTrue(self.doc["draft"])
        self.doc.update(data)
        return self.doc.copy()

    def upload(self, repo, release_id, path):
        self.assertEqual((repo, release_id), ("example/project", self.doc["id"]))
        self.assertEqual(self.doc["tag_name"], self.tag)
        self.assertNotIn(path.name, self.files)
        self.files[path.name] = path.read_bytes()
        self.uploads += 1

    def download(self, asset, path):
        path.write_bytes(self.files[asset["name"]])

    def test_interrupted_transfer_and_conflicts(self):
        draft = self.draft
        draft.open(create=True)
        path = self.root / draft.names["platform", "linux-x64"]
        path.write_bytes(b"original")
        with patch.object(downloads, "upload", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                draft.append([path])
        self.doc["tag_name"] = "untagged-123"
        resumed = downloads.VersionDraft(self.lock)
        self.assertFalse(resumed.open(create=True))
        resumed.append([path])
        resumed.append([path])
        self.assertEqual((self.creates, self.uploads), (1, 1))
        path.write_bytes(b"replacement")
        with self.assertRaisesRegex(ValueError, "different bytes"):
            resumed.append([path])
        with self.assertRaisesRegex(ValueError, "different recipe"):
            downloads.VersionDraft(dict(self.lock, recipe_sha256="e"*64)).open()
        self.files[path.name] = b"corrupt"
        with self.assertRaisesRegex(ValueError, "conflicting attachment"):
            resumed.open()

    def test_platform_and_cache_publish_once_and_read_back_all_bytes(self):
        self.assertEqual(self.tag, "m148-e7c90ecca9")
        self.assertEqual(matrix.batch("cache", 2)["tag"], self.tag + "-r2")
        draft = self.draft
        self.assertFalse(draft.open(probe=True))
        self.assertEqual(self.creates, 0)
        self.assertFalse(draft.open(create=True))
        _, raw = runpy.run_path("tests/contracts/package/test_contracts.py")["fixture"]()
        sdk, caches = [], []
        for (kind, key), name in draft.names.items():
            path = self.root / name
            if kind == "platform":
                sdk_fixture(path, raw[key], self.lock)
                sdk.append(path)
            else:
                cache_fixture(path, key, self.lock)
                caches.append(path)
        draft.finalize(draft.append(sdk), self.root)
        cache = downloads.VersionDraft(matrix.batch("cache", 1))
        self.assertEqual(len(cache.open(create=True)), 13)
        cache.finalize(cache.append(caches[:-1]), self.root)
        self.assertTrue(self.doc["draft"])
        self.assertEqual(len(self.files), 17)
        cache.finalize(cache.append(caches[-1:]), self.root)
        self.assertFalse(self.doc["draft"])
        self.assertEqual((self.creates, self.uploads), (1, 20))
        self.assertEqual(self.doc["name"], "Skia " + self.tag)
        for text in ("Pending", "skiafactory {", "build-platform-"):
            self.assertNotIn(text, self.doc["body"])
        for name in self.files:
            self.assertIn("/download/" + self.tag + "/" + name, self.doc["body"])
        manifest = json.loads(self.files["manifest.json"])
        self.assertEqual(sum(len(a["targets"]) for a in manifest["assets"].values()), 18)
        self.assertEqual(len(manifest["caches"]), 5)
        self.assertEqual(manifest["caches"]["windows-x64"]["toolchain"]["vs"], "18.13.0")
        self.assertEqual(len(self.files["SHA256SUMS"].splitlines()), 19)
        with self.assertRaisesRegex(ValueError, "occupied tag"):
            draft.open(create=True)
        audit = self.root / "audit"
        audit.mkdir()
        trusted = sha256(self.files["manifest.json"]).hexdigest()
        self.check_cache_restore(manifest, trusted)
        downloads.audit(self.tag, trusted, audit)
        self.assertTrue(read(audit / "audit.json")["verified"])
        self.files["SHA256SUMS"] += b"unexpected\n"
        with self.assertRaisesRegex(ValueError, "incorrect SHA256SUMS"):
            downloads.audit(self.tag, trusted, audit)
        self.assertFalse(read(audit / "audit.json")["verified"])

    def check_cache_restore(self, manifest, trusted):
        from tools.cache_sync import sync

        key = "linux-x64-tsan"
        row = manifest["caches"][key]
        repo = "example/project"
        name = row["name"]
        with tarfile.open(self.root / name) as tar:
            embedded = json.load(tar.extractfile("release-manifest.json"))
        variant = embedded["variants"][row["variant"]]
        approval = dict(repository=repo, tag=self.tag, profile=key, variant=row["variant"],
                        version_manifest_sha256=trusted, manifest_sha256=row["manifest_sha256"],
                        cache_manifest_sha256=variant["cache_manifest"]["sha256"])
        base = f"https://example.org/{repo}/releases/download"
        requests = []

        def fetch(url):
            requests.append(url)
            return BytesIO(self.files[url.split("/")[-1]])

        target = self.root / "restore"
        installed = sync(base, approval, target, fetch=fetch)
        self.assertEqual(requests, [f"{base}/{self.tag}/{n}" for n in ("manifest.json", name)])
        self.assertEqual({p.stem for p in installed.glob("*/*.zip")}, {row["skia_abi"]})
        with self.assertRaisesRegex(ValueError, "unexpected cache manifest"):
            sync(base, dict(approval, variant="regular"), target, fetch=fetch)
        self.assertEqual((target / "active" / (key + ".tsan")).read_text().strip(), installed.name)
        with patch.dict(self.files, {name: b"truncated"}):
            with self.assertRaisesRegex(ValueError, "incorrect download digest"):
                sync(base, approval, self.root / "fresh", fetch=fetch)

    def test_unexpected_bundle_members(self):
        key = "linux-x64"
        path = self.root / self.draft.names["cache", key]
        with tarfile.open(path, "w:gz") as tar:
            tar.addfile(tarfile.TarInfo("../outside"), BytesIO())
        with self.assertRaisesRegex(ValueError, "unexpected cache payload"):
            downloads.cache_entry(path, self.lock, key)
