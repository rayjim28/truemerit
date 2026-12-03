import os, time, json, hmac, hashlib, tempfile
# Always use a throwaway database, never the owner's local store.db.
_test_dir = tempfile.TemporaryDirectory(prefix='odj-test-')
os.environ['DATABASE_URL'] = 'sqlite:///' + _test_dir.name + '/test.db'
import pytest
from fastapi.testclient import TestClient
import main
from database import SessionLocal, Product, Order
from security import make_password_hash

@pytest.fixture
def client(monkeypatch):
    main.registration_attempts.clear()
    main.account_attempts.clear()
    monkeypatch.setenv('SESSION_SECRET','test-long-admin-signing-key-123456789abcdef')
    monkeypatch.setenv('ADMIN_PASSWORD_HASH',make_password_hash('StrongTestPassword!234'))
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET','whsec_testing_only_secret_key')
    with TestClient(main.app) as c:
        yield c

@pytest.fixture
def authenticated(client):
    r=client.post('/api/admin/login',json={'password':'StrongTestPassword!234'})
    assert r.status_code==200
    r=client.post('/api/account/register',json={'full_name':'Checkout Test Buyer',
        'email':'checkout-buyer@example.com','password':'CustomerPassword12345!'})
    assert r.status_code in (200,409),r.text
    if r.status_code==409:
        r=client.post('/api/account/login',json={'email':'checkout-buyer@example.com','password':'CustomerPassword12345!'})
        assert r.status_code==200
    return client

def create_item(authenticated, name='Test cleaning product', stock=5):
    r=authenticated.post('/api/admin/products',json={'name':name,'category':'Test',
        'description':'Test item','price_cents':1234,'stock':stock,'image_url':'/static/images/default.svg',
        'active':True,'featured':False,'badge':''})
    assert r.status_code==200,r.text
    return r.json()['id']

def test_home_and_admin_auth(client,authenticated):
    assert client.get('/').status_code==200
    assert client.get('/healthz').json()=={'ok':True}
    assert isinstance(client.get('/api/products').json(),list)
    assert authenticated.get('/api/admin/products').status_code==200
    client.cookies.clear()
    assert client.get('/api/admin/products').status_code==401


def test_product_manage_and_stock(authenticated):
    pid=create_item(authenticated, 'Managed test item', stock=3)
    assert authenticated.post(f'/api/admin/products/{pid}/stock',json={'change':-2}).json()['stock']==1
    failed=authenticated.post(f'/api/admin/products/{pid}/stock',json={'change':-3})
    assert failed.status_code==409
    assert authenticated.post(f'/api/admin/products/{pid}/stock',json={'change':5}).json()['stock']==6
    patch=authenticated.patch(f'/api/admin/products/{pid}',json={'name':'Updated item',
        'category':'Test','description':'Updated','price_cents':4000,'stock':6,
        'image_url':'/static/images/default.svg','badge':'NEW','featured':True,'active':False})
    assert patch.status_code==200 and patch.json()['active'] is False
    assert pid not in [p['id'] for p in authenticated.get('/api/products').json()]
    blocked=authenticated.post('/api/admin/products',json={'name':'Bad image','category':'Test',
        'description':'','price_cents':120,'stock':1,'image_url':'javascript:alert(1)'})
    assert blocked.status_code==400


def sign_event(event):
    body=json.dumps(event).encode();stamp=int(time.time());secret=b'whsec_testing_only_secret_key'
    signature=hmac.new(secret,f'{stamp}.'.encode()+body,hashlib.sha256).hexdigest()
    return body,{'stripe-signature':f't={stamp},v1={signature}','content-type':'application/json'}


def test_checkout_unconfigured_keeps_inventory(authenticated,monkeypatch):
    pid=create_item(authenticated,'Checkout error item',stock=7)
    monkeypatch.delenv('STRIPE_SECRET_KEY',raising=False)
    resp=authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':2}]})
    assert resp.status_code==503
    with SessionLocal() as db:
        assert db.get(Product,pid).stock==7
        assert not db.query(Order).filter(Order.status == 'pending', Order.customer_id.is_not(None)).count()


def test_checkout_payment_webhook_idempotency(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    pid=create_item(authenticated,'Paid order item',stock=9)
    async def fake_checkout(order,base_url):
        return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    r=authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':3}]})
    assert r.status_code==200 and r.json()['url'].startswith('https://checkout.stripe.com/')
    with SessionLocal() as db:
        o=db.query(Order).order_by(Order.created_at.desc()).first()
        oid=o.id
        assert db.get(Product,pid).stock==6
        session_id=o.stripe_session_id
    event={'id':'evt_test_paid_'+oid,'type':'checkout.session.completed','data':{'object':{
        'id':session_id,'client_reference_id':oid,'payment_status':'paid','amount_total':4502,
        'customer_details':{'email':'customer@example.com'}}}}
    body,headers=sign_event(event)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).json()['duplicate'] is True
    with SessionLocal() as db:
        assert db.get(Order,oid).status=='paid'
        assert db.get(Order,oid).paid_total_cents==4502
        assert db.get(Product,pid).stock==6
    expired={'id':'evt_test_expired_'+oid,'type':'checkout.session.expired',
             'data':{'object':{'id':session_id,'client_reference_id':oid}}}
    body,headers=sign_event(expired)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    with SessionLocal() as db:
        assert db.get(Order,oid).status=='paid'
        assert db.get(Product,pid).stock==6


