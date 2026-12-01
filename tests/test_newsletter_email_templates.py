"""Newsletter rendering and consent-flow regression checks."""
from html.parser import HTMLParser
import pytest
from middleware.newsletter_email import render_newsletter_email


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.hrefs.append(dict(attrs).get('href'))


@pytest.mark.parametrize('kind,action,copy', [
    ('confirm_newsletter', 'Confirm my subscription', '7 days'),
    ('welcome_newsletter', 'Unsubscribe from updates', 'Essential order and account security emails'),
])
def test_newsletter_email_matches_plain_text_and_preserves_link(kind, action, copy):
    url = 'https://example.invalid/newsletter/example?token=preview&value=test'
    message = render_newsletter_email(kind, url)
    parser = Links()
    parser.feed(message['html'])
    assert parser.hrefs == [url, url]
    assert url in message['text'].splitlines()
    assert action in message['html'] and action in message['text']
    assert copy in message['html'] and copy in message['text']
    assert 'background-color:#ff821c' in message['html']
    assert 'name="viewport"' in message['html']


def test_unknown_newsletter_email_kind():
    with pytest.raises(ValueError):
        render_newsletter_email('unknown', 'https://example.invalid')
