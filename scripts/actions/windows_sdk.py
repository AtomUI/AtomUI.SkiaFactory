"""Resolve the standalone MSVC ABI and inspect the complete COFF archives."""
import os
import subprocess
from pathlib import Path

from scripts import toolchains
from .common import ROOT, read, require
from .hosted import checked_output, freeze_sdk


def prepare_windows(item, root, cache):
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    install = checked_output(vswhere, "-latest", "-products", "*", "-requires",
                             "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath")
    vc = Path(install) / "VC"
    sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10"
    version, arch = item["sdk"], item["arch"]
    msvc = vc / "Tools/MSVC" / item["toolset"]
    libs = [sdk/"Lib"/version/"um"/arch/"kernel32.lib", sdk/"Lib"/version/"ucrt"/arch/"libucrt.lib"]
    files = [sdk/"Include"/version/"um/windows.h", sdk/"Include"/version/"ucrt/stdio.h", *libs]
    require(all(p.is_file() for p in (msvc/"include/vector", msvc/"lib"/arch/"libcmt.lib")),
            f"missing MSVC {item['toolset']} for {arch}")
    return freeze_sdk(item, sdk, files, vc=vc)


def configure(item, tools, folder, cache):
    ninja = Path(tools["ninja"]["path"]).parent
    clang = Path(tools["cc"]["path"]).parent
    cmake = toolchains.prepare_tool(read(ROOT/"manifests/toolchains.json"), "cmake", cache, folder)
    item["target_args"].update(win_toolchain_version=item["toolset"], win_vc=item["vc"].as_posix(),
                               win_sdk_version=item["sdk"], clang_win=clang.parent.as_posix())
    item["extra_roots"] = {"$VC": str(item["vc"]), "$LLVM": str(clang.parent)}
    item["build_env"] = dict(PATH=os.pathsep.join([str(ninja), str(Path(cmake["path"]).parent),
                                                   str(clang), os.environ["PATH"]]))
    # SDK import libraries may contain hybrid ARM64X stubs and MSVC LTCG
    # records. Check the target by linking actual CRT and Win32 references.
    sdk = Path(item["sdk_combinations"][0]["path"])
    msvc = item["vc"] / "Tools/MSVC" / item["toolset"]
    include, lib = sdk / "Include" / item["sdk"], sdk / "Lib" / item["sdk"]
    arch = item["arch"]
    probe = folder / "target.cpp"
    probe.write_text('#include <windows.h>\n#include <cstdio>\nint main(){return printf("%lu", GetCurrentProcessId());}\n')
    headers = [msvc / "include", *(include / n for n in ("um", "shared", "ucrt"))]
    libs = [d / arch for d in (lib / "um", lib / "ucrt", msvc / "lib")]
    subprocess.run([tools["cc"]["path"], "--target=" + item["triple"], "/nologo", "/c", "/MT", "/X",
                    *["/I" + str(path) for path in headers], probe], cwd=folder, check=True)
    subprocess.run([tools["ar"]["path"], "/machine:" + arch, "/out:target.exe", "target.obj", "kernel32.lib",
                    *["/libpath:" + str(path) for path in libs]], cwd=folder, check=True)
    toolchains.check_arch(folder / "target.exe", "windows-" + arch)
    item["vc"] = str(item["vc"])


def check_machine(path, arch):
    # Microsoft libraries use the ar envelope, including two linker index members.
    machine = {"arm64": 0xaa64, "x64": 0x8664}[arch]
    count = 0
    with path.open("rb") as stream:
        require(stream.read(8) == b"!<arch>\n", f"invalid COFF archive: {path}")
        while header := stream.read(60):
            require(header[58:] == b"`\n", f"bad member in {path}")
            size = int(header[48:58])
            start = stream.tell()
            name = header[:16].rstrip()
            if name not in (b"/", b"//", b"/<ECSYMBOLS>/"):
                magic = stream.read(8)
                value = magic[6:8] if magic[:4] == b"\0\0\xff\xff" else magic[:2]
                require(int.from_bytes(value, "little") == machine, f"{path.name}: unexpected {name} for {arch}")
                count += 1
            stream.seek(start + size + size % 2)
    require(count, f"empty COFF library: {path.name}")


def check_objects(item, folder, record):
    for lib in [*item["libraries"], "dawn_combined.lib"]:
        check_machine(folder / lib, item["arch"])
    options = (folder / "cmake_dawn/CMakeCache.txt").read_text(encoding="utf-8")
    for backend in ("D3D11", "D3D12"):
        require(f"DAWN_ENABLE_{backend}:BOOL=ON" in options, f"missing Dawn {backend} backend")
    record["target"]["toolchain"]["msvc"] = item["toolset"]


def add_dawn_headers(source, build_dir, add):
    headers = {}
    for base in (source / "third_party/externals/dawn/include", build_dir / "gen/third_party/dawn/include"):
        for name in ("webgpu", "dawn"):
            for path in (base / name).rglob("*"):
                if path.is_file() and path.suffix in (".h", ".hpp", ".inc", ".inl"):
                    headers[path.relative_to(base).as_posix()] = path
    require("webgpu/webgpu.h" in headers and "dawn/webgpu.h" in headers, "missing generated WebGPU API")
    for name, path in headers.items():
        add("include/dawn/" + name, path)
