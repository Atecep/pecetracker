"""Isolate external system processes from PyInstaller's bundled libraries.

On POSIX, PyInstaller's bootloader prepends the bundle's ``_internal``
directory to ``LD_LIBRARY_PATH`` so bundled native libraries load first.
The original value (if any) is preserved in ``LD_LIBRARY_PATH_ORIG``.
That contamination must not leak into external system processes such as
``xdg-open``, ``kde-open``, ``/bin/sh``, browsers, ``lspci`` or
``nvidia-smi``: they may load an older bundled ``libstdc++`` /
``libreadline`` and fail with missing symbols (e.g.
``GLIBCXX_3.4.32``, ``rl_trim_arg_from_keyseq``) on modern systems.

Internal application processes keep the bundled environment untouched.
Only the environment handed to an external child is cleaned, by restoring
``LD_LIBRARY_PATH`` from ``LD_LIBRARY_PATH_ORIG`` or unsetting it when the
pre-bundle value was absent/empty. Windows behaviour is unchanged.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager

_LIBRARY_PATH_KEYS = ("LD_LIBRARY_PATH", "LD_LIBRARY_PATH_ORIG")


def _is_frozen_bundle() -> bool:
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")


def external_process_env() -> dict[str, str] | None:
    """Return a cleaned environment for an external child process.

    Returns ``None`` when no cleaning is needed (Windows, or an unfrozen
    process without PyInstaller's ``LD_LIBRARY_PATH_ORIG`` marker), so
    ``subprocess`` calls can pass ``env=None`` and inherit unchanged.

    When cleaning is needed, the returned copy restores the pre-bundle
    ``LD_LIBRARY_PATH`` (unsetting it when there was none) and drops the
    ``LD_LIBRARY_PATH_ORIG`` marker added by the bootloader. The current
    process environment is never mutated.
    """
    if os.name == "nt":
        return None
    if not _is_frozen_bundle() and "LD_LIBRARY_PATH_ORIG" not in os.environ:
        return None

    env = os.environ.copy()
    original = env.pop("LD_LIBRARY_PATH_ORIG", None)
    if original:
        env["LD_LIBRARY_PATH"] = original
    else:
        env.pop("LD_LIBRARY_PATH", None)
    return env


@contextmanager
def clean_external_env() -> Iterator[None]:
    """Temporarily apply :func:`external_process_env` to ``os.environ``.

    Used for launchers that cannot take an explicit environment, such as
    ``webbrowser.open``: the child is spawned synchronously inside the
    ``with`` block, so it inherits the cleaned environment, and the
    bundled environment is restored exactly afterwards (even on error).
    """
    cleaned = external_process_env()
    if cleaned is None:
        yield
        return

    saved = {key: os.environ.get(key) for key in _LIBRARY_PATH_KEYS}
    try:
        for key in _LIBRARY_PATH_KEYS:
            if key in cleaned:
                os.environ[key] = cleaned[key]
            else:
                os.environ.pop(key, None)
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
