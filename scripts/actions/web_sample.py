"""Link a packaged browser sample against only its matching .NET workload on Actions."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import sys
from threading import Thread

from scripts import package, wasm
from scripts.targets import archive_name, load_platforms
from tools.download import inspect_archive
from . import artifacts, matrix, platform
from .common import ROOT, digest, parse_ref, read, require, workspace
from .web_sdk import prepare_web


def fetch(root, rid, ref):
    run = parse_ref(ref)[0]
    require(artifacts.api(f"actions/runs/{run}")["head_branch"] == artifacts.api("")["default_branch"],
            "expected main-branch artifacts")
    index = artifacts.fetch(ref, "index", root / "index", "platform")
    entry, = [pkg for pkg in index["packages"] if pkg["key"] == rid]
    require(parse_ref(entry["ref"])[0] == run and parse_ref(index["lock"])[0] == run, "mixed runs")
    lock = artifacts.fetch(index["lock"], "lock", root / "lock", "platform")
    receipt = artifacts.fetch(entry["ref"], "package", root / "input", "platform")
    expected = archive_name(lock["tag"], load_platforms()[rid])
    archive = root / "input" / expected
    require(receipt["lock"] == index["lock"] and receipt["key"] == rid and receipt["name"] == expected
            and receipt["sha256"] == entry["sha256"] == digest(archive), "foreign WebAssembly package")


def render(root, sample, env):
    """Let the browser load the packaged JS/Wasm and report the actual renderer."""
    chrome = shutil.which("google-chrome")
    require(chrome, "no Chrome on the hosted browser runner")
    serve = partial(SimpleHTTPRequestHandler, directory=str(sample))
    with ThreadingHTTPServer(("127.0.0.1", 0), serve) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            command = [chrome, "--headless", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
                       "--disable-dev-shm-usage", f"--user-data-dir={root / 'chrome-profile'}",
                       "--virtual-time-budget=45000", "--dump-dom",
                       f"http://127.0.0.1:{server.server_port}/index.html"]
            result = subprocess.run(command, env=env, text=True, stdout=subprocess.PIPE, timeout=120, check=True)
        finally:
            server.shutdown()
            worker.join()
    observed = result.stdout.partition('<pre id="status">')[2].partition("</pre>")[0]
    print("Browser observation:", observed[:250])
    require(observed.startswith("SKIA_PROBE WebGL2 ff0000ff ") and observed.split()[-1] != "ff0000ff",
            "browser did not report a WebGL 2 draw and readback")


def link(root, rid):
    row, = matrix.select(rid)
    spec = platform.load_profile(row)
    platform.validate_profile(row, spec)
    archive, = (root / "input").glob("*.tar.gz")
    info = package.inspect_archive(archive)
    require(info["sha256"] == read(root / "input/receipt.json")["sha256"], "archive changed")
    top = archive.name.removesuffix(".tar.gz")
    inspect_archive(archive, top, root, extracting=True)
    sample = root / top / "examples/minimal"
    expected = {**spec["samples"], **{Path(name).name: sha for name, sha in spec["common_samples"].items()}}
    if os.environ.get("PREPARE") == "wasm-sample":
        # Development only. Test the proposed example outside the original extraction.
        print("Checking proposed sample sources against the previous SDK. Not an archive acceptance result.")
        proposed = root / "proposed/examples/minimal"
        proposed.mkdir(parents=True)
        for folder in ("include", "out"):
            (proposed.parents[1] / folder).symlink_to(root / top / folder, target_is_directory=True)
        for name in spec["common_samples"]:
            shutil.copyfile(ROOT / "tests/consumer" / name, proposed / Path(name).name)
        for name in spec["samples"]:
            shutil.copyfile(ROOT / "tests/consumer" / row["targets"][0] / name, proposed / name)
        sample = proposed
    for name, sha in expected.items():
        require(digest(sample / name) == sha, f"sample input differs: {name}")
    item = prepare_web(spec, root, root / "downloads")
    sdk = root / "emsdk"
    wasm.plan(wasm.select_profile(spec["sdk"]), sdk, root / "probe")
    env = {**item["build_env"], "HOME": str(root)}
    env["PATH"] = str(sdk / "upstream/emscripten") + os.pathsep + env["PATH"]
    subprocess.run(["bash", "build.sh"], cwd=sample, env=env, check=True, timeout=600)
    require((sample / "drawing.js").stat().st_size and (sample / "drawing.wasm").read_bytes()[:4] == b"\0asm",
            "sample did not produce a WebAssembly application")
    # Exercise the actual non-local jump even when no browser is attached.
    (sample / "check.c").write_text("int jump_probe(void); int main(void){return jump_probe()!=7;}\n")
    helpers = ["workload_sjlj.o"] if "workload_sjlj.c" in spec["samples"] else []
    subprocess.run(["emcc", *spec["target_args"]["extra_cflags"], "check.c", "jump.o", *helpers,
                    "-sENVIRONMENT=node", "-sEXIT_RUNTIME=1", "-o", "check.js"], cwd=sample, env=env,
                   check=True, timeout=180)
    subprocess.run(["node", "check.js"], cwd=sample, env=env, check=True, timeout=30)
    render(root, sample, env)
    print(f"{rid} linked with the original {info['sha256']} archive")


if __name__ == "__main__":
    root = workspace()
    rid = "browser-wasm-emscripten-" + os.environ["VERSION"]
    if sys.argv[1] == "fetch":
        fetch(root, rid, os.environ["INDEX_REF"])
    else:
        link(root, rid)
