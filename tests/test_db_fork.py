"""The connection pool must keep working in a forked worker after its first
connections are retired. gunicorn --preload creates the app in the master and
forks the worker; a pool opened before the fork has no background threads in
the child, so it cannot make replacement connections. Skipped without a database."""
from __future__ import annotations

import os
import sys
import time

import pytest

from app import db


@pytest.fixture(autouse=True)
def require_db(app):
    if not db.ping():
        pytest.skip("No database available")


@pytest.mark.skipif(sys.platform == "darwin", reason=(
    "macOS cannot safely look up hostnames in a child forked from a threaded "
    "process (the child crashes); the host runs Linux, where this test applies"))
def test_pool_survives_fork_and_connection_retirement(monkeypatch):
    monkeypatch.setattr(db, "POOL_MAX_IDLE", 2)
    monkeypatch.setattr(db, "POOL_MAX_LIFETIME", 3)
    monkeypatch.setattr(db, "_pool", None)
    db.query("select 1")                     # pool opened in the "master"

    pid = os.fork()
    if pid == 0:                             # the "worker"
        code = 0
        try:
            deadline = time.time() + 9       # well past idle and lifetime limits
            while time.time() < deadline:
                assert db.query("select 1 as ok")[0]["ok"] == 1
                time.sleep(0.5)
        except BaseException:                # noqa: BLE001 — report via exit code
            code = 1
        os._exit(code)
    _, status = os.waitpid(pid, 0)
    assert os.WIFEXITED(status), "forked worker crashed"
    assert os.WEXITSTATUS(status) == 0, "pool stopped working in the forked worker"
