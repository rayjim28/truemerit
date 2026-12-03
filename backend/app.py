"""TrueMerit Cleaning Supplies storefront — FastAPI + SQLAlchemy + hosted Stripe Checkout."""
import os, re, uuid, json, time, secrets, hashlib, hmac, base64, binascii
from pathlib import Path
from typing import Optional
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from sqlalchemy import select, update, func, text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import FastAPI, Request, HTTPException, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps, UnidentifiedImageError
from io import BytesIO
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = ROOT / 'frontend'
STATIC_DIR = FRONTEND_DIR / 'static'
TEMPLATE_DIR = FRONTEND_DIR / 'templates'
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / '.env')
except ImportError:
    env_file = ROOT / '.env'
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

from database import create_tables, SessionLocal, Product, Order, Customer, WebhookEvent, StripeRefund, StoreSettings, LaunchVerification, EmailOutbox, Bundle, BundleComponent, NewsletterSubscriber, Favorite, Promotion, StoreEvent, LoginFailure, now, engine
from security import (COOKIE_NAME, MAX_AGE, is_admin, create_token, verify_password,
    make_password_hash, origin_allowed, CUSTOMER_COOKIE, CUSTOMER_MAX_AGE,
    customer_claims, create_customer_token)
from payment import create_checkout, verify_webhook, read_stripe_checkout_refunds, StripeError
from notifications import store_settings, queue_order_notice, queue_token_message, queue_message, newsletter_email, order_email, email_layout
from launch_readiness import launch_readiness, sales_prerequisite_failures, OWNER_REVIEW_TASKS
from backend.catalog import serialize_product, bundle_data, public_catalog, suggested_catalog_products
from backend.serializers import serialize_order
from backend.order_details import order_detail_view
from backend.merchandising import build_home_merchandising
from backend.guest_orders import (guest_checkout_enabled, guest_order_token, guest_token_matches,
    guest_order_signer, GUEST_ORDER_MAX_AGE_SECONDS)
from middleware.analytics import analytics_summary, ANALYTICS_EVENTS
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv('APP_ENV') == 'production':
        errors = []
        if os.getenv('PAYMENT_MODE', 'demo').lower() != 'stripe':
            errors.append('Demo checkout is prohibited in production.')
        if not os.getenv('STRIPE_SECRET_KEY', '').startswith(('sk_live_', 'rk_live_')) or not os.getenv('STRIPE_WEBHOOK_SECRET', '').startswith('whsec_'):
            errors.append('Configure production Stripe secret and webhook signing key.')
        if not os.getenv('DATABASE_URL', '').startswith(('postgresql://','postgresql+psycopg://','postgres://')):
            errors.append('Set a production PostgreSQL DATABASE_URL.')
        if not os.getenv('PUBLIC_BASE_URL', '').startswith('https://'):
            errors.append('Set PUBLIC_BASE_URL to the public HTTPS URL.')
        if len(os.getenv('SESSION_SECRET', '')) < 32 or not os.getenv('ADMIN_PASSWORD_HASH'):
            errors.append('Configure SESSION_SECRET and ADMIN_PASSWORD_HASH.')
        if not os.getenv('MEDIA_DIR'):
            errors.append('Set MEDIA_DIR to a persistent storage location.')
        if errors:
            raise RuntimeError('Production configuration incomplete: ' + ' '.join(errors))
    if os.getenv('APP_ENV') == 'staging':
        from staging_security import staging_config_errors
        staging_errors = staging_config_errors()
        if staging_errors:
            raise RuntimeError('Staging configuration incomplete: ' + ' '.join(staging_errors))
        if payment_mode() != 'demo':
            raise RuntimeError('Staging must use PAYMENT_MODE=demo in this release.')
    create_tables()
    # This legacy-only data correction is idempotent and leaves owner-edited
    # fields, product data, policies, payment configuration and orders untouched.
    if os.getenv('APP_ENV') == 'production':
        from backend.brand_settings import rebrand_legacy_store_settings
        with SessionLocal() as db:
            rebrand_legacy_store_settings(db)
    yield

def public_storefront_preview() -> bool:
    """Opt-in public browse-only preview. Never enables payments or bypasses admin auth."""
    return (os.getenv('APP_ENV', '').lower() == 'staging' and
            os.getenv('PUBLIC_STOREFRONT', '').strip().lower() in ('1', 'true', 'yes', 'on'))


def preview_test_email() -> str:
    """Server-side allowlist for public, unpaid customer-account testing."""
    email = os.getenv('ACCOUNT_TEST_EMAIL', '').strip().lower()
    return email if (email.isascii() and
        re.fullmatch(r'[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}', email)) else ''


def account_testing_preview() -> bool:
    return (public_storefront_preview() and
            os.getenv('PUBLIC_ACCOUNT_TESTING', '').strip().lower() in ('1', 'true', 'yes', 'on') and
            bool(preview_test_email()))


app = FastAPI(title='TrueMerit Cleaning Supplies', lifespan=lifespan, docs_url=None if os.getenv('APP_ENV') == 'production' else '/docs')
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')
from backend.wholesale_inquiries import router as tm_bulk_router
app.include_router(tm_bulk_router)
MEDIA_DIR = Path(os.getenv('MEDIA_DIR') or (ROOT / 'media')).resolve()
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/media', StaticFiles(directory=MEDIA_DIR), name='media')
templates = Jinja2Templates(directory=TEMPLATE_DIR)

# Browser recovery pages must not change API or asset error contracts.
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from middleware.error_pages import browser_page, error_response, unexpected_response
from backend.seo import canonical_origin, private_path, information_description


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code >= 400 and browser_page(request):
        return error_response(request, templates, exc.status_code, headers=exc.headers)
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    if browser_page(request):
        return error_response(request, templates, 422)
    # FastAPI's default errors may echo passwords, reset tokens and other input.
    # Keep the field location and error code, but never return raw input/context.
    details = [{'loc': list(error.get('loc', ())), 'type': error.get('type', 'invalid'),
                'msg': 'Invalid or missing value.'} for error in exc.errors()]
    return JSONResponse({'detail': details}, status_code=422)


