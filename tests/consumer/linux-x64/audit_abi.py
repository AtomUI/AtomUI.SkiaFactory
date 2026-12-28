"""Check the Linux x86-64 ELF and glibc version boundary with readelf."""

import argparse
from pathlib import Path
import re
import subprocess


def requirements(report):
    needed = set()
    in_needs = False
    for line in report.splitlines():
        if line.startswith("Version "):
            in_needs = line.startswith("Version needs section")
        if in_needs:
            needed.update(re.findall(r"\bName:\s+(GLIBC_\S+)", line))
    return needed


def version(text):
    if re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", text) is None:
        raise ValueError(f"unsupported version {text}")
    parts = tuple(map(int, text.split(".")))
    return parts + (0,) * (3 - len(parts))


def audit(path, maximum, readelf):
    command = [readelf, "-W", "-h", "-V", "--", str(path)]
    report = subprocess.check_output(command, text=True)
    classes = re.findall(r"^\s*Class:\s+(.*?)\s*$", report, re.M)
    machines = re.findall(r"^\s*Machine:\s+(.*?)\s*$", report, re.M)
    if not classes or len(classes) != len(machines) or any(
        pair != ("ELF64", "Advanced Micro Devices X86-64") for pair in zip(classes, machines)
    ):
        raise ValueError(f"{path.name}: contains a target other than ELF x86-64")

    needed = requirements(report)
    for name in sorted(needed):
        suffix = name.removeprefix("GLIBC_")
        if suffix == "ABI_DT_RELR":
            # The dynamic loader only supports DT_RELR from glibc 2.36.
            suffix = "2.36"
        elif re.fullmatch(r"[0-9]+\.[0-9]+(?:\.[0-9]+)?", suffix) is None:
            raise ValueError(f"{path.name}: unsupported private or unknown requirement {name}")
        if version(suffix) > maximum:
            raise ValueError(f"{path.name}: {name} exceeds glibc {'.'.join(map(str, maximum[:2]))}")
    print(f"{path.name}: {len(classes)} x86-64 ELF object(s), requirements {' '.join(sorted(needed)) or 'none'}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-glibc", default="2.34")
    parser.add_argument("--readelf", default="readelf")
    parser.add_argument("elf", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        maximum = version(args.max_glibc)
        for path in args.elf:
            audit(path, maximum, args.readelf)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
