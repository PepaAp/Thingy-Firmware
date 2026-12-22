#!/usr/bin/env python3
"""Permit binary reuse only for runtime content changes, and extract the exact
ARM64 executable from the verified baseline SD image (no mounting/writing media).
"""
import argparse
import lzma
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import tomllib

ROOT=Path(__file__).resolve().parents[1]

def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])

def normalized(ref):
    cargo=tomllib.loads(git("show",ref+":thingy/Cargo.toml").decode())
    lock=tomllib.loads(git("show",ref+":thingy/Cargo.lock").decode())
    version=cargo["package"]["version"]
    package=cargo["package"]["name"]
    cargo["package"]["version"]="<release-version>"
    entries=[p for p in lock["package"] if p["name"]==package and "source" not in p]
    if len(entries)!=1 or entries[0]["version"]!=version:
        raise ValueError("Unexpected root Cargo lock entry")
    entries[0]["version"]="<release-version>"
    return cargo,lock

def can_reuse(baseline,head="HEAD"):
    if not re.fullmatch(r"[a-f0-9]{40}",baseline):
        raise ValueError("Expected full baseline commit SHA")
    changes=git("diff","--name-only","-z",baseline,head,"--","thingy").decode().split("\x00")
    allowed=("thingy/assets/","thingy/tools/","thingy/pc/","thingy/previews/")
    # Anything outside known runtime assets/tools, documentation, or the two
    # Cargo metadata files is a compiler input until proven otherwise.
    if any(p and p not in ("thingy/README.md","thingy/Cargo.toml","thingy/Cargo.lock")
           and not p.startswith(allowed) for p in changes):
        return False
    return normalized(baseline)==normalized(head)

def copy_exact(src,dst,length):
    while length:
        b=src.read(min(length,4*1024*1024))
        if not b:raise ValueError("Truncated image")
        dst.write(b);length-=len(b)

def extract(image,output):
    if output.exists():raise ValueError("Output must not already exist")
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="baseline-app-",dir=output.parent) as tmp:
        tmp=Path(tmp);root=tmp/"system.ext4";binary=tmp/"thingy"
        with lzma.open(image,"rb") as src:
            mbr=src.read(512)
            if len(mbr)!=512 or mbr[510:]!=b"\x55\xaa":raise ValueError("Invalid MBR")
            parts=[struct.unpack_from("<B3xB3xII",mbr,446+16*i) for i in range(4)]
            if [x[1] for x in parts]!=[0x0c,0x83,0x83,0] or parts[0][0]!=0x80:
                raise ValueError("Unexpected Thingy partition layout")
            last=1
            for _,_,start,count in parts[:3]:
                if start<last or count<=0 or (start+count)*512>8*1024**3:raise ValueError("Invalid partition bounds")
                last=start+count
            _,_,start,count=parts[1]
            if count*512>2*1024**3:raise ValueError("Root partition exceeds expected limit")
            src.seek(start*512)
            with root.open("wb") as dst:copy_exact(src,dst,count*512)
        with root.open("rb") as f:
            f.seek(1024);sb=f.read(1024)
        if sb[56:58]!=b"\x53\xef" or sb[120:136].rstrip(b"\x00")!=b"thingy-system":
            raise ValueError("Not the Thingy system filesystem")
        subprocess.run(["e2fsck","-fn",str(root)],check=True)
        stat=subprocess.run(["debugfs","-R","stat /usr/bin/thingy",str(root)],check=True,text=True,capture_output=True).stdout
        if not re.search(r"Type:\s+regular\b",stat) or not re.search(r"Mode:\s+0755\b",stat):
            raise ValueError("Baseline executable missing or not a regular executable")
        subprocess.run(["debugfs","-R",f"dump /usr/bin/thingy {binary.name}",root.name],cwd=tmp,check=True)
        with binary.open("rb") as f:header=f.read(20)
        if len(header)!=20 or header[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",header,18)[0]!=183:
            raise ValueError("Baseline executable is not ARM64 ELF")
        binary.replace(output)
        output.chmod(0o755)
    print("Reused verified baseline ARM64 binary:",output)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    check=sub.add_parser("check");check.add_argument("baseline");check.add_argument("--head",default="HEAD")
    unpack=sub.add_parser("extract");unpack.add_argument("image",type=Path);unpack.add_argument("output",type=Path)
    args=p.parse_args()
    if args.command=="check":print("true" if can_reuse(args.baseline,args.head) else "false")
    else:extract(args.image.resolve(),args.output.resolve())
