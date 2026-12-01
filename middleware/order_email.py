"""Render order notifications from saved order values, without sending mail."""
from html import escape


def money(cents):
    return '${:,.2f}'.format(int(cents or 0) / 100)


def paragraph(copy):
    return '<p style="margin:0 0 16px;font-size:15px;line-height:1.65;color:#325a7b">' + escape(copy) + '</p>'


def section(title):
    return '<h2 style="margin:26px 0 12px;font-size:19px;line-height:1.35;color:#082956">' + escape(title) + '</h2>'


def amount_row(label, amount, total=False):
    style = 'padding:8px 0;line-height:1.5;color:#123557;'
    if total:
        style += 'border-top:1px solid #c8dbea;font-weight:bold;font-size:17px;'
    return (f'<tr><td style="{style}">{escape(label)}</td>'
            f'<td align="right" style="{style}white-space:nowrap">{escape(amount)}</td></tr>')


def render_order_email(order, kind, link='', guest=False):
    if kind not in ('order_confirmation', 'shipping_update'):
        raise ValueError('Unsupported order email type')
    demo = order.status == 'demo'
    paid = order.status == 'paid'
    shipping = kind == 'shipping_update'
    number = '#' + order.id[:8].upper()
    heading = 'Your TrueMerit shipping update' if shipping else 'Your TrueMerit order'
    if demo:
        intro = 'This is a test notification. No payment was collected and no real delivery is scheduled.'
    elif shipping:
        intro = 'Here is the latest recorded delivery information for your order.'
    elif paid:
        intro = 'Thank you for shopping with TrueMerit. Your payment is confirmed and we have received your order.'
    else:
        intro = 'Here are the saved details for your order. Check your account or contact TrueMerit for the current payment status.'

    subtotal = int(order.subtotal_cents or 0)
    discount = int(order.discount_cents or 0)
    postage = int(order.shipping_cents or 0)
    tax = int(order.tax_cents or 0)
    recorded = int(order.paid_total_cents or 0)
    total = recorded if not demo and recorded else max(0, subtotal - discount + postage + tax)
    totals = [('Subtotal', money(subtotal))]
    if discount:
        totals.append(('Promotion', '−' + money(discount)))
    totals.extend([('Shipping', money(postage)), ('Sales tax', money(tax))])
    totals.append(('Demo total (not charged)' if demo else 'Order total', money(total)))
    if not demo and getattr(order, 'refunded_cents', 0):
        totals.append(('Refund recorded', money(order.refunded_cents)))

    body = paragraph(intro)
    text = [heading, 'Order ' + number, intro]
    if demo:
        body += '<p style="padding:14px;background-color:#fff1dd;color:#713d09;border-left:3px solid #ff821c;font-weight:bold;line-height:1.6">DEMO ONLY — NOT PAID. NO REAL PURCHASE OR SHIPMENT.</p>'
        text.append('DEMO ONLY — NO PAYMENT')

    if shipping and not demo:
        status = {'unfulfilled':'Order received', 'processing':'Processing', 'shipped':'Shipped', 'delivered':'Marked as delivered'}.get(order.fulfillment_status, 'Status unavailable')
        delivery = ['Status: ' + status, 'Carrier: ' + (order.carrier or 'Pending'),
                    'Tracking: ' + (order.tracking_number or 'Not available')]
        body += section('Delivery update') + '<div style="padding:16px;background-color:#eef5fc;border-left:3px solid #1153a2;overflow-wrap:anywhere;word-break:break-word">' + ''.join(paragraph(line) for line in delivery) + '</div>'
        text.extend(['Delivery update', *delivery])

    body += section('Order summary')
    text.append('Order summary')
    body += '<table width="100%" cellspacing="0" cellpadding="0" style="table-layout:fixed;border-collapse:collapse"><thead><tr><th scope="col" align="left" width="65%" style="padding:9px 0;border-bottom:1px solid #c8dbea;color:#315e83;font-size:13px">Item</th><th scope="col" align="right" style="padding:9px 0;border-bottom:1px solid #c8dbea;color:#315e83;font-size:13px">Amount</th></tr></thead><tbody>'
    for item in order.items_snapshot or []:
        name = str(item.get('name', 'Product'))
        qty = int(item.get('qty', 0))
        amount = money(int(item.get('price_cents', 0)) * qty)
        item_label = name + ' × ' + str(qty)
        body += '<tr><td style="padding:12px 8px 12px 0;border-bottom:1px solid #e1ebf4;font-size:15px;line-height:1.5;overflow-wrap:anywhere;word-break:break-word;color:#123557">' + escape(item_label) + '</td><td align="right" style="padding:12px 0;border-bottom:1px solid #e1ebf4;font-size:15px;color:#123557">' + escape(amount) + '</td></tr>'
        text.append(item_label + ' — ' + amount)
    body += '</tbody></table><table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin-top:16px;border-collapse:collapse">'
    for label, amount in totals:
        body += amount_row(label, amount, label in ('Order total', 'Demo total (not charged)'))
        text.append(label + ': ' + amount)
    body += '</table>'

    saved = order.shipping_details or {}
    address = saved.get('address') or {}
    lines = [saved.get('name') or address.get('name'), address.get('line1'), address.get('line2'),
             ' '.join(str(address.get(key) or '') for key in ('city', 'state', 'postal_code')).strip(),
             address.get('country')]
    lines = [str(line) for line in lines if line]
    if lines:
        body += section('Shipping address') + '<p style="margin:0;line-height:1.65;color:#325a7b;font-size:15px">' + '<br>'.join(escape(line) for line in lines) + '</p>'
        text.extend(['Shipping address', *lines])

    if guest:
        body += section('Your order reference') + paragraph('Full order ID (save this for support): ' + order.id)
        text.append('Full order ID: ' + order.id)
    if link:
        action = 'View your order securely' if guest else 'View your order'
        body += '<table role="presentation" cellspacing="0" cellpadding="0" border="0" style="margin-top:26px"><tr><td bgcolor="#ff821c" style="background-color:#ff821c;border-radius:8px;mso-padding-alt:15px 24px"><a href="' + escape(link, quote=True) + '" style="display:inline-block;padding:15px 24px;border-radius:8px;background-color:#ff821c;color:#082956;font-weight:bold;font-size:16px;line-height:1.4;text-decoration:none;mso-padding-alt:0">' + action + '</a></td></tr></table>'
        text.extend([action + ':', link])
        if guest:
            note = 'This private link expires after 30 days. Do not share it. Keep your full order ID for support.'
            body += '<div style="margin-top:14px">' + paragraph(note) + '</div>'
            text.append(note)
        else:
            body += '<div style="margin-top:14px">' + paragraph('Sign in to your TrueMerit account to view your order details.') + '</div>'
            text.append('Sign in to your TrueMerit account to view your order details.')

    text.append('TrueMerit Cleaning Supplies · Operated by ODJ Group LLC')
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><title>{heading} | TrueMerit</title></head>
<body style="margin:0;padding:0;background-color:#eaf3fc;color:#123557;font-family:Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eaf3fc"><tr><td align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="600" cellspacing="0" cellpadding="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:600px;background-color:#ffffff;border:1px solid #c8dbea;border-radius:12px">
<tr><td bgcolor="#082956" style="padding:22px 24px;background-color:#082956;border-top:4px solid #ff821c;color:#ffffff;font-size:21px;line-height:1.3;font-weight:bold">TrueMerit<br><span style="font-size:11px;letter-spacing:1px;color:#d7e5f3;font-weight:normal">CLEANING SUPPLIES</span></td></tr>
<tr><td style="padding:28px 24px"><p style="margin:0 0 12px;color:#315e83;font-size:12px;font-weight:bold;letter-spacing:1px">{'DELIVERY UPDATE' if shipping else 'ORDER CONFIRMATION'}</p>
<h1 style="margin:0 0 12px;color:#082956;font-size:28px;line-height:1.25">{heading}</h1>
<p style="margin:0 0 20px;color:#315e83;font-weight:bold;font-size:15px">Order {escape(number)}</p>
{body}</td></tr>
<tr><td bgcolor="#f4f8fd" style="padding:18px 24px;background-color:#f4f8fd;color:#506b83;font-size:12px;line-height:1.6">TrueMerit Cleaning Supplies<br>Operated by ODJ Group LLC<br>Order notification</td></tr>
</table><!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""
    subject = ('TRUEMERIT TEST ORDER' if demo else 'TrueMerit ' + ('Shipping update' if shipping else 'Order confirmation')) + ' ' + number
    return {'subject': subject, 'html': html, 'text': '\n\n'.join(text)}
