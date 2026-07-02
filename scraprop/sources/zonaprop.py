"""Adapter de Zonaprop (stub — se completa en la Task 6)."""
from __future__ import annotations

from .base import SourceAdapter
from ..models import Listing


class Zonaprop(SourceAdapter):
    name = "zonaprop"
    hostnames = ("zonaprop.com.ar",)
    search_wait_selector = None
    detail_wait_selector = None

    def id_from_url(self, url: str):
        return None

    def search_urls(self) -> list[str]:
        return []

    def parse_search(self, html: str, search_url: str) -> list[Listing]:
        return []

    def parse_detail(self, html: str, listing: Listing) -> Listing:
        return listing
