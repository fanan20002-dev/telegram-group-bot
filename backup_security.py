"""Create consistent, restricted SQLite backups; encrypt outbound files for one owner."""
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import time


def snapshot(db_path, destination):
    destination.touch(mode=0o600, exist_ok=False)
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as source:
        with closing(sqlite3.connect(destination, timeout=10)) as target:
            deadline = time.monotonic() + 20

            def bounded_copy(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("SQLite backup took too long")

            source.backup(target, pages=256, progress=bounded_copy, sleep=0.05)
            if target.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("Backup failed SQLite integrity check")


def encrypt_snapshot(db_path, cert_pem, workdir):
    """Return DER CMS AuthEnvelopedData. The decryption key stays with the owner."""
    work = Path(workdir)
    recipient = work / "recipient.pem"
    recipient.write_text(cert_pem, encoding="ascii")
    encrypted = work / "madar-backup.db.cms"
    with tempfile.TemporaryDirectory(prefix="snapshot-", dir=work) as staging:
        plain = Path(staging) / "bot.db"
        snapshot(db_path, plain)
        subprocess.run(
            ["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm",
             "-in", str(plain), "-outform", "DER", "-out", str(encrypted), str(recipient)],
            check=True, capture_output=True, timeout=60,
        )
    return encrypted


def keep_local_snapshot(db_path, *, kind="manual"):
    """Verify a staged copy before publishing it atomically; keep each rotation separate."""
    if kind not in ("manual", "prestart"):
        raise ValueError("Unknown snapshot kind")
    directory = Path(db_path).parent / ".bot_backups"
    directory.mkdir(exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    with tempfile.TemporaryDirectory(prefix=f"{kind}-", dir=directory) as staging:
        plain = Path(staging) / "bot.db"
        snapshot(db_path, plain)
        target = directory / f"bot_{kind}_{time.time_ns()}.db"
        plain.replace(target)
    for old in sorted(directory.glob(f"bot_{kind}_*.db"), key=lambda file: file.stat().st_mtime_ns, reverse=True)[3:]:
        old.unlink(missing_ok=True)
