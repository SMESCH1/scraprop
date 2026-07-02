"""Adapter de Argenprop (venta). Parsing defensivo/fail-open como MercadoLibre."""
from __future__ import annotations

import re
from typing import Optional

from bs4 import BeautifulSoup

from .. import config
from ..models import Listing
from .base import SourceAdapter

_ID_RE = re.compile(r"--(\d+)\b")
_M2_RE = re.compile(r"(\d+)\s*m[²2]")
_AMB_RE = re.compile(r"(\d+)\s*(?:amb|dorm)")
_AMB_DETAIL_RE = re.compile(r"ambientes?\s*:?\s*(\d+)|(\d+)\s*ambiente", re.IGNORECASE)
_NUM_RE = re.compile(r"[\d.]+")


def _to_int(text: Optional[str]) -> Optional[int]:
    if not text:
        return None
    m = _NUM_RE.search(text.replace(".", ""))
    return int(m.group()) if m else None


class Argenprop(SourceAdapter):
    name = "argenprop"
    hostnames = ("argenprop.com",)
    base = "https://www.argenprop.com"
    search_wait_selector = ".listing__item"
    detail_wait_selector = ".titlebar__title, h1"
    content_markers = ("listing__item", "card__price", "argenprop")

    def id_from_url(self, url: str) -> Optional[str]:
        m = _ID_RE.search(url or "")
        return f"AP-{m.group(1)}" if m else None

    def search_urls(self) -> list[str]:
        return [u for u in (config.load_search_urls() or []) if "argenprop.com" in u]

    def _card_to_listing(self, card) -> Optional[Listing]:
        link = card.select_one('a[href*="--"]')
        if not link or not link.get("href"):
            return None
        url = link["href"]
        if url.startswith("/"):
            url = self.base + url
        lid = self.id_from_url(url)
        if not lid:
            return None

        listing = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])

        # title: prefer .card__title--primary, fall back to .card__title
        title_el = card.select_one(".card__title--primary") or card.select_one(".card__title")
        if title_el:
            listing.title = title_el.get_text(strip=True) or None

        # price: e.g. "USD440.000+ $650.000 expensas" — take FIRST number
        price_el = card.select_one(".card__price")
        if price_el:
            txt = price_el.get_text(" ", strip=True)
            listing.currency = "USD" if any(k in txt for k in ("U$S", "USD", "US$")) else "ARS"
            listing.price = float(_to_int(txt) or 0) or None

        # features: "142 m² cubie. | 3 dorm. | 70 años"
        features_el = card.select_one(".card__main-features")
        if features_el:
            attrs = features_el.get_text(" ", strip=True).lower()
            m2 = _M2_RE.search(attrs)
            if m2:
                listing.surface_m2 = int(m2.group(1))
            amb = _AMB_RE.search(attrs)
            if amb:
                listing.rooms = int(amb.group(1))

        # address
        addr_el = card.select_one(".card__address")
        if addr_el:
            listing.address = addr_el.get_text(" ", strip=True) or None

        # image
        img = card.select_one("img")
        if img:
            listing.image = img.get("data-src") or img.get("src")

        return listing

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        soup = BeautifulSoup(html, "lxml")
        out: dict[str, Listing] = {}
        skipped = 0

        for item in soup.select(".listing__item"):
            # each .listing__item contains a .card; parse the item element
            listing = self._card_to_listing(item)
            if not listing or listing.listing_id in out:
                continue
            if config.ML_EXCLUDE_EMPRENDIMIENTOS:
                blob = f"{listing.title or ''} {item.get_text(' ', strip=True)} {listing.url}"
                if config.is_emprendimiento(blob):
                    skipped += 1
                    continue
            out[listing.listing_id] = listing

        if skipped:
            print(f"  ⊘ {skipped} emprendimientos excluidos (argenprop)")

        # fallback: gather links with -- id if selector failed
        if not out:
            for a in soup.select('a[href*="--"]'):
                url = a["href"]
                if url.startswith("/"):
                    url = self.base + url
                lid = self.id_from_url(url)
                if lid and lid not in out:
                    out[lid] = Listing(source=self.name, listing_id=lid, url=url.split("#")[0])

        return list(out.values())

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        soup = BeautifulSoup(html, "lxml")

        # title: h1 is property title; titlebar__title is "Venta en Belgrano, ..."
        h1 = soup.select_one("h1")
        if h1:
            listing.title = h1.get_text(strip=True)

        neighbourhood_raw = None
        titlebar = soup.select_one(".titlebar__title")
        if titlebar:
            neighbourhood_raw = titlebar.get_text(strip=True)

        addr_el = soup.select_one(".titlebar__address")
        if addr_el:
            listing.address = addr_el.get_text(" ", strip=True) or None

        # price (only if not already set from search)
        if not listing.price:
            price_el = soup.select_one(".titlebar__price")
            if price_el:
                txt = price_el.get_text(" ", strip=True)
                listing.currency = "USD" if any(k in txt for k in ("U$S", "USD", "US$")) else (listing.currency or "ARS")
                listing.price = float(_to_int(txt) or 0) or None

        # features: "Cant. Ambientes: 4 Cant. Dormitorios: 3 ..."
        features_el = soup.select_one(".property-features")
        features_txt = features_el.get_text(" ", strip=True) if features_el else ""
        features_low = features_txt.lower()

        if not listing.surface_m2:
            m2 = _M2_RE.search(features_low)
            if m2:
                listing.surface_m2 = int(m2.group(1))

        # Open Graph
        def _og(prop):
            tag = soup.find("meta", property=prop)
            return tag.get("content") if tag and tag.get("content") else None

        og_title = _og("og:title")
        og_desc = _og("og:description")
        og_image = _og("og:image")

        if og_image:
            listing.image = og_image

        # Try surface from og:title if still missing
        if og_title:
            og_low = og_title.lower()
            if not listing.surface_m2:
                m2 = _M2_RE.search(og_low)
                if m2:
                    listing.surface_m2 = int(m2.group(1))

        # rooms: prefer AMBIENTES from detail (authoritative) — override card value
        # search blob: property-features text + og:title covers both label forms
        amb_blob = features_txt + " " + (og_title or "")
        amb_m = _AMB_DETAIL_RE.search(amb_blob)
        if amb_m:
            n = amb_m.group(1) or amb_m.group(2)
            listing.rooms = int(n)
        elif not listing.rooms:
            # fallback: dormitorios from features when no ambientes found and rooms unset
            dorm = _AMB_RE.search(features_low)
            if dorm:
                listing.rooms = int(dorm.group(1))

        # description body
        desc_el = soup.select_one(".section-description--content")
        description = desc_el.get_text(" ", strip=True) if desc_el else ""

        # status
        listing.status = listing.status or "activa"

        # assemble description blob for LLM
        listing.description = " | ".join(
            x for x in [og_title, neighbourhood_raw, listing.address,
                         features_txt, description, og_desc] if x
        )

        return listing
