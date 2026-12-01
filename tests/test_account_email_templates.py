"""Check account email copy, links, and plain-text fallback without sending mail."""
from html import escape
from html.parser import HTMLParser

import pytest
from middleware.account_email import account_email


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.hrefs.append(dict(attrs).get('href'))


@pytest.mark.parametrize('kind,path,expiry,action', [
    ('verify_email', '/account/verify?token=example', '24 hours', 'Verify my email'),
    ('password_reset', '/account/reset#token=example', '30 minutes', 'Reset my password'),
])
def test_account_email_preserves_link_and_has_matching_text(kind, path, expiry, action):
    url = 'https://example.invalid' + path
    message = account_email(kind, url)
    parser = Links()
    parser.feed(message['html'])
    assert parser.hrefs == [url, url]
    assert url in message['text'].splitlines()
    assert expiry in message['html'] and expiry in message['text']
    assert action in message['html'] and action in message['text']
    assert 'TrueMerit' in message['subject']
    assert 'ODJ Group LLC' in message['html']
    assert 'do not share this link' in message['text']
    assert 'name="viewport"' in message['html']
    assert 'background-color:#ff821c' in message['html']
    assert 'color:#082956' in message['html']


def test_account_email_escapes_html_attributes():
    url = 'https://example.invalid/account/verify?token=test&note="quoted"'
    message = account_email('verify_email', url)
    assert escape(url, quote=True) in message['html']
    parser = Links()
    parser.feed(message['html'])
    assert parser.hrefs == [url, url]


def test_unknown_account_email_type_fails_closed():
    with pytest.raises(ValueError):
        account_email('unknown', 'https://example.invalid')
