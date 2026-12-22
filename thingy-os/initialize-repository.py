#!/usr/bin/env python3
"""One-time personal repository setup, using the owner's local GitHub CLI."""
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "PepaAp/Thingy-Firmware"
UPSTREAM = "Rivzer/Thingy-Firmware"
BRANCH = "rust-version-progress"
RUN = "51128983529"
BASELINE = "ea40537c9ef48233e8bf09ac9508de9ae1922b99"
TAG = "thingy-build-baseline-" + RUN
IMAGE = "Thingy-OS-v0.1.0-alpha.img.xz"
# GitHub artifact ZIP digests from the verified successful upstream run.
ARTIFACTS = (
    (17582846164, "1f642ebaf3c84688a37b63231be960bee0651d71463ccdc7969e0b915eef2cc7", "image"),
    (17580469456, "d0cb55c7ece9be75362abcb90caa5b5042d8dc8f4b67224d751ae3167db5974a", "sdk"),
)


def run(*args, capture=False, cwd=ROOT, **kwargs):
    return subprocess.run(list(map(str, args)), cwd=cwd, check=True,
                          stdout=subprocess.PIPE if capture else None,
                          **kwargs).stdout


def gh(*args, capture=False, **kwargs):
    return run("gh", *args, capture=capture, **kwargs)


def probe(*args):
    p = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True)
    if p.returncode:
        if b"HTTP 404" in p.stderr or b"release not found" in p.stderr.lower():
            return None
        raise RuntimeError(p.stderr.decode(errors="replace").strip())
    return json.loads(p.stdout)


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_artifact(archive, dest, kind):
    dest.mkdir()
    with zipfile.ZipFile(archive) as z:
        names = {i.filename for i in z.infolist()}
        if len(names) != len(z.infolist()):
            raise ValueError("Duplicate ZIP entries")
        expected = {IMAGE, "SHA256SUMS", "build-info.txt"} if kind == "image" else {
            n for n in names if re.fullmatch(r"[A-Za-z0-9._+-]+_sdk-buildroot\.tar\.gz", n)}
        if not expected <= names or (kind == "sdk" and len(expected) != 1):
            raise ValueError("Unexpected baseline artifact contents")
        for name in sorted(expected):
            info = z.getinfo(name)
            if info.is_dir() or info.file_size > 2 * 1024**3:
                raise ValueError("Invalid baseline artifact size")
            with z.open(info) as src, (dest / name).open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)


def import_baseline():
    fields = "isDraft,assets,tagName"
    prev = probe("release", "view", TAG, "--repo", REPO, "--json", fields)
    if prev and not prev["isDraft"]:
        names = {a["name"] for a in prev["assets"]}
        if {IMAGE, "SHA256SUMS", "build-info.txt", "SDK-SHA256SUMS"} <= names and any(n.endswith("_sdk-buildroot.tar.gz") for n in names):
            print("Baseline already imported.")
            return
        raise RuntimeError("Existing baseline release is incomplete; inspect it before retrying.")
    with tempfile.TemporaryDirectory(prefix="thingy-baseline-") as work:
        work = Path(work)
        for aid, digest, kind in ARTIFACTS:
            archive = work / (kind + ".zip")
            print("Downloading verified existing", kind, "(no compilation)...", flush=True)
            with archive.open("wb") as f:
                subprocess.run(["gh", "api", f"repos/{UPSTREAM}/actions/artifacts/{aid}/zip"],
                               cwd=ROOT, stdout=f, check=True)
            if sha(archive) != digest:
                raise ValueError("GitHub artifact ZIP digest does not match the known build.")
            extract_artifact(archive, work / kind, kind)
            archive.unlink()
        img, sdk = work / "image", work / "sdk"
        expected = (img / "SHA256SUMS").read_text().split()
        if expected != [sha(img / IMAGE), IMAGE]:
            raise ValueError("Baseline image checksum mismatch.")
        if f"firmware={BASELINE}" not in (img / "build-info.txt").read_text().splitlines():
            raise ValueError("Wrong baseline commit.")
        sdk_file = next(sdk.glob("*_sdk-buildroot.tar.gz"))
        (sdk / "SDK-SHA256SUMS").write_bytes(f"{sha(sdk_file)}  {sdk_file.name}\n".encode())
        assets = [img / IMAGE, img / "SHA256SUMS", img / "build-info.txt", sdk_file, sdk / "SDK-SHA256SUMS"]
        print("Uploading previously public build inputs to your own repository...", flush=True)
        if prev:
            gh("release", "upload", TAG, *assets, "--repo", REPO, "--clobber")
        else:
            gh("release", "create", TAG, *assets, "--repo", REPO, "--target", BASELINE,
               "--draft", "--prerelease", "--latest=false", "--title", "Thingy verified build inputs",
               "--notes", "Imported verified public upstream build image and SDK from run " + RUN)
        gh("release", "edit", TAG, "--repo", REPO, "--draft=false", "--latest=false")


