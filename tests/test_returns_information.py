"""Returns page renders the owner's actual policy and safe recovery links."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend/templates')),
                  autoescape=select_autoescape())


def render(topic='returns', body=''):
    return ENV.get_template('store_info.html').render(
        topic=topic, title='Returns & refunds', body=body,
        settings={'standard_shipping_cents': 799, 'express_shipping_cents': 1599,
                  'contact_email': 'support@example.com', 'contact_phone': ''})


def test_returns_preserve_owner_policy_and_escape_markup():
    html = render(body='Owner policy <example>\r\n\r\nAdditional terms')
    assert 'truemerit-returns-info.css?v=1' in html
    assert 'Owner policy &lt;example&gt;' in html
    assert '<p class="v6-policy-text">Additional terms</p>' in html
    assert 'do not approve a return or guarantee a refund' in html
    assert 'not currently available here' not in html
    for path in ('/information/contact', '/account', '/guest/order-lookup', '/information/shipping'):
        assert 'href="' + path + '"' in html


def test_returns_missing_policy_does_not_invent_terms():
    for body in ('', '  \r\n  '):
        html = render(body=body)
        assert 'The return and refund policy is not currently available here' in html
        assert 'Contact customer support' in html
        assert 'tm-returns-empty' in html


def test_returns_styles_and_steps_are_isolated():
    for topic in ('contact', 'shipping'):
        html = render(topic, 'Owner policy')
        assert 'truemerit-returns-info.css' not in html
        assert 'tm-returns-steps' not in html
