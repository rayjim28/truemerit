"""Visual regression against the storefront's actual linked stylesheets."""
from pathlib import Path
from urllib.parse import urlsplit
import re

import pytest
playwright = pytest.importorskip('playwright.sync_api')

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'frontend' / 'static'


def luminance(rgb):
    channels = [int(v) / 255 for v in re.findall(r'\d+', rgb)[:3]]
    return sum(w * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)
               for w, v in zip((.2126, .7152, .0722), channels))


def test_search_suggestions_contrast():
    source = (ROOT / 'frontend/templates/index.html').read_text()
    links = ''.join(re.findall(r'<link rel="stylesheet"[^>]+>', source))
    # The real search markup with representative long catalog text; no live data.
    start = source.index('<div class="header-search"')
    end = source.index('<div class="nav-actions">', start)
    search = source[start:end]
    search = search.replace('id="header-search"', 'id="header-search"').replace('class="header-search"', 'class="header-search open"')
    search = search.replace('id="search-suggestions" hidden', 'id="search-suggestions"')
    search = search.replace('aria-label="Product search suggestions"></div>',
        'aria-label="Product search suggestions"><a id="suggestion-0" role="option" aria-selected="false" class="suggestion-row" href="/products/1"><img src="/static/images/default.svg" alt=""><span class="suggestion-copy"><strong>Extra long microfiber mop cleaning refill</strong><small>Mops and cleaning accessories · Sold out</small></span><span class="suggestion-price">$1,234.56</span></a></div>')
    markup = '<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">' + links + '</head><body><header class="site-header">' + search + '</header></body></html>'
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 768, 390, 320):
            page = browser.new_page(viewport={'width': width, 'height': 900})
            def serve(route):
                path = urlsplit(route.request.url).path
                if path == '/':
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
            page.goto('http://visual.test/')
            row = page.locator('.suggestion-row')
            def check(selected=False):
                bg = row.evaluate('el => getComputedStyle(el).backgroundColor')
                assert bg == ('rgb(8, 41, 86)' if selected else 'rgb(255, 255, 255)')
                for selector in ('strong', 'small', '.suggestion-price'):
                    el = row.locator(selector)
                    fg = el.evaluate('el => getComputedStyle(el).color')
                    if selected:
                        assert fg == 'rgb(255, 255, 255)'
                    lo, hi = sorted((luminance(fg), luminance(bg)))
                    assert (hi + .05) / (lo + .05) >= 4.5, (width, selector, fg, bg)
                    assert el.evaluate('el => el.scrollWidth <= el.clientWidth + 1'), (width, selector)
                box = row.bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= width + 1
            page.mouse.move(0, 0)
            check()
            row.hover()
            check(True)
            page.mouse.move(0, 0)
            row.evaluate("el => el.setAttribute('aria-selected','true')")
            check(True)
            page.close()
        browser.close()
