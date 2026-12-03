"""Publication rules shared by information routes and the sitemap."""
from backend.information import PAGES, information_paths


def test_information_registry_keeps_unpublished_legal_pages_out_of_sitemap():
    settings = {'shipping_policy': 'Owner shipping policy', 'privacy_policy': '  '}
    assert information_paths(settings) == [
        '/information/shipping', '/information/returns', '/information/contact']
    assert PAGES['shipping'].body(settings) == 'Owner shipping policy'
    assert not PAGES['privacy'].published(settings)
    assert not PAGES['terms'].published(settings)
    settings.update(privacy_policy='Owner privacy policy', terms_of_service='Owner terms')
    assert information_paths(settings) == ['/information/' + topic for topic in PAGES]
    assert all(page.description for page in PAGES.values())
