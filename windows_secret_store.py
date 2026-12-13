"""Windows Credential Manager for ephemeral RME IPC secrets."""
from __future__ import annotations
import ctypes
import os
from ctypes import wintypes

TARGET = "RME_Alpha_AI/IPC_TOKEN"

class _CREDENTIALW(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

def _api():
    if os.name != "nt":
        return None
    api = ctypes.WinDLL("Advapi32.dll")
    api.CredWriteW.argtypes = [ctypes.POINTER(_CREDENTIALW), wintypes.DWORD]
    api.CredWriteW.restype = wintypes.BOOL
    api.CredReadW.argtypes = [wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
    api.CredReadW.restype = wintypes.BOOL
    api.CredDeleteW.argtypes = [wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    api.CredDeleteW.restype = wintypes.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    return api

def write_ephemeral(value: str) -> bool:
    api = _api()
    if api is None:
        return False
    blob = value.encode("utf-8")
    buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    item = _CREDENTIALW(Type=1, TargetName=TARGET, CredentialBlobSize=len(blob), CredentialBlob=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)), Persist=1, UserName="RME Alpha AI")
    return bool(api.CredWriteW(ctypes.byref(item), 0))

def read_ephemeral() -> str | None:
    api = _api()
    if api is None:
        return None
    pointer = ctypes.POINTER(_CREDENTIALW)()
    if not api.CredReadW(TARGET, 1, 0, ctypes.byref(pointer)):
        return None
    try:
        item = pointer.contents
        return ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize).decode("utf-8")
    finally:
        api.CredFree(pointer)

def delete_ephemeral() -> None:
    api = _api()
    if api is not None:
        api.CredDeleteW(TARGET, 1, 0)