def test_expired_checkout_restores_stock(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    pid=create_item(authenticated,'Expired order item',stock=4)
    async def fake_checkout(order,base_url):return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':3}]})
    with SessionLocal() as db:
        o=db.query(Order).order_by(Order.created_at.desc()).first();oid=o.id;session_id=o.stripe_session_id
        assert db.get(Product,pid).stock==1
    event={'id':'evt_test_expired_'+oid,'type':'checkout.session.expired',
             'data':{'object':{'id':session_id,'client_reference_id':oid}}}
    body,headers=sign_event(event)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    with SessionLocal() as db:
        assert db.get(Order,oid).status=='expired'
        assert db.get(Product,pid).stock==4


def test_webhook_requires_signature(authenticated):
    resp=authenticated.post('/api/stripe/webhook',json={'type':'checkout.session.completed'})
    assert resp.status_code==400

def test_admin_image_upload(authenticated):
    from PIL import Image
    from io import BytesIO
    output=BytesIO()
    Image.new('RGB',(80,80),(211,167,90)).save(output,format='PNG')
    response=authenticated.post('/api/admin/upload-image',files={'file':('example.png',output.getvalue(),'image/png')})
    assert response.status_code==200,response.text
    assert response.json()['url'].startswith('/media/')
    image=authenticated.get(response.json()['url'])
    assert image.status_code==200 and len(image.content)>0
    bad=authenticated.post('/api/admin/upload-image',files={'file':('bad.jpg',b'not-an-image','image/jpeg')})
    assert bad.status_code==400


def test_customers_must_sign_in_for_checkout(client):
    r = client.post('/api/checkout', json={'items':[{'id':1,'qty':1}]})
    assert r.status_code == 401
    assert 'Sign in' in r.json()['detail']
    assert client.get('/account').status_code == 200
    assert client.get('/api/account/me').status_code == 401
    assert client.get('/api/account/orders').status_code == 401


def test_customer_register_signin_signout_and_duplicate_email(client):
    p={'full_name':'Morgan Shopper', 'email':'  MORGAN@example.com  ', 'password':'ExamplePass12345!'}
    r=client.post('/api/account/register',json=p)
    assert r.status_code==200, r.text
    assert r.json()['name']=='Morgan Shopper'
    assert client.get('/api/account/me').json()['email']=='morgan@example.com'
    assert client.get('/api/admin/products').status_code==401
    assert client.post('/api/account/register',json=p).status_code==409
    assert client.post('/api/account/logout').status_code==200
    assert client.get('/api/account/me').status_code==401
    assert client.post('/api/account/login',json={'email':p['email'],'password':'WRONG'}).status_code==401
    assert client.post('/api/account/login',json={'email':p['email'],'password':p['password']}).status_code==200
    assert client.get('/account').status_code==200
    assert client.get('/api/account/orders').json()==[]


def test_signed_in_customers_can_only_see_their_own_orders(client, monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    # Admin creates item, but only a registered customer can purchase it.
    admin=client.post('/api/admin/login',json={'password':'StrongTestPassword!234'})
    assert admin.status_code==200
    pid=create_item(client,'Customer history item',stock=6)
    client.post('/api/admin/logout')
    payload={'full_name':'Buyer One','email':'buyer.one@example.com','password':'SecureBuyerPasswordA!'}
    assert client.post('/api/account/register',json=payload).status_code==200
    async def fake_checkout(order,base_url):return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    r=client.post('/api/checkout',json={'items':[{'id':pid,'qty':2}]})
    assert r.status_code==200,r.text
    history=client.get('/api/account/orders').json()
    assert len(history)==1 and history[0]['items'][0]['qty']==2
    assert history[0]['email']=='buyer.one@example.com'
    assert client.get('/account').status_code == 200
    client.post('/api/account/logout')
    assert client.post('/api/account/register',json={'full_name':'Buyer Two','email':'buyer.two@example.com','password':'SecureBuyerPasswordB!'}).status_code==200
    assert client.get('/api/account/orders').json()==[]
    assert client.get('/api/admin/orders').status_code==401
    assert client.get('/api/account/me').json()['email']=='buyer.two@example.com'


def test_customer_cookie_cannot_be_reused_as_admin(client):
    r=client.post('/api/account/register',json={'full_name':'Test Customer','email':'nobody-admin@example.com','password':'AComplexPassword12345!'})
    assert r.status_code==200
    assert client.get('/api/admin/summary').status_code==401
    assert client.post('/api/admin/products/1/stock',json={'change':500}).status_code==401


def test_product_pages_and_shop_links(authenticated):
    pid = create_item(authenticated, 'Product detail test item', stock=7)
    home = authenticated.get('/')
    assert home.status_code == 200
    assert f'href="/products/{pid}"' in home.text
    detail = authenticated.get(f'/products/{pid}')
    assert detail.status_code == 200
    assert 'Product detail test item' in detail.text
    assert 'id="detail-plus"' in detail.text
    assert 'id="detail-add"' in detail.text
    assert 'window.ODJ_DETAIL_PRODUCT' in detail.text
    assert 'data-add' in home.text  # Quick add is still present on listing.
    assert authenticated.get('/products/9999999').status_code == 404
    original = authenticated.get('/api/admin/products').json()
    target = next(item for item in original if item['id'] == pid)
    target['active'] = False
    assert authenticated.patch(f'/api/admin/products/{pid}', json=target).status_code == 200
    assert authenticated.get(f'/products/{pid}').status_code == 404


def test_sold_out_product_detail_disables_purchase(authenticated):
    pid = create_item(authenticated, 'Out of stock detail', stock=0)
    response = authenticated.get(f'/products/{pid}')
    assert response.status_code == 200
    assert 'Currently sold out' in response.text
    assert 'id="detail-add" type="button" disabled' in response.text

# Phase 4: unpublished draft products, photo galleries, product codes and safe archiving.
def test_draft_catalog_photo_gallery_and_publish(authenticated,monkeypatch):
    payload={'name':'ODJ Spin Mop Kit Draft','category':'Mops & Buckets','sku':'ODJ-MOP-KIT-TEST',
        'description':'Test description','price_cents':0,'stock':0,'image_url':'',
        'additional_images':[],'featured':False,'active':False}
    create=authenticated.post('/api/admin/products',json=payload)
    assert create.status_code==200,create.text
    pid=create.json()['id']
    assert create.json()['sku']=='ODJ-MOP-KIT-TEST'
    assert pid not in [p['id'] for p in authenticated.get('/api/products').json()]
    assert authenticated.get(f'/products/{pid}').status_code==404
    no_price=authenticated.patch(f'/api/admin/products/{pid}',json={**payload,'active':True})
    assert no_price.status_code==400
    image1='/static/images/cloth.svg'
    image2='/static/images/spray.svg'
    published={**payload,'price_cents':2999,'stock':12,'active':True,
        'image_url':image1,'additional_images':[image2]}
    response=authenticated.patch(f'/api/admin/products/{pid}',json=published)
    assert response.status_code==200,response.text
    assert response.json()['additional_images']==[image2]
    detail=authenticated.get(f'/products/{pid}')
    assert detail.status_code==200
    assert 'product-image-thumbs' in detail.text
    assert image2 in detail.text
    assert pid in [p['id'] for p in authenticated.get('/api/products').json()]
    bad_gallery=authenticated.patch(f'/api/admin/products/{pid}',json={**published,'additional_images':['javascript:alert(1)']})
    assert bad_gallery.status_code==400
    duplicate=authenticated.patch(f'/api/admin/products/{pid}',json={**published,'additional_images':[image1]})
    assert duplicate.status_code==400
    same_sku=authenticated.post('/api/admin/products',json={**payload,'name':'Different Product'})
    assert same_sku.status_code==409
    archived=authenticated.post(f'/api/admin/products/{pid}/archive')
    assert archived.status_code==200 and not archived.json()['active']
    assert authenticated.get(f'/products/{pid}').status_code==404
    assert authenticated.get(f'/api/admin/products/{pid}').status_code==405  # no public edit API


def test_catalog_import_has_six_private_drafts_and_is_idempotent(authenticated):
    import subprocess, sys
    def run():
        completed=subprocess.run([sys.executable,'scripts/import_odj_catalog.py'],
            cwd=os.path.abspath(os.path.join(os.path.dirname(__file__),'..')),
            capture_output=True,text=True,check=True)
        return completed.stdout
    assert 'private ODJ product drafts' in run()
    assert 'Added 0 new private' in run()
    inventory=authenticated.get('/api/admin/products').json()
    imported=[p for p in inventory if p['sku'] in {
        'ODJ-MOP-KIT','ODJ-MOP-HEAD-3','ODJ-MOP-HANDLE','ODJ-MOP-BUCKET','ODJ-MICROFIBER','ODJ-SCRUB-BRUSH'}]
    assert len(imported)==6
    assert all(p['price_cents']==0 and not p['active'] for p in imported)
    visible_ids={p['id'] for p in authenticated.get('/api/products').json()}
    assert all(p['id'] not in visible_ids for p in imported)


def test_customer_cannot_upload_images_or_archive_products(client):
    assert client.post('/api/admin/upload-image',files={'file':('a.png',b'bad','image/png')}).status_code==401
    assert client.post('/api/admin/products/1/archive').status_code==401

def test_delete_only_unpublished_without_order_history(authenticated):
    pid=create_item(authenticated,'Delete test item', stock=1)
    assert authenticated.delete(f'/api/admin/products/{pid}').status_code==409
    assert authenticated.post(f'/api/admin/products/{pid}/archive').status_code==200
    assert authenticated.delete(f'/api/admin/products/{pid}').status_code==200
    assert authenticated.delete(f'/api/admin/products/{pid}').status_code==404
    ordered=create_item(authenticated,'Ordered item', stock=2)
    # An order item snapshot must continue referring to the item; deletion blocked.
    with SessionLocal() as db:
        from uuid import uuid4
        db.add(Order(id=str(uuid4()),items_snapshot=[{'id':ordered,'name':'Ordered item','qty':1,'price_cents':1234}],status='pending'))
        db.commit()
    assert authenticated.post(f'/api/admin/products/{ordered}/archive').status_code==200
    assert authenticated.delete(f'/api/admin/products/{ordered}').status_code==409


def test_admin_configuration_not_exposed_to_visitors(client, monkeypatch):
    # No store-management link or server secret/key names in public homepage.
    home = client.get('/')
    assert home.status_code == 200
    assert 'href="/admin"' not in home.text
    for secret in ('SESSION_SECRET', 'ADMIN_PASSWORD_HASH', 'STRIPE_SECRET_KEY', 'STRIPE_WEBHOOK_SECRET'):
        assert secret not in home.text
    # Guests see only the login screen; admin inventory remains server-protected.
    page = client.get('/admin')
    assert page.status_code == 200
    assert 'no-store' in page.headers['cache-control']
    assert 'noindex' in page.headers['x-robots-tag']
    assert 'id="inventory-body"' not in page.text
    assert 'reset_admin_password.py' not in page.text
    assert client.get('/api/admin/products').status_code == 401
    assert 'no-store' in client.get('/api/admin/products').headers['cache-control']
    # A missing admin configuration never discloses names of private .env variables.
    monkeypatch.delenv('SESSION_SECRET', raising=False)
    monkeypatch.delenv('ADMIN_PASSWORD_HASH', raising=False)
    resp = client.post('/api/admin/login', json={'password':'anything'})
    assert resp.status_code == 503
    assert 'SESSION_SECRET' not in resp.text and 'ADMIN_PASSWORD_HASH' not in resp.text
    assert client.get('/.env').status_code == 404
    assert client.get('/static/.env').status_code == 404


def test_admin_branding_and_noindex(client):
    assert 'Disallow: /admin' in client.get('/robots.txt').text
    login = client.get('/admin')
    assert 'TrueMerit' in login.text
    assert '<div class="admin-user-dot">OJ</div>' not in login.text
    assert 'TM' in (open(str(main.STATIC_DIR / 'images/favicon.svg')).read())

# V5 — account-only checkout, explicitly simulated payments and fulfillment controls.
def test_v5_checkout_requires_account_and_has_no_public_admin(client, monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE', 'demo')
    assert client.get('/checkout',follow_redirects=False).headers['location'].startswith('/account')
    assert client.post('/api/checkout/quote',json={'items':[{'id':1,'qty':1}]}).status_code==401
    assert client.post('/api/checkout/demo',json={'items':[{'id':1,'qty':1}], 'shipping_address':{'name':'A B','line1':'Main St','city':'Baltimore','state':'MD','postal_code':'21201'}}).status_code==401
    assert client.patch('/api/admin/orders/not-real/fulfillment',json={'status':'processing'}).status_code==401
    assert 'ODJ_CHECKOUT_MODE' not in client.get('/').text


def test_v5_quote_demo_order_no_payment_no_stock_change(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    monkeypatch.setenv('APP_ENV','development')
    monkeypatch.setenv('SHIPPING_CENTS','795')
    monkeypatch.setenv('EXPRESS_SHIPPING_CENTS','1495')
    product_id=create_item(authenticated,'V5 Demo Scrub Kit',stock=7)
    assert authenticated.get('/checkout').status_code==200
    assert 'NO REAL PAYMENT' in authenticated.get('/checkout').text
    q=authenticated.post('/api/checkout/quote',json={'items':[{'id':product_id,'qty':2}],'shipping_option':'express'})
    assert q.status_code==200,q.text
    assert q.json()['subtotal_cents']==2468 and q.json()['shipping_cents']==1495
    bad=authenticated.post('/api/checkout/quote',json={'items':[{'id':product_id,'qty':8}]})
    assert bad.status_code==409
    body={'items':[{'id':product_id,'qty':2}],'shipping_option':'express','shipping_address':{
        'name':'Example Buyer','line1':'123 Example Way','line2':'Suite 1','city':'Baltimore','state':'MD','postal_code':'21201','country':'US'}}
    r=authenticated.post('/api/checkout/demo',json=body)
    assert r.status_code==200,r.text
    assert r.json()['charged'] is False and r.json()['inventory_changed'] is False
    oid=r.json()['order_id']
    assert authenticated.get('/demo-order/'+oid).status_code==200
    with SessionLocal() as db:
        order=db.get(Order,oid)
        assert order.status=='demo' and order.payment_mode=='demo'
        assert order.paid_total_cents==0 and order.inventory_reserved is False
        assert order.subtotal_cents==2468 and order.shipping_cents==1495
        assert db.get(Product,product_id).stock==7
    history=authenticated.get('/api/account/orders').json()
    assert any(x['id']==oid and x['payment_mode']=='demo' for x in history)
    assert authenticated.get('/api/admin/summary').json()['demo_orders']>=1


def test_v5_only_admin_controls_fulfillment(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    monkeypatch.setenv('APP_ENV','development')
    product_id=create_item(authenticated,'V5 Fulfillment Sample',stock=6)
    request={'items':[{'id':product_id,'qty':1}],'shipping_address':{
        'name':'Fulfillment Test','line1':'321 Maple St','city':'Richmond','state':'VA','postal_code':'23219','country':'US'}}
    r=authenticated.post('/api/checkout/demo',json=request)
    assert r.status_code==200
    oid=r.json()['order_id']
    change={'status':'shipped','carrier':'USPS','tracking_number':'TEST1234'}
    update=authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json=change)
    assert update.status_code==200,update.text
    assert update.json()['fulfillment_status']=='shipped'
    assert update.json()['tracking_number']=='TEST1234'
    assert update.json()['shipped_at']
    bad=authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json={**change,'status':'refunded'})
    assert bad.status_code==422
    done=authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json={**change,'status':'delivered'})
    assert done.status_code==200
    undo=authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json={**change,'status':'processing'})
    assert undo.status_code==409
    assert authenticated.post('/api/admin/logout').status_code==200
    assert authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json=change).status_code==401
    assert authenticated.get('/demo-order/'+oid).status_code==200 # owner retains customer session


