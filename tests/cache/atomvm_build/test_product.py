"""Hosted vcpkg integration for PAT-02. No production code or private inputs in the fixture."""
from dataclasses import replace
import io
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import unittest

from scripts import atomvm_build as product, cache_build, cache_recipe
from scripts.actions.common import digest, read, write
from scripts.atomvm_patches import PORTS, REGISTRY, TRIPLETS


class ProductTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.project = self.root / "original manifests"
        self.tools = Path(os.environ["SKIAFACTORY_VCPKG_ROOT"])
        self.cc = Path(shutil.which("c++"))
        self.env = dict(os.environ, CXX=str(self.cc), ATOMVM_UNRELATED="unused", ATOMVM_CLANG_CL_ROOT="/unrelated")
        trip = self.project / TRIPLETS
        trip.mkdir(parents=True)
        self.triplet = trip / "x64-atomvm-fixture.cmake"
        self.triplet.write_text("""set(VCPKG_TARGET_ARCHITECTURE x64)
set(VCPKG_CRT_LINKAGE dynamic)
set(VCPKG_LIBRARY_LINKAGE static)
set(VCPKG_CMAKE_SYSTEM_NAME Linux)
if(NOT EXISTS "$ENV{VCPKG_ROOT}/scripts/toolchains/linux.cmake")
    message(FATAL_ERROR "the verified vcpkg platform toolchain is missing")
endif()
if(NOT EXISTS "$ENV{ATOMVM_DEPENDENCY_IDENTITY}" OR NOT EXISTS "$ENV{ATOMVM_HOST_SYSTEM_REPORT}" OR DEFINED ENV{ATOMVM_UNRELATED} OR DEFINED ENV{ATOMVM_CLANG_CL_ROOT})
    message(FATAL_ERROR "incorrect environment")
endif()
set(VCPKG_HASH_ADDITIONAL_FILES "$ENV{ATOMVM_DEPENDENCY_IDENTITY}")
""")
        self.chainload = self.project / "cmake/toolchains/native.cmake"
        self.chainload.parent.mkdir()
        self.chainload.write_text("# native\n")
        self.chainload.with_name("linux-clang.cmake").write_text("# linux\n")
        self.port = self.project / PORTS / "skia"
        (self.port / "patches").mkdir(parents=True)
        reg = read("manifests/atomvm/patches.lock.json")["registry"]
        self.registry = dict(kind="git", repository=REGISTRY, baseline=reg["baseline"], reference=reg["baseline"])
        self.config = {"default-registry":self.registry, "overlay-ports":[PORTS]}
        write(self.project/"vcpkg-configuration.json",self.config)
        write(self.project/"vcpkg.json",dict(name="consumer",version="1",dependencies=["skia"],
              features={"skia-tsan":{"description":"TSan", "dependencies":[{"name":"skia","features":["tsan"]}]}}))
        write(self.port/"vcpkg.json",dict(name="skia",version="148",license="MIT",features={"tsan":{"description":"TSan"}}))
        self.commit = "d"*40
        self.dawn = "e"*40
        self.source = self.root/"skia.tar.gz"
        with tarfile.open(self.source,"w:gz") as tar:
            for name,body in [
                ("include/core/SkMilestone.h", "#define SK_MILESTONE 148\n"),
                ("DEPS",f"  'third_party/externals/dawn': 'https://dawn.googlesource.com/dawn.git@{self.dawn}',\n"),
                ("value.h","#define VALUE 1\n"),
            ]:
                item=tarfile.TarInfo("skia-"+self.commit+"/"+name)
                item.size=len(body)
                tar.addfile(item,io.BytesIO(body.encode()))
        for n in [1,2]:
            (self.port / f"patches/{n}.patch").write_text(
                "--- a/value.h\n+++ b/value.h\n@@ -1 +1 @@\n"+f"-#define VALUE {n}\n+#define VALUE {n+1}\n")
        self.trigger=self.root/"interrupt"
        self.port.joinpath("portfile.cmake").write_text(
            'set(patches patches/1.patch patches/2.patch)\n'
            f'if(EXISTS "{self.trigger}")\n  set(patches patches/1.patch patches/1.patch)\nendif()\n'
            'vcpkg_extract_source_archive(SOURCE_PATH ARCHIVE "${DOWNLOADS}/google-skia-'+self.commit+
            '.tar.gz" PATCHES ${patches})\n'
            'file(INSTALL "${SOURCE_PATH}/value.h" DESTINATION "${CURRENT_PACKAGES_DIR}/include")\n'
            'file(WRITE "${CURRENT_PACKAGES_DIR}/share/skia/copyright" "MIT\\n")\n')
        paths = product.file_map(self.project)
        root_files = {n:paths[n] for n in ("vcpkg.json","vcpkg-configuration.json")}
        self.original = root_files
        report={"os":"ubuntu","glibc":{"version":"2.39"},"packages":{}}
        report["identity_sha256"]=cache_recipe._identity(dict(os="ubuntu",glibc="2.39",packages={}))
        name=self.triplet.stem
        tool=read('manifests/toolchains.json')['tools']['vcpkg']
        doc=dict(profile_id="linux-x64-clang",project=dict(kind="root",files=root_files,
                 ports=product.file_map(self.project/PORTS)), registry=self.registry,triplet=name,host_triplet=name,
                 inputs={k:v for k,v in paths.items() if not k.startswith(PORTS+"/")},
                 tools={"CXX":{"path":str(self.cc),"sha256":digest(self.cc)}},
                 tool=dict(revision=tool['revision'],sha256=tool['binaries']['linux-x64']['sha256']),
                 environment={"CXX":str(self.cc)},host_system=product.host_identity(report))
        doc['input_digest']=product.consumer_digest(doc)
        self.binding=product.Product(self.root/"derived.json", self.root/"identity.json",self.root/"report.json",
                                     archive=self.source)
        self.observed=dict(sdk="fixture",toolset="fixture",crt="2.39",stdlib="fixture",system_dependencies={})
        patches=[dict(path=f"{PORTS}/skia/patches/{n}.patch",sha256=digest(self.port/f"patches/{n}.patch")) for n in (1,2)]
        write(self.binding.recipe,dict(schema_version=1,recipe_commit='a'*40,profile_id=doc['profile_id'],
              identity_sha256=write(self.binding.identity,doc),report_sha256=write(self.binding.host_report,report),
              lock_sha256="b"*64,host_triplet=name,target_triplet=name,variants={"regular":[],"tsan":["skia-tsan"]},
              environment=self.observed,system_dependencies={},compiler_sha256=digest(self.cc),
              tool_scripts_sha256=cache_recipe.tree_digest(self.tools/"scripts"),skia_source=dict(
                 commit=self.commit,dawn_commit=self.dawn,milestone=148,archive_sha256=digest(self.source),patches=patches)))

    def freeze(self, variant="regular", binding=True):
        return cache_recipe.freeze(self.project,self.tools,variant,self.observed,compiler=self.cc,host="linux-x64",
                                   skia_archive=self.source,product=self.binding if binding else None)

    def build(self, name, frozen, **opts):
        work=self.root/name
        try:
            return cache_build.build(self.project,self.tools,work,frozen,environment=self.env,
                                     product=opts.pop("product",self.binding),**opts)
        except ValueError:
            if (work/"install.log").is_file():
                print((work/"install.log").read_text()[-1900:])
            raise

    def test_01_02_root_unchanged_and_drift_rejected_before_spawn(self):
        with self.assertRaisesRegex(ValueError,"recipe.json"):
            self.freeze(binding=False)
        original=self.freeze()
        self.assertFalse((self.project/"recipe.json").exists())
        for path in (self.triplet,self.chainload,self.binding.host_report,self.binding.identity):
            data=path.read_bytes()
            path.write_bytes(data+b" ")
            with self.assertRaises(ValueError):
                self.build("forbidden",original)
            self.assertFalse((self.root/"forbidden").exists())
            path.write_bytes(data)
        self.env["CFLAGS"]="-ffast-math"
        with self.assertRaisesRegex(ValueError,"flag or tool drift"):
            self.build("forbidden",original)
        self.assertEqual(self.original,{k:digest(self.project/k) for k in self.original})
        self.config["default-registry"]["repository"]="https://invalid.example/unknown"
        write(self.project/"vcpkg-configuration.json",self.config)
        with self.assertRaisesRegex(ValueError,"registry"):
            self.freeze()

    def test_03_04_05_real_vcpkg_order_failure_retry_variants_and_restore(self):
        normal=self.freeze()
        tsan=self.freeze("tsan")
        self.assertEqual(normal["input_digest"],tsan["input_digest"])
        before=digest(self.source)
        installed=self.build("first",normal)
        header=installed/self.triplet.stem/"include/value.h"
        self.assertEqual(header.read_text(),"#define VALUE 3\n")
        record=self.root/"first/build-record.json"
        saved=read(record)
        self.assertEqual([p["order"] for p in saved["patches"]],[1,2])
        self.trigger.touch()
        with self.assertRaisesRegex(ValueError,"patch 2"):
            self.build("conflict",normal)
        self.assertTrue((self.root/"conflict/FAILED").exists())
        self.assertEqual(digest(self.source),before)
        self.assertEqual(header.read_text(),"#define VALUE 3\n")
        self.trigger.unlink()
        self.build("retry",normal)
        retry=read(self.root/"retry/build-record.json")
        self.assertEqual(saved["patches"],retry["patches"])
        self.build("sanitized",tsan)
        other=read(self.root/"sanitized/build-record.json")
        key="skia:"+self.triplet.stem
        self.assertNotEqual(saved["packages"][key]["abi"],other["packages"][key]["abi"])
        self.assertEqual(other["packages"][key]["features"],["tsan"])
        self.build("restored",normal,product=replace(self.binding,previous=record),restore_cache=self.root/"first/cache")
        self.assertEqual(read(self.root/"restored/build-record.json")["restored_from"],digest(record))
        self.assertEqual(self.original,{k:digest(self.project/k) for k in self.original})
        self.assertFalse((self.project/"recipe.json").exists())
        print("PAT-02: isolated root, 2 applied patches, interrupted second patch, clean retry,"
              " two distinct Skia ABIs and binary-only recovery")

    def test_02_platform_projection_and_unexpected_inputs(self):
        normal = self.freeze()
        missing = replace(self.binding, host_report=None)
        with self.assertRaisesRegex(ValueError, "host report"):
            missing.environment(self.project, normal, self.env, None)
        projected = self.binding.environment(self.project,normal,self.env,None)
        self.assertEqual({k for k in projected if k.startswith("ATOMVM_")},
                         {"ATOMVM_DEPENDENCY_IDENTITY","ATOMVM_HOST_SYSTEM_REPORT"})
        doc = read(self.binding.identity)
        lock = read(self.binding.recipe)
        for platform in ("windows-x64-msvc", "macos-x64-clang"):
            doc["profile_id"] = lock["profile_id"] = platform
            doc["host_system"] = None
            for name in ("windows-msvc.cmake","windows-msvc-pins.cmake"):
                file=self.chainload.with_name(name)
                file.write_text("# pinned")
                doc["inputs"][file.relative_to(self.project).as_posix()] = digest(file)
            doc["input_digest"] = product.consumer_digest(doc)
            lock["identity_sha256"] = write(self.binding.identity,doc)
            write(self.binding.recipe,lock)
            self.binding=replace(self.binding,clang_cl_root=self.cc.resolve().parent.parent)
            frozen=self.freeze()
            values=self.binding.environment(self.project,frozen,self.env,None)
            self.assertNotIn("ATOMVM_HOST_SYSTEM_REPORT",values)
            self.assertNotIn("ATOMVM_UNRELATED",values)
            if platform.startswith("windows"):
                self.assertEqual(values["ATOMVM_CLANG_CL_ROOT"],str(self.cc.resolve().parent.parent))
                with self.assertRaisesRegex(ValueError,"clang-cl"):
                    replace(self.binding,clang_cl_root=self.root).environment(self.project,frozen,self.env,None)
            else:
                self.assertNotIn("ATOMVM_CLANG_CL_ROOT",values)

    def test_04_reject_reversal_skip_duplicate_and_patched_source(self):
        frozen=self.freeze()
        patches=read(self.binding.recipe)["skia_source"]["patches"]
        triplet=self.triplet.stem
        folder=self.root/"buildtrees/skia"
        folder.mkdir(parents=True)
        log="-- Extracting source fresh.tar.gz\n-- Applying patch patches/1.patch\n-- Applying patch patches/2.patch\n"
        for n in (0,1):
            file=folder/f"patch-{triplet}-{n}-err.log"
            file.write_text("Applied patch value.h cleanly.\n")
        for bad in (log+log,log.splitlines()[1],log.replace("1.patch","2.patch")):
            with self.assertRaises(ValueError):
                product.collect_patches(self.root,triplet,patches,bad,0)
        file.write_text("Reversed patch value.h\nApplied patch value.h cleanly.\n")
        with self.assertRaisesRegex(ValueError,"patch 2"):
            product.collect_patches(self.root,triplet,patches,log,0)
        self.source.write_bytes(self.source.read_bytes()+b"changed")
        with self.assertRaisesRegex(ValueError,"changed Skia archive"):
            self.build("preapplied",frozen)
