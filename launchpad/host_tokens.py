"""Read operator-managed Apify keys. No token values leave the worker interface."""
import hashlib
import os
import re
import stat
from pathlib import Path

from .db import ROOT

NAMES = ("APIFY_TOKEN", "APIFY_BACKUP_TOKENS")


def env_path():
    return Path(os.environ.get("LAUNCHPAD_ENV_FILE", ROOT / ".env")).expanduser()


def init_env():
    """Create a private template once. Preserve every existing setting on a rerun."""
    path = env_path()
    template = (ROOT / ".env.example").read_bytes()
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as stream:
        stream.write(template)
    return True


def _file_settings(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > 131072:
            raise ValueError("The host .env must be a regular configuration file.")
        if os.name == "posix" and meta.st_mode & 0o077:
            raise ValueError("Restrict the host .env to its owner with chmod 600.")
        settings = {}
        for line in stream.read(131073).decode("utf-8-sig").splitlines():
            name, separator, raw = line.strip().removeprefix("export ").partition("=")
            name = name.strip()
            if not separator or name not in NAMES:
                continue
            # Token characters exclude #. Shell commands and variable expansion are never executed.
            raw = raw.partition("#")[0].strip()
            if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0]:
                raw = raw[1:-1]
            settings[name] = raw
        return settings


def configured():
    """Return an ordered map of stable, nonsecret run identities to bearer tokens."""
    settings = {} if all(name in os.environ for name in NAMES) else _file_settings(env_path())
    primary, backups = (os.environ.get(name, settings.get(name, "")) for name in NAMES)
    ordered = {}
    for raw in [primary, *backups.split(",")]:
        token = raw.strip()
        if not token:
            continue
        if not re.fullmatch(r"[A-Za-z0-9._~-]{12,300}", token):
            raise ValueError("Check the token format in the host Apify settings.")
        key_id = "env:" + hashlib.sha256(token.encode("ascii")).hexdigest()
        ordered[key_id] = token
    return ordered


def available():
    try:
        return bool(configured())
    except (OSError, ValueError):
        # A bad host file must not break the free demo or reveal parser details to visitors.
        return False
