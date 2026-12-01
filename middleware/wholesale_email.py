"""Wholesale email presentation. No pricing, delivery or database side effects."""
from html import escape


def _layout(heading, reference, body):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(heading)} | TrueMerit</title></head>
<body style="margin:0;padding:0;background-color:#eaf3fc;color:#123557;font-family:Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eaf3fc"><tr><td align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="600" cellspacing="0" cellpadding="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:600px;background-color:#ffffff;border:1px solid #c8dbea;border-radius:12px">
<tr><td bgcolor="#082956" style="padding:22px 24px;background-color:#082956;border-top:4px solid #ff821c;color:#ffffff;font-size:21px;line-height:1.3;font-weight:bold">TrueMerit<br><span style="font-size:11px;letter-spacing:1px;color:#d7e5f3;font-weight:normal">CLEANING SUPPLIES</span></td></tr>
<tr><td style="padding:28px 24px"><p style="margin:0 0 12px;color:#315e83;font-size:12px;font-weight:bold;letter-spacing:1px">WHOLESALE INQUIRIES</p>
<h1 style="margin:0 0 12px;color:#082956;font-size:28px;line-height:1.25">{escape(heading)}</h1>
<p style="margin:0 0 24px;padding:12px 14px;background-color:#eef5fc;border-left:3px solid #ff821c;color:#123557;font-size:14px;font-weight:bold;line-height:1.6">Inquiry reference: {escape(reference)}</p>
{body}</td></tr>
<tr><td bgcolor="#f4f8fd" style="padding:18px 24px;background-color:#f4f8fd;color:#506b83;font-size:12px;line-height:1.6">TrueMerit Cleaning Supplies<br>Operated by ODJ Group LLC<br>Wholesale communication</td></tr>
</table><!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""


def _paragraph(copy):
    return '<p style="margin:0 0 16px;color:#325a7b;font-size:15px;line-height:1.65;overflow-wrap:anywhere;word-break:break-word">' + escape(copy).replace('\n', '<br>') + '</p>'


def _summary(inquiry, include_contact=False):
    rows = [('Business', inquiry.business_name)]
    if include_contact:
        rows.append(('Email', inquiry.email))
    rows.extend([('Product', inquiry.product_name), ('Quantity', f'{inquiry.quantity:,}')])
    html = '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="table-layout:fixed;border-collapse:collapse;margin:0 0 22px">'
    for label, value in rows:
        html += ('<tr><td width="30%" valign="top" style="padding:10px 8px 10px 0;border-bottom:1px solid #d5e3ef;color:#506b83;font-size:13px">'
                 + escape(label) + '</td><td valign="top" style="padding:10px 0;border-bottom:1px solid #d5e3ef;color:#123557;font-size:15px;line-height:1.5;overflow-wrap:anywhere;word-break:break-word">'
                 + escape(str(value)) + '</td></tr>')
    return html + '</table>', [label + ': ' + str(value) for label, value in rows]


def inquiry_email(inquiry, admin_url=''):
    reference = f'TM-W-{inquiry.id:06d}'
    heading = 'New bulk pricing request'
    intro = 'A business has submitted a wholesale inquiry for review.'
    summary, details = _summary(inquiry, include_contact=True)
    notes = inquiry.notes or 'None provided'
    notice = 'This is an inquiry, not an order. Review pricing and availability before responding.'
    body = _paragraph(intro) + summary + _paragraph('Additional details:\n' + notes) + _paragraph(notice)
    text = [heading, 'Inquiry reference: ' + reference, intro, *details, 'Additional details: ' + notes, notice]
    if admin_url:
        body += ('<table role="presentation" cellspacing="0" cellpadding="0" border="0"><tr><td bgcolor="#ff821c" style="background-color:#ff821c;border-radius:8px;mso-padding-alt:15px 24px">'
                 '<a href="' + escape(admin_url, quote=True) + '" style="display:inline-block;padding:15px 24px;color:#082956;background-color:#ff821c;border-radius:8px;font-size:16px;font-weight:bold;text-decoration:none;mso-padding-alt:0">Open admin dashboard</a></td></tr></table>')
        text.extend(['Open admin dashboard:', admin_url])
    return {'subject': 'TrueMerit wholesale inquiry #' + str(inquiry.id),
            'html': _layout(heading, reference, body), 'text': '\n\n'.join(text)}


def reply_email(inquiry, message):
    reference = f'TM-W-{inquiry.id:06d}'
    heading = 'Your wholesale inquiry'
    summary, details = _summary(inquiry)
    note = 'You can reply directly to this email with questions or additional details. Keep your inquiry reference for future correspondence.'
    # Preserve the owner's approved words and newlines; never treat them as HTML.
    body = _paragraph(message) + '<h2 style="margin:26px 0 12px;color:#082956;font-size:18px">Your request</h2>' + summary + _paragraph(note)
    return {'subject': 'Re: TrueMerit bulk pricing request #' + str(inquiry.id),
            'html': _layout(heading, reference, body),
            'text': '\n\n'.join([message, 'Inquiry reference: ' + reference, 'Your request', *details, note])}