@app.middleware('http')
async def protect_private_pages(request: Request, call_next):
    # Entire staging site (including media, API endpoints and static assets) stays private.
    # Don't leak a public page or API response before checking staging access.
    if os.getenv('APP_ENV', '').lower() == 'staging' and not public_storefront_preview():
        from staging_security import staging_authorized
        if not staging_authorized(request.headers.get('authorization', '')):
            return Response(status_code=401, headers={
                'WWW-Authenticate': 'Basic realm="TrueMerit private staging", charset="UTF-8"',
                'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow',
                'X-Content-Type-Options': 'nosniff',
            })
    # Public preview never accepts orders or newsletter subscriptions.
    # Allow account testing ONLY with explicit, configured email allowlisting.
    if public_storefront_preview():
        path = request.url.path
        payment_or_marketing = (path in ('/checkout', '/api/checkout') or
            path.startswith(('/api/checkout/', '/demo-order/', '/api/newsletter/', '/newsletter/', '/guest/', '/api/guest/')))
        account_path = (path == '/account' or path.startswith(('/account/', '/api/account/')))
        if payment_or_marketing or (account_path and not account_testing_preview()):
            return JSONResponse(status_code=503,
                content={'detail': 'TrueMerit Cleaning Supplies is open for browsing. Online orders are coming soon.'},
                headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow'})
    """Sensitive responses must not be cached or indexed by search engines."""
    try:
        response = await call_next(request)
    except Exception as exc:
        response = unexpected_response(request, templates, exc)
    path = request.url.path
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = ('no-referrer' if response.status_code >= 400 or path in ('/success', '/account/verify', '/account/reset') or path.startswith(
        ('/guest/orders/', '/demo-order/', '/newsletter/')) else 'strict-origin-when-cross-origin')
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    if payment_mode() == 'demo' or os.getenv('APP_ENV') == 'staging':
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    if private_path(path) or response.status_code >= 400:
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    if response.status_code >= 400:
        response.headers['Cache-Control'] = 'no-store, private'
    elif path.startswith(('/static/', '/media/')):
        # Private staging must never be cached by a shared proxy.
        if os.getenv('APP_ENV', '').lower() == 'staging' and not public_storefront_preview():
            response.headers['Cache-Control'] = 'no-store, private'
        elif re.fullmatch(r'/media/[0-9a-f]{32}\.webp', path):
            # Uploads receive unique names; a replacement has a new URL.
            response.headers['Cache-Control'] = 'public, max-age=86400'
        else:
            response.headers['Cache-Control'] = 'public, max-age=3600'
    if os.getenv('APP_ENV') in ('production','staging'):
        response.headers['Strict-Transport-Security'] = 'max-age=31536000'
    if path == '/admin' or path.startswith('/api/admin/'):
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
    elif path.startswith('/newsletter/') or path in ('/account', '/checkout', '/success') or path.startswith(('/account/', '/api/store/')) or path.startswith(('/api/account/','/api/checkout/','/demo-order/','/guest/','/api/guest/')):
        response.headers['Cache-Control'] = 'no-store, private'
    # Customer-specific storefront HTML must not be shared or reused with
    # stale account state. Catalog prices and stock remain server-authoritative.
    if path == '/' or path.startswith('/products/'):
        response.headers['Cache-Control'] = 'no-store, private'
    return response

@app.get('/robots.txt', include_in_schema=False)
def robots_txt():
    from fastapi.responses import PlainTextResponse
    if payment_mode() == 'demo' or os.getenv('APP_ENV', '').lower() == 'staging':
        return PlainTextResponse('User-agent: *\nDisallow: /\nDisallow: /admin\nDisallow: /api/admin/\nDisallow: /account\nDisallow: /newsletter/\n')
    root = canonical_origin()
    sitemap = f'Sitemap: {root}/sitemap.xml\n' if root else ''
    return PlainTextResponse('User-agent: *\nDisallow: /admin\nDisallow: /api/\nDisallow: /account\nDisallow: /checkout\nDisallow: /newsletter/\nDisallow: /guest/\nDisallow: /demo-order/\nDisallow: /success\nDisallow: /docs\nDisallow: /openapi.json\n' + sitemap)


def public_origin(request: Request) -> str:
    """Canonical URL only when the store owner has configured an HTTPS public domain."""
    return canonical_origin()

@app.get('/sitemap.xml', include_in_schema=False)
def sitemap_xml(request: Request):
    """List canonical, published storefront pages only, in UTF-8 sitemap XML."""
    from xml.etree import ElementTree as ET

    root = public_origin(request) or str(request.base_url).rstrip('/')
    with SessionLocal() as db:
        ids = [p['id'] for p in public_catalog(db)]
        settings = store_settings(db)
    paths = ['/', '/wholesale', '/information/shipping', '/information/returns', '/information/contact']
    paths.extend('/information/' + topic for topic, key in (('privacy', 'privacy_policy'), ('terms', 'terms_of_service'))
                 if (settings.get(key) or '').strip())
    paths.extend(f'/products/{product_id}' for product_id in ids)

    urlset = ET.Element('urlset', {'xmlns': 'http://www.sitemaps.org/schemas/sitemap/0.9'})
    for path in dict.fromkeys(paths):
        ET.SubElement(ET.SubElement(urlset, 'url'), 'loc').text = root + path
    ET.indent(urlset, space='  ')
    body = b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(urlset, encoding='utf-8') + b'\n'
    return Response(body, media_type='application/xml; charset=utf-8',
                    headers={'Cache-Control': 'public, max-age=300'})


class AnalyticsInput(BaseModel):
    event: str = Field(max_length=24)
    product_id: Optional[int] = None


@app.post('/api/analytics/event', status_code=204)
def record_analytics(payload: AnalyticsInput, request: Request):
    """Anonymous page/interactions only: no IPs, emails, device identifiers, or user cookies saved."""
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    if payload.event not in ANALYTICS_EVENTS:
        raise HTTPException(422, 'Unknown event type.')
    if payload.event in ('product_view','add_to_cart'):
        if payload.product_id is None or payload.product_id == 0:
            raise HTTPException(422, 'Product identifier required.')
        with SessionLocal() as db:
            if not any(p['id'] == payload.product_id for p in public_catalog(db)):
                raise HTTPException(404, 'Product unavailable.')
    elif payload.product_id is not None:
        raise HTTPException(422, 'Product identifier not allowed for this event.')
    with SessionLocal() as db:
        db.add(StoreEvent(event_type=payload.event, product_id=payload.product_id))
        db.commit()
    return Response(status_code=204)


@app.get('/api/admin/analytics')
def admin_analytics(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return analytics_summary(db)


def seo_images(data: dict, request: Request):
    root = public_origin(request)
    urls = [data.get('image_url','')] + list(data.get('additional_images') or [])
    return list(dict.fromkeys(root + url if url.startswith('/') else url for url in urls
        if url and ((root and url.startswith('/') and not url.startswith('//')) or url.startswith('https://'))))


def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=401, detail='Admin login required.')
    if not origin_allowed(request):
        raise HTTPException(status_code=403, detail='Cross-origin request blocked.')


def payment_mode() -> str:
    mode = os.getenv('PAYMENT_MODE', 'demo').strip().lower()
    return 'stripe' if mode == 'stripe' else 'demo'


def production_sales_ready() -> bool:
    """The owner's saved launch approval and server prerequisites must all pass."""
    with SessionLocal() as db:
        settings = db.get(StoreSettings, 1)
        return bool(settings and settings.owner_launch_approved and
                    not sales_prerequisite_failures(db))


def base_url(request: Request) -> str:
    return (os.getenv('PUBLIC_BASE_URL') or str(request.base_url)).rstrip('/')


@app.get('/', response_class=HTMLResponse)
def home(request: Request):
    with SessionLocal() as db:
        products = public_catalog(db)
    categories = sorted(set(p['category'] for p in products))
    customer = signed_in_customer(request)
    with SessionLocal() as db:
        settings = store_settings(db)
    return templates.TemplateResponse(request, 'index.html', {'products':products,'categories':categories,'settings':settings,
        'merch':build_home_merchandising(products), 'bundles':[p for p in products if p.get('is_bundle') and p['stock']>0][:3],
        'canonical_url':public_origin(request) + '/' if public_origin(request) else '', 'customer':customer, 'public_preview':public_storefront_preview(), 'checkout_open':(not public_storefront_preview() and (os.getenv('APP_ENV') != 'production' or production_sales_ready())), 'account_testing':account_testing_preview(), 'customer_json':({'signedIn': True, 'name':customer.full_name} if customer else {'signedIn':False}), 'guest_checkout_enabled':guest_checkout_enabled()})



@app.get('/products/{product_id}', response_class=HTMLResponse)
def product_detail(product_id: int, request: Request):
    with SessionLocal() as db:
        if product_id < 0:
            bundle = db.get(Bundle, -product_id)
            if not bundle or not bundle.active or bundle.price_cents < 1:
                raise HTTPException(404, 'This bundle is unavailable.')
            data = bundle_data(db,bundle)
            if not data['components_valid']:
                raise HTTPException(404, 'This bundle is unavailable.')
            related = suggested_catalog_products(data, public_catalog(db))
            customer = signed_in_customer(request)
            return templates.TemplateResponse(request, 'product.html', {
                'product':data, 'related':related, 'customer':customer, 'guest_checkout_enabled':guest_checkout_enabled(), 'public_preview':public_storefront_preview(), 'account_testing':account_testing_preview(), 'now_year':datetime.now().year, 'canonical_url':public_origin(request) + f'/products/{product_id}' if public_origin(request) else '', 'seo_images':seo_images(data,request)})
        product = db.get(Product, product_id)
        if not product or not product.active or product.price_cents <= 0:
            raise HTTPException(status_code=404, detail='This product is unavailable.')
        data = serialize_product(product)
        # Only active, publicly visible catalog items are recommended.
        related = suggested_catalog_products(data, public_catalog(db))
    customer = signed_in_customer(request)
    return templates.TemplateResponse(request, 'product.html', {
        'product': data, 'related': related, 'customer': customer, 'guest_checkout_enabled':guest_checkout_enabled(), 'public_preview':public_storefront_preview(), 'account_testing':account_testing_preview(), 'canonical_url':public_origin(request) + f'/products/{product_id}' if public_origin(request) else '', 'seo_images':seo_images(data,request),
        'customer_json': {'signedIn': bool(customer)}
    })


def signed_in_customer(request: Request):
    claims = customer_claims(request)
    if not claims:
        return None
    with SessionLocal() as db:
        user = db.get(Customer, claims['id'])
        if user and user.active and user.session_version == claims['version']:
            if account_testing_preview() and user.email != preview_test_email():
                return None
            return user
    return None


def require_customer(request: Request):
    customer = signed_in_customer(request)
    if not customer:
        raise HTTPException(status_code=401, detail='Sign in or create an account to complete checkout.')
    return customer


def token_signer(purpose: str):
    secret = os.getenv('SESSION_SECRET', '')
    if len(secret) < 32:
        return None
    return URLSafeTimedSerializer(secret, salt='odj-'+purpose+'-v6')


def issue_email_token(customer, purpose, nonce=''):
    signer = token_signer(purpose)
    if not signer:
        return None
    return signer.dumps({'id':customer.id,'version':customer.session_version,'nonce':nonce})


def read_email_token(token, purpose, max_age):
    signer = token_signer(purpose)
    if not signer:
        raise HTTPException(503, 'Email services are not configured.')
    try:
        claims = signer.loads(token, max_age=max_age)
        if not isinstance(claims.get('id'),int) or not isinstance(claims.get('version'),int):
            raise ValueError('Invalid token')
        return claims
    except (BadSignature, SignatureExpired, ValueError, TypeError, AttributeError):
        raise HTTPException(400, 'This link is invalid or has expired. Request a new link.')


def customer_cookie(response, customer):
    token = create_customer_token(customer.id, customer.session_version)
    if not token:
        raise HTTPException(503, 'Account sign-in is temporarily unavailable.')
    response.set_cookie(CUSTOMER_COOKIE, token, max_age=CUSTOMER_MAX_AGE,
        httponly=True, secure=os.getenv('APP_ENV') in ('production','staging'), samesite='lax', path='/')
    return response


@app.get('/account', response_class=HTMLResponse)
def account_page(request: Request):
    customer = signed_in_customer(request)
    orders = []
    if customer:
        with SessionLocal() as db:
            orders = [serialize_order(o) for o in db.scalars(select(Order).where(
                Order.customer_id == customer.id).order_by(Order.created_at.desc()).limit(30)).all()]
    return templates.TemplateResponse(request, 'account.html', {
        'customer':customer, 'orders':orders,
        'order_views':{order['id']:order_detail_view(order) for order in orders},
        'account_testing':account_testing_preview()})


class RegisterInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(min_length=5, max_length=255)
    password: str = Field(min_length=12, max_length=128)

class CustomerLoginInput(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


def normalize_email(address: str) -> str:
    email = address.strip().lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 255:
        raise HTTPException(422, 'Enter a valid email address.')
    return email


account_attempts: dict[str,list[float]] = {}
registration_attempts: dict[str,list[float]] = {}

def throttle(request, attempts, max_attempts, period):
    ip = request.client.host if request.client else 'unknown'
    ts = time.time()
    recent = [t for t in attempts.get(ip, []) if ts-t < period]
    if len(recent) >= max_attempts:
        raise HTTPException(429, 'Too many attempts. Please try again later.')
    recent.append(ts)
    attempts[ip] = recent
    return ip


@app.post('/api/account/register')
def customer_register(payload: RegisterInput, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Cross-origin request blocked.')
    throttle(request, registration_attempts, 10, 3600)
    name = ' '.join(payload.full_name.split())
    if len(name) < 2:
        raise HTTPException(422, 'Enter your name.')
    email = normalize_email(payload.email)
    if account_testing_preview() and email != preview_test_email():
        raise HTTPException(403, 'Account testing is limited to the authorized test email.')
    if not create_customer_token(1, 1):
        raise HTTPException(503, 'Account registration is temporarily unavailable.')
    with SessionLocal() as db:
        user = Customer(full_name=name, email=email, password_hash=make_password_hash(payload.password))
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'An account with that email already exists. Please sign in.')
        token = issue_email_token(user, 'verify')
        if not token:
            raise HTTPException(503, 'Account registration is temporarily unavailable.')
        address = base_url(request)+'/account/verify?token='+token
        queue_token_message(db,'verify_email',user,address,'verify:'+str(user.id)+':'+str(user.session_version))
        db.commit()
    return customer_cookie(JSONResponse({'ok':True,'name':user.full_name}), user)


@app.post('/api/account/login')
def customer_login(payload: CustomerLoginInput, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Cross-origin request blocked.')
    ip = throttle(request, account_attempts, 8, 900)
    email = normalize_email(payload.email)
    if account_testing_preview() and email != preview_test_email():
        raise HTTPException(403, 'Account testing is limited to the authorized test email.')
    with SessionLocal() as db:
        user = db.scalar(select(Customer).where(Customer.email == email))
        # Generic message prevents email enumeration from the login endpoint.
        if not user or not user.active or not verify_password(payload.password, user.password_hash):
            raise HTTPException(401, 'Incorrect email or password.')
    account_attempts.pop(ip, None)
    return customer_cookie(JSONResponse({'ok':True,'name':user.full_name}), user)


@app.post('/api/account/logout')
def customer_logout(request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Cross-origin request blocked.')
    response = JSONResponse({'ok':True})
    response.delete_cookie(CUSTOMER_COOKIE, path='/')
    return response


@app.get('/api/account/me')
def customer_me(request: Request):
    user = require_customer(request)
    return {'name':user.full_name,'email':user.email}


@app.get('/api/account/orders')
def customer_orders(request: Request):
    user = require_customer(request)
    with SessionLocal() as db:
        return [serialize_order(o) for o in db.scalars(select(Order).where(
            Order.customer_id == user.id).order_by(Order.created_at.desc()).limit(50)).all()]


# ---- V6: order detail, private contact settings, account recovery / verification ----
@app.get('/information/{topic}',response_class=HTMLResponse)
def store_information(topic: str, request: Request):
    options={'shipping':('Shipping information','shipping_policy'),
             'returns':('Returns & refunds','return_policy'),
             'contact':('Contact TrueMerit Cleaning Supplies',''),
             'privacy':('Privacy policy','privacy_policy'),
             'terms':('Terms of service','terms_of_service')}
    if topic not in options:
        raise HTTPException(404,'Page not found.')
    with SessionLocal() as db:
        settings=store_settings(db)
    title,key=options[topic]
    body = (settings.get(key) or '') if key else ''
    response = templates.TemplateResponse(request,'store_info.html',{
        'topic':topic,'title':title,'body':body,'settings':settings,
        'legal_published':bool(body.strip()), 'seo_description':information_description(topic), 'canonical_url':public_origin(request) + '/information/' + topic if public_origin(request) else ''})
    if topic in ('privacy', 'terms') and not body.strip():
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return response

@app.get('/api/store/settings')
def public_store_settings():
    with SessionLocal() as db:
        return store_settings(db)


class SettingsInput(BaseModel):
    contact_email: str = Field(default='', max_length=255)
    contact_phone: str = Field(default='', max_length=50)
    announcement: str = Field(default='', max_length=180)
    shipping_policy: str = Field(default='', max_length=2500)
    return_policy: str = Field(default='', max_length=2500)
    privacy_policy: Optional[str] = Field(default=None, max_length=20000)
    terms_of_service: Optional[str] = Field(default=None, max_length=20000)
    standard_shipping_cents: int = Field(ge=0, le=100000)
    express_shipping_cents: int = Field(ge=0, le=100000)

class OwnerReviewInput(BaseModel):
    key: str = Field(min_length=2, max_length=64)
    confirmed: bool


@app.post('/api/admin/launch-review')
def update_launch_review(payload: OwnerReviewInput, request: Request):
    """Store a specific owner's manual sign-off; never forge technical evidence."""
    require_admin(request)
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    allowed = {key for key, _title, _note, _required in OWNER_REVIEW_TASKS}
    if payload.key not in allowed:
        raise HTTPException(422, 'Unknown checklist task.')
    with SessionLocal() as db:
        row = db.get(LaunchVerification, payload.key)
        if payload.confirmed and row is None:
            db.add(LaunchVerification(key=payload.key))
        elif not payload.confirmed and row is not None:
            db.delete(row)
        db.commit()
    return launch_readiness()


@app.get('/api/admin/launch-readiness')
def admin_launch_readiness(request: Request):
    require_admin(request)
    return launch_readiness()

class SalesApprovalInput(BaseModel):
    enabled: bool
    acknowledged: bool = False


@app.post('/api/admin/sales')
def set_owner_sales_approval(payload: SalesApprovalInput, request: Request):
    """Owner-controlled sales toggle; Render SALES_ENABLED remains an emergency stop."""
    require_admin(request)
    if payload.enabled and not payload.acknowledged:
        raise HTTPException(422, 'Confirm the business and payment launch requirements before opening sales.')
    with SessionLocal() as db:
        if payload.enabled:
            blockers = sales_prerequisite_failures(db)
            if blockers:
                raise HTTPException(409, 'Checkout cannot open: ' + '; '.join(blockers))
        settings = db.get(StoreSettings, 1)
        if settings is None:
            settings = StoreSettings(id=1)
            db.add(settings)
        settings.owner_launch_approved = payload.enabled
        db.commit()
    return launch_readiness()


@app.get('/api/admin/settings')
def get_admin_settings(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return store_settings(db)

@app.put('/api/admin/settings')
def save_admin_settings(payload: SettingsInput, request: Request):
    require_admin(request)
    if payload.contact_email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",payload.contact_email.strip()):
        raise HTTPException(422, 'Enter a valid contact email.')
    if not re.fullmatch(r'[+()0-9. -]{0,50}',payload.contact_phone):
        raise HTTPException(422, 'Enter a valid contact phone number.')
    with SessionLocal() as db:
        # Older admin clients omit new legal fields; do not erase saved text.
        data = payload.model_dump(exclude_none=True)
        settings = db.get(StoreSettings,1)
        if not settings:
            settings = StoreSettings(id=1, **data)
            db.add(settings)
        else:
            for key,value in data.items(): setattr(settings,key,value)
        db.commit()
        return store_settings(db)

@app.get('/account/orders/{order_id}',response_class=HTMLResponse)
def order_detail_page(order_id: str, request: Request):
    customer = require_customer(request)
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order or order.customer_id != customer.id:
            raise HTTPException(404, 'Order not found.')
        data = serialize_order(order)
        for line in data['items'] or []:
            if not line.get('image_url'):
                product = db.get(Product,line.get('id')) if isinstance(line.get('id'),int) else None
                line['image_url'] = product.image_url if product else '/static/images/default.svg'
    return templates.TemplateResponse(request,'order_detail.html',{
        'customer':customer, 'order':data, 'view':order_detail_view(data), 'guest':False})

@app.get('/api/account/orders/{order_id}')
def order_detail_api(order_id: str, request: Request):
    customer = require_customer(request)
    with SessionLocal() as db:
        order = db.get(Order,order_id)
        if not order or order.customer_id != customer.id:
            raise HTTPException(404, 'Order not found.')
        return serialize_order(order)

class ChangePasswordInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12,max_length=128)

@app.post('/api/account/change-password')
def change_password(payload: ChangePasswordInput, request: Request):
    if not origin_allowed(request): raise HTTPException(403, 'Cross-origin request blocked.')
    customer = require_customer(request)
    with SessionLocal() as db:
        user = db.get(Customer,customer.id)
        if not verify_password(payload.current_password,user.password_hash):
            raise HTTPException(401,'Current password is incorrect.')
        user.password_hash = make_password_hash(payload.new_password)
        user.session_version += 1
        user.reset_nonce_hash = None
        db.commit()
    resp=JSONResponse({'ok':True,'message':'Password changed. Please sign in again.'})
    resp.delete_cookie(CUSTOMER_COOKIE,path='/')
    return resp

class EmailRequest(BaseModel):
    email: str = Field(min_length=5,max_length=255)

class ResetPasswordInput(BaseModel):
    token: str = Field(min_length=20,max_length=1000)
    new_password: str = Field(min_length=12,max_length=128)

reset_attempts: dict[str,list[float]] = {}

@app.post('/api/account/forgot-password')
def forgot_password(payload: EmailRequest, request: Request):
    if not origin_allowed(request): raise HTTPException(403,'Cross-origin request blocked.')
    throttle(request,reset_attempts,5,3600)
    email = normalize_email(payload.email)
    if account_testing_preview() and email != preview_test_email():
        return {'ok': True, 'message': 'If the account exists, password reset instructions will be emailed.'}
    with SessionLocal() as db:
        user = db.scalar(select(Customer).where(Customer.email == email, Customer.active.is_(True)))
        if user:
            nonce = secrets.token_urlsafe(24)
            user.reset_nonce_hash = hashlib.sha256(nonce.encode()).hexdigest()
            token = issue_email_token(user,'reset',nonce)
            if token:
                link=base_url(request)+'/account/reset#token='+token
                queue_token_message(db,'password_reset',user,link,'reset:'+str(user.id)+':'+uuid.uuid4().hex)
                db.commit()
    return {'ok':True, 'message':'If the account exists, password reset instructions will be emailed when the store email service is active.'}

@app.get('/account/reset',response_class=HTMLResponse)
def reset_password_page(request: Request):
    # Reset secret is in the URL fragment; it never enters HTTP request logs or referrers.
    return templates.TemplateResponse(request,'reset_password.html',{})

@app.post('/api/account/reset-password')
def reset_password(payload: ResetPasswordInput, request: Request):
    if not origin_allowed(request): raise HTTPException(403,'Cross-origin request blocked.')
    claims=read_email_token(payload.token,'reset',1800)
    with SessionLocal() as db:
        customer=db.get(Customer,claims['id'])
        nonce=str(claims.get('nonce',''))
        if not customer or not customer.active or customer.session_version!=claims['version'] or not customer.reset_nonce_hash or not hmac.compare_digest(customer.reset_nonce_hash,hashlib.sha256(nonce.encode()).hexdigest()) or (account_testing_preview() and customer.email != preview_test_email()):
            raise HTTPException(400,'This link has expired or has already been used.')
        customer.password_hash=make_password_hash(payload.new_password)
        customer.session_version+=1
        customer.reset_nonce_hash=None
        db.commit()
    response=JSONResponse({'ok':True})
    response.delete_cookie(CUSTOMER_COOKIE,path='/')
    return response

@app.get('/account/verify')
def verify_customer_email(request: Request, token: str = ''):
    # Keep signed-token validation and staging restrictions unchanged.
    def unavailable(status):
        return templates.TemplateResponse(request, 'verify_email.html', {
            'unavailable': status == 503
        }, status_code=status, headers={'Cache-Control': 'no-store, private'})

    try:
        claims = read_email_token(token, 'verify', 86400)
    except HTTPException as exc:
        return unavailable(exc.status_code)
    with SessionLocal() as db:
        customer = db.get(Customer, claims['id'])
        if not customer or not customer.active or customer.session_version != claims['version']:
            return unavailable(400)
        if account_testing_preview() and customer.email != preview_test_email():
            return unavailable(403)
        customer.email_verified = True
        db.commit()
    return RedirectResponse('/account?verified=1', status_code=303)

@app.post('/api/account/resend-verification')
def resend_verification(request: Request):
    if not origin_allowed(request):raise HTTPException(403,'Cross-origin request blocked.')
    user=require_customer(request)
    throttle(request,reset_attempts,5,3600)
    with SessionLocal() as db:
        user=db.get(Customer,user.id)
        if user.email_verified:return {'ok':True}
        prefix = 'verify:' + str(user.id) + ':' + str(user.session_version)
        # Suppress repeated requests briefly, but allow a fresh link after the cooldown.
        recent = db.scalar(select(EmailOutbox.id).where(
            EmailOutbox.kind == 'verify_email',
            EmailOutbox.recipient == user.email,
            EmailOutbox.created_at >= now() - timedelta(minutes=5),
            (EmailOutbox.event_key == prefix) | EmailOutbox.event_key.startswith(prefix + ':')
        ).limit(1))
        if recent is not None:
            return {'ok': True}
        token = issue_email_token(user, 'verify')
        if not token:
            raise HTTPException(503, 'Email verification is temporarily unavailable.')
        key = prefix + ':' + str(int(time.time() // 300))
        queue_token_message(db, 'verify_email', user, base_url(request) + '/account/verify?token=' + token, key)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            # A concurrent request may already have queued the same email.
            if not db.scalar(select(EmailOutbox.id).where(EmailOutbox.event_key == key)):
                raise
    return {'ok': True}

@app.post('/api/admin/orders/{order_id}/sync-stripe-refunds')
async def sync_historical_stripe_refunds(order_id: str, request: Request):
    """Read Stripe state for legacy payments, without creating a charge or refund."""
    require_admin(request)
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            raise HTTPException(404, 'Order not found.')
        if (order.payment_mode != 'stripe' or
                order.status not in ('paid', 'partially_refunded', 'refunded') or
                not order.stripe_session_id or not order.paid_total_cents):
            raise HTTPException(409, 'Only settled Stripe orders can be reconciled.')
        session_id = order.stripe_session_id
        expected_amount = order.paid_total_cents
        known_intent = order.stripe_payment_intent_id

    try:
        checkout, refunds = await read_stripe_checkout_refunds(session_id)
    except StripeError as exc:
        raise HTTPException(502, str(exc)) from exc

    # A payment from another order must never change this order, even if a
    # persisted Session ID was incorrect or the Stripe key belongs to another account.
    metadata = checkout.get('metadata') or {}
    owner_id = checkout.get('client_reference_id')
    if not isinstance(metadata, dict):
        raise HTTPException(409, 'Invalid Stripe checkout metadata.')
    if (checkout.get('id') != session_id or
            (owner_id != order_id and metadata.get('order_id') != order_id) or
            checkout.get('livemode') is not True or
            checkout.get('payment_status') != 'paid' or
            checkout.get('currency') not in ('usd', None) or
            type(checkout.get('amount_total')) is not int or
            checkout['amount_total'] != expected_amount):
        raise HTTPException(409, 'Stripe checkout details do not match this paid order.')
    payment_intent = checkout.get('payment_intent')
    if isinstance(payment_intent, dict):
        payment_intent = payment_intent.get('id')
    if not isinstance(payment_intent, str) or (known_intent and known_intent != payment_intent):
        raise HTTPException(409, 'PaymentIntent does not match this order.')

    validated = []
    successful_cents = 0
    for refund in refunds:
        pi = refund.get('payment_intent')
        if isinstance(pi, dict):
            pi = pi.get('id')
        amount = refund.get('amount')
        status = refund.get('status')
        refund_id = refund.get('id')
        created = refund.get('created')
        if (not isinstance(refund_id, str) or not re.fullmatch(r're_[A-Za-z0-9_]+', refund_id) or
                pi != payment_intent or type(amount) is not int or not 0 < amount <= expected_amount or
                status not in ('succeeded', 'pending', 'failed', 'canceled', 'requires_action') or
                type(created) is not int or created < 0):
            raise HTTPException(409, 'Stripe refund details failed validation; no changes were saved.')
        validated.append((refund_id, amount, status, created))
        if status == 'succeeded':
            successful_cents += amount
    if successful_cents > expected_amount:
        raise HTTPException(409, 'Stripe refund amounts exceed the order payment; no changes were saved.')
    if not validated:
        raise HTTPException(409, 'Stripe has no refunds recorded for this checkout.')

    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if (not order or order.stripe_session_id != session_id or
                order.paid_total_cents != expected_amount or
                order.status not in ('paid', 'partially_refunded', 'refunded') or
                (order.stripe_payment_intent_id and order.stripe_payment_intent_id != payment_intent)):
            raise HTTPException(409, 'Order changed while reconciling. Refresh and try again.')
        existing = db.scalars(select(StripeRefund).where(StripeRefund.order_id == order_id)).all()
        returned_ids = {record[0] for record in validated}
        if any(item.refund_id not in returned_ids for item in existing):
            raise HTTPException(409, 'A previously recorded refund was not returned by Stripe.')
        for refund_id, amount, status, created in validated:
            record = db.get(StripeRefund, refund_id)
            if record and record.order_id != order_id:
                raise HTTPException(409, 'A refund is already associated with another order.')
            if record is None:
                db.add(StripeRefund(refund_id=refund_id, order_id=order_id,
                                    amount_cents=amount, status=status,
                                    last_event_created=created))
            else:
                record.amount_cents = amount
                record.status = status
                record.last_event_created = max(created, record.last_event_created)
        order.stripe_payment_intent_id = payment_intent
        order.refunded_cents = successful_cents
        order.status = ('refunded' if successful_cents == expected_amount
                        else 'partially_refunded' if successful_cents else 'paid')
        # Refunds never restock items or update fulfillment automatically.
        db.commit()
        return {'verified_from_stripe': True, 'status': order.status,
                'refunded_cents': order.refunded_cents, 'refund_count': len(validated)}


@app.get('/api/admin/orders/{order_id}/email-preview',response_class=HTMLResponse)
def admin_order_email_preview(order_id: str, request: Request, kind: str = 'order_confirmation'):
    require_admin(request)
    if kind not in ('order_confirmation','shipping_update'):
        raise HTTPException(422,'Invalid email type.')
    with SessionLocal() as db:
        order=db.get(Order,order_id)
        if not order:raise HTTPException(404,'Order not found.')
        content=order_email(order,kind)
    response=HTMLResponse(content['html'])
    response.headers['Cache-Control']='no-store, private'
    response.headers['X-Frame-Options']='SAMEORIGIN'
    return response

@app.get('/api/admin/email-outbox')
def email_queue_status(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        result=db.scalars(select(EmailOutbox).order_by(EmailOutbox.id.desc()).limit(100)).all()
        # No email bodies, reset links, secrets, or signed tokens ever returned to dashboard.
        return [{'id':e.id,'kind':e.kind,'status':e.status,'created_at':e.created_at.isoformat() if e.created_at else None} for e in result]

# ---- V7.3: customer retention (no payment-provider dependency) ----
class NewsletterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    consent: bool = False

newsletter_attempts: dict[str, list[float]] = {}

def newsletter_url(email: str, action: str) -> str:
    signer=token_signer('newsletter-'+action)
    if not signer:
        raise HTTPException(503, 'Newsletter setup requires a configured session secret.')
    return signer.dumps({'email':email})

def newsletter_claims(token: str, action: str, age: int):
    signer=token_signer('newsletter-'+action)
    if not signer:
        raise HTTPException(503, 'Newsletter setup is not configured.')
    try:
        value=signer.loads(token, max_age=age)
        return normalize_email(value['email'])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        raise HTTPException(400, 'This newsletter link is invalid or expired.')

@app.post('/api/newsletter/subscribe')
def newsletter_subscribe(payload: NewsletterRequest, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    if not payload.consent:
        raise HTTPException(422, 'Check the box to consent to receiving TrueMerit updates.')
    throttle(request, newsletter_attempts, 8, 3600)
    email=normalize_email(payload.email)
    with SessionLocal() as db:
        sub=db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email==email))
        if not sub:
            sub=NewsletterSubscriber(email=email,status='pending')
            db.add(sub)
        elif sub.status=='unsubscribed':
            sub.status='pending';sub.consent_at=now();sub.confirmed_at=None
        # No unsolicited marketing: a confirmation email must be accepted first.
        if sub.status == 'pending':
            link=base_url(request)+'/newsletter/confirm?token='+newsletter_url(email,'confirm')
            built=newsletter_email('confirm_newsletter',link)
            queue_message(db,'newsletter:confirm:'+email+':'+uuid.uuid4().hex,
                'confirm_newsletter',email,built['subject'],built['html'],built['text'])
        db.commit()
    return {'ok':True,'message':'Check your inbox to confirm your subscription once email delivery is enabled. No marketing emails are sent before confirmation.'}

def newsletter_status_page(request, state, token='', action='', status=200):
    return templates.TemplateResponse(request, 'newsletter_status.html', {
        'state': state, 'token': token, 'action': action, 'unavailable': status == 503
    }, status_code=status, headers={'Cache-Control': 'no-store, private'})


def newsletter_confirmation_page(request, token, action):
    try:
        newsletter_claims(token, action, 7*86400 if action == 'confirm' else 365*86400*2)
    except HTTPException as exc:
        return newsletter_status_page(request, 'error', action=action, status=exc.status_code)
    return newsletter_status_page(request, action, token=token)


@app.get('/newsletter/confirm',response_class=HTMLResponse)
def confirm_newsletter_confirmation(request: Request, token: str=''):
    return newsletter_confirmation_page(request, token, 'confirm')

@app.post('/newsletter/confirm',response_class=HTMLResponse)
def confirm_newsletter(request: Request,token: str=Form(...)):
    try:
        email=newsletter_claims(token,'confirm',7*86400)
    except HTTPException as exc:
        return newsletter_status_page(request, 'error', action='confirm', status=exc.status_code)
    with SessionLocal() as db:
        sub=db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email==email))
        if not sub or sub.status=='unsubscribed':
            return newsletter_status_page(request, 'error', action='confirm', status=400)
        if sub.status!='confirmed':
            sub.status='confirmed';sub.confirmed_at=now()
            link=base_url(request)+'/newsletter/unsubscribe?token='+newsletter_url(email,'unsubscribe')
            built=newsletter_email('welcome_newsletter',link)
            queue_message(db,'newsletter:welcome:'+email+':'+sub.confirmed_at.isoformat(),
                'welcome_newsletter',email,built['subject'],built['html'],built['text'])
            db.commit()
    return newsletter_status_page(request, 'confirmed')

@app.get('/newsletter/unsubscribe',response_class=HTMLResponse)
def unsubscribe_newsletter_confirmation(request: Request, token: str=''):
    return newsletter_confirmation_page(request, token, 'unsubscribe')

@app.post('/newsletter/unsubscribe',response_class=HTMLResponse)
def unsubscribe_newsletter(request: Request, token: str=Form(...)):
    try:
        email=newsletter_claims(token,'unsubscribe',365*86400*2)
    except HTTPException as exc:
        return newsletter_status_page(request, 'error', action='unsubscribe', status=exc.status_code)
    with SessionLocal() as db:
        sub=db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email==email))
        if sub:
            sub.status='unsubscribed';sub.unsubscribed_at=now()
            # Drop queued marketing emails; preserve password reset/security emails.
            for mail in db.scalars(select(EmailOutbox).where(EmailOutbox.recipient==email,
                EmailOutbox.kind.in_(['welcome_newsletter','confirm_newsletter']),EmailOutbox.status=='pending')).all():
                mail.status='cancelled'
            db.commit()
    return newsletter_status_page(request, 'unsubscribed')

@app.get('/api/account/marketing')
def account_marketing_status(request: Request):
    customer=require_customer(request)
    with SessionLocal() as db:
        sub=db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email==customer.email))
        return {'status':sub.status if sub else 'not_subscribed'}

