"""Preview order emails with fictional data. Never queues or sends messages."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from middleware.order_email import render_order_email


def main():
    folder = Path(tempfile.mkdtemp(prefix='truemerit-order-email-preview-'))
    order = SimpleNamespace(id='a123b456-7890-4abc-9def-123456789012', status='paid',
        subtotal_cents=3998, discount_cents=400, shipping_cents=795, tax_cents=264,
        paid_total_cents=4657, refunded_cents=0,
        items_snapshot=[{'name':'Microfiber cleaning cloths', 'qty':2, 'price_cents':999},
                        {'name':'Floor cleaning essentials', 'qty':1, 'price_cents':2000}],
        shipping_details={'name':'Sample Customer', 'address':{'line1':'100 Example Street',
                          'city':'Sample City','state':'MD','postal_code':'00000','country':'US'}},
        fulfillment_status='shipped', carrier='Sample carrier', tracking_number='PREVIEW-123456')
    for kind in ('order_confirmation', 'shipping_update'):
        message = render_order_email(order, kind, 'https://example.invalid/guest/orders/preview-only', guest=True)
        path = folder / (kind + '.html')
        path.write_text(message['html'], encoding='utf-8')
        (folder / (kind + '.txt')).write_text(message['text'], encoding='utf-8')
        print(path)
        webbrowser.open(path.as_uri())
    print('Fictional local previews only. No messages were queued or sent.')


if __name__ == '__main__':
    main()
