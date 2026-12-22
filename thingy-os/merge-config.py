#!/usr/bin/env python3
"""Merge the board defconfig and Thingy-specific overrides by symbol."""
import re
import sys
from pathlib import Path

def key(line):
    m = re.match(r'^(?:# )?(BR2_[A-Za-z0-9_]+)(?:=| is not set$)', line)
    return m[1] if m else None

def main():
    base, fragment, dest = map(Path, sys.argv[1:])
    config = {}
    for path in (base, fragment):
        for line in path.read_text().splitlines():
            if k := key(line):
                config[k] = line
    dest.write_text('\n'.join(config.values()) + '\n')

if __name__ == '__main__':
    main()
