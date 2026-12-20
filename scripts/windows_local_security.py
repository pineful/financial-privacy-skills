"""Windows local path and NTFS owner-only ACL checks for the native CLI.

A trusted, uncompromised user/host is a precondition. These checks do not
recognize every third-party sync folder or defend against a malicious local
user racing pathname validation on an untrusted directory.
"""
from contextlib import contextmanager
import ctypes as C
from ctypes import wintypes as W
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import stat


_REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT (symlink, junction, cloud placeholder)
_OFFLINE = 0x1000  # FILE_ATTRIBUTE_OFFLINE
_RECALL = 0x40000 | 0x400000  # FILE_ATTRIBUTE_RECALL_ON_OPEN / RECALL_ON_DATA_ACCESS
_BAD_ATTRS = _REPARSE | _OFFLINE | _RECALL
_OWNER = 1
_DACL = 4
_PROTECTED_DACL = 0x80000000
_SE_FILE_OBJECT = 1
_HOLD = "Windows local path or private ACL verification failed"
_DEVICE = re.compile(r"(?i)(?:CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])(?:\..*)?\Z")
_P = C.c_void_p
_D = W.DWORD
_U = W.UINT


def _reject():
    raise ValueError(_HOLD)


def _split(value):
    raw = os.fspath(value)
    if not isinstance(raw, str):
        _reject()
    drive, tail = ntpath.splitdrive(raw)
    if not re.fullmatch(r"[a-zA-Z]:", drive) or tail[:1] not in ("/", "\\"):
        _reject()
    parts = [x for x in re.split(r"[/\\]", tail) if x]
    if any(
        not x or x[-1] in " ." or _DEVICE.fullmatch(x.partition(".")[0].rstrip(" "))
        or any(ord(c) < 32 or c in '<>:"|?*' for c in x)
        for x in parts
    ):
        _reject()
    return drive + "\\", parts


def _win(name, result, *args):
    if os.name != "nt":
        _reject()
    dll, fn = name.split(".")
    call = getattr(C.WinDLL(dll, use_last_error=True), fn)
    call.restype = result
    call.argtypes = args
    return call


def _fixed_drive(root):
    drive_type = _win("kernel32.GetDriveTypeW", _U, W.LPCWSTR)
    query = _win("kernel32.QueryDosDeviceW", _D, W.LPCWSTR, W.LPWSTR, _D)
    target = C.create_unicode_buffer(32768)
    # Only direct local fixed-disk volumes. A SUBST drive is not accepted.
    return (bool(query(root[:2], target, len(target)))
            and target.value.casefold().startswith(r"\device\harddiskvolume")
            and target.value[len(r"\device\harddiskvolume"):].isdigit()
            and drive_type(root) == 3)


def _validate_components(root, parts, lstat, fixed):
    if not fixed(root):
        _reject()
    names = [root]
    for part in parts:
        names.append(ntpath.join(names[-1], part))
    missing = False
    for i, name in enumerate(names):
        try:
            s = lstat(name)
        except FileNotFoundError:
            if i == 0:
                _reject()
            missing = True
            continue
        if missing or getattr(s, "st_file_attributes", 0) & _BAD_ATTRS or stat.S_ISLNK(s.st_mode):
            _reject()
        if i < len(names) - 1 and not stat.S_ISDIR(s.st_mode):
            _reject()
    return names[-1]


def require_local(path):
    """Return the validated absolute fixed-drive path, allowing new leafs."""
    try:
        root, parts = _split(path)
        return Path(_validate_components(root, parts, os.lstat, _fixed_drive))
    except OSError:
        raise ValueError(_HOLD) from None


def config_root():
    appdata = os.environ.get("LOCALAPPDATA")
    if not appdata:
        _reject()
    return require_local(PureWindowsPath(appdata) / "financial-privacy")


@contextmanager
def _owner_sid():
    get_process = _win("kernel32.GetCurrentProcess", W.HANDLE)
    open_token = _win("advapi32.OpenProcessToken", W.BOOL, W.HANDLE, _D, C.POINTER(W.HANDLE))
    token_info = _win("advapi32.GetTokenInformation", W.BOOL, W.HANDLE, C.c_int, _P, _D, C.POINTER(_D))
    close = _win("kernel32.CloseHandle", W.BOOL, W.HANDLE)
    token = W.HANDLE()
    if not open_token(get_process(), 0x0008, C.byref(token)):  # TOKEN_QUERY
        _reject()
    try:
        size = _D()
        token_info(token, 1, None, 0, C.byref(size))  # TokenUser
        if not 0 < size.value <= 65536:
            _reject()
        buf = C.create_string_buffer(size.value)
        if not token_info(token, 1, buf, size.value, C.byref(size)):
            _reject()
        # TOKEN_USER begins with SID_AND_ATTRIBUTES, whose first field is PSID.
        sid = C.cast(buf, C.POINTER(_P)).contents
        if not sid.value:
            _reject()
        yield sid
    finally:
        close(token)


