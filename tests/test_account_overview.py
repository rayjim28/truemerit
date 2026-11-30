"""Account order cards use saved totals and only the signed-in customer's history."""
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_tmp=tempfile.TemporaryDirectory(prefix='truemerit-account-overview-')
os.environ['DATABASE_URL']='sqlite:///'+str(Path(_tmp.name)/'review.db')
os.environ['APP_ENV']='development'
os.environ['PAYMENT_MODE']='demo'
os.environ['SESSION_SECRET']='isolated-account-overview-test-secret-1234567890'
import main
from database import Customer, Order, SessionLocal
from security import CUSTOMER_COOKIE, create_customer_token


def customer():
    with SessionLocal() as db:
        person=Customer(full_name='Review Customer',email=uuid.uuid4().hex+'@example.com',password_hash='unused',email_verified=True)
        db.add(person);db.commit();return person.id


def order(customer_id,status='paid',offset=0,paid_total=3111):
    oid=str(uuid.uuid4())
    with SessionLocal() as db:
        db.add(Order(id=oid,customer_id=customer_id,email='review@example.com',status=status,
            fulfillment_status='shipped',subtotal_cents=1999,shipping_cents=795,discount_cents=100,tax_cents=120,
            paid_total_cents=paid_total,refunded_cents=1000 if 'refunded' in status else 0,
            created_at=datetime(2026,11,30,tzinfo=timezone.utc)+timedelta(minutes=offset),
            items_snapshot=[{'id':1,'name':'Sample cleaning item <script>bad()</script>','qty':2,'price_cents':1999,'image_url':''}]))
        db.commit()
    return oid


@pytest.mark.parametrize('status,label,delivery',[
    ('paid','Payment confirmed','Your order has shipped'),
    ('partially_refunded','Partially refunded','Your order has shipped'),
    ('refunded','Refunded','Order refunded'),
    ('demo','DEMO ORDER / NOT PAID','No delivery scheduled'),
    ('pending','Payment pending','Awaiting payment confirmation'),
    ('expired','Payment not completed','Payment not completed'),
    ('unknown','Payment status unavailable','Delivery status unavailable'),
])
def test_order_cards_show_saved_payment_and_delivery(status,label,delivery):
    with TestClient(main.app) as client:
        cid=customer();oid=order(cid,status)
        client.cookies.set(CUSTOMER_COOKIE,create_customer_token(cid,1))
        response=client.get('/account')
        assert response.status_code==200
        assert label in response.text and delivery in response.text
        assert 'Nov 30, 2026' in response.text and '2 items' in response.text
        assert ('$28.14' if status=='demo' else '$31.11') in response.text
        assert 'href="/account/orders/'+oid+'"' in response.text
        assert '&lt;script&gt;bad()&lt;/script&gt;' in response.text
        assert '<script>bad()</script>' not in response.text
        assert response.text.index('id="account-orders"')<response.text.index('id="account-settings"')
        assert response.headers['Cache-Control']=='no-store, private'


def test_history_is_private_and_keeps_newest_thirty_orders():
    with TestClient(main.app) as client:
        cid=customer();other=customer();private=order(other);guest=order(None)
        ids=[order(cid,offset=i) for i in range(32)]
        client.cookies.set(CUSTOMER_COOKIE,create_customer_token(cid,1))
        text=client.get('/account').text
        assert private not in text and guest not in text
        assert ids[0] not in text and ids[1] not in text
        assert text.count('aria-label="View order ')==30
        assert text.index(ids[-1])<text.index(ids[-2])
        assert client.get('/api/account/orders/'+private).status_code==404
        client.cookies.clear()
        signed_out=client.get('/account').text
        assert ids[-1] not in signed_out
        assert 'truemerit-account-overview.css' not in signed_out
        assert 'id="customer-signin"' in signed_out


def test_empty_history_and_total_fallback_with_tax():
    with TestClient(main.app) as client:
        cid=customer();client.cookies.set(CUSTOMER_COOKIE,create_customer_token(cid,1))
        assert 'Your first order starts here.' in client.get('/account').text
        order(cid,paid_total=0)
        assert '$28.14' in client.get('/account').text
