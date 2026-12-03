"""Shipping page uses saved rates and policy text without changing checkout."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend/templates')),
                  autoescape=select_autoescape())

def render(topic='shipping', body=''):
    return ENV.get_template('store_info.html').render(
        topic=topic, title='Shipping information', body=body,
        settings={'standard_shipping_cents': 0, 'express_shipping_cents': 1899,
                  'contact_email': 'support@example.com', 'contact_phone': ''})

def test_shipping_uses_configured_rates_and_escaped_policy():
    html = render(body='Owner policy <example>\r\n\r\nSecond paragraph')
    assert 'truemerit-shipping-info.css?v=1' in html
    assert 'Standard delivery</span><strong>$0.00' in html
    assert 'Express delivery</span><strong>$18.99' in html
    assert 'Owner policy &lt;example&gt;' in html
    assert '<p class="v6-policy-text">Second paragraph</p>' in html
    for path in ('/information/contact', '/account', '/guest/order-lookup', '/information/returns'):
        assert 'href="' + path + '"' in html

def test_missing_shipping_policy_and_other_pages():
    assert 'Shipping policy details are not currently available' in render()
    for topic in ('returns', 'contact'):
        html = render(topic, 'Example policy')
        assert 'truemerit-shipping-info.css' not in html
        assert 'tm-shipping-rates' not in html
