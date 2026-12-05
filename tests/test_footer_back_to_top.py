"""Footer fragment navigation must scroll past the sticky header to the document start."""
from pathlib import Path
import re

import pytest

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / 'frontend/templates/index.html').read_text()
STICKY = (ROOT / 'frontend/static/truemerit-sticky-nav.css').read_text()


@pytest.mark.parametrize('width', [320, 390, 768, 1440])
def test_footer_back_to_top_scrolls_to_document_start(width):
    # Use the actual template's anchor targets and sticky positioning, but
    # isolate the navigation from unrelated catalog, network and image loads.
    body = re.search(r'<body\b[^>]*>', HOME).group()
    header = re.search(r'<header class="site-header"[^>]*>', HOME).group()
    footer = HOME.split('<footer class="footer"', 1)[1].split('</footer>', 1)[0]
    link = re.search(r'<a\b[^>]*>Back to top</a>', footer).group()
    markup = (
        '<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">'
        '<style>body{margin:0}.site-header{height:78px}'
        '@media(max-width:750px){.site-header{height:64px}}'
        + STICKY + '</style></head>' + body
        + '<div class="announcement">Announcement</div>' + header + 'Navigation</header>'
        '<main style="height:3000px">Catalog</main><footer>' + link + '</footer></body></html>'
    )
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={'width': width, 'height': 800},
                                is_mobile=width < 768, has_touch=width < 768)
        page.set_content(markup)
        assert page.locator('#top').count() == 1
        assert page.locator('#top').evaluate('el => el.tagName') == 'BODY'
        for _ in range(2):
            page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
            assert page.evaluate('window.scrollY') > 1000
            page.get_by_role('link', name='Back to top').click()
            page.wait_for_function('window.scrollY === 0')
        browser.close()
