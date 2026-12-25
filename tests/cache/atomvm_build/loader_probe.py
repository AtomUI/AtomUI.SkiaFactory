"""Isolate the pinned public Vulkan loader port before a full cloud rebuild."""
import subprocess

from scripts.actions import cache, matrix
from scripts.actions.common import workspace, write
from scripts.atomvm_patches import TRIPLETS

root=workspace()
work=root/"probe"
work.mkdir()
row,=matrix.select("linux-x64","cache")
recipe,tools,frozen,product,env=cache.inputs(row,work)
spec=frozen["identity"]
env.update(product.environment(recipe,frozen,env,None))
target=spec["target_triplet"]
fixture=work/"fixture"
fixture.mkdir()
loader,=[p for p in spec["manifest"]["dependencies"] if isinstance(p,dict) and p["name"]=="vulkan-loader"]
write(fixture/"vcpkg.json",{"name":"loader-fixture","version":"1","dependencies":[loader]})
write(fixture/"vcpkg-configuration.json",{"default-registry":spec["vcpkg_configuration"]["default-registry"]})
env.update(VCPKG_MAX_CONCURRENCY="2",VCPKG_DISABLE_METRICS="1")
command=[str(tools/"vcpkg"),"install",f"--vcpkg-root={tools}",f"--triplet={target}",
         f"--host-triplet={target}",f"--overlay-triplets={recipe/TRIPLETS}","--binarysource=clear",
         f"--x-buildtrees-root={work/'buildtrees'}",f"--x-packages-root={work/'packages'}",
         f"--x-install-root={work/'installed'}",f"--downloads-root={work/'downloads'}"]
status=subprocess.run(command,env=env,cwd=fixture)
if status.returncode:
    for log in sorted((work/"buildtrees/vulkan-loader").glob("*.log")):
        if any(k in log.name for k in ("out.log","err.log")):
            print(log.name)
            print(log.read_text(errors="replace")[-2500:])
status.check_returncode()