def _existing(path, *, report_missing=False):
    p = require_local(path)
    try:
        st = p.lstat()
    except FileNotFoundError:
        if report_missing:
            raise
        raise ValueError(_HOLD) from None
    except OSError:
        raise ValueError(_HOLD) from None
    is_dir = stat.S_ISDIR(st.st_mode)
    if not is_dir and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1):
        _reject()
    return p, is_dir


def restrict_private(path):
    """Create a protected DACL granting access only to the current user."""
    p, directory = _existing(path)
    local_free = _win("kernel32.LocalFree", _P, _P)
    sid_text = _win("advapi32.ConvertSidToStringSidW", W.BOOL, _P, C.POINTER(_P))
    parse = _win("advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW", W.BOOL,
                 W.LPCWSTR, _D, C.POINTER(_P), C.POINTER(_D))
    get_dacl = _win("advapi32.GetSecurityDescriptorDacl", W.BOOL, _P, C.POINTER(W.BOOL),
                     C.POINTER(_P), C.POINTER(W.BOOL))
    set_info = _win("advapi32.SetNamedSecurityInfoW", _D, W.LPWSTR, C.c_int, _D, _P, _P, _P, _P)
    ptr = _P()
    with _owner_sid() as sid:
        if not sid_text(sid, C.byref(ptr)):
            _reject()
        try:
            sddl = "D:P(A;" + ("OICI" if directory else "") + ";FA;;;" + C.wstring_at(ptr) + ")"
        finally:
            local_free(ptr)
    sd = _P()
    if not parse(sddl, 1, C.byref(sd), None):
        _reject()
    try:
        present, defaulted, acl = W.BOOL(), W.BOOL(), _P()
        if not get_dacl(sd, C.byref(present), C.byref(acl), C.byref(defaulted)) or not present.value or not acl.value:
            _reject()
        pathbuf = C.create_unicode_buffer(str(p))
        # An elevated Windows token may default new files to Administrators
        # ownership. Set the exact user explicitly instead of accepting it.
        with _owner_sid() as sid:
            if set_info(pathbuf, _SE_FILE_OBJECT, _OWNER | _DACL | _PROTECTED_DACL, sid, None, acl, None):
                _reject()
    finally:
        local_free(sd)
    check_private(p)


class _AclSize(C.Structure):
    _fields_ = [("ace_count", _D), ("bytes_used", _D), ("bytes_free", _D)]


class _AceHeader(C.Structure):
    _fields_ = [("kind", C.c_ubyte), ("flags", C.c_ubyte), ("size", C.c_ushort), ("mask", _D)]


def check_private(path, *, report_missing=False):
    """Require owner=current token SID and a protected user-only NTFS DACL."""
    p, directory = _existing(path, report_missing=report_missing)
    local_free = _win("kernel32.LocalFree", _P, _P)
    get_info = _win("advapi32.GetNamedSecurityInfoW", _D, W.LPCWSTR, C.c_int, _D,
                    C.POINTER(_P), C.POINTER(_P), C.POINTER(_P), C.POINTER(_P), C.POINTER(_P))
    control = _win("advapi32.GetSecurityDescriptorControl", W.BOOL, _P,
                   C.POINTER(W.WORD), C.POINTER(_D))
    equal = _win("advapi32.EqualSid", W.BOOL, _P, _P)
    get_acl = _win("advapi32.GetAclInformation", W.BOOL, _P, _P, _D, C.c_int)
    get_ace = _win("advapi32.GetAce", W.BOOL, _P, _D, C.POINTER(_P))
    owner, acl, descriptor = _P(), _P(), _P()
    if get_info(str(p), _SE_FILE_OBJECT, _OWNER | _DACL, C.byref(owner), None, C.byref(acl), None, C.byref(descriptor)):
        _reject()
    try:
        flags, revision = W.WORD(), _D()
        if not owner.value or not acl.value or not control(descriptor, C.byref(flags), C.byref(revision)):
            _reject()
        if not flags.value & 0x1000:  # SE_DACL_PROTECTED
            _reject()
        size = _AclSize()
        if not get_acl(acl, C.byref(size), C.sizeof(size), 2) or size.ace_count != 1:
            _reject()
        bp = _P()
        if not get_ace(acl, 0, C.byref(bp)) or not bp.value:
            _reject()
        h = C.cast(bp, C.POINTER(_AceHeader)).contents
        if h.kind != 0 or h.flags != (3 if directory else 0) or h.size < C.sizeof(_AceHeader) + 8:
            _reject()
        if h.mask != 0x1F01FF:  # FILE_ALL_ACCESS
            _reject()
        with _owner_sid() as sid:
            if not equal(owner, sid) or not equal(_P(bp.value + C.sizeof(_AceHeader)), sid):
                _reject()
    finally:
        local_free(descriptor)
