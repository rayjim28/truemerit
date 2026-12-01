"""Preview wholesale notifications locally without sending or queuing mail."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from middleware.wholesale_email import inquiry_email, reply_email


def main():
    folder = Path(tempfile.mkdtemp(prefix='truemerit-wholesale-preview-'))
    inquiry = SimpleNamespace(id=12, business_name='Example Office', product_name='Microfiber cleaning cloths',
                              email='buyer@example.invalid', quantity=120,
                              notes='Please confirm bulk availability and shipping options.')
    reply = 'Hello,\n\nThank you for contacting TrueMerit Cleaning Supplies. We are reviewing your request for 120 units and will follow up with pricing and availability.\n\nBest regards,\nTrueMerit Cleaning Supplies'
    messages = {
        'wholesale_inquiry': inquiry_email(inquiry, 'https://example.invalid/admin'),
        'wholesale_reply': reply_email(inquiry, reply),
    }
    for kind, message in messages.items():
        path = folder / (kind + '.html')
        path.write_text(message['html'], encoding='utf-8')
        (folder / (kind + '.txt')).write_text(message['text'], encoding='utf-8')
        print(path)
        webbrowser.open(path.as_uri())
    print('Fictional local previews only. No messages were queued or sent.')


if __name__ == '__main__':
    main()
