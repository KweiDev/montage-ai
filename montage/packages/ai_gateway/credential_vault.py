"""Local API credentials, protected for the current Windows account.

Credential Manager is preferred. Some Windows installations deny its API to
the launcher process; in that case a DPAPI encrypted file lives in data_root.
Only ciphertext is written to disk and the application never returns keys.
"""
import hashlib
import os
import ctypes
from pathlib import Path
from uuid import uuid4

import keyring


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Use the current Windows account's DPAPI without a pywin32 DLL dependency."""
    if os.name != "nt":
        raise OSError("DPAPI_UNAVAILABLE")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    source_buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(Blob)]
    function.restype = ctypes.c_int
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    try:
        if not function(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(result)):
            raise OSError(ctypes.get_last_error(), "DPAPI_FAILED")
        return ctypes.string_at(result.data, result.size)
    finally:
        if result.data:
            kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


class CredentialVaultError(Exception):
    pass


class WindowsCredentialVault:
    def __init__(self, root: Path, primary=None):
        self.root = Path(root)
        self.primary = primary or keyring

    def _path(self, service: str, name: str) -> Path:
        digest = hashlib.sha256(f"{service}\0{name}".encode("utf-8")).hexdigest()
        return self.root / f"{digest}.dpapi"

    def get_password(self, service: str, name: str):
        try:
            value = self.primary.get_password(service, name)
            if value:
                return value
        except Exception:
            pass
        path = self._path(service, name)
        if not path.is_file():
            return None
        try:
            return _dpapi(path.read_bytes(), False).decode("utf-8")
        except Exception as exc:
            raise CredentialVaultError("LOCAL_CREDENTIAL_DECRYPT_FAILED") from exc

    def set_password(self, service: str, name: str, value: str):
        try:
            self.primary.set_password(service, name, value)
            return
        except Exception:
            pass
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            encrypted = _dpapi(value.encode("utf-8"), True)
            path = self._path(service, name)
            temporary = self.root / f".{uuid4().hex}.tmp"
            temporary.write_bytes(encrypted)
            os.replace(temporary, path)
        except Exception as exc:
            raise CredentialVaultError("LOCAL_CREDENTIAL_SAVE_FAILED") from exc
        finally:
            if "temporary" in locals():
                temporary.unlink(missing_ok=True)

    def delete_password(self, service: str, name: str):
        try:
            self.primary.delete_password(service,name)
        except Exception:
            # Credential Manager may be unavailable; the DPAPI fallback is handled below.
            pass
        self._path(service,name).unlink(missing_ok=True)
        if self.get_password(service,name):
            raise CredentialVaultError('LOCAL_CREDENTIAL_DELETE_FAILED')