def setup():
    if not shutil.which("gh") or not shutil.which("git"):
        raise RuntimeError("Git and GitHub CLI must be installed.")
    user = gh("api", "user", "--jq", ".login", capture=True).decode().strip()
    if user.casefold() != "PepaAp".casefold():
        raise RuntimeError("Sign into GitHub CLI as PepaAp first; current account: " + user)
    branch = run("git", "branch", "--show-current", capture=True).decode().strip()
    if branch != BRANCH or run("git", "status", "--porcelain", capture=True).strip():
        raise RuntimeError("Run from the clean personal-repository bundle checkout.")
    signer = runpy.run_path(str(ROOT / "thingy-os/sign-update.py"))
    if not signer["PRIVATE"].is_file() or not signer["PUBLIC"].is_file():
        raise RuntimeError("Recover the existing signing key first. Do not generate a replacement for the enrolled public key.")
    print("Repository:", REPO, "(public, like the existing firmware)")
    print("The original repository will not be modified. The existing signing key is retained.")
    if input("Type CREATE to initialize your repository: ").strip() != "CREATE":
        return
    repo = probe("api", "repos/" + REPO)
    if repo is None:
        gh("repo", "create", REPO, "--public", "--description", "Thingy OS and firmware")
        repo = probe("api", "repos/" + REPO)
    if not repo or repo.get("private") or not repo.get("permissions", {}).get("admin") or repo["owner"]["login"].casefold() != user.casefold():
        raise RuntimeError("Expected your own public repository with admin permissions.")
    # No force push. A non-fast-forward or unrelated existing repo stops safely.
    origin = "https://github.com/" + REPO + ".git"
    run("git", "remote", "set-url", "origin", origin)
    if b"upstream" not in run("git", "remote", capture=True).splitlines():
        run("git", "remote", "add", "upstream", "https://github.com/" + UPSTREAM + ".git")
    run("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
        "push", "--set-upstream", "origin", BRANCH)
    gh("repo", "edit", REPO, "--default-branch", BRANCH)
    # First push does not build the OS or sign before bootstrapping is complete.
    import_baseline()
    if signer["configure_ci"]() is not True:
        raise RuntimeError("Signing authorization cancelled; rerun setup when ready.")
    gh("variable", "set", "THINGY_SDK_RUN_ID", "--repo", REPO, "--body", RUN)
    gh("variable", "set", "THINGY_RELEASE_READY", "--repo", REPO, "--body", "true")
    version = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "thingy/Cargo.toml").read_text(), re.M).group(1)
    gh("workflow", "run", "thingy-app-release.yml", "--repo", REPO, "--ref", BRANCH,
       "-f", "sdk_run_id=" + RUN, "-f", "version=" + version)
    print("Initialized:", "https://github.com/" + REPO)
    print("First automatic release:", "https://github.com/" + REPO + "/actions")
    print("Your existing device still needs the one-time update-feed migration.")


if __name__ == "__main__":
    try:
        setup()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
        print("Stopped:", e, file=sys.stderr)
        sys.exit(1)
