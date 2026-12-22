#!/usr/bin/env python3
"""Development only: create a private WPA2-Personal NetworkManager keyfile."""
import getpass
import hashlib
import os
import re
import sys
import uuid
from pathlib import Path

def keyfile(ssid, password):
    ssid = ssid.encode('utf-8')
    if not 1 <= len(ssid) <= 32 or b'\x00' in ssid:
        raise ValueError('SSID must be 1–32 UTF-8 bytes')
    if re.fullmatch(r'[0-9a-fA-F]{64}', password):
        psk = password.lower()
    elif 8 <= len(password.encode('utf-8')) <= 63:
        psk = hashlib.pbkdf2_hmac('sha1', password.encode('utf-8'), ssid, 4096, 32).hex()
    else:
        raise ValueError('WPA2 passphrase must be 8–63 bytes or a 64-digit PSK')
    # NetworkManager keyfiles support byte-list encoding for the SSID.
    encoded = ''.join(f'{b};' for b in ssid)
    return f'''[connection]
id=Thingy development Wi-Fi
uuid={uuid.uuid4()}
type=wifi
interface-name=wlan0
autoconnect=true

[wifi]
mode=infrastructure
ssid={encoded}

[wifi-security]
key-mgmt=wpa-psk
psk={psk}

[ipv4]
method=auto

[ipv6]
method=auto
'''

def main():
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    dest = directory / 'thingy-dev.nmconnection'
    ssid = input('Wi-Fi SSID: ')
    psk = getpass.getpass('WPA2 password (not displayed): ')
    content = keyfile(ssid, psk)
    # Refuse to replace any existing file.
    fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f'Created {dest}. Treat this file as your Wi-Fi password.')
    print('Copy to the test SD boot partition, remove after first successful boot.')

if __name__ == '__main__':
    main()
