#!/usr/bin/env python3
"""Exercise setup without touching a real Wi-Fi network or device filesystem."""
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
OS = REPO / "thingy-os/board/zero2w/overlay/usr/libexec"
os.environ["THINGY_ASSETS"] = str(REPO / "thingy/assets/runtime")
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_RENDER_DRIVER"] = "software"


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / "config"
        self.env = patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.ui = runpy.run_path(str(OS / "thingy-setup"))
        self.net = runpy.run_path(str(OS / "thingy-setup-network"))

    def test_scan_parser(self):
        self.assertEqual(self.net["split_nm"](r"*:Home\:WiFi\\5:WPA2:78"), ["*", "Home:WiFi\\5", "WPA2", "78"])
        with patch.dict(self.net["scan"].__globals__, nm=lambda *a, **k:
                        "*:Home:WPA2:80\n:Home:WPA2:90\n:Guest:--:62\n:Biz:WPA2 802.1X:70\n:Hidden::50\n"):
            rows = self.net["scan"]()
        self.assertEqual(rows[0], {"ssid": "Home", "mode": "wpa2", "signal": 80, "active": True})
        self.assertIn("unsupported", [r["mode"] for r in rows])

    def test_key_derivation_and_validation(self):
        p = self.net["profile_text"]("IEEE", "password", "wpa2", "id", True)
        self.assertIn("psk=f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e", p)
        self.assertNotIn("password", p)
        self.assertIn("ssid=73;69;69;69;", p)
        self.assertIn("autoconnect=true", p)
        with self.assertRaises(ValueError):
            self.net["profile_text"]("test\n[connection]", "password", "wpa2", "id", True)
        with self.assertRaises(ValueError):
            self.net["profile_text"]("test", "short", "wpa2", "id", True)
        self.assertNotIn("psk=", self.net["profile_text"]("Guest", "", "open", "id", False))

    def test_broker_schema(self):
        self.assertFalse(self.net["dispatch"]({"op": "shell", "command": "id"})["ok"])
        self.assertFalse(self.net["dispatch"]({"op": "scan", "command": "id"})["ok"])
        self.assertFalse(self.net["dispatch"]({"op": "connect", "ssid": "a", "mode": "wpa2", "password": "no"})["ok"])

    def test_connection_commit_and_rollback(self):
        n = self.net
        glob = n["connect"].__globals__
        profiles = Path(self.temp.name)
        calls = []
        def nm(*args, **kwargs):
            calls.append(args)
            if args[:2] == ("-t", "-f"):
                return next(iter(profiles.glob("setup-*.nmconnection"))).stem.removeprefix("setup-") + ":wlan0\n"
            return ""
        with patch.dict(glob, {"PROFILES": profiles, "nm": nm, "connected": lambda: True}):
            self.assertTrue(n["connect"]("IEEE", "password", "wpa2")["ok"])
        path, = profiles.glob("setup-*.nmconnection")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("autoconnect=true", path.read_text())
        self.assertNotIn("password", repr(calls))
        path.unlink()
        with patch.dict(glob, {"PROFILES": profiles, "nm": nm, "connected": lambda: False}):
            with self.assertRaises(ValueError):
                n["connect"]("IEEE", "password", "wpa2")
        self.assertFalse(list(profiles.glob("setup-*.nmconnection")))

    def test_touch_flow_and_persistence(self):
        wizard = self.ui["Wizard"]()
        def fake_work(op, **args):
            wizard.busy = True
        wizard.work = fake_work
        wizard.draw()
        wizard.tap(400, 270)  # Czech
        self.assertEqual(wizard.prefs["language"], "cs")
        self.assertEqual(wizard.page, "network")
        wizard.result.put(("scan", {"ok": True, "networks": [{"ssid": "Thingy test", "mode": "wpa2", "signal": 80, "active": False}]}))
        wizard.poll()
        wizard.draw()
        wizard.tap(400, 171)
        self.assertEqual(wizard.page, "password")
        wizard.draw()
        wizard.tap(69, 204)  # 1
        self.assertEqual(wizard.password, "1")
        wizard.append("2345678")
        wizard.draw()
        wizard.tap(650, 445)
        self.assertTrue(wizard.busy)
        wizard.result.put(("connect", {"ok": False, "error": "connection_failed"}))
        wizard.poll()
        self.assertTrue(wizard.error)
        wizard.connect()
        wizard.result.put(("connect", {"ok": True}))
        wizard.poll()
        self.assertEqual(wizard.page, "zone")
        self.assertEqual(wizard.password, "")
        wizard.draw()
        wizard.tap(200, 145)
        self.assertEqual(wizard.prefs["timezone"], "Europe/Prague")
        wizard.draw()
        wizard.tap(400, 315)
        self.assertTrue(wizard.completed)
        self.assertEqual(self.ui["prefs_load"]()["language"], "cs")
        self.assertEqual(self.ui["prefs_load"]()["timezone"], "Europe/Prague")
        self.assertTrue((self.config / "thingy/setup.done").is_file())
        self.assertNotIn("12345678", (self.config / "thingy/preferences.json").read_text())

    def test_idle_heartbeat_and_recovery(self):
        wizard = self.ui["Wizard"]()
        ticks = [0.0]
        repaints = []
        uploads = []
        class Display:
            def show(self, image):
                uploads.append(ticks[0])
            def repaint(self):
                repaints.append(ticks[0])
            def events(self):
                return []
        def sleep(seconds):
            ticks[0] += seconds
        rc = wizard.run(Display(), clock=lambda: ticks[0], sleep=sleep)
        self.assertEqual(rc, 2)
        self.assertEqual(len(uploads), 1)
        self.assertGreater(len([x for x in repaints if x < 2]), 50)
        self.assertGreater(len([x for x in repaints if 10 <= x < 11]), 3)
        self.assertLess(len([x for x in repaints if 10 <= x < 11]), 7)
        self.assertFalse(wizard.completed)
        self.assertFalse((self.config / "thingy/setup.done").exists())

    def test_initial_tap_does_not_wait_for_idle_timeout(self):
        wizard = self.ui["Wizard"]()
        ticks = [0.0]
        frames = []
        wizard.work = lambda *a, **k: None
        class Display:
            def show(self, image):
                frames.append(wizard.page)
            def repaint(self):
                pass
            def events(self):
                if ticks[0] == 0:
                    return [("tap", (400, 200))]
                if ticks[0] > 65:
                    return [("quit", None)]
                return []
        def sleep(seconds):
            ticks[0] += seconds
        rc = wizard.run(Display(), clock=lambda: ticks[0], sleep=sleep)
        self.assertEqual(rc, 1)
        self.assertEqual(frames[:2], ["language", "network"])
        self.assertGreater(ticks[0], 65)

    def test_report_contains_only_fixed_status(self):
        report = runpy.run_path(str(OS / "thingy-setup-report"))
        runtime = Path(self.temp.name)
        (runtime / "setup-heartbeat").write_text("password 123\n")
        (runtime / "setup-result").write_text("exit-2\n")
        (runtime / "boot-profile.log").write_text("secret-password\nFirst frame: 500ms\n")
        result = report["snapshot"](runtime, os.getuid())
        self.assertEqual(result, "setup_phase=password setup_result=exit-2 dashboard_first_frame=yes")
        (runtime / "setup-heartbeat").unlink()
        (runtime / "setup-heartbeat").symlink_to(runtime / "boot-profile.log")
        self.assertIn("setup_phase=unavailable", report["snapshot"](runtime, os.getuid()))
        self.assertNotIn("secret-password", result)

    def test_sdl_and_all_screens(self):
        wizard = self.ui["Wizard"]()
        display = self.ui["SDL"](False)
        try:
            wizard.networks = [{"ssid": "A:B \\ Home", "mode": "wpa2", "signal": 77, "active": False}]
            wizard.network = wizard.networks[0]
            for lang in self.ui["LANGS"]:
                wizard.prefs["language"] = lang
                for page in ("language", "network", "password", "zone", "finish"):
                    wizard.page = page
                    im = wizard.draw()
                    self.assertEqual(im.size, (800,480))
                    display.show(im)
        finally:
            display.close()


if __name__ == "__main__":
    unittest.main()
