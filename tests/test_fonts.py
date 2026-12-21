"""The Arabic font must come from this deployment, and the footer must not invent a number.

Two defects this holds shut: the page asked Google Fonts for its typeface while its own CSP refused
that host, so every load fell back to a system font; and the footer badge carried a hardcoded test
count that disagreed with the app's own /status.json and with the repo's status.json.
"""
from __future__ import annotations

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


def test_the_page_asks_no_external_host_for_its_font(client):
    html = client.get("/").text
    assert "fonts.googleapis.com" not in html, "the page still asks Google Fonts for its typeface"
    assert "fonts.gstatic.com" not in html, "the page still preconnects to the font CDN"
    assert "/static/fonts/fonts.css" in html, "the page does not link the self-hosted stylesheet"


def test_the_self_hosted_font_files_are_served(client):
    css = client.get("/static/fonts/fonts.css")
    assert css.status_code == 200, css.status_code
    assert css.headers["content-type"].startswith("text/css"), css.headers["content-type"]
    assert css.text.count("@font-face") >= 4, css.text.count("@font-face")

    face = client.get("/static/fonts/ibm-plex-sans-arabic-400-arabic.woff2")
    assert face.status_code == 200, face.status_code
    assert face.headers["content-type"] == "font/woff2", face.headers["content-type"]
    assert len(face.content) > 10_000, len(face.content)


def test_the_footer_reads_the_published_count_instead_of_a_hardcoded_one(client):
    html = client.get("/").text
    assert "fetch('/status.json'" in html, "the footer does not read the published count"
    # the old badge printed a frozen string like "17 → 21 tests"
    assert "CFG.tests+' tests'" not in html, "the footer still prints a hardcoded test count"


def test_every_font_file_the_stylesheet_names_exists():
    css = (HERE / "static" / "fonts" / "fonts.css").read_text(encoding="utf-8")
    named = {part.split(")")[0] for part in css.split("url(")[1:]}
    assert named, "the stylesheet names no font files"
    for path in named:
        assert path.startswith("/static/fonts/"), path
        local = HERE / path.lstrip("/")
        assert local.exists(), f"{path} is named by the stylesheet but missing from the repo"


def test_woff2_is_registered_as_a_font_type():
    # Python 3.10's mimetypes has no woff2 entry, so the deployed static mount answered text/plain
    # and the browser refused the font. This holds the registration in place whatever the version.
    import mimetypes

    import app.main  # noqa: F401 - importing the app registers the type

    assert mimetypes.guess_type("ibm-plex-sans-arabic-400-arabic.woff2")[0] == "font/woff2"


def test_the_badge_looks_the_count_up_inside_its_own_shadow_root(client):
    # the badge is rendered into a shadow root, where document.getElementById cannot reach it
    html = client.get("/").text
    assert "btn.querySelector('#testcount')" in html, "the badge lookup cannot see its own shadow root"
    assert "document.getElementById('testcount')" not in html, "the badge still looks itself up on document"
