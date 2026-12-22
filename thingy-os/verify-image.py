#!/usr/bin/env python3
"""Sanity check the actual partition table and ext4 labels without mounting."""
import struct
import sys
from pathlib import Path

def verify(path):
    size = path.stat().st_size
    with path.open('rb') as f:
        mbr = f.read(512)
        assert len(mbr) == 512 and mbr[510:512] == b'\x55\xaa', 'missing MBR'
        parts = [struct.unpack_from('<B3xB3xII', mbr, 446 + 16*i) for i in range(4)]
        assert [p[1] for p in parts] == [0x0c, 0x83, 0x83, 0], parts
        last = 1
        for boot, typ, start, count in parts[:3]:
            assert start >= last and count > 0 and (start+count)*512 <= size, parts
            last = start + count
        assert parts[0][0] == 0x80, 'FAT partition not bootable'
        for part, label in zip(parts[1:3], (b'thingy-system', b'thingy-data')):
            f.seek(part[2]*512 + 1024)
            sb = f.read(1024)
            assert sb[56:58] == b'\x53\xef', 'missing ext4 superblock'
            assert sb[120:136].rstrip(b'\0') == label, (label, sb[120:136])
    assert size < 8 * 1024**3, 'unexpected image size'
    print(f'Image layout validated: {size:,} bytes, FAT boot + two ext4 partitions.')

if __name__ == '__main__':
    verify(Path(sys.argv[1]))
