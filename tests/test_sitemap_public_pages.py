"""Sitemap regression using an isolated database and actual public routes."""
import os
import tempfile
import json
import re
from xml.etree import ElementTree as ET

_tmp = tempfile.TemporaryDirectory(prefix='truemerit-sitemap-')
os.environ['DATABASE_URL'] = 'sqlite:///' + _tmp.name + '/sitemap.db'
os.environ['APP_ENV'] = 'development'
os.environ['PAYMENT_MODE'] = 'demo'

from fastapi.testclient import TestClient
from backend.database import SessionLocal, Product, Bundle, BundleComponent, StoreSettings
import main

NS = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}


def test_sitemap_matches_public_catalog_and_excludes_archived(monkeypatch):
    root = 'https://truemeritsupply.com'
    monkeypatch.setenv('PUBLIC_BASE_URL', root)
    monkeypatch.setenv('PAYMENT_MODE', 'stripe')
    with TestClient(main.app, base_url=root) as client:
        with SessionLocal() as db:
            visible = Product(name='Public item', slug='sitemap-visible', price_cents=1000, active=True, stock=4)
            sold_out = Product(name='Sold out', slug='sitemap-soldout', price_cents=1200, active=True, stock=0)
            hidden = Product(name='Archived item', slug='sitemap-archived', price_cents=500, active=False, stock=5)
            draft = Product(name='Unpriced draft', slug='sitemap-draft', price_cents=0, active=True, stock=1)
            db.add_all([visible, sold_out, hidden, draft]); db.flush()
            active_bundle = Bundle(name='Public bundle', price_cents=1800, active=True,
                components=[BundleComponent(product_id=visible.id, quantity=1), BundleComponent(product_id=sold_out.id, quantity=1)])
            archived_bundle = Bundle(name='Archived bundle', price_cents=1800, active=False,
                components=[BundleComponent(product_id=visible.id, quantity=1), BundleComponent(product_id=sold_out.id, quantity=1)])
            invalid_bundle = Bundle(name='Hidden component bundle', price_cents=1400, active=True,
                components=[BundleComponent(product_id=visible.id, quantity=1), BundleComponent(product_id=hidden.id, quantity=1)])
            db.add_all([active_bundle, archived_bundle, invalid_bundle]); db.flush()
            active = [visible.id, sold_out.id, -active_bundle.id]
            excluded = [hidden.id, draft.id, -archived_bundle.id, -invalid_bundle.id]
            archive_id = visible.id
            db.commit()

        def fetch_sitemap():
            response = client.get('/sitemap.xml')
            assert response.status_code == 200
            assert response.headers['content-type'] == 'application/xml; charset=utf-8'
            assert response.content.startswith(b'<?xml version="1.0" encoding="UTF-8"?>')
            assert '\n    <loc>' in response.text
            document = ET.fromstring(response.content)
            assert document.tag == '{' + NS['s'] + '}urlset'
            locations = [el.text for el in document.findall('s:url/s:loc', NS)]
            assert len(locations) == len(set(locations))
            assert all(loc.startswith(root + '/') for loc in locations)
            return set(locations)

        static = {root + path for path in ('/', '/wholesale', '/information/shipping', '/information/returns', '/information/contact')}
        locations = fetch_sitemap()
        catalog = client.get('/api/products').json()
        assert locations == static | {root + '/products/' + str(p['id']) for p in catalog}
        for pid in active:
            assert root + '/products/' + str(pid) in locations
        for pid in excluded:
            assert root + '/products/' + str(pid) not in locations
        for loc in locations:
            page = client.get(loc.removeprefix(root))
            assert page.status_code == 200, loc
            assert 'noindex' not in page.headers.get('x-robots-tag', ''), loc
            assert not re.search(r'<meta\s+name="robots"[^>]*noindex', page.text, re.I), loc
            assert f'rel="canonical" href="{loc}"' in page.text, loc
            assert '<meta name="description"' in page.text, loc
        home = client.get('/').text
        schemas = [json.loads(raw) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)]
        assert {'Organization', 'WebSite'} <= {entry['@type'] for entry in schemas}
        product = client.get('/products/' + str(active[0])).text
        breadcrumbs = [json.loads(raw) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', product, re.S)]
        assert any(entry['@type'] == 'BreadcrumbList' for entry in breadcrumbs)
        for path in ('/account', '/admin', '/guest/order-lookup', '/api/products', '/missing-page'):
            assert 'noindex' in client.get(path).headers.get('x-robots-tag', ''), path
        assert 'Sitemap: ' + root + '/sitemap.xml' in client.get('/robots.txt').text

        with SessionLocal() as db:
            db.get(Product, archive_id).active = False
            db.commit()
        updated = fetch_sitemap()
        assert root + '/products/' + str(archive_id) not in updated
        assert root + '/products/' + str(active[-1]) not in updated
        assert client.get('/products/' + str(archive_id)).status_code == 404


def test_legal_pages_are_indexed_only_when_published(monkeypatch):
    root = 'https://truemeritsupply.com'
    monkeypatch.setenv('PUBLIC_BASE_URL', root)
    monkeypatch.setenv('PAYMENT_MODE', 'stripe')
    with TestClient(main.app, base_url=root) as client:
        with SessionLocal() as db:
            row = db.get(StoreSettings, 1)
            if row is None:
                row = StoreSettings(id=1)
                db.add(row)
            row.privacy_policy = ''
            row.terms_of_service = '  '
            db.commit()

        def locations():
            return {el.text for el in ET.fromstring(client.get('/sitemap.xml').content).findall('s:url/s:loc', NS)}

        for topic in ('privacy', 'terms'):
            page = client.get('/information/' + topic)
            assert page.status_code == 200
            assert 'noindex' in page.headers.get('x-robots-tag', '')
            assert 'Policy not available' in page.text
            assert root + '/information/' + topic not in locations()

        with SessionLocal() as db:
            row = db.get(StoreSettings, 1)
            row.privacy_policy = 'Owner-approved <privacy> policy\n\nSecond paragraph'
            row.terms_of_service = 'Owner-approved terms'
            db.commit()
        privacy = client.get('/information/privacy')
        assert privacy.status_code == 200
        assert 'noindex' not in privacy.headers.get('x-robots-tag', '')
        assert 'Owner-approved &lt;privacy&gt; policy' in privacy.text
        assert '<p>Second paragraph</p>' in privacy.text
        assert 'Owner-approved terms' in client.get('/information/terms').text
        assert {root + '/information/privacy', root + '/information/terms'} <= locations()
        with SessionLocal() as db:
            row = db.get(StoreSettings, 1)
            row.privacy_policy = ''
            row.terms_of_service = ''
            db.commit()
