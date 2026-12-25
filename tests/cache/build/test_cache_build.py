import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import jsonschema

from scripts import cache_build
from scripts.cache_recipe import _identity, _overlays, tree_digest


def write_json(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")


class CacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = os.environ.get("SKIAFACTORY_VCPKG_ROOT") or os.environ.get("VCPKG_ROOT")
        if not root:
            raise RuntimeError("Set SKIAFACTORY_VCPKG_ROOT or VCPKG_ROOT to the locked installation")
        cls.tool = Path(root).resolve()
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.recipe = cls.root / "recipe"
        cls.workspace = cls.root / "build"
        (cls.recipe / "triplets").mkdir(parents=True)
        (cls.recipe / "triplets/fixture.cmake").write_text(
            "set(VCPKG_TARGET_ARCHITECTURE x64)\nset(VCPKG_CRT_LINKAGE dynamic)\n"
            "set(VCPKG_LIBRARY_LINKAGE static)\nset(VCPKG_CMAKE_SYSTEM_NAME Linux)\n",
            encoding="utf-8",
        )
        write_json(cls.recipe / "vcpkg.json",
                   {"name": "cache-fixture", "version": "1", "dependencies": ["outer"]})
        write_json(cls.recipe / "vcpkg-configuration.json",
                   {"default-registry": None, "overlay-ports": ["ports"],
                    "overlay-triplets": ["triplets"]})
        for name, spec in (("inner", {}), ("outer", {"dependencies": ["inner"]})):
            port = cls.recipe / "ports" / name
            port.mkdir(parents=True)
            write_json(port / "vcpkg.json", {"name": name, "version": "1", "license": "MIT", **spec})
            (port / "portfile.cmake").write_text(
                'file(WRITE "${CURRENT_PACKAGES_DIR}/include/' + name + '.h" "// Cache fixture\\n")\n'
                'file(WRITE "${CURRENT_PACKAGES_DIR}/share/' + name + '/copyright" "MIT fixture license\\n")\n',
                encoding="utf-8",
            )
        toolchain = json.loads(Path("manifests/toolchains.json").read_text(encoding="utf-8"))
        manifest = json.loads((cls.recipe / "vcpkg.json").read_text(encoding="utf-8"))
        configuration = json.loads((cls.recipe / "vcpkg-configuration.json").read_text(encoding="utf-8"))
        overlay_sha256, _ = _overlays(cls.recipe, configuration, ("fixture",))
        cls.identity = {"variant": "regular", "features": [],
                        "identity": {"target_triplet": "fixture", "host_triplet": "fixture",
                                     "manifest": manifest, "vcpkg_configuration": configuration,
                                     "overlay_sha256": overlay_sha256, "host": "linux-x64",
                                     "tool": {
                                         "exe_sha256": toolchain["tools"]["vcpkg"]["binaries"]["linux-x64"]["sha256"],
                                         "scripts_sha256": tree_digest(cls.tool / "scripts"),
                                     }}}
        cls.identity["input_digest"] = _identity(cls.identity["identity"])
        # The hosted image installs CMake and Ninja outside the default POSIX path.
        bins = [str(Path(shutil.which(name)).parent) for name in ("cmake", "ninja")]
        cls.environment = {"PATH": os.pathsep.join([*bins, os.defpath]), "VCPKG_FORCE_SYSTEM_BINARIES": "1"}
        cls.installed = cache_build.build(cls.recipe, cls.tool, cls.workspace, cls.identity,
                                          environment=cls.environment)

    def tearDown(self):
        sealed = self.root / "sealed"
        if sealed.exists():
            sealed.chmod(0o755)
            for path in sealed.rglob("*"):
                if path.is_dir():
                    path.chmod(0o755)
            shutil.rmtree(sealed)

    def test_real_cache_and_empty_restore(self):
        destination = cache_build.seal(self.installed, self.workspace / "cache",
                                       self.root / "sealed", self.identity)
        manifest = json.loads((destination / "cache-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual({item["name"] for item in manifest["packages"]}, {"inner", "outer"})
        self.assertEqual({item["path"] for item in manifest["packages"]},
                         {p.relative_to(destination).as_posix() for p in destination.glob("*/*.zip")})
        for item in manifest["packages"]:
            original = self.workspace / "cache" / item["path"]
            sealed = destination / item["path"]
            self.assertEqual(original.read_bytes(), sealed.read_bytes())
            self.assertEqual(sealed.stat().st_mode & 0o222, 0)
        sbom = json.loads((destination / "dependency-sbom.json").read_text(encoding="utf-8"))
        outer = next(pkg for pkg in sbom["packages"] if pkg["name"] == "outer")
        self.assertEqual(outer["control"][0]["Depends"], "inner")
        for name, doc in (("cache-manifest", manifest), ("dependency-sbom", sbom)):
            schema = json.loads(Path(f"schemas/cache/{name}.json").read_text(encoding="utf-8"))
            jsonschema.validate(doc, schema)
        self.assertEqual(manifest["sbom_sha256"],
                         hashlib.sha256((destination / "dependency-sbom.json").read_bytes()).hexdigest())
        restored = cache_build.build(self.recipe, self.tool, self.root / "restore", self.identity,
                                     restore_cache=destination, environment=self.environment)
        self.assertEqual({p.name for p in (restored / "fixture/include").iterdir()}, {"inner.h", "outer.h"})
        self.assertEqual((restored / "fixture/include/inner.h").read_bytes(),
                         (self.installed / "fixture/include/inner.h").read_bytes())
        for package in cache_build._inventory(restored):
            cache_build._audit_zip(package, restored, destination / f"{package.abi[:2]}/{package.abi}.zip")
        log = (self.root / "restore/install.log").read_text(encoding="utf-8")
        self.assertIn("Restored 2 package(s)", log)
        self.assertNotIn("Building inner", log)
        self.assertNotIn("Building outer", log)
        reused = self.root / "reused"
        cache_build.build(self.recipe, self.tool, reused, self.identity, reusable_cache=destination,
                          environment=self.environment)
        self.assertIn("Restored 2 package(s)", (reused / "install.log").read_text(encoding="utf-8"))
        for item in manifest["packages"]:
            self.assertEqual((reused / "cache" / item["path"]).read_bytes(),
                             (destination / item["path"]).read_bytes())

    def corrupt(self, scenario):
        cache = self.root / scenario
        shutil.copytree(self.workspace / "cache", cache)
        sample = next(cache.glob("*/*.zip"))
        if scenario == "missing":
            sample.unlink()
        else:
            replacement = sample.with_suffix(".tmp")
            with zipfile.ZipFile(sample) as original, zipfile.ZipFile(replacement, "w") as changed:
                for item in original.infolist():
                    data = original.read(item)
                    if item.filename == "CONTROL" and scenario == "control":
                        data = data.replace(b"Version: 1", b"Version: 2")
                    if item.filename.endswith(".h"):
                        if scenario == "type":
                            item.create_system = 3
                            item.external_attr = 0o120777 << 16
                        if scenario == "digest":
                            data += b"changed"
                    changed.writestr(item, data)
            replacement.rename(sample)
        return cache

    def test_rejects_incomplete_and_modified_archives(self):
        cases = {"missing": "missing", "control": "CONTROL", "type": "file type", "digest": "content"}
        for scenario, diagnostic in cases.items():
            with self.subTest(scenario=scenario):
                cache = self.corrupt(scenario)
                destination = self.root / "sealed"
                with self.assertRaisesRegex(ValueError, diagnostic):
                    cache_build.seal(self.installed, cache, destination, self.identity)
                self.assertFalse(destination.exists())


    def test_recipe_drift_rejected_and_environment_filtered(self):
        config = self.recipe / "vcpkg-configuration.json"
        original = config.read_bytes()
        try:
            write_json(config, {"default-registry": None})
            with self.assertRaisesRegex(ValueError, "vcpkg-configuration"):
                cache_build.build(self.recipe, self.tool, self.root / "drift", self.identity)
        finally:
            config.write_bytes(original)
        self.assertFalse((self.root / "drift").exists())
        with patch.object(cache_build.subprocess, "run", wraps=cache_build.subprocess.run) as run:
            cache_build.build(
                self.recipe, self.tool, self.root / "filtered", self.identity,
                environment={**self.environment, "GITHUB_TOKEN": "not-a-real-token",
                             "AWS_SECRET_ACCESS_KEY": "not-a-real-key",
                             "VCPKG_BINARY_SOURCES": "invalid"},
            )
            env = run.call_args.kwargs["env"]
            self.assertNotIn("GITHUB_TOKEN", env)
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
            self.assertNotIn("VCPKG_BINARY_SOURCES", env)


    def test_license_metadata_for_gn_helpers(self):
        from pathlib import PurePosixPath
        host = "fixture"
        for name in ("vcpkg-gn", "vcpkg-tool-gn", "other"):
            location = Path("share") / name / "vcpkg.spdx.json"
            path = self.root / "metadata" / host / location
            path.parent.mkdir(parents=True, exist_ok=True)
            archive = self.root / (name + ".zip")
            fields = {"Package":name,"Version":"1","Architecture":host}
            package = cache_build._Package(name,host,"1","a"*64,[fields],{PurePosixPath(location)})
            for declared in (name,"foreign"):
                write_json(path, {"spdxVersion":"SPDX-2.3","name":declared+":"+host+"@1"})
                with zipfile.ZipFile(archive,"w") as z:
                    z.write(path,location.as_posix())
                    z.writestr("BUILD_INFO","")
                    z.writestr("CONTROL","".join(k+": "+v+"\n" for k,v in fields.items()))
                if name=="other" or declared != name:
                    with self.assertRaises(ValueError):
                        cache_build._audit_zip(package,self.root/"metadata",archive)
                else:
                    self.assertEqual(cache_build._audit_zip(package,self.root/"metadata",archive),location)

    def test_rejects_identity_mismatch_and_unapproved_seal_destination(self):
        cache = self.workspace / "cache"
        output = self.root / "sealed"
        wrong = {**self.identity, "input_digest": "0" * 64}
        build_dir = self.root / "wrong-identity"
        with self.assertRaisesRegex(ValueError, "input digest"):
            cache_build.build(self.recipe, self.tool, build_dir, wrong, environment=self.environment)
        with self.assertRaisesRegex(ValueError, "input digest"):
            cache_build.seal(self.installed, cache, output, wrong)
        self.assertFalse(build_dir.exists())
        self.assertFalse(output.exists())
        spec = {**self.identity["identity"], "target_triplet": "wrong", "host_triplet": "wrong-host"}
        wrong = {**self.identity, "identity": spec, "input_digest": _identity(spec)}
        with self.assertRaisesRegex(ValueError, "triplet"):
            cache_build.seal(self.installed, cache, output, wrong)
        self.assertFalse(output.exists())
        with patch.object(cache_build, "_REPOSITORY", self.root):
            with self.assertRaisesRegex(ValueError, "repository"):
                cache_build.seal(self.installed, cache, output, self.identity)
        self.assertFalse(output.exists())
