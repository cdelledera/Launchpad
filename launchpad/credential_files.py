"""Store immutable AES-GCM envelopes outside the checkout. SQL holds labels and ordering."""
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

from .db import ROOT, data_dir

FILE_MARKER = "file:v1"
HOST_SPACE = "00000000000000000000000000000000"


def private_root():
    base = "Library/Application Support" if sys.platform == "darwin" else ".local/share"
    return Path.home() / base / "Launchpad"


def directory():
    key_dir = Path(os.environ.get("LAUNCHPAD_KEY_DIR", private_root() / "vault-keys")).expanduser()
    path = Path(os.environ.get("LAUNCHPAD_CREDENTIAL_DIR", key_dir.parent / "credentials")).expanduser()
    if path.is_symlink():
        raise RuntimeError("The credential directory must be a real directory.")
    path = path.resolve()
    if path.is_relative_to(ROOT) or path.is_relative_to(data_dir()) or path.is_relative_to(key_dir.resolve()) or key_dir.resolve().is_relative_to(path):
        raise RuntimeError("Keep encrypted credentials outside the project, database and master key folders.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if info.st_mode & 0o077 or (hasattr(os, "geteuid") and info.st_uid != os.geteuid()):
        raise RuntimeError("The credential directory must be owned by this service with mode 0700.")
    return path


def location(ws, item):
    if not all(re.fullmatch(r"[0-9a-f]{32}", part) for part in (ws, item)):
        raise ValueError("Invalid credential identity.")
    return directory() / f"{ws}.{item}.enc"


def read_file(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        owner_matches = not hasattr(os, "geteuid") or info.st_uid == os.geteuid()
        if not owner_matches or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > 2048:
            raise RuntimeError("Credential files require owner-only access.")
        return stream.read().decode("ascii")


def install(d, ws, item, envelope):
    target = location(ws, item)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(envelope.encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(temp, target)
        except FileExistsError:
            if read_file(target) != envelope:
                raise RuntimeError("Credential file identity mismatch.") from None
        else:
            d.after_rollback.append(lambda: target.unlink(missing_ok=True))
    finally:
        temp.unlink(missing_ok=True)


def migrate(d):
    for row in d.all("SELECT ws,id,ciphertext FROM credentials WHERE ciphertext<>?", (FILE_MARKER,)):
        install(d, row["ws"], row["id"], row["ciphertext"])
        d.run("UPDATE credentials SET ciphertext=? WHERE id=?", (FILE_MARKER, row["id"]))


def remove_after_commit(d, ws, item):
    target = location(ws, item)
    d.after_commit.append(lambda: target.unlink(missing_ok=True))
