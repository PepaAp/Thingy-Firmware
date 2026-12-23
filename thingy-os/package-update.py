#!/usr/bin/env python3
"""Build an app bundle from an installed target or SDK-built binary.

An optional local signing key produces the signature. Without it the output
is an unsigned build artifact and must be signed before publication.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile


def package(binary, assets, tools, pc, license_path, output, sequence, version, key):
    if not 1 <= sequence <= 2147483647 or not re.fullmatch(r"[A-Za-z0-9._ -]{1,48}", version):
        raise ValueError("invalid version or sequence")
    output.mkdir(parents=True, exist_ok=True)
    if key is None and (output / "manifest.sig").exists():
        raise ValueError("Unsigned output must not reuse a signed directory")
    name = f"thingy-app-{sequence}.tar.gz"
    dest = output / name
    files = [(binary, "bin/thingy"), (license_path, "LICENSE"),
             (tools / "spotify_api.py", "tools/spotify_api.py"),
             (tools / "config_server.py", "tools/config_server.py"),
             (pc / "Thingy-Windows-Companion.zip", "pc/Thingy-Windows-Companion.zip")]
    for directory, prefix in [(assets / p, "assets/" + p) for p in ("runtime", "custom", "fonts")] + [(tools / "editor", "tools/editor")]:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and not path.is_symlink() and "__pycache__" not in path.parts:
                files.append((path, prefix + "/" + path.relative_to(directory).as_posix()))
    if len(files) > 3000 or sum(path.stat().st_size for path, _ in files) > 144*1024*1024:
        raise ValueError("package too large")
    with tarfile.open(dest, "w:gz", compresslevel=4, dereference=True) as archive:
        for path, name_in_archive in files:
            if path.is_symlink() or not path.is_file():
                raise ValueError("only regular payload files")
            item = archive.gettarinfo(str(path), arcname=name_in_archive)
            item.uid=item.gid=0
            item.uname=item.gname="root"
            item.mode=0o755 if name_in_archive=="bin/thingy" else 0o644
            with path.open("rb") as f:
                archive.addfile(item, f)
    if dest.stat().st_size > 64*1024*1024:
        raise ValueError("archive exceeds quota")
    with dest.open("rb") as f:
        digest=hashlib.file_digest(f, "sha256").hexdigest()
    manifest = output / "manifest.json"
    manifest.write_text(json.dumps({"schema":1,"product":"thingy-app-aarch64-v1",
        "sequence":sequence,"version":version,"size":dest.stat().st_size,
        "sha256":digest,"file":name}, separators=(",",":"))+"\n")
    if key is not None:
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(key),"-rawin",
                        "-in",str(manifest),"-out",str(output/"manifest.sig")],check=True)
        print("Signed app package:",dest)
    else:
        print("UNSIGNED app package (local signing required):",dest)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target",type=Path)
    p.add_argument("--binary",type=Path)
    p.add_argument("--source",type=Path)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--sequence",type=int,required=True)
    p.add_argument("--version",required=True)
    p.add_argument("--key",type=Path,help="Local signing key; omit for unsigned CI artifact")
    args=p.parse_args()
    if args.target:
        root=args.target/"opt/thingy"
        binary=args.target/"usr/bin/thingy"
    elif args.binary and args.source:
        root=args.source
        binary=args.binary
    else:
        p.error("provide --target or --binary and --source")
    license_file=root/"LICENSE"
    if not license_file.exists():
        license_file=root.parent/"LICENSE"
    package(binary,root/"assets",root/"tools",root/"pc",license_file,
            args.output,args.sequence,args.version,args.key)
