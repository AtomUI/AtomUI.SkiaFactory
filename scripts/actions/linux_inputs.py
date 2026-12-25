"""Prepare pins for a native arm64 package on the hosted Linux builder."""
import hashlib
import io
import json
import lzma
import re
from urllib.request import urlopen
import zipfile

from .common import read, require


def download(url, expected=None):
    with urlopen(url,timeout=90) as response:
        data = response.read()
    if expected:
        require(hashlib.sha256(data).hexdigest() == expected, "wrong upstream metadata")
    return data


def arm64():
    template = read("profiles/linux-x64.json")
    gn = template["gn_tool"].copy()
    gn["url"] = gn["url"].replace("linux-amd64","linux-arm64")
    payload = download(gn["url"])
    gn["archive_sha256"] = hashlib.sha256(payload).hexdigest()
    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        gn["executable_sha256"] = hashlib.sha256(bundle.read("gn")).hexdigest()
    spec = template["sysroot"]
    base = "https://old-releases.ubuntu.com/ubuntu/"
    distro = base + "dists/" + spec["suite"] + "/"
    signed = download(distro+"InRelease",spec["inrelease_sha256"]).decode()
    filename="main/binary-arm64/Packages.xz"
    sha, = re.findall(r"^ ([0-9a-f]{64})\s+[0-9]+ "+re.escape(filename)+"$",signed,re.MULTILINE)
    index=lzma.decompress(download(distro+filename,sha)).decode()
    packages = {}
    for block in index.split("\n\n"):
        fields = dict(re.findall(r"^(Package|Architecture|Version|Filename|SHA256): (.+)$",block,re.MULTILINE))
        name = fields.get("Package")
        if name not in spec["packages"]:
            continue
        require(fields["Architecture"]=="arm64" and name not in packages, "unexpected Debian package")
        packages[name] = {"url":base+fields["Filename"],"version":fields["Version"],"sha256":fields["SHA256"]}
    require(packages.keys()==spec["packages"].keys(),"incomplete arm64 sysroot")
    require(packages["libc6"]["version"] == spec["packages"]["libc6"]["version"], "glibc drift")
    print("ARM64-PINS " + json.dumps(dict(gn_tool=gn,sysroot=dict(spec, architecture="arm64",relative_links={},
          packages=packages,packages_index_sha256=sha)),separators=(",",":")))


if __name__ == "__main__":
    arm64()
