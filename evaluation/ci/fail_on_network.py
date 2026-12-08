"""Linux regression harness: terminate a process tree on any socket syscall.

This is test instrumentation, not a runtime dependency or a security mode for
user files. Run only on synthetic cases, never across unrelated processes.
"""
import ctypes
import os
import sys

if not sys.platform.startswith('linux') or len(sys.argv) < 2:
    raise SystemExit('Linux and a test command are required')
lib = ctypes.CDLL('libseccomp.so.2')
lib.seccomp_init.argtypes = (ctypes.c_uint32,)
lib.seccomp_init.restype = ctypes.c_void_p
lib.seccomp_syscall_resolve_name.argtypes = (ctypes.c_char_p,)
lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
lib.seccomp_rule_add.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint)
lib.seccomp_rule_add.restype = ctypes.c_int
lib.seccomp_load.argtypes = (ctypes.c_void_p,)
lib.seccomp_load.restype = ctypes.c_int
lib.seccomp_release.argtypes = (ctypes.c_void_p,)
lib.seccomp_release.restype = None
ctx = lib.seccomp_init(0x7fff0000)  # SCMP_ACT_ALLOW
if not ctx:
    raise SystemExit('test filter initialization failed')
try:
    for name in b'socket socketpair connect bind listen accept accept4 sendto sendmsg sendmmsg recvfrom recvmsg recvmmsg socketcall'.split():
        number = lib.seccomp_syscall_resolve_name(name)
        if number == -1 and name == b'socketcall':
            continue
        if number == -1 or lib.seccomp_rule_add(ctx, 0x80000000, number, 0) != 0:
            raise SystemExit(f'test filter rule failed: {name!r}')
    if lib.seccomp_load(ctx) != 0:
        raise SystemExit('test filter load failed')
finally:
    lib.seccomp_release(ctx)
os.execvp(sys.argv[1], sys.argv[1:])
