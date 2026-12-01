"""Open local previews of account emails without sending or queuing anything."""
from pathlib import Path
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from middleware.account_email import account_email


def main():
    folder = Path(tempfile.mkdtemp(prefix='truemerit-email-preview-'))
    examples = {
        'verify_email': 'https://example.invalid/account/verify?token=preview-only',
        'password_reset': 'https://example.invalid/account/reset#token=preview-only',
    }
    for kind, url in examples.items():
        email = account_email(kind, url)
        path = folder / (kind + '.html')
        path.write_text(email['html'], encoding='utf-8')
        (folder / (kind + '.txt')).write_text(email['text'], encoding='utf-8')
        print(path)
        webbrowser.open(path.as_uri())
    print('Local previews only. No email was sent. The preview links are deliberately inactive.')


if __name__ == '__main__':
    main()
