"""Catalog query and storefront rendering regression checks."""
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from backend.database import Base, Product, Bundle, BundleComponent
from backend.catalog import public_catalog

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_reuses_component_products_and_preserves_availability():
    engine = create_engine('sqlite:///:memory:')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        active = Product(name='Mop', slug='mop', price_cents=1200, active=True, stock=5)
        hidden = Product(name='Archived refill', slug='refill', price_cents=300, active=False, stock=10)
        db.add_all([active, hidden])
        db.flush()
        active_id = active.id
        db.add_all([
            Bundle(name='Valid kit', price_cents=2000, active=True,
                   components=[BundleComponent(product_id=active.id, quantity=2)]),
            Bundle(name='Invalid kit', price_cents=1300, active=True,
                   components=[BundleComponent(product_id=active.id, quantity=1),
                               BundleComponent(product_id=hidden.id, quantity=1)]),
        ])
        db.commit()

    statements = []

    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement)

    event.listen(engine, 'before_cursor_execute', record)
    try:
        with Session(engine) as db:
            result = public_catalog(db)
            assert len(result) == 2
            assert result[0]['id'] == active_id
            kit = result[1]
            assert kit['name'] == 'Valid kit'
            assert kit['stock'] == 2
            assert kit['save_cents'] == 400
            assert kit['components'][0]['id'] == active_id
        # Active products, active bundles, select-in bundle components.
        assert len(statements) == 3, statements
    finally:
        event.remove(engine, 'before_cursor_execute', record)
        engine.dispose()


def test_storefront_keeps_fast_suggestions_and_coalesces_grid_updates():
    script = (ROOT / 'frontend/static/js/store.js').read_text()
    assert 'const productsById = new Map(' in script
    assert 'currencyFormatter.format(' in script
    assert 'text:searchableText.get(p.id)' in script
    assert 'gridKey!==renderedGridKey' in script
    assert 'gridTimer=setTimeout(renderProducts,120)' in script
    assert 'clearTimeout(gridTimer)' in script
    template = (ROOT / 'frontend/templates/index.html').read_text()
    assert '/static/js/store.js?v=' in template
    assert '/static/js/shared-bag.js?v=' in template
    assert template.index('/static/js/shared-bag.js?v=') < template.index('/static/js/store.js?v=')
    detail = (ROOT / 'frontend/templates/product.html').read_text()
    assert 'id="detail-image" fetchpriority="high"' in detail
    assert 'src="{{photo}}" alt="" width="56" height="56" loading="lazy"' in detail
