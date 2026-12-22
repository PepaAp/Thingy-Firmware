#!/usr/bin/env python3
"""Patch the first-boot wizard and confirmed Wi-Fi fix into the pinned base."""
import argparse
import hashlib
import lzma
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile

common = runpy.run_path(str(Path(__file__).with_name("patch-wifi-image.py")))
REPO, OVERLAY = common["REPO"], common["OVERLAY"]
run, verify, copy_bytes = common["run"], common["verify"], common["copy_bytes"]
partition_table, hash_region = common["partition_table"], common["hash_region"]
BASE_SHA = "af4f37105db8139d132d538cafde7a4a39272a1ae3cee84a087544ca9eab9bcd"
LAUNCH_SHA = "ac9ccc708500afdd68461de002c752b932d78600de83216c06504a71162ee8ea"
CMDLINE_SHA = "5bfbaddb94aad55a1bd96c46ebaff4d310a01d25421011e5d56689d8604f9584"
FILES = (
    "usr/libexec/thingy-launch",
    "usr/libexec/thingy-setup",
    "usr/libexec/thingy-setup-network",
    "etc/init.d/S45thingy-setup-network",
    "usr/libexec/thingy-setup-report",
    "etc/init.d/S96thingy-setup-report",
)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def extract(image, partition, target):
    start, size = partition
    with image.open("rb") as src, target.open("wb") as dst:
        src.seek(start)
        copy_bytes(src, dst, size)


def insert(image, partition, source):
    start, size = partition
    if source.stat().st_size != size:
        raise ValueError("Partition size changed")
    with image.open("r+b") as dst, source.open("rb") as src:
        dst.seek(start)
        copy_bytes(src, dst, size)


def patch(base, output):
    if sha(base) != BASE_SHA or output.exists():
        raise ValueError("Wrong pinned base or output already exists")
    for tool in ("debugfs", "e2fsck", "mcopy", "fsck.fat", "xz"):
        if not shutil.which(tool):
            raise RuntimeError(f"Missing tool {tool}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="thingy-setup-") as folder:
        work = Path(folder)
        image, root, boot = (work / name for name in ("image.img", "root.ext4", "boot.fat"))
        with lzma.open(base, "rb") as src, image.open("wb") as dst:
            shutil.copyfileobj(src, dst, 4*1024*1024)
        verify(image)
        parts = partition_table(image)
        data_hash = hash_region(image, *parts[2])
        extract(image, parts[0], boot)
        extract(image, parts[1], root)
        run("e2fsck", "-fn", str(root))
        run("fsck.fat", "-n", str(boot))
        # Verify exact original cmdline before adding the tested Broadcom fix.
        run("mcopy", "-i", str(boot), "::cmdline.txt", str(work / "old-cmdline"))
        old = (work / "old-cmdline").read_bytes()
        # FAT firmware tooling may normalize the final newline.
        if hashlib.sha256(old.rstrip(b"\r\n") + b"\n").hexdigest() != CMDLINE_SHA:
            raise ValueError("Unexpected original boot parameters")
        boot_parameters = (REPO / "thingy-os/board/zero2w/cmdline.txt").read_text().strip()
        if not boot_parameters.endswith("brcmfmac.roamoff=1 brcmfmac.feature_disable=0x282000"):
            raise ValueError("Missing confirmed Wi-Fi fix")
        # Only the experimental quick test image writes a small, sanitized
        # lifecycle report to the FAT boot volume after 75 seconds.
        new = work / "cmdline.txt"
        new.write_text(boot_parameters + " thingy.setup_report=1\n")
        run("mcopy", "-o", "-i", str(boot), str(new), "::cmdline.txt")
        run("mcopy", "-i", str(boot), "::cmdline.txt", str(work / "new-cmdline"))
        if (work / "new-cmdline").read_bytes() != new.read_bytes():
            raise ValueError("Boot parameter verification failed")
        run("fsck.fat", "-n", str(boot))

        for i, path in enumerate(FILES):
            dest = "/" + path
            payload = work / f"payload{i}"
            shutil.copyfile(OVERLAY / path, payload)
            before = run("debugfs", "-R", f"stat {dest}", str(root))
            if i == 0:
                run("debugfs", "-R", f"dump {dest} original-launch", "root.ext4", cwd=work)
                if sha(work / "original-launch") != LAUNCH_SHA:
                    raise ValueError("Unexpected original launcher")
                run("debugfs", "-w", "-R", f"rm {dest}", str(root))
            elif "File not found" not in before or "Inode:" in before:
                raise ValueError(f"Unexpected preexisting file: {dest}")
            for command in (f"write payload{i} {dest}", f"sif {dest} mode 0100755",
                            f"sif {dest} uid 0", f"sif {dest} gid 0"):
                run("debugfs", "-w", "-R", command, "root.ext4", cwd=work)
            stat = run("debugfs", "-R", f"stat {dest}", str(root))
            if not re.search(r"Mode:\s+0755\b", stat) or not re.search(r"User:\s+0\s+Group:\s+0\b", stat):
                raise ValueError(f"Bad permissions: {dest}")
            run("debugfs", "-R", f"dump {dest} readback{i}", "root.ext4", cwd=work)
            if (work / f"readback{i}").read_bytes() != payload.read_bytes():
                raise ValueError(f"Failed readback: {dest}")
        run("e2fsck", "-fn", str(root))
        insert(image, parts[0], boot)
        insert(image, parts[1], root)
        verify(image)
        if partition_table(image) != parts or hash_region(image, *parts[2]) != data_hash:
            raise ValueError("Partition layout or persistent partition changed")
        fd, tmp = tempfile.mkstemp(prefix=output.name, suffix=".tmp", dir=output.parent)
        pending = Path(tmp)
        try:
            with os.fdopen(fd, "wb") as f:
                subprocess.run(["xz", "-T2", "-3", "-c", str(image)], stdout=f, check=True)
            run("xz", "-t", str(pending))
            os.replace(pending, output)
        finally:
            pending.unlink(missing_ok=True)
    print("Validated setup image:", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    patch(args.base.resolve(), args.output.resolve())
