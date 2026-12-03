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
    return {
        'shipping': 'Review TrueMerit Cleaning Supplies delivery options, shipping charges and shipping policy.',
        'returns': 'Read TrueMerit Cleaning Supplies return and refund policy and find order support.',
        'contact': 'Contact TrueMerit Cleaning Supplies for customer support, order questions or bulk pricing.',
        'privacy': 'Read the published TrueMerit Cleaning Supplies privacy policy.',
        'terms': 'Read the published TrueMerit Cleaning Supplies terms of service.',
    }[topic]
