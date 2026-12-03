"""Contact information respects saved support channels and safe fallbacks."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
ENV = Environment(loader=FileSystemLoader(str(ROOT / 'frontend/templates')),
                  autoescape=select_autoescape())


def render(email='', phone='', topic='contact'):
    return ENV.get_template('store_info.html').render(
        topic=topic, title='Contact TrueMerit Cleaning Supplies', body='Owner policy',
        settings={'standard_shipping_cents': 799, 'express_shipping_cents': 1599,
                  'contact_email': email, 'contact_phone': phone})


def test_contact_uses_owner_channels_and_valid_links():
    html = render(' support@example.com ', ' +1 (555) 123-4567 ')
    assert 'truemerit-contact-info.css?v=1' in html
    assert 'href="mailto:support@example.com"' in html
    assert 'href="tel:+15551234567"' in html
    assert 'Direct contact details are not currently available' not in html
    for path in ('/account', '/guest/order-lookup', '/information/shipping',
                 '/information/returns', '/wholesale'):
        assert 'href="' + path + '"' in html
    assert 'Never send your password or full payment card details' in html


def test_contact_missing_channels_are_not_rendered():
    html = render('support@example.com', '  ')
    assert 'mailto:' in html and 'tel:' not in html
    html = render('', '(555) 123-4567')
    assert 'mailto:' not in html and 'href="tel:5551234567"' in html
    html = render('  ', '+ ( ) . -')
    assert 'Direct contact details are not currently available' in html
    assert 'mailto:' not in html and 'tel:' not in html
    assert 'tm-contact-shortcut' in html


def test_contact_email_query_characters_are_encoded():
    html = render('help+orders@example.com')
    assert 'href="mailto:help%2Borders@example.com"' in html


def test_contact_layout_is_isolated():
    for topic in ('returns', 'shipping'):
        html = render(topic=topic)
        assert 'truemerit-contact-info.css' not in html
        assert 'tm-contact-shortcuts' not in html
