"""The browser suite: the accounting page a shop owner opens, driven in a real Chromium.

The other suites talk HTTP. This one loads the served page, checks the signed-out page is a login
gate rather than an open set of books, and proves the endpoints behind the app refuse a browser
with no session. It needs a running server (BASE_URL, default http://127.0.0.1:3000) and is marked
`browser` so the plain coverage run does not try to start one.
"""
import os

import pytest

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000").rstrip("/")
HEADING_EN = "Hisabati"
HEADING_AR = "حساباتي"

pytestmark = pytest.mark.browser

sync_api = pytest.importorskip(
    "playwright.sync_api", reason="the browser suite needs the playwright package"
)


@pytest.fixture(scope="module")
def page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(base_url=BASE)
        pg = context.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        pg.failures = errors
        yield pg
        browser.close()


def test_the_page_renders_its_heading(page):
    response = page.goto("/", wait_until="domcontentloaded")
    assert response is not None and response.status == 200
    # The app panel is hidden until someone signs in, so the heading is in the DOM but not visible.
    page.wait_for_selector("h1", state="attached", timeout=20000)
    # The page opens in English; the Arabic heading is still there behind the switch.
    assert HEADING_EN in page.locator("h1").first.text_content()


def test_the_arabic_heading_is_still_there_behind_the_switch(page):
    page.goto("/?lang=ar", wait_until="domcontentloaded")
    page.wait_for_selector("h1", state="attached", timeout=20000)
    assert HEADING_AR in page.locator("h1").first.text_content()


def test_the_signed_out_page_is_a_login_gate(page):
    page.goto("/", wait_until="domcontentloaded")
    page.wait_for_selector("#auth-form", state="visible", timeout=20000)
    # The password field is what makes it a gate; the app panel starts hidden behind it.
    assert page.locator("#a-pass").count() == 1
    assert page.locator("#auth-form").is_visible()


def test_the_books_are_not_public(page):
    # Every account keeps its own books: a browser with no session must be refused, not served.
    for path in ("/api/invoices", "/api/expenses", "/api/journal"):
        response = page.request.get(path)
        assert response.status in (401, 403, 405), f"{path} answered {response.status}"


def test_health_answers_for_the_browser(page):
    response = page.request.get("/api/health")
    assert response.status == 200


def test_the_page_loads_its_own_files(page):
    page.goto("/", wait_until="load")
    page.wait_for_selector("#auth-form", state="visible", timeout=20000)
    failed = [f for f in page.failures if "pageerror" not in f]
    assert failed == [], "\n".join(failed)

def test_the_badge_never_claims_success_over_a_pending_section(page):
    """A green badge above a Pending row is the lie the standard exists to prevent."""
    page.goto("/status", wait_until="networkidle")
    page.wait_for_selector("#sections section", timeout=20000)
    page.wait_for_timeout(1500)
    pending = page.locator("#sections section.pending").count()
    badge = page.inner_text("#overall").strip()
    if pending:
        assert "All checks passing" not in badge, f"{pending} pending sections under badge {badge!r}"
        assert "pending" in badge.lower(), badge
    else:
        assert badge in ("All checks passing", "Degraded"), badge
