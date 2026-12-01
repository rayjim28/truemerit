"""Browser regression for the admin overview's real stylesheet cascade."""
from pathlib import Path
import re

import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'frontend' / 'static'
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend' / 'templates')),
                  autoescape=select_autoescape())


def luminance(rgb):
    channels = [int(value) / 255 for value in re.findall(r'\d+', rgb)[:3]]
    return sum(weight * (value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4)
               for weight, value in zip((.2126, .7152, .0722), channels))


def test_overview_text_contrast():
    markup = ENV.get_template('admin.html').render(authenticated=True, checkout_mode='demo')
    # Render the actual template and styles; no API, login, customer data, or network calls.
    markup = re.sub(r'<script\b[^>]*>[\s\S]*?</script>', '', markup)
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 768, 390, 320):
            page = browser.new_page(viewport={'width': width, 'height': 900})

            def serve(route):
                from urllib.parse import urlsplit
                path = urlsplit(route.request.url).path
                if path == '/admin':
                    route.fulfill(content_type='text/html', body=markup)
                elif path.startswith('/static/'):
                    file = STATIC / path.removeprefix('/static/')
                    if file.is_file():
                        route.fulfill(path=str(file))
                    else:
                        route.abort()
                else:
                    route.abort()

            page.route('**/*', serve)
            page.goto('http://visual.test/admin')
            panel = page.locator('#tab-overview .admin-welcome')
            for selector in ('.section-kicker', 'h2', 'h2 em', 'p:not(.v5-demo-caption)',
                             '.v5-demo-caption', '.v5-demo-caption strong', '#overview-add'):
                fg, bg = panel.locator(selector).evaluate("""el => {
                    let bg = el;
                    while (bg && getComputedStyle(bg).backgroundColor === 'rgba(0, 0, 0, 0)') bg = bg.parentElement;
                    return [getComputedStyle(el).color, getComputedStyle(bg).backgroundColor];
                }""")
                lo, hi = sorted((luminance(fg), luminance(bg)))
                assert (hi + .05) / (lo + .05) >= 4.5, (width, selector, fg, bg)
            page.close()
        browser.close()
