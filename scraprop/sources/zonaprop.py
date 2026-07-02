"""Adapter de Zonaprop (venta). Anti-bot agresivo: ver riesgo en el plan."""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .. import config
from ..models import Listing
from .base import SourceAdapter

_ID_RE = re.compile(r"-(\d+)\.html")
_M2_RE = re.compile(r"(\d+)\s*m[²2]")
_AMB_RE = re.compile(r"(\d+)\s*amb")
_DORM_RE = re.compile(r"(\d+)\s*dorm")
_NUM_RE = re.compile(r"[\d.]+")


def _to_int(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = _NUM_RE.search(text.replace(".", ""))
    return int(m.group()) if m else None


class Zonaprop(SourceAdapter):
    name = "zonaprop"
    hostnames = ("zonaprop.com.ar",)
    base = "https://www.zonaprop.com.ar"
    search_wait_selector = '[data-qa="posting PROPERTY"]'
    detail_wait_selector = 'h1, .title-type-sup-property'
    content_markers = ("posting PROPERTY", "postingCard", "zonaprop")

    def id_from_url(self, url: str) -> Optional[str]:
        m = _ID_RE.search(url or "")
        return f"ZP-{m.group(1)}" if m else None

    def search_urls(self) -> list[str]:
        return [u for u in (config.load_search_urls() or []) if "zonaprop.com.ar" in u]

    def _card_to_listing(self, card) -> Optional[Listing]:
        # Prefer data-id attribute as primary id source
        data_id = card.get("data-id")

        # Find the detail link — href containing .html
        link = card.select_one('a[href*=".html"]')
        href = link.get("href") if link else None
        if not href:
            return None

        # Strip query string and build absolute URL
        href = href.split("?")[0]
        url = (self.base + href) if href.startswith("/") else href

        # Determine listing id
        if data_id:
            lid = f"ZP-{data_id}"
        else:
            lid = self.id_from_url(url)
        if not lid:
            return None

        listing = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])

        # price: "USD 215.000" / "$ 215.000"
        price_el = card.select_one('[data-qa="POSTING_CARD_PRICE"]')
        if price_el:
            txt = price_el.get_text(" ", strip=True)
            listing.currency = "USD" if any(k in txt for k in ("U$S", "USD", "US$")) else "ARS"
            listing.price = float(_to_int(txt) or 0) or None

        # features: "86 m² tot. | 4 amb. | 3 dorm. | 1 baño"
        feats_el = card.select_one('[data-qa="POSTING_CARD_FEATURES"]')
        if feats_el:
            t = feats_el.get_text(" ", strip=True)
            m2 = _M2_RE.search(t)
            if m2:
                listing.surface_m2 = int(m2.group(1))
            # AMBIENTES preferred; fall back to dormitorios only if no ambientes
            amb = _AMB_RE.search(t)
            if amb:
                listing.rooms = int(amb.group(1))
            elif not listing.rooms:
                dorm = _DORM_RE.search(t)
                if dorm:
                    listing.rooms = int(dorm.group(1))

        # location: "Belgrano, Capital Federal"
        loc_el = card.select_one('[data-qa="POSTING_CARD_LOCATION"]')
        if loc_el:
            listing.neighbourhood_raw = loc_el.get_text(" ", strip=True) or None

        # image
        img = card.select_one("img")
        if img:
            listing.image = img.get("data-src") or img.get("src") or None

        return listing

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        soup = BeautifulSoup(html, "lxml")
        out: dict[str, Listing] = {}
        skipped = 0

        for card in soup.select('[data-qa="posting PROPERTY"]'):
            listing = self._card_to_listing(card)
            if not listing or listing.listing_id in out:
                continue
            if config.ML_EXCLUDE_EMPRENDIMIENTOS:
                blob = f"{listing.neighbourhood_raw or ''} {card.get_text(' ', strip=True)} {listing.url}"
                if config.is_emprendimiento(blob):
                    skipped += 1
                    continue
            out[listing.listing_id] = listing

        if skipped:
            print(f"  ⊘ {skipped} emprendimientos excluidos (zonaprop)")

        # fallback: gather links with -<digits>.html pattern if primary selector failed
        if not out:
            for a in soup.select('a[href*=".html"]'):
                href = a.get("href", "").split("?")[0]
                if not href:
                    continue
                url = (self.base + href) if href.startswith("/") else href
                lid = self.id_from_url(url)
                if lid and lid not in out:
                    out[lid] = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])

        return list(out.values())

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        soup = BeautifulSoup(html, "lxml")

        # title from h1
        h1 = soup.select_one("h1")
        if h1:
            listing.title = h1.get_text(strip=True) or listing.title

        # subtitle with surface + ambientes: "Departamento · 86m² · 4 ambientes"
        title_sup = soup.select_one(".title-type-sup-property")
        title_sup_txt = title_sup.get_text(" ", strip=True) if title_sup else ""

        # price from .price-value (only if not already set)
        if not listing.price:
            price_el = soup.select_one(".price-value")
            if price_el:
                txt = price_el.get_text(" ", strip=True)
                listing.currency = "USD" if any(k in txt for k in ("U$S", "USD", "US$")) else (listing.currency or "ARS")
                listing.price = float(_to_int(txt) or 0) or None

        # Open Graph tags
        def _og(prop: str) -> Optional[str]:
            tag = soup.find("meta", property=prop)
            return tag.get("content") if tag and tag.get("content") else None

        og_title = _og("og:title")
        og_desc = _og("og:description")
        og_image = _og("og:image")

        if og_image:
            listing.image = og_image

        # description body
        desc_el = soup.select_one("#reactDescription")
        description_txt = desc_el.get_text(" ", strip=True) if desc_el else ""

        # Build joined blob for surface + rooms extraction
        blob = " ".join(x for x in [
            og_title, listing.neighbourhood_raw, listing.address,
            title_sup_txt, description_txt, og_desc
        ] if x)

        # Extract surface from blob if not already set
        if not listing.surface_m2:
            m2 = _M2_RE.search(blob)
            if m2:
                listing.surface_m2 = int(m2.group(1))

        # Extract rooms (ambientes preferred) from blob
        amb = _AMB_RE.search(blob)
        if amb:
            listing.rooms = int(amb.group(1))
        elif not listing.rooms:
            dorm = _DORM_RE.search(blob)
            if dorm:
                listing.rooms = int(dorm.group(1))

        listing.status = listing.status or "activa"

        listing.description = " | ".join(x for x in [
            og_title,
            listing.neighbourhood_raw,
            listing.address,
            title_sup_txt,
            description_txt,
            og_desc,
        ] if x) or None

        return listing
