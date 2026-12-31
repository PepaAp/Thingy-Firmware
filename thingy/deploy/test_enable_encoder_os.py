import tempfile
import unittest
from pathlib import Path
import importlib.util
import subprocess

spec = importlib.util.spec_from_file_location("encoder", Path(__file__).with_name("enable-encoder-os.py"))
encoder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(encoder)

class EncoderMigration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.boot = Path(self.temp.name)
        self.original = b"console=tty1 root=/dev/mmcblk0p2 rootwait ro rootfstype=ext4 loglevel=4\n"
        (self.boot / "cmdline.txt").write_bytes(self.original)
        (self.boot / "config.txt").write_text("kernel=Image\n")
        (self.boot / "Image").touch()

    def tearDown(self):
        self.temp.cleanup()

    def test_prepare_and_restore(self):
        encoder.prepare(self.boot)
        self.assertEqual((self.boot / encoder.BACKUP).read_bytes(), self.original)
        prepared = (self.boot / "cmdline.txt").read_text()
        self.assertIn("init=/bin/sh -- -c", prepared)
        self.assertIn(encoder.SCRIPT, prepared)
        self.assertLess(len(prepared), 1024)
        subprocess.run(["sh", "-n", str(self.boot / encoder.SCRIPT)], check=True)
        subprocess.run(["sh", "-n", "-c", encoder.BOOTSTRAP], check=True)
        with self.assertRaises(ValueError): encoder.prepare(self.boot)
        encoder.restore(self.boot)
        self.assertEqual((self.boot / "cmdline.txt").read_bytes(), self.original)

    def test_refuses_wrong_system_without_writes(self):
        wrong = self.original.replace(b"mmcblk0p2", b"mmcblk0p3")
        (self.boot / "cmdline.txt").write_bytes(wrong)
        with self.assertRaises(ValueError): encoder.prepare(self.boot)
        self.assertEqual((self.boot / "cmdline.txt").read_bytes(), wrong)
        self.assertFalse((self.boot / encoder.BACKUP).exists())

    def test_refuses_conflicting_backup(self):
        (self.boot / encoder.BACKUP).write_bytes(b"other")
        with self.assertRaises(ValueError): encoder.prepare(self.boot)
        self.assertEqual((self.boot / "cmdline.txt").read_bytes(), self.original)

if __name__ == "__main__":
    unittest.main()
