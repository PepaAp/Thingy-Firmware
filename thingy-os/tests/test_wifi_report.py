"""Exercise the safe report against fake nmcli output without mounting disks."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


class WifiReportTests(unittest.TestCase):
    def test_numeric_status_without_sensitive_values(self):
        report = Path(__file__).resolve().parents[1] / 'board/zero2w/overlay/usr/libexec/thingy-wifi-report'
        with tempfile.TemporaryDirectory() as d:
            fake_nmcli = Path(d) / 'nmcli'
            fake_nmcli.write_text('''#!/bin/sh
case "$*" in
  *GENERAL.STATE*) echo '30 (PRIVATE_SSID_TOKEN)' ;;
  *GENERAL.REASON*) echo '7 (PRIVATE_PASSWORD_TOKEN)' ;;
  *IP4.ADDRESS*) echo '192.0.2.3/24' ;;
  *RUNNING*) echo running ;;
  *'WIFI general'*) echo enabled ;;
  *'connection show'*) printf 'Thingy development Wi-Fi\\nPRIVATE_SSID_TOKEN\\n' ;;
esac
''')
            fake_nmcli.chmod(0o755)
            fake_su = Path(d) / 'su'
            fake_su.write_text('#!/bin/sh\nexit 0\n')
            fake_su.chmod(0o755)
            env = dict(os.environ, PATH=d + ':' + os.environ['PATH'])
            result = subprocess.run(['sh', str(report)], env=env, text=True, capture_output=True, check=True, timeout=30)
        for expected in ('THINGY_WIFI_REPORT_V1', 'nmcli_responding=yes', 'nmcli_responding_as_thingy=yes',
                         'wifi_radio=enabled', 'nm_device_state=30', 'nm_device_reason=7',
                         'dev_profile_loaded=yes', 'ipv4_assigned=yes'):
            self.assertIn(expected, result.stdout)
        for private in ('PRIVATE_SSID_TOKEN', 'PRIVATE_PASSWORD_TOKEN', '192.0.2.3', 'Thingy development Wi-Fi'):
            self.assertNotIn(private, result.stdout)


if __name__ == '__main__':
    unittest.main()
