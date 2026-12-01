"""Test order email layouts without sending or queuing messages."""
from types import SimpleNamespace
from html.parser import HTMLParser
import pytest
from middleware.order_email import render_order_email


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.hrefs.append(dict(attrs).get('href'))


def order(**changes):
    values = dict(id='a123b456-7890-4abc-9def-123456789012', status='paid',
        subtotal_cents=2000, discount_cents=200, shipping_cents=500, tax_cents=150,
        paid_total_cents=2450, refunded_cents=0,
        items_snapshot=[{'name':'Cloths <special>', 'qty':2, 'price_cents':1000}],
        shipping_details={'name':'Sample & Customer','address':{'line1':'100 Example Street',
                          'city':'Example City','state':'MD','postal_code':'00000','country':'US'}},
        fulfillment_status='shipped', carrier='Carrier & Co', tracking_number='TRACK-123')
    values.update(changes)
    return SimpleNamespace(**values)


@pytest.mark.parametrize('kind', ['order_confirmation', 'shipping_update'])
def test_order_email_totals_and_private_link(kind):
    saved = order()
    url = 'https://example.invalid/guest/orders/preview-only'
    message = render_order_email(saved, kind, url, guest=True)
    parser = Links()
    parser.feed(message['html'])
    assert parser.hrefs == [url]
    for text in ('$20.00', '$2.00', '$5.00', '$1.50', '$24.50', saved.id, '30 days'):
        assert text in message['html'] and text in message['text']
    assert 'Cloths &lt;special&gt;' in message['html']
    assert 'Sample &amp; Customer' in message['html']
    assert 'Cloths <special>' in message['text']
    assert 'background-color:#ff821c' in message['html']
    assert 'name="viewport"' in message['html']
    assert ('TRACK-123' in message['text']) == (kind == 'shipping_update')


def test_demo_never_claims_payment_or_shipping():
    message = render_order_email(order(status='demo', paid_total_cents=0), 'shipping_update')
    assert 'DEMO ONLY' in message['html'] and 'DEMO ONLY' in message['text']
    assert 'payment is confirmed' not in message['text']
    assert 'TRACK-123' not in message['text']
    assert '$24.50' in message['text']


def test_member_email_and_recorded_total():
    message = render_order_email(order(paid_total_cents=2499), 'order_confirmation',
                                 'https://example.invalid/account#account-orders')
    assert '$24.99' in message['text']
    assert 'Sign in' in message['text']
    assert '30 days' not in message['text']
    assert 'Full order ID' not in message['text']


def test_no_link_when_guest_signer_unavailable():
    message = render_order_email(order(), 'order_confirmation', guest=True)
    assert 'Full order ID' in message['text']
    assert 'View your order securely' not in message['html']


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        render_order_email(order(), 'unknown')
