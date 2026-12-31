"""Local file permission hardening and optional Windows DPAPI envelope."""
from __future__ import annotations

import base64
import ctypes
import os
import sys
from pathlib import Path

_DPAPI_MAGIC = b"QJDPAPI1:"


def restrict_private_file(path: Path) -> None:
    """Restrict local user-data files to owner read/write on POSIX systems."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass


def dpapi_protect(data: bytes) -> bytes:
    """Encrypt bytes using the current Windows user's DPAPI key."""
    if sys.platform != "win32":
        return data
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    in_buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _Blob(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _Blob()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), "QingjianLocal", None, None, None, 0x1, ctypes.byref(out_blob)):
        raise OSError("Windows DPAPI 加密失败。")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(data: bytes) -> bytes:
    """Decrypt bytes previously protected by ``dpapi_protect``."""
    if sys.platform != "win32":
        raise ValueError("当前系统不支持读取 Windows DPAPI 加密文件。")
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    in_buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _Blob(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _Blob()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0x1, ctypes.byref(out_blob)):
        raise ValueError("无法解密本机保护的数据，请确认当前为原 Windows 账户。")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def encode_private_bytes(raw: bytes, *, encrypt: bool | None = None) -> bytes:
    use_dpapi = (os.environ.get("QINGJIAN_ENCRYPT_REDACTION") == "1") if encrypt is None else bool(encrypt)
    if use_dpapi and sys.platform == "win32":
        return _DPAPI_MAGIC + base64.b64encode(dpapi_protect(raw))
    return raw


def decode_private_bytes(raw: bytes) -> bytes:
    if raw.startswith(_DPAPI_MAGIC):
        return dpapi_unprotect(base64.b64decode(raw[len(_DPAPI_MAGIC):], validate=True))
    return raw
