"""Inventory browser regression with isolated mock responses; never contacts the store."""
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'frontend' / 'static'
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend' / 'templates')),
                  autoescape=select_autoescape())


def test_inventory_responsive_filters_and_stock():
    markup = ENV.get_template('admin.html').render(authenticated=True, checkout_mode='demo')
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        for width in (1440, 1024, 768, 390, 320):
            products = [
                {'id': 1, 'name': 'Microfiber cloth', 'category': 'Cleaning Essentials',
                 'sku': 'TM-001', 'price_cents': 1299, 'stock': 3, 'active': True},
                {'id': 2, 'name': 'Brush <draft>', 'category': 'Brushes',
                 'sku': 'TM-002', 'price_cents': 0, 'stock': 0, 'active': False},
                {'id': 3, 'name': 'Mop', 'category': 'Mops', 'sku': 'TM-003',
                 'price_cents': 1999, 'stock': 1920, 'active': False},
            ]
            page = browser.new_page(viewport={'width': width, 'height': 900})
            requests = []

            def serve(route):
                path = urlsplit(route.request.url).path
                if path == '/admin':
                    route.fulfill(content_type='text/html', body=markup)
                elif path == '/api/admin/summary':
                    route.fulfill(json={'products': 3, 'orders': 0, 'demo_orders': 0,
                                        'revenue_cents': 0, 'stock': products[0]['stock']})
                elif path == '/api/admin/products':
                    route.fulfill(json=products)
                elif path == '/api/admin/products/1/stock':
                    requests.append(route.request.post_data_json)
                    products[0]['stock'] += route.request.post_data_json['change']
                    route.fulfill(json={'stock': products[0]['stock']})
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
            if width <= 850:
                page.locator('#admin-menu-toggle').click()
            page.locator('.side-nav[data-tab="inventory"]').click()
            playwright.expect(page.locator('#inventory-count')).to_have_text('3 of 3 products')
            row = page.locator('[data-inventory-id="1"]')
            playwright.expect(row).to_be_visible()
            assert row.locator('.edit-action').evaluate(
                "el => getComputedStyle(el).backgroundColor") == 'rgb(255, 130, 28)'
            assert row.locator('.admin-product strong').evaluate(
                "el => getComputedStyle(el).color") == 'rgb(8, 41, 86)'
            page.locator('#inventory-filter').select_option('draft')
            playwright.expect(page.locator('#inventory-count')).to_have_text('1 of 3 products')
            playwright.expect(page.locator('[data-inventory-id="2"] [data-change="-1"]')).to_be_disabled()
            page.locator('#inventory-filter').select_option('all')
            page.locator('#inventory-search').fill('TM-001')
            playwright.expect(page.locator('#inventory-count')).to_have_text('1 of 3 products')
            row.locator('[data-change="1"]').click()
            playwright.expect(page.locator('#inventory-feedback')).to_have_text('Stock updated.')
            playwright.expect(row.locator('.stock-control span')).to_have_text('4')
            assert requests == [{'change': 1}]
            page.locator('#inventory-search').fill('')
            playwright.expect(page.locator('#inventory-count')).to_have_text('3 of 3 products')
            assert page.locator('#tab-inventory').evaluate(
                'el => el.scrollWidth <= el.clientWidth + 1')
            if width <= 720 or 851 <= width <= 1100:
                assert row.evaluate("el => getComputedStyle(el).display") == 'grid'
            page.close()
        browser.close()
