"""Send pending TrueMerit notification emails via SMTP when explicitly enabled.

Usage:
 python scripts/send_notifications.py            # count pending, safe no-op
 python scripts/send_notifications.py --send     # SMTP required; sends in small batch
 Run --send periodically with a trusted task scheduler once configured.
"""
from pathlib import Path
import sys, os, smtplib, ssl, argparse
from email.message import EmailMessage
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1]/'.env')
from sqlalchemy import select
from database import create_tables, SessionLocal, EmailOutbox, StoreSettings, now
from backend.email_address import valid_email

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--send',action='store_true',help='Actually deliver queued messages')
    args=parser.parse_args();create_tables()
    with SessionLocal() as db:
        pending=db.scalars(select(EmailOutbox).where(EmailOutbox.status=='pending').order_by(EmailOutbox.id).limit(20)).all()
        print('Pending messages (up to 20):',len(pending))
        if not args.send:
            print('No emails sent. Add --send when SMTP is configured.');return
        if not pending: return
        host=os.getenv('SMTP_HOST',''); username=os.getenv('SMTP_USERNAME','');password=os.getenv('SMTP_PASSWORD','');sender=os.getenv('SMTP_FROM','')
        port=int(os.getenv('SMTP_PORT','587'))
        if not (host and username and password and sender and port==587):
            raise SystemExit('SMTP delivery requires SMTP_HOST, SMTP_PORT=587, SMTP_USERNAME, SMTP_PASSWORD and SMTP_FROM in private .env.')
        # STARTTLS strictly required. Fail closed on unsupported or refused TLS.
        with smtplib.SMTP(host,port,timeout=20) as server:
            server.ehlo();server.starttls(context=ssl.create_default_context());server.ehlo();server.login(username,password)
            if not deliver_batch(db, server, pending, sender):
                raise SystemExit('Some notifications remain pending after recipient rejection.')


def deliver_batch(db, server, pending, sender):
    """Isolate bad recipients, preserve retryable messages and commit each outcome."""
    retryable = False
    for message in pending:
        if not valid_email(message.recipient):
            message.status = 'failed'
            db.commit()
            print('Notification failed: invalid recipient syntax', message.id, message.kind)
            continue
        mail = EmailMessage()
        mail['From'] = sender
        mail['To'] = message.recipient
        mail['Subject'] = message.subject
        if message.kind == 'wholesale_reply':
            settings = db.get(StoreSettings, 1)
            contact = (settings.contact_email or '').strip() if settings else ''
            mail['Reply-To'] = contact if valid_email(contact) else 'truemeritsupplies@gmail.com'
        mail.set_content(message.text_body)
        mail.add_alternative(message.html_body, subtype='html')
        try:
            server.send_message(mail)
        except smtplib.SMTPRecipientsRefused as exc:
            # Only explicit bad-mailbox responses are terminal. Provider policy
            # blocks, throttling and other failures remain retryable.
            responses = list(exc.recipients.values())
            if responses and all(code in (501, 553) or
                    (500 <= code < 600 and any(detail.startswith(status)
                        for status in (b'5.1.1', b'5.1.3')))
                    for code, detail in responses):
                message.status = 'failed'
                db.commit()
                print('Notification failed: recipient rejected', message.id, message.kind)
            else:
                retryable = True
                print('Notification pending: recipient refusal', message.id, message.kind)
            continue
        except smtplib.SMTPException:
            # Connection, authentication, DATA and other systemic failures are
            # not recipient errors. Do not discard queued emails or leak addresses.
            raise SystemExit('SMTP delivery failed; remaining notifications stay pending.') from None
        message.status = 'sent'
        message.sent_at = now()
        db.commit()
        print('Sent notification', message.id, message.kind)
    return not retryable


if __name__=='__main__':main()
