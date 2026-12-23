#!/usr/bin/env python3
"""CI-only signing and publishing for the immutable owner's app-update feed.

The sign and publish commands are deliberately separate: signing receives only
the environment secret, and publication receives only the release credential.
"""
import argparse
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import tarfile
import zipfile

ROOT=Path(__file__).resolve().parent
SIGNER=runpy.run_path(str(ROOT/"sign-update.py"))
TAG="thingy-app-updates"
REPO="PepaAp/Thingy-Firmware"
BRANCH="rust-version-progress"

def openssl(*args):
    return subprocess.run(["openssl",*map(str,args)],check=True,stdout=subprocess.PIPE).stdout

def fingerprint(public):
    der=openssl("pkey","-pubin","-in",public,"-outform","DER")
    if len(der)!=44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("Signing key must be Ed25519")
    return hashlib.sha256(der).hexdigest()

def validate_run(folder,commit,run_number,version):
    manifest,payload,m=SIGNER["check_package"](folder)
    if m["sequence"]!=1000000+run_number or m["version"]!=version:
        raise ValueError("Package does not match this workflow run")
    info=folder/"build-info.txt"
    if not info.is_file() or info.stat().st_size>4096:
        raise ValueError("Missing or oversized build metadata")
    matches=[line.split("=",1)[1] for line in info.read_text().splitlines() if line.startswith("source_commit=")]
    if not re.fullmatch(r"[a-f0-9]{40}",commit) or matches!=[commit]:
        raise ValueError("Package is not from this source commit")
    return manifest,payload,m

def verify(manifest,signature,public):
    if not manifest.is_file() or manifest.stat().st_size>4096 or not signature.is_file() or signature.stat().st_size!=64:
        raise ValueError("Invalid signed metadata size")
    openssl("pkeyutl","-verify","-pubin","-inkey",public,"-rawin","-in",manifest,"-sigfile",signature)

def sign(folder,commit,run_number,version,expected):
    manifest,payload,m=validate_run(folder,commit,run_number,version)
    secret=os.environ.pop("THINGY_UPDATE_SIGNING_KEY","")
    if not secret:
        raise ValueError("Configure automatic signing once with the owner signing tool (option 5).")
    if not re.fullmatch(r"[a-f0-9]{64}",expected):
        raise ValueError("Missing CI public-key fingerprint; configure signing first.")
    if (folder/"manifest.sig").exists() or (folder/"release-public.pem").exists():
        raise ValueError("Refusing to overwrite preexisting signing output")
    with tempfile.TemporaryDirectory(prefix="thingy-release-key-") as tmp:
        tmp=Path(tmp);private=tmp/"key.pem";public=tmp/"pub.pem"
        fd=os.open(private,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"wb") as file:file.write(secret.encode())
        del secret
        try:
            openssl("pkey","-in",private,"-passin","pass:","-pubout","-out",public)
            if not hmac.compare_digest(fingerprint(public),expected):
                raise ValueError("CI signing key does not match the authorized public key")
            signature=folder/"manifest.sig"
            openssl("pkeyutl","-sign","-inkey",private,"-passin","pass:","-rawin","-in",manifest,"-out",signature)
            verify(manifest,signature,public)
            (folder/"release-public.pem").write_bytes(public.read_bytes())
        finally:
            private.unlink(missing_ok=True)
    print("Signature verified for release",m["version"],"sequence",m["sequence"])

def gh(*args,capture=True):
    return subprocess.run(["gh",*map(str,args)],check=True,stdout=subprocess.PIPE if capture else None).stdout

def view_release():
    args=["gh","release","view",TAG,"--repo",REPO,"--json","isDraft,assets,tagName"]
    result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
    if result.returncode:
        # Don't interpret arbitrary authorization or network errors as absent.
        if b"release not found" in result.stderr.lower() or b"HTTP 404" in result.stderr:
            return None
        raise RuntimeError("Cannot read update feed; check release permissions.")
    result=json.loads(result.stdout)
    if result.get("tagName")!=TAG:raise ValueError("Unexpected release tag")
    return result

