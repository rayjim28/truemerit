"""Release 2: TrueMerit shopping-bag brand and interaction regression."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HOME = (ROOT / "frontend/templates/index.html").read_text()
CART = (ROOT / "frontend/static/truemerit-cart.css").read_text()
BAG_JS = (ROOT / "frontend/static/js/shared-bag.js").read_text()
BAG = (ROOT / "frontend/templates/_shopping_bag.html").read_text()


def test_cart_theme_loads_after_legacy_css_and_uses_truemerit_palette():
    assert 'href="/static/truemerit-cart.css?v=bag-polish-1"' in HOME
    theme = re.search(r'truemerit-theme\.css\?v=[^" ]+', HOME)
    assert theme, 'Homepage must load the TrueMerit stylesheet'
    assert HOME.index('style.css?v=7-4') < theme.start()
    assert theme.start() < HOME.index('truemerit-cart.css?v=bag-polish-1')
    assert '{% include "_shopping_bag.html" %}' in HOME
    assert 'TRUEMERIT / YOUR BAG' in BAG
    assert re.search(r'src="/static/js/shared-bag\.js\?v=[^"]+"', HOME)
    assert re.search(r'src="/static/js/store\.js\?v=[^"]+"', HOME)
    for selector in (
        ".cart-drawer",
        ".cart-drawer .drawer-head",
        ".cart-drawer .drawer-items",
        ".cart-drawer .cart-empty",
        ".cart-drawer .cart-empty .cart-empty-icon",
        ".cart-drawer .cart-empty-shop-link",
        ".cart-drawer .cart-line",
        ".cart-drawer .cart-line-body",
        ".cart-drawer .quantity-controls",
        ".cart-drawer .remove-line",
        ".cart-drawer .drawer-bottom",
        ".cart-drawer .drawer-subtotal",
        ".cart-drawer .checkout-button",
        ".cart-drawer .checkout-button:disabled",
        ".cart-drawer .payments-caption",
    ):
        assert selector in CART, f"Missing new TrueMerit styling for {selector}"
    assert "background:#f2f8fe;" in CART
    assert "background:#fff;" in CART
    assert "background:var(--tm-orange);" in CART
    assert "background:linear-gradient(125deg,#082956,#10457a);" in CART
    assert "#fbfaf7" not in CART
    assert "#bd955c" not in CART
    assert "#ebc275" not in CART
    assert "@media(max-width:550px)" in CART
    assert "@media(max-height:640px)" in CART


def test_cart_empty_state_links_back_to_shop_without_changing_checkout():
    assert '<div class="cart-empty"' in BAG_JS
    assert 'class="cart-empty-shop-link"' in BAG_JS
    assert 'Explore cleaning supplies' in BAG_JS
    assert "btn.classList.contains('cart-empty-shop-link')" in BAG_JS
    assert "closeCart();" in BAG_JS
    assert "const shop=byId('shop');if(shop)shop.scrollIntoView(" in BAG_JS
    assert "prefers-reduced-motion: reduce" in BAG_JS
    assert "else location.assign('/#shop');" in BAG_JS
    assert 'data-qty="${p.id}"' in BAG_JS
    assert 'data-remove="${p.id}"' in BAG_JS
    assert "changeQty(btn.dataset.qty,Number(btn.dataset.step))" in BAG_JS
    assert "window.location.assign('/checkout')" in BAG_JS
    assert "window.ODJ_GUEST_CHECKOUT_ENABLED" in BAG_JS


def test_cart_styles_are_scoped_and_css_is_balanced():
    assert CART.count('{') == CART.count('}')
    assert ".admin-body" not in CART
    assert ".checkout-body" not in CART
    # A single global rule controls only the cart backdrop.
    for selector in re.findall(r"([^{}]+)\{[^{}]*\}", CART):
        selector = re.sub(r"/\*.*?\*/", "", selector, flags=re.S).strip()
        if not selector or selector.startswith("@"):
            continue
        assert (selector.startswith(".cart-drawer")
                or selector.startswith(".drawer-backdrop")), selector


def test_checkout_arrow_circle_is_green_without_affecting_checkout_flow():
    base = CART.split('.cart-drawer .checkout-button .checkout-arrow{', 1)[1].split('}', 1)[0]
    hover = CART.split('.cart-drawer .checkout-button:hover:not(:disabled) .checkout-arrow{', 1)[1].split('}', 1)[0]
    assert 'background:#178447;' in base
    assert 'background:#116b38;' in hover
    assert 'color:#fff;' in base
    assert 'Review checkout <span class="checkout-arrow"' in BAG_JS
