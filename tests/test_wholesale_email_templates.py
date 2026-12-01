"""Check wholesale email rendering without sending or queuing messages."""
from types import SimpleNamespace
from html.parser import HTMLParser
from middleware.wholesale_email import inquiry_email, reply_email


def example():
    return SimpleNamespace(id=12, business_name='Sample & Co', product_name='Brush <large>',
                           email='customer@example.invalid', quantity=1200,
                           notes='Please confirm availability.\nInclude <details>.')


def test_admin_inquiry_has_reference_and_escaped_details():
    inquiry = example()
    mail = inquiry_email(inquiry, 'https://example.invalid/admin')
    assert mail['subject'] == 'TrueMerit wholesale inquiry #12'
    for value in ('TM-W-000012', '1,200', 'customer@example.invalid', 'not an order'):
        assert value in mail['html'] and value in mail['text']
    assert 'Sample &amp; Co' in mail['html']
    assert 'Brush &lt;large&gt;' in mail['html']
    assert 'Include &lt;details&gt;.' in mail['html']
    assert 'Include <details>.' in mail['text']
    assert 'href="https://example.invalid/admin"' in mail['html']
    assert 'name="viewport"' in mail['html']


def test_customer_reply_preserves_approved_copy():
    copy = 'Hello,\n\nWe can review <pricing> for your request.\nThank you.'
    mail = reply_email(example(), copy)
    assert mail['subject'] == 'Re: TrueMerit bulk pricing request #12'
    assert copy in mail['text']
    assert 'Hello,<br><br>We can review &lt;pricing&gt;' in mail['html']
    assert '<pricing>' not in mail['html']
    assert 'TM-W-000012' in mail['html'] and 'TM-W-000012' in mail['text']
    assert 'reply directly' in mail['html'] and 'reply directly' in mail['text']
    assert 'customer@example.invalid' not in mail['html']
    assert 'Include <details>' not in mail['text']


def test_admin_link_is_optional():
    mail = inquiry_email(example())
    assert 'Open admin dashboard' not in mail['html']
    assert 'Open admin dashboard' not in mail['text']
