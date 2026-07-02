"""Registry de adapters de fuente + ruteo por dominio."""
from __future__ import annotations

from urllib.parse import urlparse
from typing import Optional

from .base import SourceAdapter
from .mercadolibre import MercadoLibre
from .argenprop import Argenprop
from .zonaprop import Zonaprop

SOURCES: list[SourceAdapter] = [MercadoLibre(), Argenprop(), Zonaprop()]


def adapter_for_url(url: str) -> Optional[SourceAdapter]:
    """Elige el adapter cuyo hostname matchea el netloc de la URL (o None)."""
    host = (urlparse(url).netloc or "").lower()
    if not host:
        return None
    for src in SOURCES:
        if any(h in host for h in src.hostnames):
            return src
    return None