@app.post('/api/account/marketing/unsubscribe')
def account_marketing_unsubscribe(request: Request):
    if not origin_allowed(request):raise HTTPException(403,'Invalid request origin.')
    customer=require_customer(request)
    with SessionLocal() as db:
        sub=db.scalar(select(NewsletterSubscriber).where(NewsletterSubscriber.email==customer.email))
        if sub:
            sub.status='unsubscribed';sub.unsubscribed_at=now()
            for mail in db.scalars(select(EmailOutbox).where(EmailOutbox.recipient==customer.email,
                EmailOutbox.kind.in_(['welcome_newsletter','confirm_newsletter']),EmailOutbox.status=='pending')).all():
                mail.status='cancelled'
            db.commit()
    return {'status':'unsubscribed'}

@app.get('/api/account/favorites')
def customer_favorites(request: Request):
    customer=require_customer(request)
    with SessionLocal() as db:
        ids=db.scalars(select(Favorite.product_id).where(Favorite.customer_id==customer.id)).all()
        active={p['id']:p for p in public_catalog(db)}
        return {'items':[active[pid] for pid in ids if pid in active]}

@app.post('/api/account/favorites/{product_id}')
def add_favorite(product_id: int,request: Request):
    if not origin_allowed(request):raise HTTPException(403,'Invalid request origin.')
    customer=require_customer(request)
    with SessionLocal() as db:
        if product_id not in {p['id'] for p in public_catalog(db)}:
            raise HTTPException(404,'Product not available.')
        if not db.scalar(select(Favorite).where(Favorite.customer_id==customer.id,Favorite.product_id==product_id)):
            db.add(Favorite(customer_id=customer.id,product_id=product_id));db.commit()
    return {'saved':True}

