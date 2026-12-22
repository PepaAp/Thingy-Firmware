#!/usr/bin/env python3
"""Local signing and physical trust enrollment for Thingy app updates.

Run on the owner's PC. Manual signing remains available. The optional
one-time CI setup authorizes GitHub Actions to sign successful branch builds
using a protected environment secret; the encrypted local backup stays local.
"""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile

REPO = "PepaAp/Thingy-Firmware"
FEED_TAG = "thingy-app-updates"
CI_ENV = "thingy-production"
CI_BRANCH = "rust-version-progress"
CI_SECRET = "THINGY_UPDATE_SIGNING_KEY"
CI_FINGERPRINT = "THINGY_UPDATE_KEY_SHA256"
KEY_DIR = Path.home() / ".thingy-update-signing"
PRIVATE = KEY_DIR / "private.pem"
PUBLIC = KEY_DIR / "thingy-update-public.pem"
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_UNPACKED = 144 * 1024 * 1024


def openssl_path():
    value = shutil.which("openssl")
    if value:
        return value
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        root = os.environ.get(env)
        if root:
            for git in (Path(root)/"Git", Path(root)/"Programs/Git"):
                for relative in ("mingw64/bin/openssl.exe", "usr/bin/openssl.exe"):
                    candidate = git / relative
                    if candidate.is_file():
                        return str(candidate)
    raise RuntimeError("OpenSSL not found. Use Git for Windows with OpenSSL, or install OpenSSL.")


