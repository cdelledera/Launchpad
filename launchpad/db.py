import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def uid():
    return uuid.uuid4().hex

def dump(obj):
    return json.dumps(obj, separators=(",",":"), allow_nan=False, ensure_ascii=False)

def data_dir():
    home = Path(os.getenv("LAUNCHPAD_DATA", ROOT / ".private")).resolve()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    if home.is_relative_to(ROOT / "web"):
        raise RuntimeError("Private data must be outside the public web folder.")
    return home


class Database:
    def __init__(self):
        self.after_commit = []
        self.after_rollback = []
        self.pg = bool(os.getenv("DATABASE_URL"))
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            self.conn = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)
        else:
            self.conn = sqlite3.connect(data_dir() / "launchpad.sqlite", timeout=12)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.execute("PRAGMA busy_timeout=12000")

    def run(self, sql, args=()):
        return self.conn.execute(sql.replace("?", "%s") if self.pg else sql, tuple(args))

    def one(self, sql, args=()):
        row = self.run(sql,args).fetchone()
        return dict(row) if row else None

    def all(self, sql, args=()):
        return [dict(row) for row in self.run(sql,args).fetchall()]

    def audit(self, ws, action):
        self.run("INSERT INTO audit VALUES(?,?,?,?)",(uid(),ws,action,time.time()))


@contextmanager
def db():
    connection = Database()
    try:
        yield connection
        connection.conn.commit()
    except BaseException:
        connection.conn.rollback()
        for cleanup in reversed(connection.after_rollback):
            cleanup()
        raise
    else:
        for cleanup in connection.after_commit:
            cleanup()
    finally:
        connection.conn.close()


def initialize():
    os.umask(0o077)
    with db() as d:
        if d.pg:
            d.run("SELECT pg_advisory_xact_lock(53182011)")
        else:
            d.run("PRAGMA journal_mode=WAL")
            d.run("BEGIN IMMEDIATE")
        d.run("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)")
        for migration in sorted((ROOT/"migrations").glob("[0-9]*.sql")):
            version=int(migration.name.split("_",1)[0])
            if d.one("SELECT version FROM schema_version WHERE version=?",(version,)):
                continue
            for statement in migration.read_text().split(";"):
                if statement.strip():
                    if d.pg:
                        statement=statement.replace("CREATE VIEW IF NOT EXISTS","CREATE OR REPLACE VIEW")
                    d.run(statement)
            if version == 5:
                from .profiles import backfill
                backfill(d)
            if version == 6:
                from .tiktok_history import backfill
                backfill(d)
            d.run("INSERT INTO schema_version VALUES(?)",(version,))
        from .credential_files import migrate
        migrate(d)
        d.run("DELETE FROM sessions WHERE expires<?",(time.time(),))
