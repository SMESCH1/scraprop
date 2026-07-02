"""Tests for _looks_blocked as a pure function (no browser needed)."""
import sys
import types

# Stub playwright/patchright so importing fetch doesn't fail in test env
for _mod in ("patchright", "patchright.sync_api",
             "playwright", "playwright.sync_api"):
    if _mod not in sys.modules:
        sys.modules[_mod] = types.ModuleType(_mod)
# Provide sync_playwright symbol that fetch.py imports
_pw_stub = sys.modules["playwright.sync_api"]
if not hasattr(_pw_stub, "sync_playwright"):
    _pw_stub.sync_playwright = None  # type: ignore[attr-defined]

from scraprop.fetch import _looks_blocked


# --- ML default markers (content_markers=None) ---

def test_ml_content_not_blocked():
    """Page with ML marker is not blocked when using default (None) markers."""
    assert _looks_blocked('<div class="ui-search-layout">results here</div>') is False


def test_ml_poly_card_not_blocked():
    assert _looks_blocked('<div class="poly-card">something</div>') is False


def test_empty_string_is_blocked():
    assert _looks_blocked("") is True


def test_none_equivalent_empty_is_blocked():
    assert _looks_blocked("   ") is True  # no content markers → blocked


# --- Argenprop markers ---

def test_argenprop_content_not_blocked():
    """Argenprop page with its own markers is not blocked."""
    html = '<div class="listing__item"><span class="card__price">USD 200.000</span></div>'
    assert _looks_blocked(html, ("listing__item", "card__price", "argenprop")) is False


def test_argenprop_markers_but_ml_html_is_blocked():
    """ML-only content is blocked when checked with Argenprop markers."""
    html = '<div class="ui-search-layout">ml content</div>'
    assert _looks_blocked(html, ("listing__item",)) is True


# --- Zonaprop markers ---

def test_zonaprop_content_not_blocked():
    html = '<div data-qa="posting PROPERTY"><div class="postingCard">...</div></div>'
    assert _looks_blocked(html, ("posting PROPERTY", "postingCard", "zonaprop")) is False


# --- Challenge / login-wall detection (orthogonal to content_markers) ---

def test_challenge_marker_blocks_even_with_valid_content():
    """challenge-platform present → blocked even if content markers match."""
    html = '<div class="listing__item">ok content</div> challenge-platform blocked'
    assert _looks_blocked(html, ("listing__item",)) is True


def test_incapsula_challenge_is_blocked():
    html = '<html><body>/_Incapsula_ stuff here</body></html>'
    assert _looks_blocked(html, ("listing__item",)) is True


def test_login_wall_blocks_even_with_valid_content():
    """Login wall phrase → blocked even if content markers match."""
    html = 'para continuar, ingresá a tu cuenta <div class="listing__item">x</div>'
    assert _looks_blocked(html, ("listing__item",)) is True


def test_login_wall_variant_without_accent():
    html = 'para continuar, ingresa a tu cuenta please'
    assert _looks_blocked(html) is True


def test_robot_or_human_challenge():
    html = '<title>Robot or human?</title>'
    assert _looks_blocked(html) is True
