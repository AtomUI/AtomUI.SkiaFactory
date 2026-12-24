"""Exercise a single offline vcpkg configuration through a local channel."""

from dataclasses import dataclass
from pathlib import Path
import io
import json
import os
import shutil
import subprocess

from scripts import cache_build, release
from scripts.cache_catalog import assemble, release_tag
from scripts.cache_recipe import _identity, _overlays, tree_digest
from tools.cache_sync import binary_sources, sync
from tools.download import digest

REPOSITORY = "fixture/cache"
BASE = "https://example.invalid/fixture/cache/releases/download"
PROFILE = "linux-x64"


def write_json(path, document):
    path.write_text(json.dumps(document, sort_keys=True) + "\n", encoding="utf-8")


@dataclass(frozen=True)
class Edition:
    release: release.Release
    recipe: Path
    identity: dict
    approval: dict


class CacheExercise:
    def __init__(self, root, tools):
        self.root = root
        self.tools = tools
        self.service = release.LocalReleaseService()
        self.downloads = root / "download"
        self.environment = {key: os.environ[key] for key in ("CC", "CXX", "PATH")
                            if key in os.environ}
        if self.environment.keys() != {"CC", "CXX", "PATH"}:
            raise ValueError("Set CC, CXX and PATH to the verified toolchain")
        self.environment["VCPKG_FORCE_SYSTEM_BINARIES"] = "1"
        self.compiler = Path(self.executable(self.environment["CXX"]))
        tools = json.loads(Path("manifests/toolchains.json").read_text(encoding="utf-8"))["tools"]
        for name, key in ((self.environment["CC"], "llvm"), (str(self.compiler), "llvm"),
                          ("cmake", "cmake"), ("ninja", "ninja")):
            output = subprocess.check_output([self.executable(name), "--version"], text=True,
                                             env=self.environment, timeout=10)
            expected = tools[key]["exact"]
            if expected not in output.splitlines()[0].split():
                raise ValueError(f"{name} must use the locked version {expected}")

    def executable(self, name):
        path = shutil.which(name, path=self.environment["PATH"])
        if not path:
            raise ValueError(f"missing tool {name}")
        return path

    def publish(self, revision):
        work = self.root / f"edition-{revision}"
        recipe = work / "recipe"
        port = recipe / "ports/tiny"
        port.mkdir(parents=True)
        triplets = recipe / "triplets"
        triplets.mkdir()
        (triplets / "fixture.cmake").write_text(
            "set(VCPKG_TARGET_ARCHITECTURE x64)\nset(VCPKG_CMAKE_SYSTEM_NAME Linux)\n"
            "set(VCPKG_CRT_LINKAGE dynamic)\nset(VCPKG_LIBRARY_LINKAGE static)\n",
            encoding="utf-8",
        )
        manifest = {"name": "cache-release-fixture", "version": "1", "dependencies": ["tiny"]}
        config = {"default-registry": None, "overlay-ports": ["ports"], "overlay-triplets": ["triplets"]}
        write_json(recipe / "vcpkg.json", manifest)
        write_json(recipe / "vcpkg-configuration.json", config)
        write_json(port / "vcpkg.json", {"name": "tiny", "version": str(revision), "license": "MIT"})
        (port / "portfile.cmake").write_text(
            f'file(WRITE "${{CURRENT_PACKAGES_DIR}}/include/tiny.h" "// baseline {revision}\\n#define TINY_VALUE {revision}\\n")\n'
            'file(WRITE "${CURRENT_PACKAGES_DIR}/share/tiny/copyright" "fixture license\\n")\n',
            encoding="utf-8",
        )
        # Synthetic commit IDs distinguish immutable fixture recipes without Git writes.
        commit = _identity({"fixture_revision": revision})
        write_json(recipe / "recipe.json", {"recipe_commit": commit})
        overlay, _ = _overlays(recipe, config, ("fixture",))
        locked = json.loads(Path("manifests/toolchains.json").read_text(encoding="utf-8"))
        spec = {
            "recipe_commit": commit, "target_triplet": "fixture", "host_triplet": "fixture",
            "manifest": manifest, "vcpkg_configuration": config, "overlay_sha256": overlay,
            "host": PROFILE, "compiler_sha256": digest(self.compiler),
            "tool": {"exe_sha256": locked["tools"]["vcpkg"]["binaries"][PROFILE]["sha256"],
                     "scripts_sha256": tree_digest(self.tools / "scripts")},
        }
        identity = {"variant": "regular", "features": [], "identity": spec, "input_digest": _identity(spec)}
        write_json(work / "recipe-lock.json", identity)
        build = work / "build"
        installed = cache_build.build(recipe, self.tools, build, identity, environment=self.environment)
        compiler_line = next(line for line in (build / "install.log").read_text(encoding="utf-8").splitlines()
                             if line.startswith("Compiler found: "))
        if not Path(compiler_line.removeprefix("Compiler found: ")).samefile(self.compiler):
            raise AssertionError("vcpkg did not use the declared C++ compiler")
        cache = cache_build.seal(installed, build / "cache", work / "sealed", identity)
        builder = "a" * 64
        catalogue, attachments = assemble(REPOSITORY, commit, builder, PROFILE, 1,
                                           {"regular": (cache, identity)})
        staging = work / "release"
        staging.mkdir()
        for name, path in attachments.items():
            shutil.copyfile(path, staging / name)
        release_manifest = staging / "release-manifest.json"
        write_json(release_manifest, catalogue)
        candidate = release.Candidate(REPOSITORY, catalogue["tag"], builder,
                                      tuple(release.Asset.from_file(p) for p in sorted(staging.iterdir())))
        permit = self.service.authorize(candidate)
        self.service.create_draft(candidate, permit)
        published = release.publish(self.service, candidate, permit)
        approval = {
            "repository": REPOSITORY, "tag": published.tag, "profile": PROFILE, "variant": "regular",
            "manifest_sha256": digest(release_manifest),
            "cache_manifest_sha256": catalogue["variants"]["regular"]["cache_manifest"]["sha256"],
        }
        write_json(work / "approval.json", approval)
        return Edition(published, recipe, identity, approval)

    def fetch(self, url):
        prefix = BASE + "/"
        if not url.startswith(prefix):
            raise ValueError("unexpected simulated channel")
        tag, name = url[len(prefix):].split("/")
        actual = self.service.lookup(REPOSITORY, tag)
        if actual is None or actual.status != "published":
            raise ValueError("cache release is unavailable")
        return io.BytesIO(self.service.read_asset(REPOSITORY, tag, name))

    def restore(self, edition, label, *, approved=True):
        approval = edition.approval if approved else {}
        if approved:
            revision = int(edition.release.tag.rsplit("-r", 1)[1])
            expected_tag = release_tag(edition.identity["identity"]["recipe_commit"], PROFILE, revision)
            if expected_tag != edition.release.tag or approval["tag"] != edition.release.tag:
                raise ValueError("recipe and approval identify different releases")
        cached = sync(BASE, approval, self.downloads, fetch=self.fetch)
        self.last_binary_source = binary_sources(cached)
        installed_manifest = json.loads((cached / "cache-manifest.json").read_text(encoding="utf-8"))
        for field in ("input_digest", "variant", "features"):
            if installed_manifest[field] != edition.identity[field]:
                raise ValueError(f"cache does not match selected recipe {field}")
        work = self.root / label
        installed = cache_build.build(edition.recipe, self.tools, work, edition.identity,
                                      restore_cache=cached, environment=self.environment)
        log = (work / "install.log").read_text(encoding="utf-8")
        if "Restored 1 package(s)" not in log or "Building tiny" in log:
            raise AssertionError("restore unexpectedly did not reuse the native cache")
        header = installed / "fixture/include/tiny.h"
        source = work / "consume.cpp"
        source.write_text('#include <tiny.h>\nint main() { return TINY_VALUE; }\n', encoding="utf-8")
        output = work / "consume"
        runtime = self.compiler.parent.parent / "lib/x86_64-unknown-linux-gnu"
        subprocess.run([str(self.compiler), "-stdlib=libc++", f"-Wl,-rpath,{runtime}",
                        "-I", str(header.parent), str(source), "-o", str(output)],
                       check=True, env=self.environment, cwd=work, timeout=15)
        value = subprocess.run([str(output)], env=self.environment, cwd=work, timeout=15).returncode
        baseline = f"// baseline {value}\n".encode()
        if not header.read_bytes().startswith(baseline):
            raise AssertionError("restored consumer returned a different version")
        return baseline

    def withdraw(self, edition):
        candidate = release.Candidate(REPOSITORY, edition.release.tag, edition.release.commit,
                                      tuple(release.Asset.from_file(p) for p in sorted(
                                          edition.recipe.parent.joinpath("release").iterdir())))
        self.service.withdraw(candidate, self.service.authorize(candidate))

    def rollback(self, editions):
        chosen = release.choose_approved(self.service, [edition.release for edition in editions])
        return next(edition for edition in editions if edition.release == chosen)
