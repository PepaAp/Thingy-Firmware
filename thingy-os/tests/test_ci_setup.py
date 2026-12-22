#!/usr/bin/env python3
"""Verify one-time GitHub delegation sends the key via stdin only."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest
from unittest.mock import patch

OS=Path(__file__).resolve().parents[1]
class SetupTest(unittest.TestCase):
    def test_environment_and_secret_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp);key=path/"private.pem";public=path/"public.pem"
            subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",str(key)],check=True)
            subprocess.run(["openssl","pkey","-in",str(key),"-pubout","-out",str(public)],check=True)
            sign=runpy.run_path(str(OS/"sign-update.py"));g=sign["configure_ci"].__globals__
            real_run=subprocess.run;environment=None;policies=[];secret_inputs=[]
            def run(args,*pargs,**kwargs):
                nonlocal environment
                if args[0]!="fake-gh":return real_run(args,*pargs,**kwargs)
                if args[1:3]==["auth","status"]:return subprocess.CompletedProcess(args,0)
                if args[1]=="api":
                    method=args[args.index("--method")+1];endpoint=args[4]
                    payload=json.loads(kwargs["input"]) if kwargs.get("input") else None
                    if endpoint.endswith("/deployment-branch-policies"):
                        if method=="POST":policies.append(payload)
                        return subprocess.CompletedProcess(args,0,json.dumps({"branch_policies":policies}).encode(),b"")
                    if method=="PUT":
                        environment={"deployment_branch_policy":payload["deployment_branch_policy"],"protection_rules":[]}
                    if environment is None:return subprocess.CompletedProcess(args,1,b"",b"HTTP 404")
                    return subprocess.CompletedProcess(args,0,json.dumps(environment).encode(),b"")
                if args[1:3]==["variable","set"]:
                    self.assertIn("thingy-production",args)
                    self.assertEqual(len(args[args.index("--body")+1]),64)
                elif args[1:3]==["secret","set"]:
                    self.assertIn("thingy-production",args)
                    self.assertIn("THINGY_UPDATE_SIGNING_KEY",args)
                    self.assertNotIn("--body",args)
                    self.assertNotIn("PRIVATE KEY"," ".join(args))
                    secret_inputs.append(kwargs["input"])
                else:raise AssertionError(args)
                return subprocess.CompletedProcess(args,0)
            with patch.dict(g,PRIVATE=key,PUBLIC=public),patch("shutil.which",side_effect=lambda name:"fake-gh" if name=="gh" else "/usr/bin/openssl"),patch("builtins.input",return_value="AUTHORIZE GITHUB"),patch("subprocess.run",side_effect=run):
                sign["configure_ci"]()
            self.assertEqual(policies,[{"name":"rust-version-progress","type":"branch"}])
            self.assertEqual(len(secret_inputs),1)
            self.assertTrue(secret_inputs[0].startswith(b"-----BEGIN PRIVATE KEY-----"))

if __name__=="__main__":unittest.main()