def test_v5_demo_disabled_in_production_and_no_stripe_key(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    monkeypatch.setenv('APP_ENV','production')
    pid=create_item(authenticated,'V5 Safe Payment Guard',stock=3)
    addr={'name':'Buyer Test','line1':'123 Test Ave','city':'Annapolis','state':'MD','postal_code':'21401'}
    r=authenticated.post('/api/checkout/demo',json={'items':[{'id':pid,'qty':1}], 'shipping_address':addr})
    assert r.status_code==404
    monkeypatch.setenv('APP_ENV','development')
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.delenv('STRIPE_SECRET_KEY',raising=False)
    r=authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':1}]})
    assert r.status_code==503
    with SessionLocal() as db:
        assert db.get(Product,pid).stock==3


def test_v5_demo_order_is_private_to_customer(authenticated,monkeypatch):
    monkeypatch.setenv('APP_ENV','development')
    monkeypatch.setenv('PAYMENT_MODE','demo')
    pid=create_item(authenticated,'V5 Private Demo Item',stock=2)
    order=authenticated.post('/api/checkout/demo',json={'items':[{'id':pid,'qty':1}], 'shipping_address':{
        'name':'Private Customer','line1':'100 Park Road','city':'Annapolis','state':'MD','postal_code':'21401'}})
    assert order.status_code==200
    oid=order.json()['order_id']
    authenticated.post('/api/account/logout')
    assert authenticated.get('/demo-order/'+oid).status_code==401
    new=authenticated.post('/api/account/register',json={'full_name':'New Buyer','email':'v5-other-buyer@example.com','password':'ANewStrongPassword12345!'})
    assert new.status_code==200,new.text
    assert authenticated.get('/demo-order/'+oid).status_code==404

# V5.1 — checkout draws every product from the public catalog independently
# of quote success, with controls to remove hidden/archived product IDs.
def test_v51_checkout_editing_assets_and_public_products(authenticated, monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE', 'demo')
    available = create_item(authenticated, 'V5.1 Available Mop', stock=2)
    archived = create_item(authenticated, 'V5.1 Archived Mop', stock=2)
    authenticated.patch(f'/api/admin/products/{archived}', json={
        'name':'V5.1 Archived Mop','category':'Test','description':'Archived',
        'price_cents':1234,'stock':2,'image_url':'/static/images/default.svg',
        'active':False,'featured':False,'badge':''
    })
    listed = authenticated.get('/api/products').json()
    assert any(x['id'] == available and x['stock'] == 2 and x['image_url'] for x in listed)
    assert not any(x['id'] == archived for x in listed)
    assert authenticated.post('/api/checkout/quote',json={'items':[
        {'id': available,'qty':1}, {'id':archived,'qty':1}]}).status_code == 409
    assert authenticated.post('/api/checkout/quote',json={'items':[
        {'id':available,'qty':2}]}).status_code == 200
    assert authenticated.post('/api/checkout/quote',json={'items':[
        {'id':available,'qty':3}]}).status_code == 409
    html = authenticated.get('/checkout').text
    assert 'checkout-count' in html and 'Edit bag' in html
    assert '/static/js/checkout.js?v=' in html
    assert 'href="#checkout-items-heading"' in html
    js = authenticated.get('/static/js/checkout.js').text
    for feature in ('data-qty-id', 'data-remove-id', 'checkout-item-photo', 'reloadCatalog', 'refreshQuote'):
        assert feature in js
    assert 'odj-cart-v1' in js

# V6 — private order details, store controls, emails, recovery.
def test_v6_admin_shipping_settings_and_public_policy(client,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    assert client.get('/api/admin/settings').status_code==401
    assert client.put('/api/admin/settings',json={'standard_shipping_cents':500,'express_shipping_cents':1200}).status_code==401
    auth=client.post('/api/admin/login',json={'password':'StrongTestPassword!234'})
    assert auth.status_code==200
    payload={'contact_email':'help@odj.example','contact_phone':'555-0100',
        'announcement':'New cleaning essentials arriving soon!',
        'shipping_policy':'Domestic shipping, rates shown at checkout.',
        'return_policy':'Contact us before returning an item.',
        'standard_shipping_cents':599,'express_shipping_cents':1299}
    updated=client.put('/api/admin/settings',json=payload)
    assert updated.status_code==200, updated.text
    assert updated.json()['standard_shipping_cents']==599
    assert 'New cleaning essentials arriving soon!' in client.get('/').text
    public=client.get('/api/store/settings')
    assert public.json()['return_policy']==payload['return_policy']
    assert 'ADMIN_PASSWORD_HASH' not in public.text
    client.post('/api/admin/logout')
    client.post('/api/account/register',json={'full_name':'Shipping Tester','email':'v6.shipping@example.com','password':'VeryStrongPassword12345!'})
    pid=create_item_for_v6_admin(client,'V6 sample')
    quote=client.post('/api/checkout/quote',json={'items':[{'id':pid,'qty':1}]})
    assert quote.status_code==200 and quote.json()['shipping_cents']==599
    assert client.put('/api/admin/settings',json=payload).status_code==401


def create_item_for_v6_admin(client, name):
    client.post('/api/admin/login',json={'password':'StrongTestPassword!234'})
    pid=create_item(client,name,stock=4)
    client.post('/api/admin/logout')
    return pid


def test_v6_private_order_details_email_preview_and_outbox(client,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    monkeypatch.setenv('APP_ENV','development')
    pid=create_item_for_v6_admin(client,'V6 detailed Spin Mop')
    client.post('/api/account/register',json={'full_name':'V6 Buyer One','email':'v6buyer@example.com','password':'BuyerPassword12345!'})
    r=client.post('/api/checkout/demo',json={'items':[{'id':pid,'qty':1}],
        'shipping_address':{'name':'V6 Buyer','line1':'123 Fake Lane','city':'Baltimore','state':'MD','postal_code':'21201'}})
    assert r.status_code==200,r.text
    oid=r.json()['order_id']
    html=client.get('/account/orders/'+oid)
    assert html.status_code==200
    assert 'V6 detailed Spin Mop' in html.text and 'DEMO ORDER / NOT PAID' in html.text
    assert client.get('/api/account/orders/'+oid).status_code==200
    assert client.get('/api/admin/orders/'+oid+'/email-preview').status_code==401
    client.post('/api/account/logout')
    assert client.get('/account/orders/'+oid).status_code==401
    client.post('/api/account/register',json={'full_name':'V6 Buyer Two','email':'v6buyer2@example.com','password':'BuyerPassword12345!'})
    assert client.get('/account/orders/'+oid).status_code==404
    assert client.get('/api/account/orders/'+oid).status_code==404
    client.post('/api/admin/login',json={'password':'StrongTestPassword!234'})
    preview=client.get('/api/admin/orders/'+oid+'/email-preview')
    assert preview.status_code==200 and 'DEMO ONLY' in preview.text
    assert 'V6 detailed Spin Mop' in preview.text
    assert not any(q['kind']=='order_confirmation' and q.get('order_id')==oid for q in client.get('/api/admin/email-outbox').json())


def test_v6_change_password_and_reset_token_one_time(client,monkeypatch):
    p={'full_name':'V6 Security Tester','email':'v6.security@example.com','password':'OriginalStrongPass123!'}
    assert client.post('/api/account/register',json=p).status_code==200
    me=client.get('/api/account/me');assert me.status_code==200
    assert client.post('/api/account/change-password',json={'current_password':'incorrect','new_password':'ChangedStrongPass123!'}).status_code==401
    r=client.post('/api/account/change-password',json={'current_password':p['password'],'new_password':'ChangedStrongPass123!'})
    assert r.status_code==200,r.text
    assert client.get('/api/account/me').status_code==401
    assert client.post('/api/account/login',json={'email':p['email'],'password':'ChangedStrongPass123!'}).status_code==200
    request=client.post('/api/account/forgot-password',json={'email':p['email']})
    assert request.status_code==200 and 'token' not in request.text
    with SessionLocal() as db:
        from database import Customer, EmailOutbox
        user=db.query(Customer).filter(Customer.email ==p['email']).one()
        assert user.reset_nonce_hash
        message=db.query(EmailOutbox).filter(EmailOutbox.kind=='password_reset',EmailOutbox.recipient==p['email']).order_by(EmailOutbox.id.desc()).first()
        assert message and '/account/reset#token=' in message.text_body
        token=message.text_body.split('/account/reset#token=')[1].splitlines()[0]
    assert client.get('/account/reset').status_code==200
    changed=client.post('/api/account/reset-password',json={'token':token,'new_password':'OneMoreStrongPass123!'})
    assert changed.status_code==200,changed.text
    assert client.post('/api/account/reset-password',json={'token':token,'new_password':'AnotherStrongPass123!'}).status_code==400
    assert client.post('/api/account/login',json={'email':p['email'],'password':'OneMoreStrongPass123!'}).status_code==200
    noexist=client.post('/api/account/forgot-password',json={'email':'not.a.real.user@example.com'})
    assert noexist.status_code==200 and noexist.json()['message']==request.json()['message']


def test_v6_queue_paid_email_only_after_signed_webhook(authenticated,monkeypatch):
    from database import EmailOutbox
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    pid=create_item(authenticated,'V6 paid mop',stock=6)
    async def fake_checkout(order,base_url):return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    r=authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':1}]})
    assert r.status_code==200
    with SessionLocal() as db:
        o=db.query(Order).order_by(Order.created_at.desc()).first();oid=o.id;session_id=o.stripe_session_id
    event={'id':'evt_v6_paid_'+oid,'type':'checkout.session.completed','data':{'object':{
        'id':session_id,'client_reference_id':oid,'payment_status':'paid','amount_total':
        1234+599,'customer_details':{'email':'v6-receipt@example.com'}}}}
    body,headers=sign_event(event)
    # Rates from previous settings test are persistent because fixture DB is shared.
    with SessionLocal() as db:
        amount=db.get(Order,oid).subtotal_cents+db.get(Order,oid).shipping_cents
    event['data']['object']['amount_total']=amount
    body,headers=sign_event(event)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    with SessionLocal() as db:
        out=db.query(EmailOutbox).filter(EmailOutbox.event_key=='order:'+oid+':order_confirmation').all()
        assert len(out)==1 and out[0].status=='pending'
    fulfilled=authenticated.patch('/api/admin/orders/'+oid+'/fulfillment',json={'status':'shipped','carrier':'USPS','tracking_number':'V6TEST123'})
    assert fulfilled.status_code==200
    with SessionLocal() as db:
        assert db.query(EmailOutbox).filter(EmailOutbox.event_key.like('order:'+oid+':shipping_update%')).count()==1

def test_v6_email_verification_and_no_public_secrets(client):
    from database import Customer, EmailOutbox
    email='v6verify@example.com'
    result=client.post('/api/account/register',json={'full_name':'V6 New Customer','email':email,'password':'StrongPasswordVerify123!'})
    assert result.status_code==200
    with SessionLocal() as db:
        user=db.query(Customer).filter(Customer.email==email).one()
        assert user.email_verified is False
        notice=db.query(EmailOutbox).filter(EmailOutbox.kind=='verify_email',EmailOutbox.recipient==email).first()
        assert notice
        token=notice.text_body.split('/account/verify?token=')[1].splitlines()[0]
    verification=client.get('/account/verify?token='+token,follow_redirects=False)
    assert verification.status_code==303
    with SessionLocal() as db:
        assert db.query(Customer).filter(Customer.email==email).one().email_verified is True
    assert client.get('/api/admin/email-outbox').status_code==401
    public=client.get('/api/store/settings').text
    for forbidden in ['SMTP_PASSWORD','SESSION_SECRET','ADMIN_PASSWORD_HASH','STRIPE_SECRET_KEY']:
        assert forbidden not in public


def test_v6_customer_details_and_checkout_markup(client):
    assert client.get('/information/shipping').status_code==200
    assert client.get('/information/returns').status_code==200
    assert client.get('/information/contact').status_code==200
    assert client.get('/information/unknown').status_code==404
    assert client.get('/account/reset').status_code==200
    assert client.get('/account/orders/not-an-order').status_code==401
    html=client.get('/').text
    assert '/information/shipping' in html
    assert 'hello@example.com' not in html
"""Safety checks for Phase 7A: sensitive configuration stays private."""
import json

def test_launch_requires_admin(client):
    r=client.get('/api/admin/launch-readiness')
    assert r.status_code == 401

def test_launch_hides_secrets(authenticated, monkeypatch):
    monkeypatch.setenv('STRIPE_SECRET_KEY', 'sk_live_DO_NOT_DISCLOSE')
    monkeypatch.setenv('STRIPE_WEBHOOK_SECRET', 'whsec_DO_NOT_DISCLOSE')
    monkeypatch.setenv('SESSION_SECRET', 'private_session_key_do_not_disclose_123456')
    assert authenticated.post('/api/admin/login',json={'password':'StrongTestPassword!234'}).status_code == 200
    data=authenticated.get('/api/admin/launch-readiness')
    assert data.status_code == 200
    report=data.json()
    assert report['launch_approved'] is False
    assert report['total_count'] >= 10
    raw=json.dumps(report)
    assert 'DO_NOT_DISCLOSE' not in raw
    assert 'private_session_key' not in raw
    assert 'stripe' in [c['key'] for c in report['checks']]

def test_launch_page_and_security_headers(authenticated):
    r=authenticated.get('/admin')
    assert r.status_code==200
    assert 'Launch checklist' in r.text
    assert r.headers['X-Content-Type-Options']=='nosniff'
    assert r.headers['X-Frame-Options']=='DENY'
    assert r.headers['Cache-Control']=='no-store, private'

# V7.1 homepage merchandising tests

def test_v71_merchandising_only_uses_public_catalog():
    catalog = [
        {'id': 71, 'name':'Spin Mop Kit', 'category':'Mop systems', 'description':'',
         'price_cents':3199,'stock':4,'featured':True,'image_url':'/static/images/default.svg'},
        {'id': 72, 'name':'Mop Head 3-Pack','category':'Refills','description':'',
         'price_cents':1299,'stock':3,'featured':False,'image_url':'/static/images/default.svg'},
        {'id': 73, 'name':'Microfiber Cloths','category':'Accessories','description':'',
         'price_cents':999,'stock':3,'featured':False,'image_url':'/static/images/default.svg'},
    ]
    data = main.build_home_merchandising(catalog)
    assert data['spotlight']['id'] == 71
    assert {p['id'] for p in data['companions']} == {72, 73}
    assert {g['title'] for g in data['guides']} == {'Mop systems', 'Parts & refills', 'Cleaning extras'}
    assert all(set(g['ids']).issubset({71, 72, 73}) for g in data['guides'])
    assert main.build_home_merchandising([]) == {'spotlight':None,'guides':[],'companions':[],'hero_products':[],
                                               'featured_picks': {'best': [], 'new': []}}


def test_v71_home_uses_published_products_only(authenticated):
    visible_id = create_item(authenticated, 'Spin Mop Kit', stock=4)
    hidden_id = create_item(authenticated, 'Unpublished Secret Mop Head', stock=4)
    r = authenticated.patch(f'/api/admin/products/{hidden_id}', json={
        'name':'Unpublished Secret Mop Head', 'category':'Refills', 'description':'Private inventory',
        'price_cents':1499, 'stock':4, 'image_url':'/static/images/default.svg',
        'active':False, 'featured':False, 'badge':''})
    assert r.status_code == 200
    r = authenticated.get('/')
    assert r.status_code == 200
    assert f'href="/products/{visible_id}"' in r.text
    assert 'Unpublished Secret Mop Head' not in r.text
    assert 'id="faq"' in r.text
    assert 'id="collections"' in r.text
    assert 'id="merch-filter-status"' in r.text
    assert 'data-merch-ids=' in r.text

def test_home_hero_shows_first_published_product_without_price(authenticated):
    pid = create_item(authenticated, 'Supplier mop', stock=6)
    product = {
        'name': 'Supplier mop', 'category': 'Mop systems',
        'description': 'Product details provided by its supplier.',
        'price_cents': 2549, 'stock': 6,
        'image_url': '',
        'active': True, 'featured': False, 'badge': '',
    }
    # A product without a real photo must not appear in the hero.
    assert authenticated.patch(f'/api/admin/products/{pid}', json=product).status_code == 200
    no_photo = authenticated.get('/')
    assert 'data-hero-stack' not in no_photo.text.split('<section class="hero">', 1)[1].split('</section>', 1)[0]

    # Upload a real image using the same admin endpoint as the owner uses.
    from PIL import Image
    from io import BytesIO
    buffer = BytesIO()
    Image.new('RGB', (96, 96), (38, 110, 170)).save(buffer, format='PNG')
    upload = authenticated.post('/api/admin/upload-image',
        files={'file':('supplier-mop.png', buffer.getvalue(), 'image/png')})
    assert upload.status_code == 200, upload.text
    url = upload.json()['url']
    assert url.startswith('/media/')
    assert authenticated.get(url).status_code == 200

    product['image_url'] = url
    assert authenticated.patch(f'/api/admin/products/{pid}', json=product).status_code == 200
    response = authenticated.get('/')
    assert response.status_code == 200
    hero = response.text.split('<section class="hero">', 1)[1].split('</section>', 1)[0]
    assert 'data-hero-stack' in hero
    assert 'data-hero-card' in hero
    assert 'Supplier mop' in hero
    assert url in hero
    assert f'href="/products/{pid}"' in hero
    assert '$25.49' not in hero

    # Unpublishing the only eligible product returns the abstract fallback.
    product['active'] = False
    assert authenticated.patch(f'/api/admin/products/{pid}', json=product).status_code == 200
    response = authenticated.get('/')
    hero = response.text.split('<section class="hero">', 1)[1].split('</section>', 1)[0]
    assert 'class="hero-art hero-abstract-art"' in hero
    assert 'data-hero-stack' not in hero


# V7.2 bundles and promotions

def bundle_payload(p1,p2, price=1700, active=True):
    return {'name':'Mop and refill starter set','description':'A mop plus replacement heads.',
        'price_cents':price,'image_url':'','badge':'BUNDLE OFFER',
        'featured':True,'active':active,
        'components':[{'product_id':p1,'quantity':1},{'product_id':p2,'quantity':2}]}

def test_v72_bundle_admin_publishing_and_merchandising(authenticated):
    p1=create_item(authenticated,'Spin mop kit v72',stock=4)
    p2=create_item(authenticated,'Replacement heads v72',stock=6)
    payload=bundle_payload(p1,p2)
    made=authenticated.post('/api/admin/bundles',json=payload)
    assert made.status_code==200,made.text
    b=made.json();bid=b['bundle_id']
    assert b['id']==-bid and b['stock']==3 and b['save_cents']==(1234*3-1700)
    assert b['is_bundle'] and len(b['components'])==2
    assert any(x['id']==-bid for x in authenticated.get('/api/products').json())
    assert 'Mop and refill starter set' in authenticated.get('/').text
    assert authenticated.get(f'/products/{-bid}').status_code==200
    assert 'YOUR BUNDLE INCLUDES' in authenticated.get(f'/products/{-bid}').text
    assert authenticated.get(f'/api/admin/bundles').json()[0]['id']==-bid
    changed={**payload,'active':False,'price_cents':1600}
    assert authenticated.patch(f'/api/admin/bundles/{bid}',json=changed).status_code==200
    assert not any(x['id']==-bid for x in authenticated.get('/api/products').json())
    assert authenticated.get(f'/products/{-bid}').status_code==404


def test_v72_bundle_drafts_and_component_safety(authenticated):
    p1=create_item(authenticated,'Bundle component v72 1',stock=2)
    p2=create_item(authenticated,'Bundle component v72 2',stock=2)
    duplicate=bundle_payload(p1,p1)
    assert authenticated.post('/api/admin/bundles',json=duplicate).status_code==400
    invalid=bundle_payload(p1,p2,price=0,active=True)
    assert authenticated.post('/api/admin/bundles',json=invalid).status_code==400
    draft=bundle_payload(p1,p2,price=0,active=False)
    r=authenticated.post('/api/admin/bundles',json=draft)
    assert r.status_code==200,r.text
    bid=r.json()['bundle_id']
    assert authenticated.get('/api/admin/bundles').status_code==200
    assert authenticated.get(f'/products/{-bid}').status_code==404
    assert authenticated.post(f'/api/admin/bundles/{bid}/archive').status_code==200
    assert authenticated.post(f'/api/admin/products/{p1}/archive').status_code==200
    assert authenticated.patch(f'/api/admin/bundles/{bid}',json=bundle_payload(p1,p2)).status_code==400
    assert authenticated.delete(f'/api/admin/products/{p1}').status_code==409


def test_admin_bundle_draft_retains_hidden_components_and_custom_image(authenticated):
    p1=create_item(authenticated,'Bundle draft retained product A',stock=6)
    p2=create_item(authenticated,'Bundle draft retained product B',stock=12)
    assert authenticated.post(f'/api/admin/products/{p2}/archive').status_code==200
    draft={**bundle_payload(p1,p2,price=0,active=False),'image_url':''}
    response=authenticated.post('/api/admin/bundles',json=draft)
    assert response.status_code==200,response.text
    bid=response.json()['bundle_id']
    saved=next(b for b in authenticated.get('/api/admin/bundles').json() if b['bundle_id']==bid)
    assert saved['custom_image_url']==''
    assert saved['image_url']
    assert {p['id']:p['qty'] for p in saved['components']}=={p1:1,p2:2}
    assert not saved['components_valid'] and saved['stock']==0
    assert authenticated.patch(f'/api/admin/bundles/{bid}',json=draft).status_code==200
    assert authenticated.patch(f'/api/admin/bundles/{bid}',json={**draft,'active':True,'price_cents':1700}).status_code==400
    assert not any(x['id']==-bid for x in authenticated.get('/api/products').json())


def test_v72_bundle_and_individual_stock_aggregate(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','demo')
    p1=create_item(authenticated,'Aggregate stock mop',stock=2)
    p2=create_item(authenticated,'Aggregate stock heads',stock=4)
    bid=authenticated.post('/api/admin/bundles',json=bundle_payload(p1,p2)).json()['id']
    good=authenticated.post('/api/checkout/quote',json={'items':[{'id':bid,'qty':1},{'id':p1,'qty':1}]})
    assert good.status_code==200,good.text
    assert good.json()['subtotal_cents']==1700+1234
    assert good.json()['items'][0]['components']==[{'id':p1,'qty':1},{'id':p2,'qty':2}]
    insufficient=authenticated.post('/api/checkout/quote',json={'items':[{'id':bid,'qty':2},{'id':p1,'qty':1}]})
    assert insufficient.status_code==409
    address={'name':'Test Customer','line1':'123 Test Road','city':'Washington','state':'DC','postal_code':'20001','country':'US'}
    demo=authenticated.post('/api/checkout/demo',json={'items':[{'id':bid,'qty':1},{'id':p1,'qty':1}], 'shipping_option':'standard', 'shipping_address':address})
    assert demo.status_code==200,demo.text
    with SessionLocal() as db:
        assert db.get(Product,p1).stock==2
        assert db.get(Product,p2).stock==4
        order=db.get(Order,demo.json()['order_id'])
        assert order.status=='demo' and order.paid_total_cents==0


def test_v72_stripe_reservation_kit_and_expiration(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    p1=create_item(authenticated,'Reserve kit stock A',stock=5)
    p2=create_item(authenticated,'Reserve kit stock B',stock=7)
    bid=authenticated.post('/api/admin/bundles',json=bundle_payload(p1,p2)).json()['id']
    async def fake_checkout(order,base_url):
        return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    checkout=authenticated.post('/api/checkout',json={'items':[{'id':bid,'qty':2},{'id':p2,'qty':1}]})
    assert checkout.status_code==200,checkout.text
    with SessionLocal() as db:
        order=db.query(Order).order_by(Order.created_at.desc()).first()
        assert db.get(Product,p1).stock==3
        assert db.get(Product,p2).stock==2
        oid=order.id;session_id=order.stripe_session_id
    event={'id':'evt_bundle_expired_'+oid,'type':'checkout.session.expired','data':{'object':{'id':session_id,'client_reference_id':oid}}}
    body,headers=sign_event(event)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    with SessionLocal() as db:
        assert db.get(Product,p1).stock==5
        assert db.get(Product,p2).stock==7
        assert db.get(Order,oid).status=='expired'


def test_v72_bundle_endpoints_admin_only(client,authenticated):
    p1=create_item(authenticated,'Private kit item 1')
    p2=create_item(authenticated,'Private kit item 2')
    client.cookies.clear()
    assert client.get('/api/admin/bundles').status_code==401
    assert client.post('/api/admin/bundles',json=bundle_payload(p1,p2)).status_code==401
    assert client.get('/api/products').status_code==200

def test_v72_bundle_paid_webhook_keeps_reserved_stock(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_placeholder_for_mocked_stripe')
    p1=create_item(authenticated,'Paid kit main component',stock=5)
    p2=create_item(authenticated,'Paid kit replacement component',stock=8)
    bid=authenticated.post('/api/admin/bundles',json=bundle_payload(p1,p2,price=1999)).json()['id']
    async def fake_checkout(order,base_url):
        return {'id':'cs_test_'+order.id,'url':'https://checkout.stripe.com/c/pay/test'}
    monkeypatch.setattr(main,'create_checkout',fake_checkout)
    checkout=authenticated.post('/api/checkout',json={'items':[{'id':bid,'qty':1}]})
    assert checkout.status_code==200
    with SessionLocal() as db:
        order=db.query(Order).order_by(Order.created_at.desc()).first()
        oid=order.id;session_id=order.stripe_session_id
    event={'id':'evt_bundle_paid_'+oid,'type':'checkout.session.completed','data':{'object':{
        'id':session_id,'client_reference_id':oid,'payment_status':'paid','amount_total':1999+795,
        'customer_details':{'email':'checkout-buyer@example.com'}}}}
    body,headers=sign_event(event)
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    assert authenticated.post('/api/stripe/webhook',content=body,headers=headers).status_code==200
    with SessionLocal() as db:
        assert db.get(Product,p1).stock==4
        assert db.get(Product,p2).stock==6
        order=db.get(Order,oid)
        assert order.status=='paid' and order.inventory_reserved is False
        assert order.subtotal_cents==1999

# V7.2.1 — compact bundle merchandising, customer transparency, and safe Stripe diagnostics.
def test_v721_bundle_home_card_shows_contents_and_uses_compact_layout(authenticated):
    p1 = create_item(authenticated, 'Spin mop starter', stock=5)
    p2 = create_item(authenticated, 'Replacement mop head', stock=8)
    bid = authenticated.post('/api/admin/bundles', json=bundle_payload(p1,p2,price=1800)).json()['id']
    page = authenticated.get('/').text
    assert 'v73-bundle-info' in page
    assert 'Spin mop starter' in page and 'Replacement mop head' in page
    assert f'/products/{bid}' in page
    assert 'Includes' in page
    assert 'grid-template-columns:repeat(auto-fill' in (main.STATIC_DIR / 'style.css').read_text()


def test_v721_fallback_uses_odj_image_instead_of_old_monogram(authenticated):
    p1 = create_item(authenticated, 'No-image mop', stock=5)
    p2 = create_item(authenticated, 'No-image refill', stock=5)
    # Product images are explicitly unset; this is a generic brand placeholder, not an invented photo.
    for pid in (p1, p2):
        r = authenticated.patch(f'/api/admin/products/{pid}', json={
            'name': 'No-image mop' if pid == p1 else 'No-image refill',
            'category': 'Test', 'description':'', 'price_cents':1234,
            'stock':5, 'image_url':'', 'badge':'', 'featured':False, 'active':True
        })
        assert r.status_code == 200, r.text
    bundle = authenticated.post('/api/admin/bundles', json=bundle_payload(p1,p2,price=1800)).json()
    assert bundle['image_url'] == '/static/images/odj-bundle-placeholder.svg'
    assert authenticated.get(bundle['image_url']).status_code == 200


def test_v721_stripe_diagnostics_never_expose_secrets():
    from scripts.diagnose_stripe import inspect_settings, key_kind
    secret = 'sk_test_' + 's'*36
    webhook = 'whsec_' + 'p'*36
    checks, allowed = inspect_settings({'PAYMENT_MODE':'demo','STRIPE_SECRET_KEY':secret,
                                        'STRIPE_WEBHOOK_SECRET':webhook, 'APP_ENV':'development'})
    assert allowed
    output = ' '.join(message for _, message in checks)
    assert secret not in output and webhook not in output
    assert 'demo' in output
    assert key_kind('pk_test_' + 'm'*35) == 'publishable'
    checks, allowed = inspect_settings({'PAYMENT_MODE':'stripe','STRIPE_SECRET_KEY':'sk_live_'+'s'*36})
    assert not allowed and any(status=='STOP' for status,_ in checks)

# ---- V7.3 retention and promotions ----

def test_v73_newsletter_requires_consent_and_queues_confirmation(authenticated):
    from database import NewsletterSubscriber, EmailOutbox
    import uuid
    email='odjoptin-'+uuid.uuid4().hex[:8]+'@example.net'
    rejected=authenticated.post('/api/newsletter/subscribe',json={'email':email,'consent':False})
    assert rejected.status_code==422
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).count()==0
    accepted=authenticated.post('/api/newsletter/subscribe',json={'email':email,'consent':True})
    assert accepted.status_code==200
    with SessionLocal() as db:
        sub=db.query(NewsletterSubscriber).filter_by(email=email).one()
        assert sub.status=='pending' and sub.confirmed_at is None
        msg=db.query(EmailOutbox).filter_by(recipient=email,kind='confirm_newsletter').first()
        assert msg.status=='pending' and 'Confirm' in msg.subject
        assert not db.query(EmailOutbox).filter_by(recipient=email,kind='welcome_newsletter').count()


def test_v73_newsletter_confirmation_and_unsubscribe(authenticated):
    import uuid
    from database import NewsletterSubscriber, EmailOutbox
    email='odjconfirm-'+uuid.uuid4().hex[:8]+'@example.net'
    assert authenticated.post('/api/newsletter/subscribe',json={'email':email,'consent':True}).status_code==200
    token=main.newsletter_url(email,'confirm')
    page=authenticated.get('/newsletter/confirm?token='+token)
    assert page.status_code==200 and 'Confirm subscription' in page.text
    assert page.headers['Referrer-Policy']=='no-referrer'
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).one().status=='pending'
    page=authenticated.post('/newsletter/confirm',data={'token':token})
    assert page.status_code==200 and 'Your subscription is confirmed' in page.text
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).one().status=='confirmed'
        assert db.query(EmailOutbox).filter_by(recipient=email,kind='welcome_newsletter').count()==1
    token=main.newsletter_url(email,'unsubscribe')
    page=authenticated.get('/newsletter/unsubscribe?token='+token)
    assert page.status_code==200 and 'Keep my subscription' in page.text
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).one().status=='confirmed'
    page=authenticated.post('/newsletter/unsubscribe',data={'token':token})
    assert page.status_code==200 and 'Your email preferences are updated' in page.text
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).one().status=='unsubscribed'
        assert db.query(EmailOutbox).filter_by(recipient=email,kind='welcome_newsletter').one().status=='cancelled'
    # Old confirmation cannot reinstate a revoked opt-in.
    assert authenticated.post('/newsletter/confirm',data={'token':main.newsletter_url(email,'confirm')}).status_code==400



def test_newsletter_invalid_links_are_branded(authenticated):
    for action in ('confirm', 'unsubscribe'):
        url='/newsletter/'+action
        for response in (authenticated.get(url,params={'token':'invalid-preview-token'}),
                         authenticated.post(url,data={'token':'invalid-preview-token'})):
            assert response.status_code==400
            assert 'This link is invalid or expired' in response.text
            assert 'invalid-preview-token' not in response.text
            assert 'no-store' in response.headers['Cache-Control']
            assert response.headers['Referrer-Policy']=='no-referrer'

def test_v73_favorites_are_private_and_only_available_catalog_items(authenticated):
    pid=create_item(authenticated,'ODJ favorite mop',stock=7)
    r=authenticated.post(f'/api/account/favorites/{pid}')
    assert r.status_code==200 and r.json()['saved']
    assert authenticated.post(f'/api/account/favorites/{pid}').status_code==200
    assert len([p for p in authenticated.get('/api/account/favorites').json()['items'] if p['id']==pid])==1
    authenticated.cookies.clear()
    assert authenticated.get('/api/account/favorites').status_code==401
    assert authenticated.post(f'/api/account/favorites/{pid}').status_code==401
    login=authenticated.post('/api/account/login',json={'email':'checkout-buyer@example.com','password':'CustomerPassword12345!'})
    assert login.status_code==200
    assert authenticated.delete(f'/api/account/favorites/{pid}').status_code==200
    assert pid not in [p['id'] for p in authenticated.get('/api/account/favorites').json()['items']]


def test_v73_archived_products_are_not_public_favorites(authenticated):
    pid=create_item(authenticated,'ODJ saved then archived',stock=2)
    assert authenticated.post(f'/api/account/favorites/{pid}').status_code==200
    assert authenticated.post(f'/api/admin/products/{pid}/archive').status_code==200
    assert pid not in [p['id'] for p in authenticated.get('/api/account/favorites').json()['items']]
    assert authenticated.post(f'/api/account/favorites/{pid}').status_code==404


def test_v73_promo_admin_only_and_discount_calculated_server_side(authenticated,monkeypatch):
    import uuid
    monkeypatch.setenv('PAYMENT_MODE','demo')
    pid=create_item(authenticated,'Promo soap',stock=5)
    code='ODJ'+uuid.uuid4().hex[:7].upper()
    r=authenticated.post('/api/admin/promotions',json={'code':code,'percent_off':25,'active':True})
    assert r.status_code==200, r.text
    quote=authenticated.post('/api/checkout/quote',json={'items':[{'id':pid,'qty':2}],'promo_code':code})
    assert quote.status_code==200,quote.text
    data=quote.json()
    assert data['subtotal_cents']==2468 and data['discount_cents']==617
    assert data['total_before_tax_cents']==2468-617+data['shipping_cents']
    assert authenticated.post('/api/checkout/quote',json={'items':[{'id':pid,'qty':1}],'promo_code':'NOTREAL'}).status_code==422
    authenticated.cookies.clear()
    assert authenticated.get('/api/admin/promotions').status_code==401


def test_v73_demo_checkout_promotion_is_recorded_and_never_paid(authenticated,monkeypatch):
    import uuid
    monkeypatch.setenv('PAYMENT_MODE','demo')
    pid=create_item(authenticated,'Demo discount kit',stock=8)
    code='ODJ'+uuid.uuid4().hex[:7].upper()
    assert authenticated.post('/api/admin/promotions',json={'code':code,'percent_off':10,'active':True}).status_code==200
    address={'name':'Demo Buyer','line1':'123 Sample Street','city':'Annapolis','state':'MD','postal_code':'21401','country':'US'}
    r=authenticated.post('/api/checkout/demo',json={'items':[{'id':pid,'qty':2}],'shipping_option':'standard','shipping_address':address,'promo_code':code})
    assert r.status_code==200,r.text
    with SessionLocal() as db:
        order=db.get(Order,r.json()['order_id'])
        assert order.status=='demo' and order.paid_total_cents==0
        assert order.subtotal_cents==2468 and order.discount_cents==246
        assert order.promo_code==code and db.get(Product,pid).stock==8
    page=authenticated.get('/account/orders/'+r.json()['order_id'])
    assert page.status_code==200 and 'Discount' in page.text and code in page.text


def test_v73_stripe_mode_does_not_apply_unconfigured_discount(authenticated,monkeypatch):
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    pid=create_item(authenticated,'Stripe reserved offer',stock=4)
    r=authenticated.post('/api/checkout/quote',json={'items':[{'id':pid,'qty':1}],'promo_code':'ODJFAKE'})
    assert r.status_code==409
    r=authenticated.post('/api/checkout',json={'items':[{'id':pid,'qty':1}],'promo_code':'ODJFAKE'})
    assert r.status_code in (409,503)
    with SessionLocal() as db:
        assert db.get(Product,pid).stock==4

def test_v73_account_can_opt_out_and_public_pages_render(authenticated):
    from database import NewsletterSubscriber
    email='checkout-buyer@example.com'
    assert authenticated.get('/').status_code == 200
    assert 'newsletter-form' in authenticated.get('/').text
    assert 'marketing-status' in authenticated.get('/account').text
    assert 'data-buy-again=' in authenticated.get('/account').text
    assert 'promo-code' in authenticated.get('/checkout').text
    assert authenticated.post('/api/newsletter/subscribe',json={'email':email,'consent':True}).status_code==200
    result=authenticated.post('/api/account/marketing/unsubscribe')
    assert result.status_code==200 and result.json()['status']=='unsubscribed'
    assert authenticated.get('/api/account/marketing').json()['status']=='unsubscribed'
    with SessionLocal() as db:
        assert db.query(NewsletterSubscriber).filter_by(email=email).one().status=='unsubscribed'


# Release 2: account-free checkout (off by default until deployment review).
def test_r2_guest_demo_checkout_and_secure_confirmation(client, monkeypatch):
    from urllib.parse import urlsplit, parse_qs
    monkeypatch.setenv('GUEST_CHECKOUT_ENABLED', 'true')
    monkeypatch.setenv('PAYMENT_MODE', 'demo')
    monkeypatch.setenv('APP_ENV', 'development')
    assert client.post('/api/admin/login',json={'password':'StrongTestPassword!234'}).status_code == 200
    product_id=create_item(client,'Guest demo scrub',stock=8)
    response=client.get('/checkout',follow_redirects=False)
    assert response.status_code == 200
    assert 'SECURE GUEST CHECKOUT' in response.text
    assert 'id="guest-email"' in response.text
    q=client.post('/api/checkout/quote',json={'items':[{'id':product_id,'qty':2}]})
    assert q.status_code == 200,q.text
    bad=client.post('/api/checkout/demo',json={
        'items':[{'id':product_id,'qty':2}], 'guest_email':'not-an-email',
        'shipping_address':{'name':'Demo Guest','line1':'124 Main Street',
        'city':'Baltimore','state':'MD','postal_code':'21201'}})
    assert bad.status_code == 422
    result=client.post('/api/checkout/demo',json={
        'items':[{'id':product_id,'qty':2}], 'guest_email':'GUEST@example.com',
        'shipping_address':{'name':'Demo Guest','line1':'124 Main Street',
        'city':'Baltimore','state':'MD','postal_code':'21201'}})
    assert result.status_code == 200,result.text
    data=result.json()
    assert data['charged'] is False and data['inventory_changed'] is False
    assert data['url'].startswith('/demo-order/') and '?access=' in data['url']
    assert client.get('/demo-order/'+data['order_id']).status_code == 404
    valid=client.get(data['url'])
    assert valid.status_code == 200 and 'DEMO' in valid.text
    assert valid.headers['Cache-Control'] == 'no-store, private'
    tampered=data['url'][:-4] + 'fake'
    assert client.get(tampered).status_code == 404
    with SessionLocal() as db:
        order=db.get(Order,data['order_id'])
        assert order.email == 'guest@example.com'
        assert order.customer_id is None and order.status == 'demo'
        assert db.get(Product,product_id).stock == 8
    assert client.get('/api/account/orders').status_code == 401


def test_r2_guest_stripe_webhook_email_private_lookup_and_no_stock_double_count(client,monkeypatch):
    from database import EmailOutbox
    from sqlalchemy import select
    import asyncio
    import main as app_module
    from backend.guest_orders import guest_order_token
    monkeypatch.setenv('GUEST_CHECKOUT_ENABLED','true')
    monkeypatch.setenv('PAYMENT_MODE','stripe')
    monkeypatch.setenv('APP_ENV','development')
    monkeypatch.setenv('STRIPE_SECRET_KEY','sk_test_only_fake_r2')
    monkeypatch.setenv('PUBLIC_BASE_URL','https://truemerit.example')
    assert client.post('/api/admin/login',json={'password':'StrongTestPassword!234'}).status_code == 200
    pid=create_item(client,'Guest checkout kit',stock=6)
    quote=client.post('/api/checkout/quote',json={'items':[{'id':pid,'qty':2}], 'shipping_option':'express'})
    assert quote.status_code == 200, quote.text
    assert quote.json()['shipping_cents'] >= 0
    async def fake_create_checkout(order, base_url):
        assert order.customer_id is None and not order.email
        return {'id':'cs_r2_'+order.id,'url':'https://checkout.stripe.com/fake'}
    monkeypatch.setattr(app_module,'create_checkout',fake_create_checkout)
    response=client.post('/api/checkout',json={'items':[{'id':pid,'qty':2}],'shipping_option':'express'})
    assert response.status_code == 200,response.text
    assert response.json()['url'] == 'https://checkout.stripe.com/fake'
    with SessionLocal() as db:
        orders=db.scalars(select(Order).where(Order.status=='pending',Order.customer_id.is_(None))).all()
        order=orders[-1]
        oid=order.id
        assert order.inventory_reserved is True
        assert db.get(Product,pid).stock == 4
        amount=order.subtotal_cents+order.shipping_cents
        stripe_id=order.stripe_session_id
    # The callback, not the customer redirect, verifies payment and guest email.
    event={'id':'evt_r2_'+oid,'type':'checkout.session.completed',
      'data':{'object':{'id':stripe_id,'client_reference_id':oid,
        'amount_total':amount,'payment_status':'paid',
        'payment_intent':'pi_r2_'+oid,
        'customer_details':{'email':'GUEST-CHECKOUT@example.com'},
        'shipping_details':{'address':{'city':'Baltimore','state':'MD','country':'US',
                                       'postal_code':'21201'}}}}}
    body,headers=sign_event(event)
    webhook=client.post('/api/stripe/webhook',content=body,headers=headers)
    assert webhook.status_code == 200, webhook.text
    assert client.post('/api/stripe/webhook',content=body,headers=headers).json()['duplicate'] is True
    with SessionLocal() as db:
        saved=db.get(Order,oid)
        assert saved.customer_id is None and saved.email=='guest-checkout@example.com'
        assert saved.status=='paid' and saved.inventory_reserved is False
        assert db.get(Product,pid).stock == 4
        token=guest_order_token(saved)
        assert token
        outbox=db.scalars(select(EmailOutbox).where(EmailOutbox.event_key == 'order:'+oid+':order_confirmation')).all()
        assert len(outbox)==1
        # Each signed link embeds its creation timestamp; regenerating it
        # across a one-second boundary can produce a different valid token.
        # Validate the actual emailed link instead of comparing token bytes.
        import re
        from backend.guest_orders import guest_token_matches
        emailed_tokens = re.findall(r'/guest/orders/([A-Za-z0-9._-]+)', outbox[0].html_body)
        assert len(emailed_tokens) == 1
        assert guest_token_matches(emailed_tokens[0], saved)
        assert oid in outbox[0].html_body
    assert client.get('/api/account/orders').status_code==401
    private_detail=client.get('/guest/orders/'+token)
    assert private_detail.status_code==200
    assert private_detail.headers['Cache-Control']=='no-store, private'
    assert private_detail.headers['Referrer-Policy']=='no-referrer'
    assert client.get('/guest/orders/'+token[:-3]+'bad').status_code==404
    assert client.get('/guest/orders/not-a-token').status_code==404
    assert client.get('/guest/order-lookup').status_code==200
    assert client.post('/api/guest/order-link',json={'order_id':oid,'email':'WRONG@example.com'}).status_code==200
    response=client.post('/api/guest/order-link',json={'order_id':oid,'email':'guest-checkout@example.com'})
    assert response.status_code==200
    with SessionLocal() as db:
        sent=db.scalars(select(EmailOutbox).where(EmailOutbox.kind=='guest_order_link')).all()
        assert any(link.recipient=='guest-checkout@example.com' for link in sent)


def test_r2_flag_off_preserves_legacy_checkout_behavior(client,monkeypatch):
    monkeypatch.delenv('GUEST_CHECKOUT_ENABLED',raising=False)
    monkeypatch.setenv('PAYMENT_MODE','demo')
    assert client.get('/checkout',follow_redirects=False).headers['location'].startswith('/account')
    assert client.post('/api/checkout/quote',json={'items':[{'id':1,'qty':1}]}).status_code == 401
    assert client.post('/api/checkout/demo',json={
      'items':[{'id':1,'qty':1}],'guest_email':'sample@example.com',
      'shipping_address':{'name':'Sample Guest','line1':'One Main Street',
        'city':'Baltimore','state':'MD','postal_code':'21201'}}).status_code == 401
    homepage=client.get('/').text
    assert "Sign in or create an account before placing an order." in homepage
    assert 'window.ODJ_GUEST_CHECKOUT_ENABLED = false' in homepage


def test_r2_real_stripe_checkout_omits_guest_email_prefill(monkeypatch):
    """Inspect actual form body without making a Stripe network request."""
    from types import SimpleNamespace
    from urllib.parse import parse_qs
    import asyncio
    import payment
    captured = []
    class FakeResponse:
        status_code = 200
        def json(self):
            return {"id":"cs_test_r2_form", "url":"https://checkout.stripe.com/fake"}
    class FakeClient:
        def __init__(self, *args, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False
        async def post(self, url, **kwargs):
            assert url == "https://api.stripe.com/v1/checkout/sessions"
            fields = parse_qs(kwargs["content"], keep_blank_values=True)
            captured.append(fields)
            return FakeResponse()
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_r2_fake_for_form")
    monkeypatch.setattr(payment.httpx,"AsyncClient",FakeClient)
    order=SimpleNamespace(id="r2-order",email="",subtotal_cents=1200,
         shipping_cents=795,shipping_details={"service":"standard"},
         items_snapshot=[{"name":"Mop","qty":1,"price_cents":1200}])
    guest=asyncio.run(payment.create_checkout(order,"https://truemerit.example"))
    assert guest["url"].startswith("https://checkout.stripe.com/")
    assert "customer_email" not in captured[-1]
    assert captured[-1]["shipping_address_collection[allowed_countries][0]"] == ["US"]
    assert captured[-1]["client_reference_id"] == ["r2-order"]

    order.email = "member@example.com"
    asyncio.run(payment.create_checkout(order,"https://truemerit.example"))
    assert captured[-1]["customer_email"] == ["member@example.com"]
