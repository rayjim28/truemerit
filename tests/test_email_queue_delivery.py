"""Email worker failure isolation, without contacting a real SMTP server."""
import smtplib
from types import SimpleNamespace

import pytest

from backend.email_address import valid_email
from scripts.send_notifications import deliver_batch


@pytest.mark.parametrize('address', [
    'first..last@example.com', '.first@example.com', 'first.@example.com',
    'first@example..com', 'first@-example.com', 'first@example-.com',
    'name <first@example.com>', 'first@example.com,second@example.com',
    'first@example.com\nBcc: second@example.com',
])
def test_invalid_recipient_syntax(address):
    assert not valid_email(address)


@pytest.mark.parametrize('address', [
    'first.last@example.com', 'first+tag@example.com', "o'neil@example.co.uk",
    'first@sub-domain.example.com',
])
def test_valid_recipient_syntax(address):
    assert valid_email(address)


def message(id, recipient):
    return SimpleNamespace(id=id, kind='verify_email', recipient=recipient,
                           subject='Test', text_body='Test', html_body='<p>Test</p>',
                           status='pending', sent_at=None)


class Database:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1


class Server:
    def __init__(self, rejection=None):
        self.calls = []
        self.rejection = rejection

    def send_message(self, mail):
        self.calls.append(str(mail['To']))
        if self.rejection and len(self.calls) == 1:
            raise self.rejection


def test_malformed_queued_recipient_does_not_block_valid_mail(capsys):
    db, server = Database(), Server()
    messages = [message(1, 'bad..address@example.com'), message(2, 'good@example.com')]
    assert deliver_batch(db, server, messages, 'sender@example.com')
    assert [m.status for m in messages] == ['failed', 'sent']
    assert messages[0].sent_at is None and messages[1].sent_at is not None
    assert db.commits == 2
    assert server.calls == ['good@example.com']
    assert 'bad..address@example.com' not in capsys.readouterr().out


@pytest.mark.parametrize('code,detail,expected,complete', [
    (501, b'Bad recipient address syntax', 'failed', True),
    (550, b'5.1.1 No such mailbox', 'failed', True),
    (450, b'Temporary failure', 'pending', False),
    (550, b'5.7.1 Policy failure', 'pending', False),
])
def test_smtp_recipient_refusal_isolated(code, detail, expected, complete, capsys):
    db = Database()
    server = Server(smtplib.SMTPRecipientsRefused({'one@example.com': (code, detail)}))
    messages = [message(1, 'one@example.com'), message(2, 'two@example.com')]
    assert deliver_batch(db, server, messages, 'sender@example.com') is complete
    assert [m.status for m in messages] == [expected, 'sent']
    assert messages[0].sent_at is None
    assert server.calls == ['one@example.com', 'two@example.com']
    assert db.commits == (2 if complete else 1)
    assert 'one@example.com' not in capsys.readouterr().out


def test_systemic_failure_leaves_batch_pending():
    db, server = Database(), Server(smtplib.SMTPServerDisconnected('connection lost'))
    messages = [message(1, 'one@example.com'), message(2, 'two@example.com')]
    with pytest.raises(SystemExit, match='remaining notifications stay pending'):
        deliver_batch(db, server, messages, 'sender@example.com')
    assert [m.status for m in messages] == ['pending', 'pending']
    assert db.commits == 0
    assert server.calls == ['one@example.com']
