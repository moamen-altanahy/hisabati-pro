from playwright.sync_api import sync_playwright
import os
with sync_playwright() as p:
    b=p.chromium.launch(); pg=b.new_page()
    for l in('ar','en'):
        pg.goto('file://'+os.path.abspath(f'case-study-{l}.html')); pg.wait_for_timeout(500)
        pg.pdf(path=f'Hisabati-Pro-case-study-{l.upper()}.pdf',format='A4',print_background=True)
    b.close()
