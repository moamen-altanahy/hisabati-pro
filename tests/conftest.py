"""Test environment: the suite runs the app the way a deployment does, with an admin token set.

Without this the write guard refuses every write in the tests, which is the correct production
behaviour but not what an app-level test is trying to exercise.
"""
import os as _os
import tempfile as _tempfile

# every run gets its own database file: a suite that reuses one left behind by an earlier run
# fails in a fresh checkout and passes in ours, which is the worst kind of test
_os.environ.setdefault("SQLITE_PATH", _os.path.join(_tempfile.mkdtemp(prefix="tests-"), "suite.db"))
import os

if not os.environ.get("ADMIN_TOKEN"):
    os.environ["ADMIN_TOKEN"] = "test-admin-token"
