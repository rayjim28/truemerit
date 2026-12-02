"""Preview newsletter emails locally without sending messages."""
from pathlib import Path
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from middleware.newsletter_email import render_newsletter_email


def main():
    folder = Path(tempfile.mkdtemp(prefix='truemerit-newsletter-preview-'))
    for kind, action in [('confirm_newsletter', 'confirm'), ('welcome_newsletter', 'unsubscribe')]:
        message = render_newsletter_email(kind, 'https://example.invalid/newsletter/' + action + '?token=preview-only')
        path = folder / (kind + '.html')
        path.write_text(message['html'], encoding='utf-8')
        (folder / (kind + '.txt')).write_text(message['text'], encoding='utf-8')
        print(path)
        webbrowser.open(path.as_uri())
    print('Local previews only. No messages were queued or sent.')


if __name__ == '__main__':
    main()
