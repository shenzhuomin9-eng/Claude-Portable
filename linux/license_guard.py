#!/usr/bin/python3 -I
"""Runtime gate for the open-source edition.

This build ships a single no-key edition (edition=friend). Startup is never
gated by an entitlement check. The module keeps the symbols referenced by
entry.py so the runtime call sites stay stable.
"""
import pathlib

STATE = pathlib.Path('/var/lib/claude-portable')
EDITION_FILE = STATE / 'edition.json'


def friend_edition():
    """The only shipped edition is the open-source friend edition."""
    return True


def check_runtime_lock():
    """No license or hardware entitlement is required; startup always passes."""
    return True
