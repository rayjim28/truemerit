"""Browser recovery pages preserve status, privacy and API response contracts."""
import os
import tempfile

_tmp = tempfile.TemporaryDirectory(prefix='truemerit-errors-')
os.environ['DATABASE_URL'] = 'sqlite:///' + _tmp.name + '/errors.db'
os.environ['APP_ENV'] = 'development'
os.environ['PAYMENT_MODE'] = 'demo'

from fastapi.testclient import TestClient
import main

HTML = {'Accept': 'text/html,application/xhtml+xml'}
JSON = {'Accept': 'application/json'}


def test_browser_errors_and_machine_routes(monkeypatch):
    monkeypatch.setenv('APP_ENV', 'development')
    monkeypatch.setenv('PAYMENT_MODE', 'demo')
    with TestClient(main.app) as client:
        for path, status, heading in (
            ('/missing-page', 404, 'Page not found'),
            ('/products/99999999', 404, 'Product unavailable'),
            ('/products/not-a-number', 422, 'Check your information'),
            ('/admin/missing', 404, 'Page not found'),
            ('/account/orders/unknown', 401, 'Sign-in required'),
        ):
            response = client.get(path, headers=HTML)
            assert response.status_code == status
            assert response.headers['content-type'].startswith('text/html')
            assert heading in response.text
            assert 'no-store' in response.headers['cache-control']
            assert 'noindex' in response.headers['x-robots-tag']
            assert response.headers['referrer-policy'] == 'no-referrer'
            assert response.headers['x-content-type-options'] == 'nosniff'
        assert 'Return to admin' in client.get('/admin/missing', headers=HTML).text
        assert 'My account' in client.get('/account/orders/unknown', headers=HTML).text
        api = client.get('/api/admin/settings', headers=HTML)
        assert api.status_code == 401
        assert api.json()['detail'] == 'Admin login required.'
        assert client.get('/missing-page', headers=JSON).json()['detail'] == 'Not Found'
        assert client.get('/static/not-present.css', headers=HTML).status_code == 404
        assert client.get('/static/not-present.css', headers=HTML).headers['content-type'].startswith('application/json')
        assert client.get('/sitemap.xml', headers=HTML).headers['content-type'].startswith('application/xml')
        response = client.request('HEAD', '/missing-page', headers=HTML)
        assert response.status_code == 404 and not response.content


def test_unexpected_failures_are_safe_for_customer_and_admin(monkeypatch):
    monkeypatch.setenv('APP_ENV', 'development')
    monkeypatch.setenv('PAYMENT_MODE', 'demo')

    def fail(*args, **kwargs):
        raise RuntimeError('private database credential example')

    with TestClient(main.app, raise_server_exceptions=False) as client:
        monkeypatch.setattr(main, 'public_catalog', fail)
        monkeypatch.setattr(main, 'is_admin', fail)
        for path in ('/', '/admin'):
            response = client.get(path, headers=HTML)
            assert response.status_code == 500
            assert 'Something went wrong' in response.text
            assert 'Support reference:' in response.text
            assert 'private database credential example' not in response.text
            assert 'no-store' in response.headers['cache-control']
            assert response.headers['referrer-policy'] == 'no-referrer'
        assert 'Return to admin' in client.get('/admin', headers=HTML).text
        response = client.get('/api/products', headers=HTML)
        assert response.status_code == 500
        assert response.json()['detail'] == 'Something went wrong. Please try again later.'
        assert len(response.json()['reference']) == 12
        assert 'private database credential example' not in response.text
