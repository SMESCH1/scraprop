"""Adapter de Argenprop (stub — se completa en la Task 5)."""
from __future__ import annotations

from .base import SourceAdapter
from ..models import Listing


class Argenprop(SourceAdapter):
    name = "argenprop"
    hostnames = ("argenprop.com",)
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
