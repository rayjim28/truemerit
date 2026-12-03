"""Browser error presentation, separate from machine-facing API contracts."""
import logging
from uuid import uuid4

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

logger = logging.getLogger('truemerit.errors')

# These endpoints must retain their normal machine-readable responses even
# when a browser navigates directly to them.
_MACHINE_PREFIXES = ('/api', '/static', '/media', '/docs', '/redoc', '/openapi.json')
_MACHINE_PATHS = {'/robots.txt', '/sitemap.xml', '/healthz'}
_MESSAGES = {
    400: ('Request could not be completed', 'Check the information you entered and try again.'),
    401: ('Sign-in required', 'Sign in again to continue securely.'),
    403: ('Access unavailable', 'You do not have access to this page or action.'),
    404: ('Page not found', 'This page may have moved or may no longer be available.'),
    405: ('Request not supported', 'Open the page using the navigation links below.'),
    409: ('Something has changed', 'Review the latest information before trying again.'),
    410: ('Link no longer available', 'Return to the store or request a new link.'),
    422: ('Check your information', 'The information provided could not be accepted.'),
    429: ('Too many requests', 'Please try again later.'),
    500: ('Something went wrong', 'The store could not complete your request.'),
    502: ('Service temporarily unavailable', 'A connected service is temporarily unavailable.'),
    503: ('Service temporarily unavailable', 'Please check back later.'),
    504: ('Service temporarily unavailable', 'The request took longer than expected.'),
}


def browser_page(request: Request) -> bool:
    path = request.url.path
    if path in _MACHINE_PATHS or any(path == p or path.startswith(p + '/') for p in _MACHINE_PREFIXES):
        return False
    if request.method not in ('GET', 'HEAD') and path not in ('/newsletter/confirm', '/newsletter/unsubscribe'):
        return False
    # Do not turn fetch(), scripts or JSON consumers into HTML clients.
    for media in request.headers.get('accept', '').lower().split(','):
        parts = [p.strip() for p in media.split(';')]
        if parts[0] not in ('text/html', 'application/xhtml+xml'):
            continue
        try:
            quality = next((float(p[2:]) for p in parts[1:] if p.startswith('q=')), 1.0)
        except ValueError:
            continue
        if quality > 0:
            return True
    return False


def error_response(request, templates, status, headers=None, reference=None):
    """Never render raw exceptions, submitted data, tokens, or request URLs."""
    path = request.url.path
    admin = path == '/admin' or path.startswith('/admin/')
    title, message = _MESSAGES.get(status, ('Request could not be completed', 'Please return to the store and try again.'))
    if status == 404 and path.startswith('/products/'):
        title, message = 'Product unavailable', 'This product or bundle is no longer available. Browse the current catalog for other options.'
    if status == 404 and path.startswith(('/account/orders/', '/guest/orders/', '/demo-order/')):
        title, message = 'Order unavailable', 'This order or link could not be found. Check your order details or contact customer support.'
    if status in (400, 410, 422) and path.startswith(('/account/reset', '/account/verify', '/guest/orders/', '/newsletter/')):
        title, message = 'Link could not be used', 'The link may be invalid or expired. Request a new link or contact customer support.'
    if status == 503 and path == '/checkout':
        message = 'Online checkout is temporarily unavailable. You can return to the shop and try again later.'
    # Preserve protocol headers (Allow, Retry-After, WWW-Authenticate), but
    # not the original body length or media type.
    safe_headers = {k:v for k,v in (headers or {}).items() if k.lower() not in ('content-length', 'content-type', 'cache-control', 'x-robots-tag', 'referrer-policy')}
    safe_headers.update({'Cache-Control':'no-store, private', 'X-Robots-Tag':'noindex, nofollow', 'Referrer-Policy':'no-referrer'})
    return templates.TemplateResponse(request, 'error.html', {
        'status':status, 'title':title, 'message':message, 'admin_error':admin,
        'reference':reference, 'account_error':path == '/account' or path.startswith('/account/'),
        'guest_error':path.startswith('/guest/'),
    }, status_code=status, headers=safe_headers)


def unexpected_response(request, templates, exc):
    reference = uuid4().hex[:12]
    # A traceback or exception message may contain SQL, personal data or signed
    # links. Log a correlation identifier and exception type, not those values.
    logger.error('Unexpected request failure reference=%s type=%s', reference, type(exc).__name__)
    if browser_page(request):
        try:
            return error_response(request, templates, 500, reference=reference)
        except Exception:
            # Keep the recovery page usable if template rendering itself fails.
            return HTMLResponse('<!doctype html><html lang="en"><title>Service unavailable | TrueMerit</title><main><h1>Something went wrong</h1><p>Please try again later.</p><p><a href="/">Return to the store</a></p></main></html>', status_code=500, headers={'Cache-Control':'no-store', 'X-Robots-Tag':'noindex, nofollow', 'Referrer-Policy':'no-referrer'})
    return JSONResponse({'detail':'Something went wrong. Please try again later.', 'reference':reference}, status_code=500, headers={'Cache-Control':'no-store', 'X-Robots-Tag':'noindex, nofollow', 'Referrer-Policy':'no-referrer'})
