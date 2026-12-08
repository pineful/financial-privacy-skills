"""Fail before touching input if the reversible CLI cannot verify local socket denial."""
import argparse
import os
from pathlib import Path
import socket
import sys

from ocr_ja import offline


class SafeArguments(argparse.ArgumentParser):
    def error(self, message):
        # argparse default errors can print paths or wrongly pasted source values.
        self.exit(2, 'BLOCKED_REVIEW_REQUIRED: invalid invocation. Use --help.\n')


def require_no_egress():
    if offline() != 'linux_no_new_sockets':
        raise RuntimeError('offline socket guard required')
    # Existing sockets can outlive seccomp's socket/connect rules; never use them.
    for fd in Path('/proc/self/fd').iterdir():
        try:
            target = os.readlink(fd)
        except FileNotFoundError:
            # The fd that enumerates this directory is already closed.
            continue
        if target.startswith('socket:'):
            raise RuntimeError('inherited socket not allowed')
    for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
        try:
            check = socket.socket(family, socket.SOCK_STREAM)
        except PermissionError:
            continue
        check.close()
        raise RuntimeError('socket guard did not cover a transport')
    try:
        a, b = socket.socketpair()
    except PermissionError:
        return 'linux_no_new_sockets'
    a.close()
    b.close()
    raise RuntimeError('socketpair remains available')
