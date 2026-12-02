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


def test_analytics_uses_brand_palette():
    markup = ENV.get_template('admin.html').render(authenticated=True, checkout_mode='demo')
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
            page.evaluate("""() => {
                document.querySelector('#tab-overview').hidden = true;
                document.querySelector('#tab-analytics').hidden = false;
                document.querySelector('#v74-analytics-stats').innerHTML =
                    '<div class="v74-stat"><span>Verified revenue</span><strong>$0.00</strong></div>';
                document.querySelector('#v74-daily-chart').innerHTML =
                    '<div class="v74-chart-day"><span class="v74-bar" style="height:50%"></span><small>12-01</small></div>';
                document.querySelector('#v74-popular-products').innerHTML =
                    '<div class="v74-product-line"><strong>Mop</strong><span>6 views</span></div>';
            }""")
            assert page.locator('.v74-bar').evaluate("el => getComputedStyle(el).backgroundColor") == 'rgb(255, 130, 28)'
            assert page.locator('.v74-stat').evaluate("el => getComputedStyle(el).backgroundColor") == 'rgb(234, 243, 252)'
            for selector in ('.v74-stat span', '.v74-stat strong', '.v74-analytics-panel h3',
                             '.v74-chart-day small', '.v74-product-line strong', '.v74-product-line span'):
                fg, bg = page.locator(selector).first.evaluate("""el => {
                    let bg = el;
                    while (bg && getComputedStyle(bg).backgroundColor === 'rgba(0, 0, 0, 0)') bg = bg.parentElement;
                    return [getComputedStyle(el).color, getComputedStyle(bg).backgroundColor];
                }""")
                lo, hi = sorted((luminance(fg), luminance(bg)))
                assert (hi + .05) / (lo + .05) >= 4.5, (width, selector, fg, bg)
            page.close()
        browser.close()
