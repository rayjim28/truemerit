"""Email outbox and safe email template generation. No network calls from request handlers.

Only scripts/send_notifications.py can send pending messages after SMTP is configured.
"""
import html
import os
from urllib.parse import quote
from backend.guest_orders import guest_order_token
from middleware.account_email import account_email
from sqlalchemy import select
from database import StoreSettings, EmailOutbox


def store_settings(db):
    saved = db.get(StoreSettings, 1)
    if saved:
        return {
            'contact_email':saved.contact_email, 'contact_phone':saved.contact_phone,
            'announcement':saved.announcement, 'shipping_policy':saved.shipping_policy,
            'return_policy':saved.return_policy,
            'standard_shipping_cents':saved.standard_shipping_cents,
            'express_shipping_cents':saved.express_shipping_cents,
        }
    return {
        'contact_email':'truemeritsupplies@gmail.com','contact_phone':'(347) 754-7717','announcement':'',
        'shipping_policy':'','return_policy':'',
        'standard_shipping_cents':int(os.getenv('SHIPPING_CENTS','795')),
        'express_shipping_cents':int(os.getenv('EXPRESS_SHIPPING_CENTS','1495')),
    }


def money(cents):
    return '${:,.2f}'.format(int(cents or 0)/100)


def email_layout(heading, body, notice=''):
    notice_html = '<p style="padding:12px;background:#173e68;color:#fff0de;border-left:3px solid #ff821c">'+html.escape(notice)+'</p>' if notice else ''
    return ('''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>TrueMerit Cleaning Supplies</title></head>
    <body style="margin:0;background:#061b3a;padding:32px 12px;font-family:Arial,sans-serif;color:#f5f0e8">
    <main style="max-width:600px;margin:auto;padding:36px;background:#0d2e58;border:1px solid #3574ac">
    <p style="font-size:12px;letter-spacing:4px;color:#ff9b42">TRUEMERIT CLEANING SUPPLIES</p>
    <h1 style="font-family:Georgia,serif;font-size:32px;color:#f5faff">'''+html.escape(heading)+'''</h1>'''+notice_html+body+'''
    <hr style="border:0;border-top:1px solid #3c6590;margin:28px 0">
    <p style="font-size:12px;color:#c5d7e9">TrueMerit Cleaning Supplies · Operated by ODJ Group LLC</p></main></body></html>''')


def order_email(order, kind='order_confirmation'):
    demo = order.status == 'demo'
    header = 'Your TrueMerit order' if kind == 'order_confirmation' else 'Your TrueMerit shipping update'
    rows = ''.join('<tr><td style="padding:7px 0;color:#f4eee3">'+html.escape(str(line.get('name','Product')))+' × '+str(int(line.get('qty',0)))+'</td><td style="text-align:right;color:#e0bd83">'+money(int(line.get('price_cents',0))*int(line.get('qty',0)))+'</td></tr>' for line in (order.items_snapshot or []))
    address = (order.shipping_details or {}).get('address') or {}
    address_parts = [address.get(field,'') for field in ('name','line1','line2','city','state','postal_code')]
    addr = ', '.join(html.escape(str(part)) for part in address_parts if part)
    guest_token = guest_order_token(order)
    guest_link = ((os.getenv('PUBLIC_BASE_URL') or 'http://localhost:8000').rstrip('/')
                  + '/guest/orders/' + quote(guest_token, safe='')) if guest_token else ''
    guest_html = ('<p>Full order ID (save this for support): <code>' +
                  html.escape(order.id) + '</code></p><p><a href="' +
                  html.escape(guest_link, quote=True) +
                  '" style="color:#ffae70">View your order securely</a> (link expires in 30 days).</p>'
                  if guest_link else '')
    guest_text = ('\nFull order ID: ' + order.id +
                  '\nSecure order details (30-day link): ' + guest_link) if guest_link else ''
    tracking = ''
    if kind == 'shipping_update':
        tracking = '<p>Carrier: '+html.escape(order.carrier or 'Pending')+'<br>Tracking: '+html.escape(order.tracking_number or 'Not available')+'<br>Status: '+html.escape(order.fulfillment_status or 'processing')+'</p>'
    body = ('<p>Order <strong>#'+html.escape(order.id[:8].upper())+'</strong></p>'
         +'<table style="width:100%">'+rows+'</table>'
         +'<p>Subtotal: '+money(order.subtotal_cents)+(('<br>Promotion: −'+money(order.discount_cents)) if (order.discount_cents or 0) else '')+'<br>Shipping: '+money(order.shipping_cents)
         +(('<br>Sales tax: '+money(order.tax_cents or 0)) if (order.tax_cents or 0) else '')
         +'<br><strong>Order total: '+money((order.paid_total_cents or 0) if not demo and order.paid_total_cents else (order.subtotal_cents+order.shipping_cents-(order.discount_cents or 0)))+'</strong></p>'
         +(('<p>Shipping address: '+addr+'</p>') if addr else '')+tracking+guest_html)
    notice='DEMO ONLY — NOT PAID. NO REAL PURCHASE OR SHIPMENT.' if demo else ''
    return {'subject':('TRUEMERIT TEST ORDER' if demo else 'TrueMerit '+ ('Shipping update' if kind == 'shipping_update' else 'Order confirmation'))+' #'+order.id[:8].upper(),
            'html':email_layout(header,body,notice),
            'text':header+'\nOrder #'+order.id[:8].upper()+'\nTax: '+money(order.tax_cents or 0)+'\nTotal: '+money((order.paid_total_cents or 0) if not demo and order.paid_total_cents else (order.subtotal_cents+order.shipping_cents-(order.discount_cents or 0)))+guest_text+('\nDEMO ONLY — NO PAYMENT' if demo else '')}


def queue_message(db, key, kind, recipient, subject, body_html, body_text):
    # Do not duplicate the same event if Stripe retries a webhook.
    if db.scalar(select(EmailOutbox).where(EmailOutbox.event_key == key)):
        return
    db.add(EmailOutbox(event_key=key, kind=kind, recipient=recipient,
        subject=subject, html_body=body_html, text_body=body_text))


def queue_order_notice(db, order, kind):
    if order.status != 'paid':
        return
    built=order_email(order, kind)
    key='order:'+order.id+':'+kind+((':'+str(order.tracking_number)) if kind=='shipping_update' else '')
    queue_message(db,key,kind,order.email,built['subject'],built['html'],built['text'])


def queue_token_message(db, kind, customer, url, key):
    built = account_email(kind, url)
    queue_message(db, key, kind, customer.email, built['subject'], built['html'], built['text'])


def newsletter_email(kind, link):
    """Only signed, server-authored URLs are included. Email sending is opt-in and separately configured."""
    safe=html.escape(link,quote=True)
    if kind == 'confirm_newsletter':
        heading='Confirm your TrueMerit updates'
        content='<p>Confirm that you asked to receive TrueMerit product news and offers.</p><p><a style="color:#ffad5d" href="'+safe+'">Confirm my subscription</a></p><p>If you did not sign up, ignore this message.</p>'
        text_body=heading+'\n'+link+'\nIgnore if not requested.'
    else:
        heading='Welcome to the TrueMerit collection'
        content='<p>Thanks for joining. We’ll share occasional cleaning essentials, product updates and offers when available.</p><p><a style="color:#ffad5d" href="'+safe+'">Unsubscribe at any time</a></p>'
        text_body=heading+'\nUnsubscribe: '+link
    return {'subject':'TrueMerit Cleaning Supplies · '+heading,'html':email_layout(heading,content),'text':text_body}
