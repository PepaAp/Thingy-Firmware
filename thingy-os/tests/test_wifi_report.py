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
            # Explicitly simulate the missing BusyBox commands on the real device.
            for name in ('timeout', 'stat'):
                absent = Path(d) / name
                absent.write_text('#!/bin/sh\nexit 127\n')
                absent.chmod(0o755)
            env = dict(os.environ, PATH=d + ':' + os.environ['PATH'])
            result = subprocess.run(['sh', str(report)], env=env, text=True, capture_output=True, check=True, timeout=30)
        for expected in ('THINGY_WIFI_REPORT_V1', 'report_revision=3', 'nmcli_exit_code=0', 'nm_service_status=running', 'nmcli_responding=yes', 'nmcli_responding_as_thingy=yes',
                         'wifi_radio=enabled', 'nm_device_state=30', 'nm_device_reason=7',
                         'dev_profile_loaded=yes', 'ipv4_assigned=yes'):
            self.assertIn(expected, result.stdout)
        for private in ('PRIVATE_SSID_TOKEN', 'PRIVATE_PASSWORD_TOKEN', '192.0.2.3', 'Thingy development Wi-Fi'):
            self.assertNotIn(private, result.stdout)


    def test_bus_failure_is_classified_without_raw_error(self):
        report = Path(__file__).resolve().parents[1] / 'board/zero2w/overlay/usr/libexec/thingy-wifi-report'
        with tempfile.TemporaryDirectory() as d:
            for name, body in [('nmcli', "echo 'D-Bus connection failed PRIVATE_TOKEN' >&2\nexit 10\n"), ('su', 'exit 10\n')]:
                f = Path(d) / name
                f.write_text('#!/bin/sh\n' + body)
                f.chmod(0o755)
            env = dict(os.environ, PATH=d + ':' + os.environ['PATH'])
            result = subprocess.run(['sh', str(report)], env=env, text=True, capture_output=True, check=True, timeout=30)
        for expected in ('nmcli_exit_code=10', 'nmcli_error=bus-or-client', 'nmcli_responding=no', 'nm_device_state=unavailable', 'dev_profile_loaded=unavailable'):
            self.assertIn(expected, result.stdout)
        self.assertNotIn('PRIVATE_TOKEN', result.stdout)


    def test_trace_keeps_only_state_and_reason(self):
        report = Path(__file__).resolve().parents[1] / 'board/zero2w/overlay/usr/libexec/thingy-wifi-report'
        mocks = {
            'nmcli': "case \"$*\" in *GENERAL.DBUS-PATH*) echo /org/freedesktop/NetworkManager/Devices/2;; *) printf '50 (PRIVATE_SSID)\\n0 (PRIVATE_PASSWORD)\\n';; esac\n",
            'wpa_cli': "printf 'ssid=PRIVATE_SSID\\nwpa_state=4WAY_HANDSHAKE\\nip_address=192.0.2.3\\n'\n",
            'dbus-monitor': "cat <<'SIGNAL'\nsignal time=1 sender=:1.4 -> destination=(null destination) serial=1 path=/org/freedesktop/NetworkManager/Devices/2; interface=org.freedesktop.NetworkManager.Device; member=StateChanged\n   uint32 120\n   uint32 50\n   uint32 11\n   string PRIVATE_PASSWORD\nSIGNAL\n",
        }
        with tempfile.TemporaryDirectory() as d:
            for name, body in mocks.items():
                f = Path(d) / name
                f.write_text('#!/bin/sh\n' + body)
                f.chmod(0o755)
            env = dict(os.environ, PATH=d + ':' + os.environ['PATH'])
            result = subprocess.run(['sh', str(report), 'trace', '1'], env=env, text=True, capture_output=True, check=True, timeout=15)
        for expected in ('trace_dbus_monitor_started=yes', 'state=50 reason=0 wpa=4WAY_HANDSHAKE', 'trace_signal new=120 old=50 reason=11', 'trace_dbus_events=1'):
            self.assertIn(expected, result.stdout)
        for private in ('PRIVATE_SSID', 'PRIVATE_PASSWORD', '192.0.2.3'):
            self.assertNotIn(private, result.stdout)


if __name__ == '__main__':
    unittest.main()
