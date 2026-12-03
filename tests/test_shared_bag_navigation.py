"""The shared bag must never navigate away when opened or dismissed."""
import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'frontend/static'
TEMPLATES = ROOT / 'frontend/templates'


@pytest.mark.parametrize('width', [390, 1440])
def test_bag_stays_on_product_page(width):
    partial = (TEMPLATES / '_shopping_bag.html').read_text()
    product = {'id': 1, 'name': 'Test mop', 'category': 'Mops',
               'image_url': '/static/images/default.svg', 'price_cents': 1200, 'stock': 5}
    context = {'products': [product], 'checkout_open': True,
               'guest_checkout_enabled': True, 'signed_in': False}
    markup = ('<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">'
              '<link rel="stylesheet" href="/static/style.css"><link rel="stylesheet" href="/static/truemerit-theme.css">'
              '<link rel="stylesheet" href="/static/truemerit-cart.css"></head><body>'
              '<header><a data-open-bag href="/?cart=1" aria-expanded="false">Bag <span data-bag-count>0</span></a></header>'
              '<main style="height:2000px"><h1>Test mop</h1></main>' + partial +
              '<script src="/static/js/shared-bag.js"></script></body></html>')
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 850})
        page.add_init_script("localStorage.setItem('odj-cart-v1', JSON.stringify({'1': 1}))")

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == '/products/1':
                route.fulfill(content_type='text/html', body=markup)
            elif path == '/api/bag/context':
                route.fulfill(content_type='application/json', body=json.dumps(context))
            elif path.startswith('/static/') and (STATIC / path.removeprefix('/static/')).is_file():
                route.fulfill(path=str(STATIC / path.removeprefix('/static/')))
            else:
                route.abort()

        page.route('**/*', serve)
        page.goto('http://visual.test/products/1')
        original = page.url
        trigger = page.locator('[data-open-bag]')
        drawer = page.locator('#cart-drawer')
        trigger.click()
        playwright.expect(drawer).to_have_class('cart-drawer open')
        playwright.expect(page.locator('#drawer-items')).to_contain_text('Test mop')
        page.locator('[data-step="1"]').click()
        playwright.expect(page.locator('#cart-subtotal')).to_have_text('$24.00')
        page.locator('#close-cart').click()
        playwright.expect(drawer).to_have_attribute('aria-hidden', 'true')
        playwright.expect(trigger).to_be_focused()
        assert page.url == original
        trigger.click()
        playwright.expect(page.locator('#cart-subtotal')).to_have_text('$24.00')
        page.keyboard.press('Escape')
        playwright.expect(drawer).to_have_attribute('aria-hidden', 'true')
        assert page.url == original
        browser.close()


def test_customer_pages_load_shared_bag_and_checkout_edits_in_place():
    for name in ('index.html', 'product.html', 'wholesale.html', 'account.html', 'success.html'):
        template = (TEMPLATES / name).read_text()
        assert '{% include "_shopping_bag.html" %}' in template
        assert '/static/js/shared-bag.js?' in template
    checkout = (TEMPLATES / 'checkout.html').read_text()
    assert 'href="/?cart=1"' not in checkout
    assert 'href="#checkout-items-heading"' in checkout
    account = (STATIC / 'js/account.js').read_text()
    assert 'window.TrueMeritBag.open()' in account
