"""Transactional account email layouts. No database or delivery side effects."""
from html import escape


def account_email(kind, url):
    if kind == 'verify_email':
        heading = 'Verify your email'
        intro = 'Thank you for creating a TrueMerit account. Confirm your email address to finish verifying your account.'
        action = 'Verify my email'
        expires = 'This link expires after 24 hours.'
        safety = 'If you did not create a TrueMerit account or request this message, you can ignore this email.'
    elif kind == 'password_reset':
        heading = 'Reset your password'
        intro = 'We received a request to reset your TrueMerit account password. Use the secure link below to choose a new password.'
        action = 'Reset my password'
        expires = 'This link expires after 30 minutes and can only be used once.'
        safety = 'If you did not request a password reset, you can ignore this email. Your current password will not change unless the reset is completed.'
    else:
        raise ValueError('Unsupported account email type')

    link = escape(url, quote=True)
    # Inline styles and presentation tables also work in clients that ignore CSS layouts.
    body = f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{heading} | TrueMerit</title></head>
<body style="margin:0;padding:0;background-color:#eaf3fc;color:#123557;font-family:Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color:#eaf3fc">
<tr><td align="center" style="padding:24px 12px">
<!--[if mso]><table role="presentation" width="600" cellspacing="0" cellpadding="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width:600px;background-color:#ffffff;border:1px solid #c8dbea;border-radius:12px">
<tr><td bgcolor="#082956" style="padding:22px 24px;background-color:#082956;border-top:4px solid #ff821c;color:#ffffff;font-size:21px;line-height:1.3;font-weight:bold">
TrueMerit<br><span style="font-size:11px;letter-spacing:1px;color:#d7e5f3;font-weight:normal">CLEANING SUPPLIES</span>
</td></tr>
<tr><td style="padding:28px 24px">
<p style="margin:0 0 12px;color:#315e83;font-size:12px;font-weight:bold;letter-spacing:1px">ACCOUNT SECURITY</p>
<h1 style="margin:0 0 16px;color:#082956;font-size:28px;line-height:1.25">{heading}</h1>
<p style="margin:0 0 24px;color:#325a7b;font-size:16px;line-height:1.65">{intro}</p>
<table role="presentation" cellspacing="0" cellpadding="0" border="0"><tr><td bgcolor="#ff821c" style="background-color:#ff821c;border-radius:8px;mso-padding-alt:15px 24px">
<a href="{link}" style="display:inline-block;padding:15px 24px;border-radius:8px;color:#082956;background-color:#ff821c;font-size:16px;line-height:1.4;font-weight:bold;text-decoration:none;mso-padding-alt:0">{action}</a>
</td></tr></table>
<p style="margin:22px 0 0;padding:14px 16px;background-color:#eef5fc;border-left:3px solid #1153a2;color:#123557;font-size:15px;line-height:1.6">{expires}</p>
<p style="margin:22px 0 8px;color:#325a7b;font-size:14px;line-height:1.6">If the button does not work, copy and paste this link into your browser:</p>
<p style="margin:0 0 24px;font-size:13px;line-height:1.6;word-break:break-all;overflow-wrap:anywhere"><a href="{link}" style="color:#1153a2;word-break:break-all">{link}</a></p>
<p style="margin:0;padding-top:18px;border-top:1px solid #d5e3ef;color:#506b83;font-size:14px;line-height:1.65">{safety} For your security, do not share this link.</p>
</td></tr>
<tr><td bgcolor="#f4f8fd" style="padding:18px 24px;background-color:#f4f8fd;color:#506b83;font-size:12px;line-height:1.6">
TrueMerit Cleaning Supplies<br>Operated by ODJ Group LLC<br>Account security notification
</td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table></body></html>"""
    text = '\n\n'.join([heading, intro, action + ':', url, expires, safety,
                          'For your security, do not share this link.',
                          'TrueMerit Cleaning Supplies · Operated by ODJ Group LLC'])
    return {'subject': 'TrueMerit Cleaning Supplies · ' + heading, 'html': body, 'text': text}
