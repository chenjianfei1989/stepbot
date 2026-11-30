"""用 Windows DPAPI 加密保存在本项目中的模型密钥和数据库密码。"""

import ctypes
import os
import re
from ctypes import wintypes
from pathlib import Path
from tempfile import NamedTemporaryFile

VAULT_DIR = Path(__file__).resolve().parent.parent / ".stepbot-credentials"
DB_PASSWORD_SETTING = "STEPBOT_DB_PASSWORD"
MAX_SECRET_BYTES = 4096
MAX_ENCRYPTED_BYTES = 64 * 1024
CRYPTPROTECT_UI_FORBIDDEN = 0x1


class CredentialError(Exception):
    """可在终端显示的凭据库错误。"""


def is_credential_name(name: str) -> bool:
    """识别数据库密码、默认模型密钥和具名模型密钥。"""
    return name in {DB_PASSWORD_SETTING, "STEPBOT_API_KEY"} or re.fullmatch(
        r"STEPBOT_PROFILE_[A-Z][A-Z0-9_]*_API_KEY", name
    ) is not None


def _credential_path(name: str) -> Path:
    """校验凭据名称，并计算对应的本地密文文件路径。"""
    if not is_credential_name(name):
        raise CredentialError("未知的凭据名称。")
    return VAULT_DIR / f"{name}.dpapi"


class _DataBlob(ctypes.Structure):
    """将缓冲区长度与地址传给 Windows API。"""

    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _protect(data: bytes, name: str, *, decrypt: bool = False) -> bytes:
    """用当前 Windows 用户的 DPAPI 密钥加密或解密。"""
    if os.name != "nt":
        raise CredentialError("加密凭据库目前需要 Windows。")

    dpapi = ctypes.WinDLL("crypt32")
    kernel = ctypes.WinDLL("kernel32")
    transform = dpapi.CryptUnprotectData if decrypt else dpapi.CryptProtectData
    blob_pointer = ctypes.POINTER(_DataBlob)
    transform.argtypes = (
        blob_pointer, ctypes.c_void_p, blob_pointer, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, blob_pointer,
    )
    transform.restype = wintypes.BOOL
    free = kernel.LocalFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = ctypes.c_void_p

    buffer = ctypes.create_string_buffer(data)
    source = _DataBlob(len(data), ctypes.addressof(buffer))
    # 把凭据名称绑定到密文，避免两个凭据文件对调后被当作对方使用。
    label = f"StepBot:{name}".encode("ascii")
    label_buffer = ctypes.create_string_buffer(label)
    entropy = _DataBlob(len(label), ctypes.addressof(label_buffer))
    result = _DataBlob()
    try:
        if not transform(
            ctypes.byref(source), None, ctypes.byref(entropy), None, None,
            CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(result),
        ):
            if decrypt:
                raise CredentialError("无法解密凭据，请使用保存凭据时的 Windows 账户，或重新录入。")
            raise CredentialError("Windows 无法加密此凭据。")
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(source.data, 0, source.size)
        if result.data:
            ctypes.memset(result.data, 0, result.size)
            free(result.data)


def load_credential(name: str) -> str | None:
    """读取并解密凭据，尚未录入时返回 None。"""
    path = _credential_path(name)
    try:
        with path.open("rb") as source:
            encrypted = source.read(MAX_ENCRYPTED_BYTES + 1)
    except FileNotFoundError:
        return None
    except OSError:
        raise CredentialError(f"无法读取凭据 {name}，请检查本地凭据库权限。") from None
    if not encrypted or len(encrypted) > MAX_ENCRYPTED_BYTES:
        raise CredentialError(f"凭据 {name} 的密文格式无效，请重新录入。")
    try:
        return _protect(encrypted, name, decrypt=True).decode("utf-8")
    except UnicodeError:
        raise CredentialError(f"凭据 {name} 的内容格式无效，请重新录入。") from None


def save_credential(name: str, value: str) -> None:
    """先加密，再用同目录的临时文件替换旧密文。"""
    path = _credential_path(name)
    data = value.encode("utf-8")
    if not value.strip() or len(data) > MAX_SECRET_BYTES or any(ch in value for ch in "\r\n\x00"):
        raise CredentialError("凭据须为非空单行文本，最多 4096 字节。")
    encrypted = _protect(data, name)
    temporary_path = None
    try:
        VAULT_DIR.mkdir(exist_ok=True)
        with NamedTemporaryFile(dir=VAULT_DIR, suffix=".tmp", delete=False) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(encrypted)
        temporary_path.replace(path)
    except OSError:
        raise CredentialError(f"无法保存凭据 {name}，请检查本地凭据库权限。") from None
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def list_credentials() -> list[str]:
    """只列出凭据名称，列出时不读取密文。"""
    try:
        return sorted(path.stem for path in VAULT_DIR.iterdir()
                      if path.suffix == ".dpapi" and is_credential_name(path.stem) and path.is_file())
    except FileNotFoundError:
        return []
    except OSError:
        raise CredentialError("无法列出凭据，请检查本地凭据库权限。") from None
