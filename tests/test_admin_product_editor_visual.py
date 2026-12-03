"""Product editor browser regression using fictional data and mocked API requests."""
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
def test_product_editor_validation_and_save(width):
    markup = ENV.get_template('admin.html').render(authenticated=True, checkout_mode='demo')
    saved = []
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 900})

        def serve(route):
            path = urlsplit(route.request.url).path
            if path == '/admin':
                route.fulfill(content_type='text/html', body=markup)
            elif path == '/api/admin/summary':
                route.fulfill(json={'products': len(saved), 'orders': 0, 'demo_orders': 0,
                                    'revenue_cents': 0, 'stock': 0})
            elif path == '/api/admin/products':
                if route.request.method == 'POST':
                    saved.append(route.request.post_data_json)
                    route.fulfill(json={'id': 1, **saved[-1]})
                else:
                    route.fulfill(json=[{'id': 1, **x} for x in saved])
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
        page.locator('#overview-add').click()
        modal = page.locator('#product-modal')
        playwright.expect(modal).to_be_visible()
        playwright.expect(page.locator('#modal-title')).to_be_focused()
        page.locator('#save-product').click()
        playwright.expect(page.locator('#editor-name-error')).to_contain_text('at least two')
        page.locator('#product-form [name="name"]').fill('Example mop')
        page.locator('#product-form [name="active"]').check()
        page.locator('#save-product').click()
        playwright.expect(page.locator('#editor-price-error')).to_contain_text('before publishing')
        assert not saved
        page.locator('#product-form [name="price"]').fill('12.99')
        page.locator('#product-form [name="description"]').fill('Sample')
        playwright.expect(page.locator('#editor-description-count')).to_have_text('6 / 2,000 characters')
        for url in ('https://example.invalid/one.png', 'https://example.invalid/two.png'):
            page.locator('#image-link').fill(url)
            page.locator('#add-image-link').click()
        playwright.expect(page.locator('#editor-photo-count')).to_have_text('2 / 6 photos')
        page.locator('[data-photo-up="1"]').click()
        assert page.locator('.catalog-photo-tile img').first.get_attribute('src').endswith('two.png')
        # Wait for the hover color transition to finish before checking the exact brand color.
        page.mouse.move(0, 0)
        playwright.expect(page.locator('#save-product')).to_have_css('background-color', 'rgb(255, 130, 28)')
        assert page.locator('#product-modal .catalog-modal').evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        page.locator('#save-product').click()
        playwright.expect(modal).to_be_hidden()
        playwright.expect(page.locator('#inventory-feedback')).to_have_text('Product added.')
        assert len(saved) == 1
        assert saved[0]['price_cents'] == 1299 and saved[0]['active']
        assert saved[0]['image_url'].endswith('two.png')
        assert saved[0]['additional_images'][0].endswith('one.png')
        page.locator('[data-edit="1"]').click()
        playwright.expect(page.locator('#product-form [name="name"]')).to_have_value('Example mop')
        page.keyboard.press('Escape')
        playwright.expect(modal).to_be_hidden()
        browser.close()