def companion_asset(folder,payload,version):
    """Publish exactly the compiled Windows binary inside the verified app bundle."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",version):
        raise ValueError("Invalid companion version")
    maximum=16*1024*1024
    with tarfile.open(payload,"r:gz") as archive:
        member=archive.getmember("pc/Thingy-Windows-Companion.zip")
        if not member.isfile() or not 0<member.size<=maximum:
            raise ValueError("Invalid companion archive size")
        with archive.extractfile(member) as src:
            binary_zip=src.read(maximum+1)
    with zipfile.ZipFile(io.BytesIO(binary_zip)) as archive:
        if sorted(archive.namelist())!=["README.txt","Thingy-Companion.exe"]:
            raise ValueError("Release requires the compiled companion ZIP, not the source-only archive")
        exe=archive.getinfo("Thingy-Companion.exe")
        readme=archive.getinfo("README.txt")
        if not 2<=exe.file_size<=maximum or not 0<readme.file_size<=16384:
            raise ValueError("Invalid companion package contents")
        if archive.read(readme).decode("utf-8-sig").splitlines()[0]!="Thingy Windows Companion "+version:
            raise ValueError("Companion version does not match app release")
        data=archive.read(exe)
        if len(data)!=exe.file_size or data[:2]!=b"MZ":
            raise ValueError("Expected a compiled Windows executable")
    asset=folder/f"Thingy-Companion-v{version}.exe"
    asset.write_bytes(data)
    return asset

def publish(folder,commit,run_number,version,expected):
    manifest,payload,m=validate_run(folder,commit,run_number,version)
    sig=folder/"manifest.sig";public=folder/"release-public.pem"
    if not re.fullmatch(r"[a-f0-9]{64}",expected) or not hmac.compare_digest(fingerprint(public),expected):
        raise ValueError("Wrong public key")
    verify(manifest,sig,public)
    current=view_release()
    if current is None:
        # Draft first: no downloader can see an incomplete first release.
        gh("release","create",TAG,payload,manifest,sig,companion_asset(folder,payload,version),"--repo",REPO,"--target",commit,
           "--draft","--title","Thingy signed app updates","--notes","Current signed cumulative app update feed.",capture=False)
        gh("release","edit",TAG,"--repo",REPO,"--draft=false",capture=False)
    else:
        assets={a["name"] for a in current.get("assets",[])}
        metadata={"manifest.json","manifest.sig"}
        if not current.get("isDraft") and assets&metadata:
            if not metadata<=assets:raise ValueError("Incomplete existing feed; inspect it before publishing.")
            with tempfile.TemporaryDirectory(prefix="thingy-current-") as tmp:
                tmp=Path(tmp)
                gh("release","download",TAG,"--repo",REPO,"--dir",tmp,"--pattern","manifest.json","--pattern","manifest.sig")
                old=tmp/"manifest.json"
                verify(old,tmp/"manifest.sig",public)
                old_data=json.loads(old.read_bytes())
                old_seq=old_data.get("sequence")
                if type(old_seq) is not int or old_data.get("product")!="thingy-app-aarch64-v1":
                    raise ValueError("Invalid existing manifest")
                if old_seq>=m["sequence"]:
                    print("Newer or equal signed release already published; not overwriting it.")
                    return False
        # Preserve sequence-named previous archives. If a reader sees the
        # metadata pair during replacement it rejects the mismatch and retries.
        gh("release","upload",TAG,payload,companion_asset(folder,payload,version),"--repo",REPO,"--clobber",capture=False)
        gh("release","upload",TAG,sig,"--repo",REPO,"--clobber",capture=False)
        gh("release","upload",TAG,manifest,"--repo",REPO,"--clobber",capture=False)
        if current.get("isDraft"):
            gh("release","edit",TAG,"--repo",REPO,"--draft=false",capture=False)
    print("Published cumulative Thingy app update",m["version"],"sequence",m["sequence"])
    return True

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["sign","publish"])
    parser.add_argument("folder",type=Path)
    parser.add_argument("--commit",required=True)
    parser.add_argument("--run-number",required=True,type=int)
    parser.add_argument("--version",required=True)
    args=parser.parse_args()
    expected=os.environ.get("THINGY_UPDATE_KEY_SHA256","")
    if os.environ.get("GITHUB_REPOSITORY")!=REPO or os.environ.get("GITHUB_REF")!="refs/heads/"+BRANCH:
        raise ValueError("Only the trusted Thingy release branch can sign or publish.")
    (sign if args.command=="sign" else publish)(args.folder,args.commit,args.run_number,args.version,expected)

if __name__=="__main__":
    os.umask(0o077)
    main()
