"""Build against the copy-capable SoC variant without changing the default NPU."""
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PATCH = HERE / "package.patch"


def package_sources(files, build, root=ROOT):
    """Apply only in this build, including the two additional DMA modules."""
    dest = Path(build).resolve() / "package_sources"
    if dest.exists():
        shutil.rmtree(dest)
    names = re.findall(r"^\+\+\+ b/(\S+)$", PATCH.read_text(), re.M)
    overrides, added = {}, []
    for name in names:
        if name in ("rtl/npu/npu_mid_copy.sv", "rtl/npu/npu_wr_back.sv") and (root / name).exists():
            raise RuntimeError(f"{name} is already in the source tree. Refresh {PATCH} before building.")
        original = (root / name).resolve()
        copy = dest / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        if original.is_file():
            shutil.copyfile(original, copy)
            overrides[original] = copy
        else:
            added.append(copy)
    subprocess.run(["patch", "--batch", "--forward", "--fuzz=0", "--no-backup-if-mismatch",
                    "-s", "-p1", "-i", str(PATCH)], cwd=dest, check=True)
    return [overrides.get(Path(f).resolve(), f) for f in files] + added
