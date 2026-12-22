#!/usr/bin/env python3
"""Real OpenSSL verification and isolated staging/rollback tests; no reboot or disk writes."""
import hashlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

OS=Path(__file__).resolve().parents[1]
UPDATER=OS/"board/zero2w/overlay/usr/libexec/thingy-updater"


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.disk=self.root/"data"
        self.run=self.root/"run"
        self.demo=self.root/"demo"
        for path in (self.disk,self.run,self.demo):
            path.mkdir()
        self.m=runpy.run_path(str(UPDATER))
        self.g=self.m["verify_manifest"].__globals__
        self.patch=patch.dict(self.g,ROOT=self.disk,RUN=self.run,DEMO=self.demo,KEY=self.disk/"release-public.pem")
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.private=self.root/"private.pem"
        self.public=self.demo/"public.pem"
        subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(self.private)],check=True)
        subprocess.run(["openssl","pkey","-in",str(self.private),"-pubout","-out",str(self.public)],check=True)

    def signed(self, seq=1, malicious=None):
        archive=self.demo/f"thingy-app-{seq}.tar.gz"
        files={
            "bin/thingy":b"\x7fELF\x02\x01"+b"\0"*12+b"\xb7\x00",
            "assets/runtime/dashboard.png":b"png",
            "assets/runtime/appearance/dark-en/dashboard.png":b"png",
            "tools/config_server.py":b"print(1)",
            "tools/spotify_api.py":b"print(1)",
            "tools/editor/index.html":b"html",
        }
        with tarfile.open(archive,"w:gz") as tar:
            for name,data in files.items():
                member=tarfile.TarInfo(name);member.size=len(data)
                tar.addfile(member,io.BytesIO(data))
            if malicious:
                member=tarfile.TarInfo(malicious);member.size=1
                tar.addfile(member,io.BytesIO(b"x"))
        data={"schema":1,"product":"thingy-app-aarch64-v1","sequence":seq,"version":"test",
            "size":archive.stat().st_size,"sha256":hashlib.sha256(archive.read_bytes()).hexdigest(),"file":archive.name}
        raw=json.dumps(data).encode()
        manifest=self.demo/"manifest.json";manifest.write_bytes(raw)
        sig=self.demo/"manifest.sig"
        subprocess.run(["openssl","pkeyutl","-sign","-inkey",str(self.private),"-rawin","-in",str(manifest),"-out",str(sig)],check=True)
        return raw,sig.read_bytes(),data

    def test_signature_verified_and_tamper_rejected(self):
        raw,sig,data=self.signed()
        self.assertEqual(self.m["verify_manifest"](raw,sig,self.public),data)
        with self.assertRaises(subprocess.CalledProcessError):
            self.m["verify_manifest"](raw+b" ",sig,self.public)

    def test_signed_staging_and_successful_commit(self):
        raw,sig,data=self.signed()
        data=self.m["verify_manifest"](raw,sig,self.public)
        current=self.m["state_default"]()
        self.m["stage"](data,True)
        self.assertEqual(current["confirmed"],0)
        self.assertEqual(current["trial"],0)
        self.m["set_trial"](current,data)
        self.assertEqual(current["confirmed"],0)
        self.assertFalse(current["attempted"])
        self.assertFalse(self.m["prepare_boot"](current))
        self.assertTrue(current["attempted"])
        self.assertEqual((self.run/"active").read_text(),"1\n")
        self.assertTrue(self.m["confirm_trial"](current))
        self.assertEqual(current["confirmed"],1)
        self.assertEqual(self.m["load_state"](),current)

    def test_power_loss_and_failed_update_roll_back(self):
        _,_,data=self.signed()
        self.m["stage"](data,True)
        current=self.m["state_default"]()
        self.m["set_trial"](current,data)
        self.m["prepare_boot"](current)
        # Second boot before health confirmation rolls back without forgetting
        # the high-water mark, so the bad version cannot auto-loop.
        state=self.m["load_state"]()
        self.assertTrue(self.m["prepare_boot"](state))
        self.assertEqual((self.run/"active").read_text(),"0\n")
        self.assertEqual(state["highwater"],1)
        self.assertEqual(state["trial"],0)
        with self.assertRaises(ValueError):
            self.m["set_trial"](state,data)

    def test_previous_confirmed_release_preserved_on_failed_second_update(self):
        _,_,one=self.signed()
        self.m["stage"](one,True)
        state=self.m["state_default"]()
        self.m["set_trial"](state,one)
        self.m["prepare_boot"](state)
        self.m["confirm_trial"](state)
        _,_,two=self.signed(seq=2)
        self.m["stage"](two,True)
        self.m["set_trial"](state,two)
        self.m["prepare_boot"](state)
        self.m["rollback_trial"](state)
        self.m["prepare_boot"](state)
        self.assertEqual((self.run/"active").read_text(),"1\n")
        self.assertTrue(self.m["release_dir"](1).is_dir())
        self.assertEqual(state["highwater"],2)

    def test_reject_tampered_payload(self):
        _,_,data=self.signed()
        p=self.demo/data["file"]
        raw=p.read_bytes();p.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
        with self.assertRaises(ValueError):
            self.m["stage"](data,True)
        self.assertFalse(self.m["release_dir"](1).exists())

    def test_reject_traversal_even_with_valid_signature(self):
        _,_,data=self.signed(malicious="../escape")
        with self.assertRaises(ValueError):
            self.m["stage"](data,True)
        self.assertFalse((self.root/"escape").exists())

    def test_unsigned_remote_not_enabled(self):
        self.assertEqual(self.m["profile"](),(self.public,True))
        self.public.unlink()
        self.assertEqual(self.m["profile"](),(None,False))


if __name__=="__main__":
    unittest.main()
