"""Security UI and existing password/session/verification contracts, on a temporary database."""
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_tmp=tempfile.TemporaryDirectory(prefix='truemerit-security-')
os.environ['DATABASE_URL']='sqlite:///'+str(Path(_tmp.name)/'security.db')
os.environ['APP_ENV']='development'
os.environ['PAYMENT_MODE']='demo'
os.environ['SESSION_SECRET']='isolated-security-tests-signing-secret-1234567890'
import main
from database import Customer, EmailOutbox, SessionLocal
from security import CUSTOMER_COOKIE, create_customer_token, make_password_hash, verify_password

OLD='SampleCurrentPassword123!'
NEW='  SampleNewPassword123!  '


@pytest.fixture
def client():
    main.reset_attempts.clear()
    with TestClient(main.app) as client:
        yield client


def sign_in(client, verified=False):
    email=uuid.uuid4().hex+'@example.com'
    with SessionLocal() as db:
        user=Customer(full_name='Sample Security Reviewer',email=email,password_hash=make_password_hash(OLD),email_verified=verified,reset_nonce_hash='old-reset-nonce')
        db.add(user);db.commit();cid=user.id
    token=create_customer_token(cid,1);client.cookies.set(CUSTOMER_COOKIE,token)
    return cid,token


@pytest.mark.parametrize('verified',[False,True])
def test_security_form_is_private_and_requires_post(client,verified):
    cid,_=sign_in(client,verified)
    response=client.get('/account');assert response.status_code==200
    assert 'method="post" action="/api/account/change-password" novalidate' in response.text
    assert 'id="password-fields" disabled' in response.text
    assert 'id="security-confirm-password"' in response.text
    assert ('id="resend-verification"' in response.text)==(not verified)
    assert ('Email verified' if verified else 'Email verification pending') in response.text
    assert '/account#account-settings' in response.text or verified
    assert response.headers['Cache-Control']=='no-store, private'
    assert OLD not in response.text and NEW not in response.text
    client.cookies.clear();signed_out=client.get('/account').text
    assert 'account-security.js' not in signed_out and 'truemerit-account-security.css' not in signed_out


def test_wrong_password_and_invalid_or_cross_origin_requests_do_not_change_credentials(client):
    cid,_=sign_in(client)
    assert client.post('/api/account/change-password',json={'current_password':'incorrect','new_password':NEW}).status_code==401
    assert client.post('/api/account/change-password',json={'current_password':OLD,'new_password':'short'}).status_code==422
    assert client.post('/api/account/change-password',json={'current_password':OLD,'new_password':NEW},headers={'origin':'https://unrelated.example'}).status_code==403
    with SessionLocal() as db:
        user=db.get(Customer,cid);assert user.session_version==1 and verify_password(OLD,user.password_hash)
    assert client.get('/api/account/me').status_code==200


def test_password_change_ends_other_sessions_and_preserves_password_characters(client):
    cid,token=sign_in(client)
    with TestClient(main.app) as other:
        other.cookies.set(CUSTOMER_COOKIE,token)
        response=client.post('/api/account/change-password',json={'current_password':OLD,'new_password':NEW})
        assert response.status_code==200 and response.json()['ok'] is True
        assert client.get('/api/account/me').status_code==401
        assert other.get('/api/account/me').status_code==401
    with SessionLocal() as db:
        user=db.get(Customer,cid)
        assert user.session_version==2 and user.reset_nonce_hash is None
        assert verify_password(NEW,user.password_hash) and not verify_password(NEW.strip(),user.password_hash)


def test_verification_request_is_queued_once_and_needs_the_link_to_verify(client):
    cid,_=sign_in(client)
    for _ in range(5):assert client.post('/api/account/resend-verification').status_code==200
    assert client.post('/api/account/resend-verification').status_code==429
    with SessionLocal() as db:
        user=db.get(Customer,cid);assert not user.email_verified
        notices=db.query(EmailOutbox).filter_by(kind='verify_email',recipient=user.email).all();assert len(notices)==1
        token=notices[0].text_body.split('/account/verify?token=')[1].splitlines()[0]
    assert client.get('/account/verify',params={'token':token},follow_redirects=False).status_code==303
    with SessionLocal() as db:assert db.get(Customer,cid).email_verified
    assert 'id="resend-verification"' not in client.get('/account').text


def test_verification_requires_a_session_and_same_origin(client):
    assert client.post('/api/account/resend-verification').status_code==401
    cid,_=sign_in(client,True)
    assert client.post('/api/account/resend-verification',headers={'origin':'https://unrelated.example'}).status_code==403
    assert client.post('/api/account/resend-verification').status_code==200
    with SessionLocal() as db:
        user=db.get(Customer,cid)
        assert not db.query(EmailOutbox).filter_by(kind='verify_email',recipient=user.email).count()
