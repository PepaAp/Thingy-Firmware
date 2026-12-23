#!/usr/bin/env python3
"""Offline automated release tests: no network or real owner credentials."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import struct
import shutil
import zipfile
import tarfile
import subprocess
import tempfile
import unittest
from unittest.mock import patch

OS=Path(__file__).resolve().parents[1]
REPO=OS.parent
COMMIT="a"*40
VERSION="0.11.6"
NUMBER=44

class CIRelease(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.ci=runpy.run_path(str(OS/"ci-release.py"))
        self.g=self.ci["sign"].__globals__
        self.ci["main"].__globals__.update(self.g)
        self.folder=self.root/"artifact"
        self.key=self.root/"private.pem"
        self.pub=self.root/"public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(self.key)],check=True)
        subprocess.run(["openssl","pkey","-in",str(self.key),"-pubout","-out",str(self.pub)],check=True)
        self.fp=self.ci["fingerprint"](self.pub)
        bin=self.root/"thingy"
        bin.write_bytes(b"\x7fELF\x02\x01"+b"\0"*12+struct.pack("<H",183))
        # Assemble a synthetic compiled companion in an isolated source tree.
        source=self.root/"source";source.mkdir()
        (source/"assets").symlink_to(REPO/"thingy"/"assets",target_is_directory=True)
        (source/"tools").symlink_to(REPO/"thingy"/"tools",target_is_directory=True)
        shutil.copyfile(REPO/"LICENSE",source/"LICENSE")
        (source/"pc").mkdir()
        self.compiled=b"MZ"+b"test compiled companion"
        with zipfile.ZipFile(source/"pc"/"Thingy-Windows-Companion.zip","w") as archive:
            archive.writestr("README.txt","Thingy Windows Companion "+VERSION+"\n")
            archive.writestr("Thingy-Companion.exe",self.compiled)
        subprocess.run(["python3",str(OS/"package-update.py"),"--binary",str(bin),
            "--source",str(source),"--output",str(self.folder),"--sequence",str(1000000+NUMBER),
            "--version",VERSION],check=True,stdout=subprocess.DEVNULL)
        (self.folder/"build-info.txt").write_text("source_commit="+COMMIT+"\nversion="+VERSION+"\n")
    def test_pc_package_contains_only_download(self):
        with tarfile.open(self.folder/f"thingy-app-{1000000+NUMBER}.tar.gz","r:gz") as payload:
            self.assertEqual([n for n in payload.getnames() if n.startswith("pc/")],["pc/Thingy-Windows-Companion.zip"])
    def signed(self):
        with patch.dict(os.environ,THINGY_UPDATE_SIGNING_KEY=self.key.read_text()):
            self.ci["sign"](self.folder,COMMIT,NUMBER,VERSION,self.fp)
            self.assertNotIn("THINGY_UPDATE_SIGNING_KEY",os.environ)
        self.assertEqual((self.folder/"manifest.sig").stat().st_size,64)
        self.assertFalse(any("private" in p.name for p in self.folder.iterdir()))
    def test_device_accepts_and_latest_snapshot_stages(self):
        self.signed()
        u=runpy.run_path(str(OS/"board/zero2w/overlay/usr/libexec/thingy-updater"))
        disk=self.root/"data";disk.mkdir()
        run=self.root/"run";run.mkdir()
        with patch.dict(u["verify_manifest"].__globals__,ROOT=disk,RUN=run,KEY=self.pub,DEMO=self.folder):
            m=u["verify_manifest"]((self.folder/"manifest.json").read_bytes(),
                (self.folder/"manifest.sig").read_bytes(),self.pub)
            u["stage"](m,True)
            state=u["state_default"]()
            # A device on the factory release can jump straight to sequence 1000044.
            u["set_trial"](state,m)
            u["prepare_boot"](state)
            self.assertTrue(u["confirm_trial"](state))
            self.assertEqual(state["confirmed"],1000044)
    def test_reject_wrong_authorized_key(self):
        with patch.dict(os.environ,THINGY_UPDATE_SIGNING_KEY=self.key.read_text()):
            with self.assertRaises(ValueError):
                self.ci["sign"](self.folder,COMMIT,NUMBER,VERSION,"0"*64)
        self.assertFalse((self.folder/"manifest.sig").exists())
    def test_reject_wrong_commit(self):
        with self.assertRaises(ValueError):self.ci["validate_run"](self.folder,"b"*40,NUMBER,VERSION)
    def test_first_publish_draft_then_public(self):
        self.signed()
        calls=[]
        with patch.dict(self.g,view_release=lambda:None,gh=lambda *args,**kw:calls.append(args)):
            self.assertTrue(self.ci["publish"](self.folder,COMMIT,NUMBER,VERSION,self.fp))
        self.assertEqual(calls[0][:3],("release","create","thingy-app-updates"))
        self.assertIn("--draft",calls[0])
        asset=self.folder/f"Thingy-Companion-v{VERSION}.exe"
        self.assertIn(asset,calls[0])
        self.assertEqual(asset.read_bytes(),self.compiled)
        self.assertEqual(calls[1][:3],("release","edit","thingy-app-updates"))
        self.assertIn("--draft=false",calls[1])
    def test_existing_feed_publishes_companion(self):
        self.signed();calls=[]
        with patch.dict(self.g,view_release=lambda:{"isDraft":True,"assets":[]},gh=lambda *args,**kw:calls.append(args)):
            self.assertTrue(self.ci["publish"](self.folder,COMMIT,NUMBER,VERSION,self.fp))
        asset=self.folder/f"Thingy-Companion-v{VERSION}.exe"
        self.assertIn(asset,calls[0])
        self.assertEqual(asset.read_bytes(),self.compiled)
        self.assertEqual(calls[2][3].name,"manifest.json")
    def test_reject_mislabeled_companion(self):
        payload=self.folder/f"thingy-app-{1000000+NUMBER}.tar.gz"
        with self.assertRaises(ValueError):
            self.ci["companion_asset"](self.folder,payload,"0.99.0")
    def test_stale_job_cannot_overwrite(self):
        self.signed()
        current={"isDraft":False,"assets":[{"name":"manifest.json"},{"name":"manifest.sig"}]}
        calls=[]
        def fake_gh(*args,**kwargs):
            calls.append(args)
            self.assertEqual(args[:2],("release","download"))
            target=Path(args[args.index("--dir")+1])
            (target/"manifest.json").write_bytes((self.folder/"manifest.json").read_bytes())
            (target/"manifest.sig").write_bytes((self.folder/"manifest.sig").read_bytes())
        with patch.dict(self.g,view_release=lambda:current,gh=fake_gh):
            self.assertFalse(self.ci["publish"](self.folder,COMMIT,NUMBER,VERSION,self.fp))
        self.assertEqual(len(calls),1)

if __name__=="__main__":unittest.main()
