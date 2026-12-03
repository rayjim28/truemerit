"""Security and recovery checks, using an isolated development database."""
import os
import tempfile
from pathlib import Path

_tmp = tempfile.TemporaryDirectory(prefix='truemerit-security-review-')
os.environ['DATABASE_URL'] = 'sqlite:///' + _tmp.name + '/security.db'
os.environ['APP_ENV'] = 'development'
os.environ['PAYMENT_MODE'] = 'demo'
os.environ['SESSION_SECRET'] = 'test-only-security-review-secret-123456789'

from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.requests import Request
from backend.database import SessionLocal, Customer, EmailOutbox
from backend.security import origin_allowed, serializer, is_admin, COOKIE_NAME
import main

ROOT = Path(__file__).resolve().parents[1]


def test_malformed_signed_admin_claim_and_browser_origins(monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://truemeritsupply.com')
    def request(headers=(), method='POST'):
        return Request({'type': 'http', 'method': method, 'scheme': 'https',
                        'server': ('truemeritsupply.com', 443), 'path': '/',
                        'headers': [(k.encode(), v.encode()) for k,v in headers]})
    assert origin_allowed(request([('origin', 'https://truemeritsupply.com')]))
    assert not origin_allowed(request([('origin', 'https://other.example')]))
    assert not origin_allowed(request([('origin', 'https://[malformed')]))
    assert not origin_allowed(request([('sec-fetch-site', 'cross-site')]))
    assert not origin_allowed(request([('sec-fetch-site', 'same-site')]))
    assert origin_allowed(request())
    token = serializer().dumps(['admin'])
    assert not is_admin(request([('cookie', COOKIE_NAME+'='+token)]))


def test_validation_does_not_echo_password_or_token():
    with TestClient(main.app) as client:
        for endpoint, data, sensitive in (
            ('/api/admin/login', {'password':'private-password-'*100}, 'private-password-'),
            ('/api/account/register', {'full_name':'Test', 'email':'test@example.com', 'password':'secret'}, 'secret'),
            ('/api/account/reset-password', {'token':['private-token'], 'new_password':'a-long-valid-password'}, 'private-token'),
        ):
            response = client.post(endpoint, json=data)
            assert response.status_code == 422
            assert sensitive not in response.text
            assert all('input' not in item and 'ctx' not in item for item in response.json()['detail'])


def test_registration_rolls_back_if_verification_queue_fails(monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://truemeritsupply.com')
    address = 'queue-failure@example.com'
    def fail(*args, **kwargs):
        raise RuntimeError('private queue details')
    with TestClient(main.app, base_url='https://truemeritsupply.com') as client:
        with monkeypatch.context() as patch:
            patch.setattr(main, 'queue_token_message', fail)
            response = client.post('/api/account/register', json={
                'full_name':'Test Customer', 'email':address, 'password':'valid-test-password'})
            assert response.status_code == 500
            assert 'private queue details' not in response.text
        with SessionLocal() as db:
            assert db.scalar(select(Customer).where(Customer.email == address)) is None
        response = client.post('/api/account/register', json={
            'full_name':'Test Customer', 'email':address, 'password':'valid-test-password'})
        assert response.status_code == 200
        with SessionLocal() as db:
            user = db.scalar(select(Customer).where(Customer.email == address))
            assert user is not None
            assert db.scalar(select(EmailOutbox).where(EmailOutbox.recipient == address)) is not None


def test_uncertain_payment_and_admin_upload_recovery_are_wired():
    checkout = (ROOT / 'frontend/static/js/checkout.js').read_text()
    assert 'uncertainCheckout=true' in checkout
    assert 'if (busy || uncertainCheckout || !quote' in checkout
    assert "setFeedback(message,'uncertain')" in checkout
    admin = (ROOT / 'frontend/static/js/admin.js').read_text()
    assert "api('/api/admin/upload-image',{method:'POST',body:fd,headers:{}})" in admin
    assert "api('/api/admin/upload-image',{method:'POST',body:form,headers:{}})" in admin
