"""Read the host-side NDK and both target sysroots on the pinned Actions image."""
import json
import os
from pathlib import Path
import re
import subprocess

from .common import ROOT, digest, fingerprint, read, require

TRIPLES = {"arm64": "aarch64-linux-android", "x64": "x86_64-linux-android"}


def ndk():
    version = read(ROOT/"manifests/toolchains.json")["tools"]["android_ndk"]["exact"]
    base = Path(os.environ["ANDROID_HOME"]) / "ndk" / version
    if not base.is_dir():
        subprocess.run(["sdkmanager","ndk;"+version],check=True)
    properties = (base/"source.properties").read_text()
    require(re.search(r"(?m)^Pkg.Revision\s*=\s*"+re.escape(version)+r"\s*$",properties), "unexpected NDK version")
    return version, base.resolve()


def pins(root, arch, api):
    triple = TRIPLES[arch]
    prefix = "toolchains/llvm/prebuilt/linux-x86_64/"
    binary = prefix+"bin/"
    lib = prefix+"sysroot/usr/lib/"+triple+"/"
    tools = {}
    files = ["source.properties","build/cmake/android.toolchain.cmake",lib+"libc++_shared.so",
             lib+str(api)+"/libc.so",lib+str(api)+"/libvulkan.so",prefix+"sysroot/usr/include/android/api-level.h"]
    for key, name in (("cc",triple+str(api)+"-clang"),("cxx",triple+str(api)+"-clang++"),("ar","llvm-ar")):
        path = root / binary / name
        require(path.resolve().is_relative_to(root), "tool outside NDK")
        response = subprocess.check_output([path,"--version"],text=True)
        version = re.search(r"\b\d+\.\d+\.\d+\b",response)[0]
        tools[key] = dict(path=binary+name,version=version,sha256=digest(path))
        files.append(binary+name)
    files.extend([binary+"clang",binary+"clang++"])
    hashes = {p:digest(root/p) for p in files}
    return dict(sdk_inventory=dict(files=hashes,files_sha256=fingerprint(hashes)), sdk_tools=tools)


if __name__ == "__main__":
    version, root = ndk()
    for arch in TRIPLES:
        print("NDK-PINS "+arch+" "+json.dumps(pins(root,arch,28),separators=(",",":")))
