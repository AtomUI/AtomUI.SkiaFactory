from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.cache_catalog import assemble
from scripts.cache_recipe import _identity, tree_digest
from tools.cache_sync import binary_sources, sync


def put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def encode(document):
    return json.dumps(document, sort_keys=True).encode()


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = "linux-x64"
        self.repo = "fixture/project"
        self.base = "https://example.invalid/fixture/project/releases/download"
        self.commit = "b" * 64
        self.downloads = self.root / "downloads"
        self.shared = "a" * 64
        self.assets_required = {}
        self.plan = {}
        for key in ("tool", "scripts", "registry", "assets", "resolution"):
            path = self.root / "offline" / key
            is_tree = key in {"scripts", "registry", "assets"}
            file = put(path / "component" if is_tree else path, key.encode())
            self.assets_required[key] = path
            self.plan[key] = {"kind": "tree" if is_tree else "file",
                              "sha256": tree_digest(path) if is_tree else sha256(file.read_bytes()).hexdigest()}
        self.identity = {"recipe_commit": self.commit, "target_triplet": self.config,
                         "host_triplet": self.config, "tool": {
                             "exe_sha256": self.plan["tool"]["sha256"],
                             "scripts_sha256": self.plan["scripts"]["sha256"]}}
        self.input_digest = _identity(self.identity)
        self.regular = self.cache("regular", [("common", self.shared, b"common"), ("skia", "1" * 64, b"normal")])
        self.tsan = self.cache("tsan", [("common", self.shared, b"common"), ("skia", "2" * 64, b"tsan")])
        self.manifest, attachments = assemble(
            self.repo, self.commit, "c" * 64, self.config, 1, {"regular": self.regular, "tsan": self.tsan},
            offline_inputs={"regular": self.plan, "tsan": self.plan},
        )
        self.payloads = {name: path.read_bytes() for name, path in attachments.items()}
        self.payloads["release-manifest.json"] = encode(self.manifest)
        self.requests = []

    def cache(self, variant, members):
        path = self.root / variant
        result = []
        details = []
        features = ["tsan"] if variant == "tsan" else []
        for name, abi, content in members:
            relative = f"{abi[:2]}/{abi}.zip"
            local = path / relative
            local.parent.mkdir(parents=True, exist_ok=True)
            control = {"Package": name, "Version": "1", "Architecture": self.config, "Abi": abi}
            with zipfile.ZipFile(local, "w") as archive:
                for member, data in (("CONTROL", "\n".join(f"{k}: {v}" for k, v in control.items()) + "\n"),
                                     ("BUILD_INFO", "fixture"),
                                     (f"share/{name}/copyright", "fixture license"),
                                     (f"share/{name}/data", content)):
                    archive.writestr(zipfile.ZipInfo(member), data)
            content = local.read_bytes()
            info = {"name": name, "triplet": self.config, "version": "1", "abi": abi,
                    "path": relative, "sha256": sha256(content).hexdigest(), "size": len(content)}
            result.append(info)
            details.append({**info, "license_file": f"share/{name}/copyright", "license_sha256": sha256(b"fixture license").hexdigest(),
                            "control": [control]})
        head = {"schema_version": 1, "input_digest": self.input_digest, "variant": variant, "features": features}
        sbom = encode({**head, "packages": details})
        put(path / "dependency-sbom.json", sbom)
        put(path / "cache-manifest.json", encode({**head, "packages": result,
                                                "sbom_sha256": sha256(sbom).hexdigest()}))
        return path, {"input_digest": self.input_digest, "features": features, "variant": variant,
                      "identity": self.identity}

    def approval(self, variant):
        return {"repository": self.repo, "tag": self.manifest["tag"], "profile": self.config,
                "variant": variant, "manifest_sha256": sha256(self.payloads["release-manifest.json"]).hexdigest(),
                "cache_manifest_sha256": self.manifest["variants"][variant]["cache_manifest"]["sha256"]}

    def fetch(self, url):
        name = url.rsplit("/", 1)[-1]
        self.requests.append(name)
        return io.BytesIO(self.payloads[name])

    def test_two_variants_share_transfer(self):
        a = sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch)
        b = sync(self.base, self.approval("tsan"), self.downloads, fetch=self.fetch)
        self.assertEqual(self.requests.count(self.shared + ".zip"), 1)
        self.assertFalse((a / "22" / ("2"*64 + ".zip")).exists())
        self.assertTrue((b / "22" / ("2"*64 + ".zip")).is_file())
        self.assertEqual(binary_sources(a), f"clear;files,{a},read")

    def test_conflicting_abi_rejected(self):
        conflict = self.cache("bad", [("common", self.shared, b"changed")])
        with self.assertRaisesRegex(ValueError, "ABI"):
            assemble(self.repo, self.commit, "c"*64, self.config, 1,
                     {"regular": self.regular, "bad": conflict})

    def test_failed_transfer_preserves_previous_cache(self):
        old = sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch)
        before = {p: p.read_bytes() for p in old.rglob("*") if p.is_file()}
        pointer = self.downloads / "active" / f"{self.config}.regular"
        approved = pointer.read_bytes()
        for payload in (None, b"corrupted", KeyboardInterrupt()):
            def fail(url):
                if url.endswith("2"*64 + ".zip"):
                    if payload is None:
                        raise FileNotFoundError("missing")
                    if isinstance(payload, BaseException):
                        raise payload
                    return io.BytesIO(payload)
                return self.fetch(url)

            with self.assertRaises((OSError, ValueError, KeyboardInterrupt)):
                sync(self.base, self.approval("tsan"), self.downloads, fetch=fail)
            self.assertEqual({p: p.read_bytes() for p in old.rglob("*") if p.is_file()}, before)
            self.assertEqual(pointer.read_bytes(), approved)
            self.assertFalse((self.downloads / "active" / f"{self.config}.tsan").exists())
        expected = self.approval("tsan")
        self.payloads["release-manifest.json"] += b"tampered"
        with self.assertRaises(ValueError):
            sync(self.base, expected, self.root / "another", fetch=self.fetch)

    def test_offline_requires_all_local_dependencies_without_fetch(self):
        sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch)
        self.requests.clear()
        for key in ("tool", "assets", "registry"):
            local = {k: v for k, v in self.assets_required.items() if k != key}
            with self.assertRaisesRegex(ValueError, key):
                sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch,
                     offline=True, local_inputs=local)
        sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch,
             offline=True, local_inputs=self.assets_required)
        self.assertEqual(self.requests, [])

    def test_failed_update_keeps_pointer_for_same_variant(self):
        previous = sync(self.base, self.approval("regular"), self.downloads, fetch=self.fetch)
        pointer = self.downloads / "active" / f"{self.config}.regular"
        candidate = self.cache("regular", [("common", self.shared, b"common"),
                                            ("skia", "3" * 64, b"new revision")])
        self.manifest, sources = assemble(self.repo, self.commit, "c" * 64, self.config, 2,
                                          {"regular": candidate})
        self.payloads = {name: path.read_bytes() for name, path in sources.items()}
        self.payloads["release-manifest.json"] = encode(self.manifest)
        del self.payloads["3" * 64 + ".zip"]

        def missing_file(url):
            try:
                return self.fetch(url)
            except KeyError:
                raise FileNotFoundError("missing attachment") from None

        with self.assertRaises(FileNotFoundError):
            sync(self.base, self.approval("regular"), self.downloads, fetch=missing_file)
        self.assertEqual(pointer.read_text(encoding="utf-8").strip(), previous.name)
        self.assertTrue((previous / "11" / ("1" * 64 + ".zip")).is_file())
