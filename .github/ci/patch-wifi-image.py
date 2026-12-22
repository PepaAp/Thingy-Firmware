#!/usr/bin/env python3
"""Patch only Thingy Wi-Fi diagnostics into the known-good raw image.

Works on regular image files without root, loop devices, or physical disks.
Uses debugfs/e2fsck from e2fsprogs; never writes the supplied base image.
"""
import argparse
import hashlib
import lzma
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OVERLAY = REPO / 'thingy-os/board/zero2w/overlay'
FILES = ('etc/init.d/S95thingy-wifi-diagnostics', 'usr/libexec/thingy-wifi-report')
BLOCK = 4 * 1024 * 1024


def run(*args, cwd=None):
    p = subprocess.run(args, cwd=cwd, check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.stdout:
        print(p.stdout, end='', flush=True)
    return p.stdout


def partition_table(image):
    with image.open('rb') as f:
        mbr = f.read(512)
    if len(mbr) != 512 or mbr[510:512] != b'\x55\xaa':
        raise ValueError('Not a Thingy MBR image')
    raw = [struct.unpack_from('<B3xB3xII', mbr, 446 + 16 * i) for i in range(4)]
    if [p[1] for p in raw] != [0x0C, 0x83, 0x83, 0] or raw[0][0] != 0x80:
        raise ValueError('Unexpected partition layout')
    parts = [(p[2] * 512, p[3] * 512) for p in raw[:3]]
    previous_end = 512
    for start, length in parts:
        if start < previous_end or length <= 0 or start + length > image.stat().st_size:
            raise ValueError('Partition bounds invalid')
        previous_end = start + length
    return parts


def copy_bytes(src, dst, size):
    while size:
        buf = src.read(min(size, BLOCK))
        if not buf:
            raise IOError('Unexpected EOF')
        dst.write(buf)
        size -= len(buf)


def hash_region(image, start, size):
    digest = hashlib.sha256()
    with image.open('rb') as f:
        f.seek(start)
        while size:
            buf = f.read(min(size, BLOCK))
            if not buf:
                raise IOError('Unexpected EOF')
            digest.update(buf)
            size -= len(buf)
    return digest.hexdigest()


def verify(image):
    run(sys.executable, str(REPO / 'thingy-os/verify-image.py'), str(image))


def patch(base, output):
    if not base.is_file() or base.suffix != '.xz':
        raise ValueError('Supply a regular .img.xz file')
    if output.exists() or output == base:
        raise ValueError('Output must be a new file')
    for tool in ('debugfs', 'e2fsck', 'xz'):
        if not shutil.which(tool):
            raise RuntimeError(f'Missing required tool: {tool}')
    for name in FILES:
        if not (OVERLAY / name).is_file():
            raise ValueError(f'Missing overlay script: {name}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='thingy-patch-') as d:
        work = Path(d)
        image = work / 'image.img'
        rootfs = work / 'root.ext4'
        print('Decompressing known-good image', flush=True)
        with lzma.open(base, 'rb') as src, image.open('wb') as dst:
            shutil.copyfileobj(src, dst, BLOCK)
        verify(image)
        parts = partition_table(image)
        start, length = parts[1]
        # Prove the boot firmware and data partition are unchanged.
        original = [hash_region(image, *part) for part in (parts[0], parts[2])]
        with image.open('rb') as src, rootfs.open('wb') as dst:
            src.seek(start)
            copy_bytes(src, dst, length)
        print('Checking original filesystem', flush=True)
        run('e2fsck', '-fn', str(rootfs))
        for i, path in enumerate(FILES):
            dest = '/' + path
            local = work / f'payload{i}'
            shutil.copyfile(OVERLAY / path, local)
            local.chmod(0o755)
            # This is intentionally a patch to a pristine, known-good base;
            # if a target already exists, refuse rather than replace it.
            before = subprocess.run(['debugfs', '-R', f'stat {dest}', str(rootfs)], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
            if 'Inode:' in before:
                raise ValueError(f'Base already contains {dest}; use the original full image')
            if 'File not found' not in before:
                raise ValueError(f'Could not confirm {dest} is absent: {before}')
            print(f'Adding {dest}', flush=True)
            for command in (f'write payload{i} {dest}', f'sif {dest} mode 0100755', f'sif {dest} uid 0', f'sif {dest} gid 0'):
                run('debugfs', '-w', '-R', command, 'root.ext4', cwd=work)
            check = run('debugfs', '-R', f'stat {dest}', str(rootfs))
            if not re.search(r'Mode:\s+0755\b', check) or not re.search(r'User:\s+0\s+Group:\s+0\b', check):
                raise ValueError(f'Invalid ownership/mode for {dest}')
            run('debugfs', '-R', f'dump {dest} readback{i}', 'root.ext4', cwd=work)
            if (work / f'readback{i}').read_bytes() != local.read_bytes():
                raise ValueError(f'Content verification failed: {dest}')
        print('Checking patched filesystem', flush=True)
        run('e2fsck', '-fn', str(rootfs))
        if rootfs.stat().st_size != length:
            raise ValueError('System partition size changed')
        with rootfs.open('rb') as src, image.open('r+b') as dst:
            dst.seek(start)
            copy_bytes(src, dst, length)
        verify(image)
        if partition_table(image) != parts or [hash_region(image, *part) for part in (parts[0], parts[2])] != original:
            raise ValueError('Partition layout, boot or data changed')
        print('Compressing diagnostic image', flush=True)
        fd, temp_name = tempfile.mkstemp(prefix=output.name + '.', suffix='.tmp', dir=output.parent)
        pending = Path(temp_name)
        try:
            with os.fdopen(fd, 'wb') as f:
                subprocess.run(['xz', '-T2', '-3', '-c', str(image)], stdout=f, check=True)
            # Check the complete compressed stream before delivery.
            run('xz', '-t', str(pending))
            os.replace(pending, output)
        finally:
            pending.unlink(missing_ok=True)
    print(f'Patched image: {output}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    patch(args.base.resolve(), args.output.resolve())


if __name__ == '__main__':
    main()
