#!/usr/bin/env python3
"""Fail early if Kconfig discarded a required feature."""
import sys
from pathlib import Path
required = {
    'BR2_aarch64', 'BR2_INIT_BUSYBOX', 'BR2_ROOTFS_DEVICE_CREATION_DYNAMIC_EUDEV',
    'BR2_LINUX_KERNEL', 'BR2_TARGET_ROOTFS_EXT2_4',
    'BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_VC4', 'BR2_PACKAGE_MESA3D_OPENGL_EGL',
    'BR2_PACKAGE_MESA3D_OPENGL_ES', 'BR2_PACKAGE_SDL2_KMSDRM',
    'BR2_PACKAGE_SDL2_OPENGLES', 'BR2_PACKAGE_SDL2_IMAGE',
    'BR2_PACKAGE_LIBOPENSSL_BIN', 'BR2_PACKAGE_PYTHON3_SSL', 'BR2_PACKAGE_PYTHON3_ZLIB',
    'BR2_PACKAGE_PYTHON_PILLOW', 'BR2_PACKAGE_NETWORK_MANAGER',
    'BR2_PACKAGE_NETWORK_MANAGER_CLI', 'BR2_PACKAGE_WPA_SUPPLICANT_DBUS',
    'BR2_PACKAGE_BRCMFMAC_SDIO_FIRMWARE_RPI_WIFI', 'BR2_PACKAGE_THINGY',
}
lines = set(Path(sys.argv[1]).read_text().splitlines())
missing = sorted(s for s in required if s + '=y' not in lines)
forbidden = sorted(s for s in ('BR2_TARGET_GENERIC_REMOUNT_ROOTFS_RW',
                               'BR2_TARGET_ENABLE_ROOT_LOGIN',
                               'BR2_TARGET_GENERIC_GETTY',
                               'BR2_PACKAGE_DROPBEAR', 'BR2_PACKAGE_OPENSSH')
                   if s + '=y' in lines)
if missing or forbidden:
    raise SystemExit(f'Kconfig validation failed: missing={missing}, forbidden={forbidden}')
print('Required Kconfig features selected; root login, getty, SSH and RW remount disabled.')