@app.delete('/api/account/favorites/{product_id}')
def delete_favorite(product_id: int, request: Request):
    if not origin_allowed(request):raise HTTPException(403,'Invalid request origin.')
    customer=require_customer(request)
    with SessionLocal() as db:
        row=db.scalar(select(Favorite).where(Favorite.customer_id==customer.id,Favorite.product_id==product_id))
        if row:db.delete(row);db.commit()
    return {'saved':False}

class PromotionInput(BaseModel):
    code: str = Field(min_length=4,max_length=24)
    percent_off: int = Field(ge=1,le=50)
    active: bool = False

@app.get('/api/admin/promotions')
def admin_promotions(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return [{'id':p.id,'code':p.code,'percent_off':p.percent_off,'active':p.active}
                for p in db.scalars(select(Promotion).order_by(Promotion.id.desc())).all()]

@app.post('/api/admin/promotions')
def admin_add_promotion(payload: PromotionInput, request: Request):
    require_admin(request)
    code=payload.code.strip().upper()
    if not re.fullmatch(r'[A-Z0-9-]{4,24}',code):
        raise HTTPException(422,'Use 4–24 letters, numbers, or hyphens.')
    with SessionLocal() as db:
        if db.scalar(select(Promotion).where(Promotion.code==code)):
            raise HTTPException(409,'That promotion code already exists.')
        item=Promotion(code=code,percent_off=payload.percent_off,active=payload.active)
        db.add(item);db.commit();return {'id':item.id,'code':code}

@app.patch('/api/admin/promotions/{promo_id}')
def admin_edit_promotion(promo_id: int,payload: PromotionInput,request: Request):
    require_admin(request)
    code=payload.code.strip().upper()
    if not re.fullmatch(r'[A-Z0-9-]{4,24}',code):raise HTTPException(422,'Invalid promotion code.')
    with SessionLocal() as db:
        item=db.get(Promotion,promo_id)
        if not item:raise HTTPException(404,'Promotion not found.')
        collision=db.scalar(select(Promotion).where(Promotion.code==code,Promotion.id!=promo_id))
        if collision:raise HTTPException(409,'That code already exists.')
        item.code=code;item.percent_off=payload.percent_off;item.active=payload.active
        db.commit()
    return {'updated':True}

@app.get('/api/admin/newsletter')
def admin_newsletter(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        values={v:db.scalar(select(func.count()).select_from(NewsletterSubscriber).where(NewsletterSubscriber.status==v)) or 0
                for v in ('pending','confirmed','unsubscribed')}
    return {'counts':values,'email_delivery_configured':bool(os.getenv('SMTP_HOST') and os.getenv('SMTP_FROM'))}

def demo_discount(db: Session, subtotal: int, code: str) -> int:
    code=code.strip().upper()
    if not code:return 0
    if not re.fullmatch(r'[A-Z0-9-]{4,24}',code):raise HTTPException(422,'Enter a valid promotion code.')
    item=db.scalar(select(Promotion).where(Promotion.code==code,Promotion.active.is_(True)))
    if not item or (item.expires_at and item.expires_at.replace(tzinfo=timezone.utc)<now()):
        raise HTTPException(422,'This promotion code is unavailable.')
    return (subtotal*item.percent_off)//100

@app.get('/api/bag/context', include_in_schema=False)
def bag_context(request: Request):
    customer = signed_in_customer(request)
    with SessionLocal() as db:
        products = public_catalog(db)
    return JSONResponse({
        'products': products,
        'checkout_open': not public_storefront_preview() and (os.getenv('APP_ENV') != 'production' or production_sales_ready()),
        'guest_checkout_enabled': guest_checkout_enabled(),
        'signed_in': bool(customer),
    }, headers={'Cache-Control': 'no-store, private'})


@app.get('/api/products')
def get_products():
    with SessionLocal() as db:
        return public_catalog(db)


class CartLine(BaseModel):
    id: int
    qty: int = Field(ge=1, le=30)

    @field_validator('id')
    @classmethod
    def valid_product_id(cls, value: int) -> int:
        # Bundle IDs are negative; zero is never a valid catalog identifier.
        if value == 0:
            raise ValueError('Choose a valid product.')
        return value

class CheckoutRequest(BaseModel):
    items: list[CartLine] = Field(min_length=1, max_length=40)
    shipping_option: str = Field(default='standard')
    promo_code: str = Field(default='', max_length=24)


def release_reservation(db: Session, order: Order, next_status: str):
    # Webhooks may be retried or delivered out of order; release exactly once.
    if order.status in ('paid', 'partially_refunded', 'refunded'):
        return
    if order.inventory_reserved:
        for product_id, units in stock_requirements(order.items_snapshot).items():
            db.execute(update(Product).where(Product.id == product_id).values(stock=Product.stock + units))
        order.inventory_reserved = False
    order.status = next_status


class ShippingAddress(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    line1: str = Field(min_length=3, max_length=140)
    line2: str = Field(default='', max_length=140)
    city: str = Field(min_length=2, max_length=80)
    state: str = Field(min_length=2, max_length=40)
    postal_code: str = Field(min_length=5, max_length=10)
    country: str = Field(default='US')

class DemoOrderRequest(CheckoutRequest):
    shipping_option: str = Field(default='standard')
    shipping_address: ShippingAddress
    guest_email: str = Field(default='', max_length=255)

class QuoteRequest(CheckoutRequest):
    shipping_option: str = Field(default='standard')


def shipping_price(choice: str) -> int:
    if choice not in ('standard', 'express'):
        raise HTTPException(422, 'Choose standard or express shipping.')
    with SessionLocal() as db:
        settings = store_settings(db)
    cents = settings['standard_shipping_cents' if choice == 'standard' else 'express_shipping_cents']
    if not isinstance(cents,int) or not 0 <= cents <= 100000:
        raise HTTPException(500, 'Shipping is not configured.')
    return cents


def stock_requirements(lines):
    """Aggregate overlapping product/bundle quantities to avoid overselling."""
    required = {}
    for line in lines:
        components = line.get('components') if line['id'] < 0 else None
        if components:
            for part in components:
                required[part['id']] = required.get(part['id'], 0) + part['qty'] * line['qty']
        else:
            required[line['id']] = required.get(line['id'], 0) + line['qty']
    return required


def quote_lines(db: Session, items: list[CartLine]):
    if len({line.id for line in items}) != len(items):
        raise HTTPException(400, 'Duplicate cart lines.')
    result = []
    for line in items:
        if line.id < 0:
            b = db.get(Bundle, -line.id)
            if not b or not b.active or b.price_cents < 1:
                raise HTTPException(409, 'A bundle is no longer available.')
            data = bundle_data(db,b)
            if not data['components_valid'] or data['stock'] < line.qty:
                raise HTTPException(409, 'A bundle is unavailable or low in stock.')
            result.append({'id':line.id, 'name':b.name, 'qty':line.qty,
                'price_cents':b.price_cents,'image_url':data['image_url'],
                'components':[{'id':part['id'],'qty':part['qty']} for part in data['components']]})
        else:
            product = db.get(Product,line.id)
            if not product or not product.active or product.price_cents < 1 or product.stock < line.qty:
                raise HTTPException(409, 'An item is unavailable or low in stock. Please review your bag.')
            result.append({'id':product.id,'name':product.name,'qty':line.qty,
                'price_cents':product.price_cents,'image_url':product.image_url})
    for pid,units in stock_requirements(result).items():
        product = db.get(Product,pid)
        if not product or not product.active or product.stock < units:
            raise HTTPException(409,'Not enough stock for all items and bundles in this bag.')
    return result

@app.get('/checkout', response_class=HTMLResponse)
def checkout_page(request: Request):
    if os.getenv('APP_ENV') == 'production' and not production_sales_ready():
        raise HTTPException(503, 'Checkout is not yet open. Please check back soon.')
    customer = signed_in_customer(request)
    if not customer and not guest_checkout_enabled():
        return RedirectResponse('/account?next=checkout', status_code=303)
    with SessionLocal() as db:
        settings = store_settings(db)
    return templates.TemplateResponse(request, 'checkout.html', {
        'customer':customer, 'demo':payment_mode() == 'demo',
        'guest':customer is None,
        'shipping_rates':{'standard':settings['standard_shipping_cents'],
                          'express':settings['express_shipping_cents']},
    })

@app.post('/api/checkout/quote')
def checkout_quote(payload: QuoteRequest, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    if not guest_checkout_enabled():
        require_customer(request)
    with SessionLocal() as db:
        lines = quote_lines(db, payload.items)
        subtotal = sum(l['price_cents'] * l['qty'] for l in lines)
        discount = demo_discount(db,subtotal,payload.promo_code) if payment_mode()=='demo' else 0
    if payment_mode()!='demo' and payload.promo_code.strip():
        raise HTTPException(409,'Promotion codes are not yet enabled for Stripe checkout.')
    shipping = shipping_price(payload.shipping_option)
    return {'items':lines, 'subtotal_cents':subtotal, 'shipping_cents':shipping,
            'discount_cents':discount,'total_before_tax_cents':subtotal+shipping-discount, 'mode':payment_mode(),
            'tax_note':'Tax, if applicable, will be calculated in Stripe checkout.' if payment_mode() == 'stripe' else 'No taxes or charges collected in demo mode.'}

@app.post('/api/checkout/demo')
def demo_checkout(payload: DemoOrderRequest, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    customer = signed_in_customer(request)
    if not customer and not guest_checkout_enabled():
        require_customer(request)
    if payment_mode() != 'demo' or os.getenv('APP_ENV') == 'production':
        raise HTTPException(404, 'Demo checkout is not enabled.')
    guest_email = normalize_email(payload.guest_email) if not customer else customer.email
    address = payload.shipping_address.model_dump()
    if address['country'] != 'US' or not re.fullmatch(r'\d{5}(?:-\d{4})?', address['postal_code']):
        raise HTTPException(422, 'Demo shipping is limited to valid US ZIP codes.')
    with SessionLocal() as db:
        lines = quote_lines(db, payload.items)
        subtotal = sum(l['qty'] * l['price_cents'] for l in lines)
        discount = demo_discount(db,subtotal,payload.promo_code)
        shipping = shipping_price(payload.shipping_option)
        order = Order(id=str(uuid.uuid4()), email=guest_email, customer_id=customer.id if customer else None,
            status='demo', payment_mode='demo', subtotal_cents=subtotal, shipping_cents=shipping,
            discount_cents=discount,promo_code=payload.promo_code.strip().upper() if discount else '',
            paid_total_cents=0, inventory_reserved=False, items_snapshot=lines,
            shipping_details={'address':address, 'service':payload.shipping_option},
            fulfillment_status='unfulfilled')
        db.add(order)
        db.commit()
        token = guest_order_token(order) if not customer else None
        return {'order_id':order.id, 'status':'demo', 'charged':False, 'inventory_changed':False,
                'url':'/demo-order/'+order.id+('?access='+token if token else '')}

@app.get('/demo-order/{order_id}', response_class=HTMLResponse)
def demo_confirmation(order_id: str, request: Request, access: str = ''):
    customer = signed_in_customer(request)
    if not customer and not guest_checkout_enabled() and not access:
        require_customer(request)
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order or order.status != 'demo' or not (
            (customer and order.customer_id == customer.id) or
            guest_token_matches(access, order)
        ):
            raise HTTPException(404, 'Demo order not found.')
        info = serialize_order(order)
        guest = order.customer_id is None
    response = templates.TemplateResponse(request, 'demo_order.html', {
        'order':info, 'guest':guest,
        'detail_url':'/guest/orders/'+access if guest else '/account/orders/'+order.id,
    })
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Robots-Tag'] = 'noindex'
    return response


@app.post('/api/checkout')
async def checkout(payload: CheckoutRequest, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    if os.getenv('APP_ENV') == 'production' and not production_sales_ready():
        raise HTTPException(503, 'Checkout is not yet open. Please check back soon.')
    customer = signed_in_customer(request)
    if not customer and not guest_checkout_enabled():
        require_customer(request)
    if os.getenv('APP_ENV') == 'production' and customer and not customer.email_verified:
        raise HTTPException(403, 'Verify your email address before making a purchase.')
    if len(set(line.id for line in payload.items)) != len(payload.items):
        raise HTTPException(400, 'Duplicate product lines.')
    if payment_mode() != 'stripe':
        raise HTTPException(503, 'Real payment is not enabled. Use demo checkout.')
    if payload.promo_code.strip():
        raise HTTPException(409,'Promotions are only previewed in demo mode until Stripe is configured.')
    if not os.getenv('STRIPE_SECRET_KEY', '').startswith(('sk_test_', 'sk_live_', 'rk_test_', 'rk_live_')):
        raise HTTPException(503, 'Secure payment is temporarily unavailable.')
    shipping = shipping_price(payload.shipping_option)
    order_id = str(uuid.uuid4())
    with SessionLocal() as db:
        try:
            # Quote server-side prices, then atomically reserve every underlying product.
            # A kit plus an individual component counts against the same stock pool.
            lines = quote_lines(db, payload.items)
            for product_id, units in stock_requirements(lines).items():
                reserved = db.execute(update(Product).where(
                    Product.id == product_id, Product.active.is_(True), Product.stock >= units
                ).values(stock=Product.stock - units))
                if reserved.rowcount != 1:
                    raise HTTPException(409, 'Inventory changed. Refresh your shopping bag.')
            subtotal = sum(item['qty'] * item['price_cents'] for item in lines)
            order = Order(id=order_id, customer_id=customer.id if customer else None,
                          email=customer.email if customer else '', status='pending', subtotal_cents=subtotal,
                          shipping_cents=shipping, inventory_reserved=True, items_snapshot=lines,
                          shipping_details={'service': payload.shipping_option}, payment_mode='stripe', fulfillment_status='unfulfilled')
            db.add(order)
            db.commit()
        except Exception:
            db.rollback()
            raise

    try:
        session_data = await create_checkout(order, base_url(request))
    except StripeError as e:
        with SessionLocal() as db:
            order_db = db.get(Order, order_id)
            if order_db:
                release_reservation(db, order_db, 'checkout_error')
                db.commit()
        raise HTTPException(503, 'Unable to open secure payment. Review your bag and try again.') from e
    with SessionLocal() as db:
        o = db.get(Order, order_id)
        o.stripe_session_id = session_data['id']
        db.commit()
    return {'url':session_data['url'], 'session_id':session_data['id']}


# Stripe event timestamps have one-second precision. Within a shared second,
# keep a terminal refund status from being replaced by a stale pending snapshot.
REFUND_STATUS_PRECEDENCE = {'pending': 0, 'requires_action': 1,
    'succeeded': 2, 'canceled': 3, 'failed': 4}


@app.post('/api/stripe/webhook')
async def stripe_webhook(request: Request):
    payload = await request.body()
    try:
        event = verify_webhook(payload, request.headers.get('stripe-signature', ''))
    except StripeError as e:
        raise HTTPException(400, 'Invalid Stripe webhook.') from e
    event_id = event.get('id')
    event_type = event.get('type', '')
    session = event.get('data', {}).get('object', {})
    if not event_id or not isinstance(session, dict):
        raise HTTPException(400, 'Malformed event.')
    with SessionLocal() as db:
        if db.get(WebhookEvent, event_id):
            return {'received': True, 'duplicate': True}
        if event_type in ('refund.created', 'refund.updated', 'refund.failed'):
            # Each refund has its own ID; partial refunds may occur multiple times.
            # Do not restock automatically: returned goods require human inspection.
            pi = session.get('payment_intent')
            pi = pi.get('id') if isinstance(pi, dict) else pi
            refund_id = session.get('id')
            if isinstance(pi, str) and isinstance(refund_id, str):
                order = db.scalar(select(Order).where(Order.stripe_payment_intent_id == pi))
                if order and order.status in ('paid', 'partially_refunded', 'refunded'):
                    amount = session.get('amount')
                    if isinstance(amount, int) and 0 <= amount <= order.paid_total_cents:
                        refund = db.get(StripeRefund, refund_id)
                        created = int(event.get('created') or 0)
                        new_status = session.get('status') or 'pending'
                        if refund is None:
                            refund = StripeRefund(refund_id=refund_id, order_id=order.id,
                                amount_cents=amount, status=new_status,
                                last_event_created=created)
                            db.add(refund)
                        elif created > refund.last_event_created or (
                            created == refund.last_event_created and
                            REFUND_STATUS_PRECEDENCE.get(new_status, 0) >= REFUND_STATUS_PRECEDENCE.get(refund.status, 0)
                        ):
                            refund.status = new_status
                            refund.amount_cents = amount
                            refund.last_event_created = created
                        db.flush()
                        refunded = db.scalar(select(func.sum(StripeRefund.amount_cents)).where(
                            StripeRefund.order_id == order.id, StripeRefund.status == 'succeeded')) or 0
                        order.refunded_cents = min(order.paid_total_cents, refunded)
                        order.status = ('refunded' if order.refunded_cents == order.paid_total_cents
                            else 'partially_refunded' if order.refunded_cents else 'paid')
            db.add(WebhookEvent(event_id=event_id, event_type=event_type))
            db.commit()
            return {'received': True}
        # Stripe's client_reference_id is the internal order ID; verify session association.
        order_id = session.get('client_reference_id') or session.get('metadata', {}).get('order_id')
        o = db.get(Order, order_id) if order_id else None
        if o and o.stripe_session_id and o.stripe_session_id != session.get('id'):
            raise HTTPException(400, 'Checkout session mismatch.')
        if o and event_type in ('checkout.session.completed', 'checkout.session.async_payment_succeeded') and o.status == 'pending':
            if o.stripe_session_id != session.get('id') or (not isinstance(session.get('amount_total'), int) or session['amount_total'] < o.subtotal_cents + o.shipping_cents):
                raise HTTPException(400, 'Payment session details do not match the order.')
        if o:
            if event_type in ('checkout.session.completed', 'checkout.session.async_payment_succeeded'):
                if session.get('payment_status') == 'paid' or event_type == 'checkout.session.async_payment_succeeded':
                    if o.status == 'pending' and o.stripe_session_id == session.get('id') and isinstance(session.get('amount_total'), int) and session['amount_total'] >= o.subtotal_cents + o.shipping_cents:
                        o.status = 'paid'
                        o.paid_at = now()
                        customer = session.get('customer_details') or {}
                        o.email = (normalize_email(customer.get('email') or session.get('customer_email') or '')
                                   if o.customer_id is None else (customer.get('email') or o.email)[:255])
                        stripe_shipping = (session.get('collected_information') or {}).get('shipping_details') or session.get('shipping_details') or {}
                        # Preserve the chosen delivery service alongside Stripe's verified address.
                        o.shipping_details = {**(o.shipping_details or {}), **(stripe_shipping if isinstance(stripe_shipping, dict) else {})}
                        o.paid_total_cents = int(session.get('amount_total') or (o.subtotal_cents + o.shipping_cents))
                        details = session.get('total_details') or {}
                        reported_tax = details.get('amount_tax') if isinstance(details, dict) else None
                        o.tax_cents = (reported_tax if isinstance(reported_tax, int) and reported_tax >= 0
                            else max(0, o.paid_total_cents - (o.subtotal_cents + o.shipping_cents - (o.discount_cents or 0))))
                        pi = session.get('payment_intent')
                        pi = pi.get('id') if isinstance(pi, dict) else pi
                        if isinstance(pi, str):
                            o.stripe_payment_intent_id = pi
                        # Stock was already reserved at checkout creation, no second decrement.
                        o.inventory_reserved = False
                        queue_order_notice(db, o, 'order_confirmation')
            elif event_type in ('checkout.session.expired', 'checkout.session.async_payment_failed'):
                release_reservation(db, o, 'expired' if event_type.endswith('expired') else 'payment_failed')
        db.add(WebhookEvent(event_id=event_id, event_type=event_type))
        db.commit()
    return {'received': True}


@app.get('/success', response_class=HTMLResponse)
def success(request: Request, session_id: str = ''):
    # Do not claim an order is paid solely from the redirect; webhook determines status.
    status = 'unknown'
    if session_id:
        with SessionLocal() as db:
            o = db.scalar(select(Order).where(Order.stripe_session_id == session_id))
            if o:
                status = o.status
    response = templates.TemplateResponse(request, 'success.html', {
        'status':status, 'session_id':session_id,
    })
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Robots-Tag'] = 'noindex'
    return response


# Guest order history uses signed, expiring links; order IDs alone are never
# authorization. Delivery links are only sent to the email Stripe collected.
guest_order_link_attempts: dict[str, list[float]] = {}


class GuestOrderLinkRequest(BaseModel):
    order_id: str = Field(min_length=36, max_length=36)
    email: str = Field(min_length=3, max_length=255)


@app.get('/guest/order-lookup', response_class=HTMLResponse)
def guest_order_lookup(request: Request):
    response = templates.TemplateResponse(request, 'guest_lookup.html', {})
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['X-Robots-Tag'] = 'noindex'
    return response


@app.post('/api/guest/order-link')
def request_guest_order_link(payload: GuestOrderLinkRequest, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Invalid request origin.')
    throttle(request, guest_order_link_attempts, 6, 3600)
    email = normalize_email(payload.email)
    # Always give the same response regardless of whether an order exists.
    answer = {'message': 'If this paid guest order matches your email, a secure link will be sent.'}
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', payload.order_id):
        return answer
    with SessionLocal() as db:
        order = db.get(Order, payload.order_id)
        if (not order or order.customer_id is not None or
                order.status not in ('paid', 'partially_refunded', 'refunded') or
                not hmac.compare_digest((order.email or '').strip().lower(), email)):
            return answer
        token = guest_order_token(order)
        if not token:
            return answer
        link = base_url(request) + '/guest/orders/' + token
        body = ('<p>Use this private link to view the status of your TrueMerit order. '
                'It expires in 30 days.</p><p><a style="color:#ffad68" href="' +
                link + '">View my order</a></p>')
        queue_message(db, 'guest-link:' + order.id + ':' + secrets.token_hex(12),
            'guest_order_link', order.email, 'TrueMerit secure order link',
            email_layout('View your order', body), 'Your private order link (30 days): ' + link)
        db.commit()
    return answer


@app.get('/guest/orders/{token}', response_class=HTMLResponse)
def guest_order_detail(token: str, request: Request):
    signer = guest_order_signer()
    if not signer:
        raise HTTPException(503, 'Secure order lookup is unavailable.')
    try:
        claims = signer.loads(token, max_age=GUEST_ORDER_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        raise HTTPException(404, 'Order link is invalid or expired.')
    order_id = claims.get('id') if isinstance(claims, dict) else None
    if not isinstance(order_id, str) or not re.fullmatch(r'[0-9a-fA-F-]{36}', order_id):
        raise HTTPException(404, 'Order link is invalid or expired.')
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not guest_token_matches(token, order):
            raise HTTPException(404, 'Order link is invalid or expired.')
        details = serialize_order(order)
    response = templates.TemplateResponse(request, 'order_detail.html', {
        'order':details, 'view':order_detail_view(details), 'guest':True, 'customer':None
    })
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Robots-Tag'] = 'noindex'
    return response


@app.get('/admin', response_class=HTMLResponse)
def admin(request: Request):
    return templates.TemplateResponse(request,'admin.html',{'authenticated':is_admin(request), 'checkout_mode':payment_mode()})


login_attempts: dict[str,list[float]] = {}  # retained for compatibility with older development tests

def _failure_key(request: Request, scope: str) -> str:
    # Never persist raw IPs, usernames, or emails in the rate-limit table.
    secret = os.getenv('SESSION_SECRET', '')
    peer = request.client.host if request.client else 'unknown'
    return hmac.new(secret.encode(), (scope + ':' + peer).encode(), hashlib.sha256).hexdigest()


def _check_admin_failures(request: Request):
    key = _failure_key(request, 'admin-login')
    with SessionLocal() as db:
        item = db.get(LoginFailure, key)
        if item and item.expires_at > time.time() and item.attempts >= 8:
            raise HTTPException(429, 'Too many attempts. Try again in 15 minutes.')
    return key


def _record_admin_failure(key: str):
    # Single atomic UPSERT works with SQLite and PostgreSQL under concurrent requests.
    ts = time.time()
    expiry = ts + 900
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO login_failures (key, attempts, expires_at)
            VALUES (:key, 1, :expires)
            ON CONFLICT (key) DO UPDATE SET
              attempts = CASE WHEN login_failures.expires_at <= :ts THEN 1
                              ELSE login_failures.attempts + 1 END,
              expires_at = CASE WHEN login_failures.expires_at <= :ts THEN :expires
                                ELSE login_failures.expires_at END"""),
            {'key':key, 'expires':expiry, 'ts':ts})


def _clear_admin_failures(key: str):
    with SessionLocal() as db:
        row = db.get(LoginFailure, key)
        if row:
            db.delete(row)
            db.commit()

class LoginInput(BaseModel):
    password: str = Field(min_length=1, max_length=500)

@app.post('/api/admin/login')
def admin_login(payload: LoginInput, request: Request):
    if not origin_allowed(request):
        raise HTTPException(403, 'Cross-origin request blocked.')
    token = create_token()
    stored = os.getenv('ADMIN_PASSWORD_HASH', '')
    if not token or not stored:
        raise HTTPException(503, 'Admin sign-in is temporarily unavailable. Contact the store owner.')
    key = _check_admin_failures(request)
    if not verify_password(payload.password, stored):
        _record_admin_failure(key)
        raise HTTPException(401, 'Incorrect password.')
    _clear_admin_failures(key)
    response = JSONResponse({'ok':True})
    response.set_cookie(COOKIE_NAME, token, max_age=MAX_AGE, httponly=True,
        secure=os.getenv('APP_ENV') in ('production','staging'), samesite='strict', path='/')
    return response

@app.post('/api/admin/logout')
def admin_logout(request: Request):
    require_admin(request)
    response = JSONResponse({'ok':True})
    response.delete_cookie(COOKIE_NAME, path='/')
    return response


@app.get('/api/admin/products')
def admin_products(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return [serialize_product(p) for p in db.scalars(select(Product).order_by(Product.id.desc())).all()]


class ProductInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(default='Cleaning Essentials', max_length=80)
    description: str = Field(default='', max_length=2000)
    price_cents: int = Field(ge=0, le=100000000)
    stock: int = Field(ge=0, le=10000000)
    image_url: str = Field(default='', max_length=500)
    additional_images: list[str] = Field(default_factory=list, max_length=5)
    sku: str = Field(default='', max_length=64)
    badge: str = Field(default='', max_length=50)
    featured: bool = False
    wholesale_available: bool = False
    active: bool = False


def check_image(url: str) -> bool:
    if not url:
        return True
    # No untrusted schemes, path traversal, or http sources. Server-generated uploads live in /media.
    if url.startswith('https://'):
        return len(url) <= 500 and not any(c in url for c in ('\\', '<', '>'))
    return bool(re.fullmatch(r'/(?:media/[a-f0-9]{32}\.webp|static/images/[a-zA-Z0-9_-]+\.(?:svg|webp|png|jpg|jpeg))', url))

def validate_catalog(payload: ProductInput):
    images = [payload.image_url] + payload.additional_images
    if any(not check_image(image) for image in images):
        raise HTTPException(400, 'Use JPG/PNG/WebP uploads or valid HTTPS product images.')
    nonempty = [image for image in images if image]
    if len(nonempty) != len(set(nonempty)):
        raise HTTPException(400, 'Duplicate product photos are not allowed.')
    if payload.active and payload.price_cents < 1:
        raise HTTPException(400, 'Enter a price before publishing a product.')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', payload.sku.strip()) and payload.sku.strip():
        raise HTTPException(400, 'SKU may contain letters, numbers, hyphens, periods and underscores.')

def ensure_unique_sku(db, sku, exclude_id=None):
    if not sku:
        return
    other = db.scalar(select(Product).where(func.lower(Product.sku) == sku.lower()))
    if other and other.id != exclude_id:
        raise HTTPException(409, 'Another product already uses that SKU.')

def slugify(name: str) -> str:
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    return slug[:130] or 'product'

@app.post('/api/admin/products')
def add_product(payload: ProductInput, request: Request):
    require_admin(request)
    validate_catalog(payload)
    with SessionLocal() as db:
        data = payload.model_dump()
        data['sku'] = data['sku'].strip() or None
        ensure_unique_sku(db, data['sku'])
        p = Product(**data, slug=slugify(payload.name)+'-'+uuid.uuid4().hex[:6])
        db.add(p); db.commit(); db.refresh(p)
        return serialize_product(p)


class BundlePartInput(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=30)

class BundleInput(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default='', max_length=2000)
    price_cents: int = Field(ge=0, le=100000000)
    image_url: str = Field(default='', max_length=500)
    badge: str = Field(default='BUNDLE OFFER', max_length=50)
    featured: bool = False
    active: bool = False
    components: list[BundlePartInput] = Field(min_length=2, max_length=10)


def validate_bundle(db: Session, data: BundleInput):
    if not check_image(data.image_url):
        raise HTTPException(400, 'Use an uploaded image or a valid HTTPS image.')
    ids = [part.product_id for part in data.components]
    if len(ids) != len(set(ids)):
        raise HTTPException(400, 'Choose different products for each bundle component.')
    for pid in ids:
        if not db.get(Product, pid):
            raise HTTPException(400, 'One of the bundle components does not exist.')
    if data.active:
        if data.price_cents <= 0:
            raise HTTPException(400, 'Set a price before publishing the bundle.')
        for pid in ids:
            product = db.get(Product,pid)
            if not product.active or product.price_cents <= 0:
                raise HTTPException(400, 'Publish and price all component products before activating this bundle.')

def admin_bundle_data(db: Session, bundle: Bundle):
    """Expose saved draft components and custom image separately from public availability."""
    data = bundle_data(db, bundle)
    data['custom_image_url'] = bundle.image_url or ''
    data['components'] = []
    for part in bundle.components:
        product = db.get(Product, part.product_id)
        data['components'].append({
            'id': part.product_id, 'qty': part.quantity,
            'name': product.name if product else 'Unavailable product',
        })
    return data


@app.get('/api/admin/bundles')
def admin_bundles(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return [admin_bundle_data(db,b) for b in db.scalars(select(Bundle).order_by(Bundle.id.desc())).all()]

@app.post('/api/admin/bundles')
def add_bundle(data: BundleInput, request: Request):
    require_admin(request)
    with SessionLocal() as db:
        validate_bundle(db,data)
        b = Bundle(**data.model_dump(exclude={'components'}))
        b.components = [BundleComponent(product_id=i.product_id, quantity=i.quantity) for i in data.components]
        db.add(b); db.commit(); db.refresh(b)
        return admin_bundle_data(db,b)

@app.patch('/api/admin/bundles/{bundle_id}')
def edit_bundle(bundle_id: int, data: BundleInput, request: Request):
    require_admin(request)
    with SessionLocal() as db:
        b = db.get(Bundle,bundle_id)
        if not b: raise HTTPException(404, 'Bundle not found.')
        validate_bundle(db,data)
        for field,value in data.model_dump(exclude={'components'}).items():
            setattr(b,field,value)
        b.components = [BundleComponent(product_id=i.product_id,quantity=i.quantity) for i in data.components]
        db.commit(); db.refresh(b)
        return admin_bundle_data(db,b)

@app.post('/api/admin/bundles/{bundle_id}/archive')
def archive_bundle(bundle_id: int,request: Request):
    require_admin(request)
    with SessionLocal() as db:
        b = db.get(Bundle,bundle_id)
        if not b: raise HTTPException(404,'Bundle not found.')
        b.active=False; db.commit(); db.refresh(b)
        return admin_bundle_data(db,b)


@app.post('/api/admin/upload-image')
async def upload_product_image(request: Request, file: UploadFile = File(...)):
    require_admin(request)
    if file.content_type not in ('image/jpeg', 'image/png', 'image/webp'):
        raise HTTPException(400, 'Upload a JPG, PNG or WebP image.')
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(413, 'Images must be smaller than 5 MB.')
    try:
        im = Image.open(BytesIO(raw))
        im.verify()
        im = Image.open(BytesIO(raw))
        if im.width * im.height > 20_000_000:
            raise HTTPException(413, 'Image dimensions are too large.')
        im = ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((1500,1500))
        filename = uuid.uuid4().hex + '.webp'
        im.save(MEDIA_DIR / filename, 'WEBP', quality=86, method=6)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, 'Invalid image file.')
    return {'url': '/media/' + filename}


@app.patch('/api/admin/products/{product_id}')
def edit_product(product_id: int, payload: ProductInput, request: Request):
    require_admin(request)
    validate_catalog(payload)
    with SessionLocal() as db:
        p = db.get(Product, product_id)
        if not p: raise HTTPException(404, 'Product not found.')
        ensure_unique_sku(db, payload.sku.strip(), product_id)
        for field, value in payload.model_dump().items():
            if field == 'sku':
                value = value.strip() or None
            setattr(p, field, value)
        db.commit(); db.refresh(p)
        return serialize_product(p)

@app.delete('/api/admin/products/{product_id}')
def delete_unpublished_product(product_id: int, request: Request):
    require_admin(request)
    with SessionLocal() as db:
        product = db.get(Product, product_id)
        if not product:
            raise HTTPException(404, 'Product not found.')
        if product.active:
            raise HTTPException(409, 'Archive this product before deleting it.')
        if db.scalar(select(BundleComponent).where(BundleComponent.product_id == product_id)):
            raise HTTPException(409, 'This product belongs to a bundle. Remove it from bundles first.')
        # Never hard-delete a product referenced by an order; failed checkout stock
        # reservations and historical order snapshots may still depend on its ID.
        for (items,) in db.execute(select(Order.items_snapshot)):
            if any(item.get('id') == product_id for item in (items or [])):
                raise HTTPException(409, 'This product has order history and cannot be deleted. Keep it archived.')
        db.delete(product)
        db.commit()
    return {'deleted': True}


@app.post('/api/admin/products/{product_id}/archive')
def archive_product(product_id: int, request: Request):
    require_admin(request)
    with SessionLocal() as db:
        product = db.get(Product, product_id)
        if not product:
            raise HTTPException(404, 'Product not found.')
        product.active = False
        db.commit()
        db.refresh(product)
        return serialize_product(product)


class Adjustment(BaseModel):
    change: int = Field(ge=-100000, le=100000)

@app.post('/api/admin/products/{product_id}/stock')
def adjust_stock(product_id: int, payload: Adjustment, request: Request):
    require_admin(request)
    with SessionLocal() as db:
        result = db.execute(update(Product).where(
            Product.id == product_id, Product.stock + payload.change >= 0
        ).values(stock=Product.stock + payload.change))
        if result.rowcount != 1:
            db.rollback(); raise HTTPException(409, 'Product missing or stock cannot go below zero.')
        db.commit()
        return {'stock':db.get(Product, product_id).stock}


@app.get('/api/admin/orders')
def admin_orders(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        return [serialize_order(o) for o in db.scalars(select(Order).order_by(Order.created_at.desc()).limit(150)).all()]

class FulfillmentInput(BaseModel):
    status: str
    carrier: str = Field(default='', max_length=80)
    tracking_number: str = Field(default='', max_length=120)

@app.patch('/api/admin/orders/{order_id}/fulfillment')
def update_fulfillment(order_id: str, payload: FulfillmentInput, request: Request):
    require_admin(request)
    statuses = ('unfulfilled', 'processing', 'shipped', 'delivered')
    if payload.status not in statuses:
        raise HTTPException(422, 'Choose a valid fulfillment status.')
    if not re.fullmatch(r'[A-Za-z0-9 _.-]{0,80}', payload.carrier) or not re.fullmatch(r'[A-Za-z0-9 _/#.-]{0,120}', payload.tracking_number):
        raise HTTPException(422, 'Enter a valid carrier or tracking number.')
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if not order:
            raise HTTPException(404, 'Order not found.')
        if order.status not in ('paid','demo'):
            raise HTTPException(409, 'Only paid or simulated demo orders can be fulfilled.')
        if order.fulfillment_status == 'delivered' and payload.status != 'delivered':
            raise HTTPException(409, 'Delivered orders cannot be rolled back here.')
        order.fulfillment_status = payload.status
        order.carrier = payload.carrier.strip()
        order.tracking_number = payload.tracking_number.strip()
        if payload.status in ('shipped','delivered') and not order.shipped_at:
            order.shipped_at = now()
        if payload.status == 'shipped' and order.status == 'paid' and order.tracking_number:
            queue_order_notice(db, order, 'shipping_update')
        db.commit()
        db.refresh(order)
        return serialize_order(order)

@app.get('/api/admin/summary')
def admin_summary(request: Request):
    require_admin(request)
    with SessionLocal() as db:
        products = db.scalar(select(func.count()).select_from(Product)) or 0
        orders = db.scalar(select(func.count()).select_from(Order)) or 0
        revenue = db.scalar(select(func.sum(Order.paid_total_cents - Order.refunded_cents)).where(
            Order.status.in_(('paid','partially_refunded','refunded')))) or 0
        stock = db.scalar(select(func.sum(Product.stock)).where(Product.active.is_(True))) or 0
        demo_orders = db.scalar(select(func.count()).select_from(Order).where(Order.status == 'demo')) or 0
        return {'products':products,'orders':orders,'demo_orders':demo_orders,'revenue_cents':revenue,'stock':stock}

@app.get('/healthz')
def health():
    with engine.connect() as conn:
        conn.execute(text('SELECT 1'))
    return {'ok':True}
