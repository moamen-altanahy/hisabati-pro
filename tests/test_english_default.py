"""The interface opens in English, and Arabic stays one click away.

The owner's rule: every app opens in the language companies and clients judge it in. Arabic is
not removed, it is the switch, and the page has to be whole in both directions: English left to
right with no Arabic left behind, and Arabic right to left with the Arabic text intact.
"""
import os
import re

ARABIC_DIGITS = re.compile(r"[\u0660-\u0669]")

import pytest

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:3000").rstrip("/")
ARABIC = re.compile(r"[\u0600-\u06FF]")

sync_api = pytest.importorskip(
    "playwright.sync_api", reason="the browser suite needs the playwright package"
)

pytestmark = pytest.mark.browser

# Every Arabic text a visitor can see in English mode, read from the live document.
VISIBLE_ARABIC = """
() => {
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = w.nextNode())) {
    const t = n.nodeValue;
    if (!t || !/[\\u0600-\\u06FF]/.test(t) || !t.trim()) continue;
    const el = n.parentElement;
    if (!el || el.closest('script,style')) continue;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width === 0 || r.height === 0 || st.visibility === 'hidden') continue;
    out.push(t.trim());
  }
  for (const el of document.body.querySelectorAll('[placeholder],[title],[aria-label],[data-lbl]')) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    for (const a of ['placeholder', 'title', 'aria-label', 'data-lbl']) {
      const v = el.getAttribute(a);
      if (v && /[\\u0600-\\u06FF]/.test(v)) out.push('@' + a + ': ' + v);
    }
  }
  return out;
}
"""


@pytest.fixture(scope="module")
def browser_page():
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(base_url=BASE)
        pg = context.new_page()
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.failures = errors
        yield pg
        browser.close()


def test_the_page_opens_in_english_left_to_right(browser_page):
    browser_page.goto("/", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#auth-form", state="visible", timeout=20000)
    assert browser_page.evaluate("() => document.documentElement.lang") == "en"
    assert browser_page.evaluate("() => document.documentElement.dir") == "ltr"
    assert "Hisabati" in browser_page.title()


def test_the_english_page_carries_no_arabic_but_the_switch(browser_page):
    browser_page.goto("/", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#auth-form", state="visible", timeout=20000)
    browser_page.wait_for_timeout(600)
    left = [t for t in browser_page.evaluate(VISIBLE_ARABIC) if "العربية" not in t]
    assert left == [], f"Arabic left on the English page: {left}"
    assert browser_page.locator("#btn-lang-auth").is_visible()


def test_the_switch_gives_the_whole_interface_back_in_arabic(browser_page):
    browser_page.goto("/?lang=ar", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#auth-form", state="visible", timeout=20000)
    browser_page.wait_for_timeout(600)
    assert browser_page.evaluate("() => document.documentElement.lang") == "ar"
    assert browser_page.evaluate("() => document.documentElement.dir") == "rtl"
    assert browser_page.locator("#btn-lang-auth").text_content().strip() == "English"
    labels = [browser_page.locator("#auth-form label").nth(i).text_content() for i in range(2)]
    assert any(ARABIC.search(t or "") for t in labels), f"the Arabic form lost its Arabic: {labels}"


def test_the_switch_itself_moves_between_the_two_languages(browser_page):
    browser_page.goto("/?lang=en", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#btn-lang-auth", state="visible", timeout=20000)
    assert browser_page.locator("#btn-lang-auth").text_content().strip() == "العربية"
    browser_page.click("#btn-lang-auth")
    browser_page.wait_for_timeout(1200)
    assert browser_page.evaluate("() => document.documentElement.dir") == "rtl"
    browser_page.click("#btn-lang-auth")
    browser_page.wait_for_timeout(1200)
    assert browser_page.evaluate("() => document.documentElement.dir") == "ltr"


def test_the_served_page_declares_english_and_keeps_the_arabic_switch():
    from pathlib import Path

    html = Path(__file__).resolve().parents[1] / "static" / "index.html"
    text = html.read_text(encoding="utf-8")
    assert '<html lang="en" dir="ltr">' in text
    assert 'id="btn-lang"' in text and 'id="btn-lang-auth"' in text
    # The dictionary is the only place Arabic UI text is translated, whole phrases at a time.
    assert '"لوحة التحكم": "Dashboard"' in text
    assert "trFlat" in text


def test_the_english_screen_counts_in_western_digits(browser_page):
    browser_page.goto("/?lang=en", wait_until="domcontentloaded")
    browser_page.wait_for_timeout(1500)
    assert browser_page.evaluate("() => typeof fmt") == "function", "the money helper is on the page"
    assert browser_page.evaluate("() => fmt(123450)") == "1,234.50"


def test_the_arabic_screen_counts_in_arabic_digits(browser_page):
    browser_page.goto("/?lang=ar", wait_until="domcontentloaded")
    browser_page.wait_for_timeout(1500)
    formatted = browser_page.evaluate("() => fmt(123450)")
    assert ARABIC_DIGITS.search(formatted), f"Arabic mode still counts in Western digits: {formatted}"


def test_the_money_helper_reads_the_language_rather_than_a_fixed_locale():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "static" / "index.html").read_text(encoding="utf-8")
    assert "window.__numLocale = LANG" in text
    assert "toLocaleString(numLocale()" in text


def test_the_trial_bar_is_written_in_the_pages_own_language(browser_page):
    """The bar a visitor sees is one language, not both: English mode carries English only."""
    # The language is pinned here: an earlier test in this file switches to Arabic, and that cookie
    # outlives the page and even a ?lang= on a route that redirects. Clearing it makes the test
    # independent of the order it runs in, which is what made it pass in CI and fail locally.
    browser_page.context.clear_cookies()
    browser_page.goto(BASE + "/demo?lang=en", wait_until="domcontentloaded")
    browser_page.wait_for_selector("#visitorBar", state="visible", timeout=25000)
    browser_page.wait_for_timeout(1200)
    text = browser_page.inner_text("#visitorBar")
    assert "Trial books" in text
    assert not ARABIC.search(text), f"Arabic left in the English trial bar: {text!r}"
    assert "Reset" in text and "Exit" in text

def test_the_footer_count_is_arabic_in_arabic_mode(browser_page):
    """The footer badge lives in a shadow root; a walk of document.body never reached it."""
    page = browser_page
    page.goto(BASE + "/?lang=ar")
    page.wait_for_timeout(2500)
    body = page.inner_text("body")
    western = [ln for ln in body.splitlines() if ln.strip() and any(ch.isdigit() and ch.isascii() for ch in ln)]
    assert not western, western[:5]
