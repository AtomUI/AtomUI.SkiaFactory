import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import tarfile
import unittest

from scripts.cache_recipe import freeze, tree_digest


class RecipeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        root = os.environ.get("SKIAFACTORY_VCPKG_ROOT") or os.environ.get("VCPKG_ROOT")
        if not root:
            self.fail("Set SKIAFACTORY_VCPKG_ROOT or VCPKG_ROOT to the locked vcpkg installation")
        self.tool = Path(root)
        for directory in ("triplets", "ports/tiny"):
            (self.root / directory).mkdir(parents=True)
        (self.root / "triplets/fixture.cmake").write_text("set(VCPKG_TARGET_ARCHITECTURE x64)\n")
        (self.root / "ports/tiny/portfile.cmake").write_text("set(VCPKG_POLICY_EMPTY_PACKAGE enabled)\n")
        (self.root / "ports/tiny/vcpkg.json").write_text('{"name":"tiny","version":"1"}', encoding="utf-8")
        self.manifest = {"name": "test-consumer", "version": "1", "dependencies": ["tiny"],
                         "features": {"tsan": {"description": "instrumented variant"}}}
        self.registry = {"kind": "git", "repository": "https://example.invalid/registry",
                         "reference": "b" * 40, "baseline": "c" * 40}
        self.config = {"default-registry": self.registry, "overlay-ports": ["ports"],
                       "overlay-triplets": ["triplets"]}
        self.compiler = self.root / "compiler"
        self.compiler.write_bytes(b"fixture compiler identity")
        self.environment = {"sdk": "fixture-sdk-1", "crt": "dynamic", "stdlib": "libc++",
                            "toolset": "fixture-toolset-1", "system_dependencies": {"oslib": "1"}}
        self.lock = {
            "schema_version": 1, "recipe_commit": "a" * 40,
            "target_triplet": "fixture", "host_triplet": "fixture",
            "compiler_sha256": hashlib.sha256(self.compiler.read_bytes()).hexdigest(),
            "tool_scripts_sha256": tree_digest(self.tool / "scripts"),
            "environment": self.environment,
            "system_dependencies": {"oslib": "system", "tiny": "vcpkg"},
            "variants": {"regular": [], "tsan": ["tsan"]},
        }
        self.save()

    def save(self):
        for name, doc in (("recipe.json", self.lock), ("vcpkg.json", self.manifest),
                          ("vcpkg-configuration.json", self.config)):
            (self.root / name).write_text(json.dumps(doc), encoding="utf-8")

    def freeze(self, variant="regular", environment=None, toolchains_path=None, archive=None):
        options = {"toolchains_path": toolchains_path} if toolchains_path else {}
        return freeze(self.root, self.tool, variant, environment or self.environment,
                      compiler=self.compiler, host="linux-x64", skia_archive=archive, **options)

    def test_requires_registry_and_rejects_conflicting_source(self):
        self.assertTrue(self.freeze()["input_digest"])
        self.config.pop("default-registry")
        self.save()
        with self.assertRaisesRegex(ValueError, "default-registry"):
            self.freeze()
        self.config["default-registry"] = self.registry
        self.lock["system_dependencies"]["tiny"] = "system"
        self.save()
        with self.assertRaisesRegex(ValueError, "tiny"):
            self.freeze()

    def test_variant_and_acquisition_are_separate_from_input_identity(self):
        ordinary = self.freeze()
        tsan = self.freeze("tsan")
        self.assertEqual(ordinary["input_digest"], tsan["input_digest"])
        self.assertNotEqual(ordinary["features"], tsan["features"])
        self.assertNotEqual(ordinary["variant"], tsan["variant"])
        (self.root / "approved-index.json").write_text('{"url":"changed"}')
        tools = json.loads(Path("manifests/toolchains.json").read_text(encoding="utf-8"))
        tools["tools"]["vcpkg"]["binaries"]["linux-x64"]["url"] = "https://example.invalid/new"
        toolchains = self.root / "toolchains.json"
        toolchains.write_text(json.dumps(tools))
        self.assertEqual(ordinary, self.freeze(toolchains_path=toolchains))
        self.compiler.write_bytes(b"different compiler")
        with self.assertRaisesRegex(ValueError, "compiler"):
            self.freeze()

    def test_mismatch_diagnostics_and_scripts_tree(self):
        for field in ("sdk", "toolset", "crt", "stdlib"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                self.freeze(environment={**self.environment, field: "different"})
        self.lock["tool_scripts_sha256"] = "a" * 64
        self.save()
        with self.assertRaisesRegex(ValueError, "scripts"):
            self.freeze()


    def test_skia_archive_dawn_and_patch_identity(self):
        commit = "d" * 40
        dawn = "e" * 40
        archive_path = self.root / "skia.tar.gz"
        files = {
            "include/core/SkMilestone.h": b"#define SK_MILESTONE 160\n",
            "DEPS": f"  'third_party/externals/dawn': 'https://dawn.googlesource.com/dawn.git@{dawn}',\n".encode(),
        }
        with tarfile.open(archive_path, "w:gz") as archive:
            for name, data in files.items():
                member = tarfile.TarInfo(f"skia-{commit}/{name}")
                member.size = len(data)
                archive.addfile(member, io.BytesIO(data))
        patch = self.root / "fixture.patch"
        patch.write_bytes(b"fixture patch")
        self.lock["skia_source"] = {
            "commit": commit, "dawn_commit": dawn, "milestone": 160,
            "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
            "patches": [{"path": patch.name, "sha256": hashlib.sha256(patch.read_bytes()).hexdigest()}],
        }
        self.manifest["dependencies"].append("skia")
        self.save()
        self.assertEqual(self.freeze(archive=archive_path)["identity"]["skia_source"]["dawn_commit"], dawn)
        self.lock["skia_source"]["dawn_commit"] = "f" * 40
        self.save()
        with self.assertRaisesRegex(ValueError, "Dawn"):
            self.freeze(archive=archive_path)
        self.lock["skia_source"]["dawn_commit"] = dawn
        self.save()
        patch.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "modified Skia patch"):
            self.freeze(archive=archive_path)


    def test_triplet_cannot_disable_compiler_tracking(self):
        path = self.root / "triplets/fixture.cmake"
        path.write_text('set(VCPKG_DISABLE_COMPILER_TRACKING "ON")\n', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "VCPKG_DISABLE_COMPILER_TRACKING"):
            self.freeze()

    def test_requires_real_environment_values(self):
        for field, value in (("sdk", " "), ("system_dependencies", {"oslib": ""}),
                             ("system_dependencies", {"oslib": []})):
            with self.subTest(field=field, value=value):
                original = self.environment[field]
                self.environment[field] = value
                self.save()
                with self.assertRaisesRegex(ValueError, field):
                    self.freeze()
                self.environment[field] = original
        self.lock["system_dependencies"] = {"oslib": ""}
        self.save()
        with self.assertRaisesRegex(ValueError, "system dependency"):
            self.freeze()