def ssl(*args, capture=False):
    return subprocess.run([openssl_path(), *map(str, args)], check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def public_der():
    data = ssl("pkey", "-pubin", "-in", PUBLIC, "-outform", "DER", capture=True)
    if len(data) != 44 or not data.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("The public key is not Ed25519.")
    return data


def prepare_key():
    KEY_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not PRIVATE.exists():
        if PUBLIC.exists():
            raise ValueError("Public key exists but private key is missing. Restore your original key; do not generate a different one.")
        fd, tmp = tempfile.mkstemp(prefix=".private-", dir=KEY_DIR)
        os.close(fd)
        pending = Path(tmp)
        try:
            print("Create a passphrase for the encrypted signing key. Keep it private.")
            ssl("genpkey", "-algorithm", "ED25519", "-aes-256-cbc", "-out", pending)
            if PRIVATE.exists():
                raise RuntimeError("A private key already exists; refusing to overwrite it.")
            os.replace(pending, PRIVATE)
        finally:
            pending.unlink(missing_ok=True)
    if not PUBLIC.exists():
        fd, tmp = tempfile.mkstemp(prefix=".public-", dir=KEY_DIR)
        os.close(fd)
        pending = Path(tmp)
        try:
            ssl("pkey", "-in", PRIVATE, "-pubout", "-out", pending)
            os.replace(pending, PUBLIC)
        finally:
            pending.unlink(missing_ok=True)
    print("Public key fingerprint (SHA-256):", hashlib.sha256(public_der()).hexdigest())
    print("Public key:", PUBLIC)
    print("Your encrypted private key is in:", KEY_DIR)
    print("Back up the private key securely. Never put it in Git, an artifact, the SD card, or chat.")


def atomic(path, content):
    fd, filename = tempfile.mkstemp(prefix=".thingy-enroll-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


def enroll(boot, confirmed=False):
    if not PUBLIC.is_file():
        raise ValueError("Prepare your public key first.")
    public_der()
    cmd = boot / "cmdline.txt"
    original = cmd.read_bytes()
    text = original.decode("ascii").strip()
    if "\n" in text or "\r" in text:
        raise ValueError("Not a single-line Thingy boot command line.")
    tokens = text.split()
    if "root=/dev/mmcblk0p2" not in tokens or "brcmfmac.feature_disable=0x282000" not in tokens:
        raise ValueError("This does not look like the tested Thingy OS boot partition.")
    destination = boot / "thingy-update-public.pem"
    public = PUBLIC.read_bytes()
    if destination.exists() and destination.read_bytes() != public:
        raise ValueError("A different public key already exists on this card; refusing to replace it.")
    print("Thingy boot partition:", boot.resolve())
    print("Only the PUBLIC key and the enrollment boot flag will be written.")
    if not confirmed and input("Type YES to enroll this key: ").strip() != "YES":
        print("Cancelled.")
        return False
    backup = boot / "thingy-cmdline-before-enroll.txt"
    if not backup.exists():
        with backup.open("xb") as file:
            file.write(original)
            file.flush()
            os.fsync(file.fileno())
    if not destination.exists():
        atomic(destination, public)
    if "thingy.enroll_update_key=1" not in tokens:
        atomic(cmd, (text + " thingy.enroll_update_key=1\n").encode("ascii"))
    print("Public key prepared. Eject the card safely and boot Thingy.")
    print("No reflashing occurs. Thingy enrolls the public key on boot.")
    return True


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def allowed(name):
    return name in ("bin/thingy", "LICENSE", "tools/config_server.py", "tools/spotify_api.py") or any(
        name.startswith(prefix) for prefix in ("assets/runtime/", "assets/custom/", "assets/fonts/", "tools/editor/", "pc/"))


def check_package(folder):
    manifest = folder / "manifest.json"
    if not manifest.is_file() or manifest.stat().st_size > 4096:
        raise ValueError("Missing or oversized manifest.json.")
    m = json.loads(manifest.read_bytes())
    if not isinstance(m, dict) or set(m) != {"schema", "product", "sequence", "version", "size", "sha256", "file"}:
        raise ValueError("Invalid manifest schema.")
    if m["schema"] != 1 or m["product"] != "thingy-app-aarch64-v1":
        raise ValueError("Unexpected update target.")
    if type(m["sequence"]) is not int or not 1 <= m["sequence"] <= 2147483647:
        raise ValueError("Invalid sequence.")
    if not isinstance(m["version"], str) or not re.fullmatch(r"[A-Za-z0-9._ -]{1,48}", m["version"]):
        raise ValueError("Invalid version.")
    if m["file"] != f"thingy-app-{m['sequence']}.tar.gz":
        raise ValueError("Unexpected archive filename.")
    if type(m["size"]) is not int or not 0 < m["size"] <= MAX_ARCHIVE:
        raise ValueError("Invalid archive size.")
    payload = folder / m["file"]
    if payload.stat().st_size != m["size"] or sha(payload) != m["sha256"]:
        raise ValueError("Archive size or SHA-256 does not match manifest.")
    seen = set()
    total = 0
    with tarfile.open(payload, "r:gz") as archive:
        for i, member in enumerate(archive):
            name = member.name
            path = PurePosixPath(name)
            if i >= 3000 or not member.isfile() or path.is_absolute() or ".." in path.parts or str(path) != name or name in seen or not allowed(name):
                raise ValueError("Unsafe update package member.")
            total += member.size
            if total > MAX_UNPACKED:
                raise ValueError("Update package exceeds the unpacked limit.")
            seen.add(name)
            if name == "bin/thingy":
                header = archive.extractfile(member).read(20)
                if len(header) != 20 or header[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", header, 18)[0] != 183:
                    raise ValueError("The binary is not ARM64 ELF.")
    required = {"bin/thingy", "assets/runtime/dashboard.png",
                "assets/runtime/appearance/dark-en/dashboard.png",
                "tools/config_server.py", "tools/spotify_api.py", "tools/editor/index.html"}
    if not required <= seen:
        raise ValueError("Package is missing required application files.")
    return manifest, payload, m


def sign_package(folder, approval=False):
    if not PRIVATE.is_file() or not PUBLIC.is_file():
        raise RuntimeError("Prepare your signing key first.")
    manifest, payload, m = check_package(folder)
    print("\nRelease version:", m["version"])
    print("Sequence:", m["sequence"])
    print("Package SHA-256:", m["sha256"])
    info = folder / "build-info.txt"
    if info.is_file() and info.stat().st_size <= 4096:
        print(info.read_text("utf-8").strip())
    print("Sign only the artifact downloaded from your own trusted GitHub Actions run.")
    if not approval and input("Type the release version to approve signing: ").strip() != m["version"]:
        print("Cancelled.")
        return False
    fd, tmp = tempfile.mkstemp(prefix=".manifest-", dir=folder)
    os.close(fd)
    pending = Path(tmp)
    try:
        ssl("pkeyutl", "-sign", "-inkey", PRIVATE, "-rawin", "-in", manifest, "-out", pending)
        if pending.stat().st_size != 64:
            raise ValueError("Unexpected signature size.")
        ssl("pkeyutl", "-verify", "-pubin", "-inkey", PUBLIC, "-rawin", "-in", manifest, "-sigfile", pending)
        os.replace(pending, folder / "manifest.sig")
    finally:
        pending.unlink(missing_ok=True)
    print("\nSignature verified. Publish only these three release assets:")
    print(payload)
    print(manifest)
    print(folder / "manifest.sig")
    return True


def publish(folder):
    manifest, payload, m = check_package(folder)
    signature = folder / "manifest.sig"
    if signature.stat().st_size != 64:
        raise ValueError("Missing or invalid signature.")
    ssl("pkeyutl", "-verify", "-pubin", "-inkey", PUBLIC, "-rawin", "-in", manifest, "-sigfile", signature)
    gh = shutil.which("gh")
    print("Public update feed: https://github.com/" + REPO + "/releases/tag/" + FEED_TAG)
    if not gh:
        print("GitHub CLI (gh) is not installed. Use GitHub Releases to upload the three signed assets manually.")
        print("For the first release, create tag:", FEED_TAG)
        print("Create release: https://github.com/" + REPO + "/releases/new")
        return
    if input("Type PUBLISH to publish version %s to the public GitHub feed: " % m["version"]).strip() != "PUBLISH":
        print("Publication cancelled; signed files are still available.")
        return
    subprocess.run([gh, "auth", "status"], check=True)
    exists = subprocess.run([gh, "release", "view", FEED_TAG, "--repo", REPO],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if not exists:
        subprocess.run([gh, "release", "create", FEED_TAG, str(payload), str(manifest), str(signature),
                        "--repo", REPO, "--target", "rust-version-progress",
                        "--title", "Thingy signed app updates",
                        "--notes", "Signed application update feed for Thingy OS."], check=True)
    else:
        # Upload the payload first. A transient metadata/signature mismatch
        # while replacing them is rejected by the device verifier.
        subprocess.run([gh, "release", "upload", FEED_TAG, str(payload), "--repo", REPO, "--clobber"], check=True)
        subprocess.run([gh, "release", "upload", FEED_TAG, str(manifest), str(signature), "--repo", REPO, "--clobber"], check=True)
    print("Published. On Thingy, open Updates and tap Check for updates.")


def configure_ci():
    """Configure one restricted Actions environment, without printing a key."""
    if not PRIVATE.is_file() or not PUBLIC.is_file():
        raise ValueError("Create or recover your existing signing key first (option 1).")
    gh=shutil.which("gh")
    if not gh:
        raise RuntimeError("Install GitHub CLI (winget install --id GitHub.cli), reopen PowerShell, and run gh auth login first.")
    subprocess.run([gh,"auth","status"],check=True)
    der=public_der()
    fingerprint=hashlib.sha256(der).hexdigest()
    print("Repository:",REPO)
    print("Publishing branch:",CI_BRANCH)
    print("Public key fingerprint:",fingerprint)
    print("This grants trusted GitHub Actions workflow code access to your signing key.")
    print("Keep repository write/admin access restricted to trusted maintainers.")
    if input("Type AUTHORIZE GITHUB to enable automatic release signing: ").strip()!="AUTHORIZE GITHUB":
        print("Cancelled. No credentials were uploaded.")
        return False
    endpoint="repos/"+REPO+"/environments/"+CI_ENV
    def api(path,method="GET",data=None,missing=False):
        args=[gh,"api","--method",method,path]
        content=None
        if data is not None:
            args+=["--input","-"];content=json.dumps(data).encode()
        proc=subprocess.run(args,input=content,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
        if proc.returncode:
            if missing and b"HTTP 404" in proc.stderr:return None
            raise RuntimeError("GitHub environment request failed: " + proc.stderr.decode(errors="replace").strip()[:500])
        return json.loads(proc.stdout or b"{}")
    env=api(endpoint,missing=True)
    if env is None or not env.get("deployment_branch_policy"):
        # Never remove review/wait/protection rules from an existing environment.
        if env and env.get("protection_rules"):
            raise RuntimeError("The signing environment has existing protection rules. Configure its branch policy manually.")
        api(endpoint,"PUT",{"deployment_branch_policy":{"protected_branches":False,"custom_branch_policies":True}})
        env=api(endpoint)
    policy=env.get("deployment_branch_policy") or {}
    if not policy.get("custom_branch_policies") or policy.get("protected_branches"):
        raise RuntimeError("Restrict the thingy-production environment to the rust-version-progress branch in GitHub Settings first.")
    policies=api(endpoint+"/deployment-branch-policies").get("branch_policies",[])
    if not policies:
        api(endpoint+"/deployment-branch-policies","POST",{"name":CI_BRANCH,"type":"branch"})
        policies=api(endpoint+"/deployment-branch-policies").get("branch_policies",[])
    if len(policies)!=1 or policies[0].get("name")!=CI_BRANCH or policies[0].get("type","branch")!="branch":
        raise RuntimeError("The signing environment must allow only the rust-version-progress branch. Review its deployment policies.")
    for rule in env.get("protection_rules",[]):
        if rule.get("type")!="branch_policy":
            raise RuntimeError("The environment has additional protection rules. Keep them if you want approval; review in GitHub Settings before automatic setup.")
    print("Enter your existing signing-key passphrase. It is not uploaded.")
    clear=ssl("pkey","-in",PRIVATE,"-outform","PEM",capture=True)
    try:
        # Confirm the existing physical trust key matches before delegation.
        exported=subprocess.run([openssl_path(),"pkey","-pubout","-outform","DER"],
            input=clear,stdout=subprocess.PIPE,check=True).stdout
        if exported!=der:raise ValueError("Private and enrolled public keys do not match.")
        subprocess.run([gh,"variable","set",CI_FINGERPRINT,"--repo",REPO,"--env",CI_ENV,"--body",fingerprint],check=True)
        # Secret is encrypted by GitHub CLI and submitted via stdin, not an
        # argument, plaintext disk file, chat, clipboard, or the Git repository.
        subprocess.run([gh,"secret","set",CI_SECRET,"--repo",REPO,"--env",CI_ENV],input=clear,check=True)
    finally:
        del clear
    print("Automatic signing configured. Push changes to "+CI_BRANCH+" to publish updates.")
    print("Keep your encrypted backup. To disable signing, remove "+CI_SECRET+" from "+CI_ENV+".")
    return True

def path_input(prompt):
    return Path(input(prompt).strip().strip('"')).expanduser()


def main():
    print("\nThingy Update Signing\n")
    print("1. Generate or recover the signing PUBLIC key (one-time)")
    print("2. Enroll the public key on the Thingy OS SD card (one-time)")
    print("3. Sign a downloaded unsigned update package")
    print("4. Publish an already signed update package")
    print("5. Enable automatic GitHub signing and publishing (one-time)")
    option = input("Choose 1–5: ").strip()
    if option == "1":
        prepare_key()
    elif option == "2":
        enroll(path_input("Thingy boot drive path (for example E:\\): "))
    elif option == "3":
        folder = path_input("Extracted update artifact folder: ")
        if sign_package(folder):
            if input("Publish now using GitHub CLI if available? [y/N]: ").lower().strip() == "y":
                publish(folder)
    elif option == "4":
        publish(path_input("Signed update folder: "))
    elif option == "5":
        configure_ci()
    else:
        print("Nothing changed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as err:
        print("Stopped:", err, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("Cancelled.", file=sys.stderr)
        sys.exit(1)
