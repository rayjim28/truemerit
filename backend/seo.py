"""Canonical origin and indexing policy shared by public storefront routes."""
import os
from urllib.parse import urlsplit


def canonical_origin():
    value = os.getenv('PUBLIC_BASE_URL', '').strip().rstrip('/')
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == 'https' and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.path and not parsed.query
                and not parsed.fragment and not any(c.isspace() for c in value)):
            return value
    except ValueError:
        pass
    return ''


def private_path(path):
    prefixes = ('/admin', '/api', '/account', '/checkout', '/success',
                '/newsletter', '/guest', '/demo-order', '/docs', '/redoc', '/openapi.json')
    return any(path == prefix or path.startswith(prefix + '/') for prefix in prefixes)


def information_description(topic):
    """Compatibility helper; metadata is owned by the information registry."""
    from backend.information import PAGES
    return PAGES[topic].description
