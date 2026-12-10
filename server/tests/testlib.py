"""Shared helpers for the end-to-end tests: base URL from argv, and cleanup of the local DB only when it really is
the DB of the server under test (tools/purge_test_accounts.py works on the local DB = $PIXELZ_DATA or server/data).
"""
import os
import pathlib
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "tools"))


def base_url(default="http://127.0.0.1:8080/"):
    """First positional argument (options start with --), always with a trailing slash (HeroClient needs it)."""
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    return (args[0] if args else default).rstrip("/") + "/"


def local_db_path():
    """Same rule as pixelz/config.py."""
    data = os.environ.get("PIXELZ_DATA", os.path.join(HERE, "..", "data"))
    return os.path.normpath(os.path.join(data, "pixelz.db"))


def local_db_has(sdk_id):
    """True if the local DB contains the account `sdk_id` (just created through the server under test)."""
    path = local_db_path()
    if not os.path.isfile(path):
        return False
    try:
        c = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            return c.execute("SELECT 1 FROM users WHERE sdk_id=?", (sdk_id,)).fetchone() is not None
        finally:
            c.close()
    except sqlite3.Error:
        return False


def purge_local(is_local):
    """Delete test accounts + their journal entries from the local DB, unless --keep or the DB is not the server's."""
    if "--keep" in sys.argv:
        return
    if not is_local:
        print("cleanup skipped: %s is not the tested server's DB (set PIXELZ_DATA to the server's data dir, or run "
              "tools/purge_test_accounts.py next to that server)" % local_db_path())
        return
    if TOOLS not in sys.path:
        sys.path.insert(0, TOOLS)
    import purge_test_accounts
    purge_test_accounts.purge()
