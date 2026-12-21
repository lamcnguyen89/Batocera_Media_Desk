"""Persistent snapshots of the media library views."""
import json
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from . import DB_DIR

DB = DB_DIR / 'media-library.db'
lock = threading.RLock()


@contextmanager
def database():
    """Open a short-lived SQLite transaction and ensure the snapshot table exists."""
    DB.parent.mkdir(mode=0o700, exist_ok=True)
    with closing(sqlite3.connect(DB)) as conn, conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS catalogs (
                section TEXT, view TEXT, source TEXT, payload TEXT NOT NULL,
                PRIMARY KEY (section, view, source)
            )
        ''')
        yield conn


def read(section, view, root, profile, scan, refresh=False):
    """Reuse a snapshot only for the matching media root, Kodi profile, section and view.

    Serialize scans with invalidation so a stale scan cannot overwrite a local file change.
    """
    source = json.dumps([str(root), str(profile)])
    with lock:
        if not refresh:
            with database() as conn:
                row = conn.execute(
                    'SELECT payload FROM catalogs WHERE section=? AND view=? AND source=?',
                    (section, view, source),
                ).fetchone()
            if row is not None:
                return json.loads(row[0])
        payload = scan()
        # An unavailable library can appear later, for example when a drive mounts.
        if root.is_dir():
            with database() as conn:
                conn.execute(
                    'INSERT OR REPLACE INTO catalogs VALUES (?, ?, ?, ?)',
                    (section, view, source, json.dumps(payload)),
                )
        return payload


def invalidate(section):
    """Drop all saved views for one section when its source changes."""
    with lock:
        if DB.is_file():
            with database() as conn:
                conn.execute('DELETE FROM catalogs WHERE section=?', (section,))


def walk(root):
    """Skip missing roots and surface errors that would produce a partial index."""
    def on_error(error):
        if not isinstance(error, FileNotFoundError) or error.filename != str(root):
            raise error

    return os.walk(root, onerror=on_error)
