"""The status page is a page whose script must actually run.

It shipped with an orphan fragment after a duplicated block, which is a syntax error: the whole
script failed to parse, so the badge sat on "checking…" forever and none of the nine sections ever
rendered. A page that looks like it is still loading is worse than one that says it is broken.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def test_the_status_page_script_parses(client):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed here; CI runs this")

    html = client.get("/status").text
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    assert scripts, "the status page carries no script at all"

    path = Path(tempfile.mkdtemp(prefix="status-page-")) / "page.js"
    path.write_text("\n".join(scripts), encoding="utf-8")
    result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, "the status page script does not parse:\n" + result.stderr[-2000:]


def test_the_status_page_has_the_placeholder_it_replaces(client):
    # the badge starts at "checking…" on purpose; what must not happen is that it stays there, and
    # the script that changes it is the one the test above proves runs
    html = client.get("/status").text
    assert 'id="overall"' in html
    assert "status endpoint did not answer" in html, "nothing sets a failure state on the badge"
