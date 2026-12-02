"""Wholesale admin browser checks with mocked data; no messages are sent."""
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from jinja2 import Environment, FileSystemLoader, select_autoescape

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'frontend' / 'static'
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend' / 'templates')),
                  autoescape=select_autoescape())


@pytest.mark.parametrize('width', [1440, 768, 390, 320])
def test_wholesale_inbox_and_reply(width):
    markup = ENV.get_template('admin.html').render(authenticated=True, checkout_mode='demo')
    items = [
        {'id': 1, 'business_name': 'Example Office', 'product_name': 'Mop',
         'email': 'buyer@example.invalid', 'quantity': 120, 'notes': 'Please quote <details>.',
         'created_at': '2026-01-01T12:00:00Z', 'reply_status': None},
        {'id': 2, 'business_name': 'Example Shop', 'product_name': 'Cloths',
         'email': 'shop@example.invalid', 'quantity': 300, 'notes': '',
         'created_at': '2026-01-02T12:00:00Z', 'reply_status': 'sent'},
        {'id': 3, 'business_name': 'Example Warehouse', 'product_name': 'Brushes',
         'email': 'warehouse@example.invalid', 'quantity': 50, 'notes': '',
         'created_at': '2026-01-03T12:00:00Z', 'reply_status': 'failed'},
    ]
    replies = []
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 900})

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == '/admin':
                route.fulfill(content_type='text/html', body=markup)
            elif path == '/api/admin/summary':
                route.fulfill(json={'products': 0, 'orders': 0, 'demo_orders': 0,
                                    'revenue_cents': 0, 'stock': 0})
            elif path == '/api/admin/wholesale-inquiries':
                route.fulfill(json=items)
            elif path == '/api/admin/wholesale-inquiries/1/reply':
                replies.append(route.request.post_data_json)
                items[0]['reply_status'] = 'pending'
                route.fulfill(status=202, json={'ok': True, 'status': 'pending'})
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
        page.locator('[data-tab="wholesale"]').click()
        section = page.locator('#tab-wholesale')
        card = section.locator('[data-inquiry-id="1"]')
        playwright.expect(card).to_be_visible()
        playwright.expect(card).to_contain_text('TM-W-000001')
        playwright.expect(card).to_contain_text('Please quote <details>.')
        playwright.expect(section.locator('[data-inquiry-id="3"]')).to_contain_text('Check delivery status')
        section.get_by_role('searchbox').fill('TM-W-000001')
        playwright.expect(section.locator('[data-inquiry-id="2"]')).to_be_hidden()
        section.get_by_role('searchbox').fill('')
        section.locator('select').select_option('new')
        playwright.expect(card).to_be_visible()
        playwright.expect(section.locator('[data-inquiry-id="2"]')).to_be_hidden()
        section.locator('select').select_option('all')
        card.get_by_role('button', name='Reply to inquiry').click()
        message = card.locator('textarea')
        message.fill('Thank you for requesting a quote for the mop.')
        page.once('dialog', lambda dialog: dialog.dismiss())
        card.get_by_role('button', name='Queue email reply').click()
        assert not replies
        page.once('dialog', lambda dialog: dialog.accept())
        card.get_by_role('button', name='Queue email reply').click()
        playwright.expect(card.locator('.tm-wholesale-badge')).to_have_text('Queued')
        assert replies == [{'message': 'Thank you for requesting a quote for the mop.'}]
        assert card.locator('.tm-wholesale-reply-form').count() == 0
        assert section.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        browser.close()
