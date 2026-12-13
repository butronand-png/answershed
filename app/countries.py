"""Los países desde los que puede buscar un experimento: el `user_location` de la herramienta de búsqueda web.

Cada experimento fija un país (el mercado en el que vende el cliente) y todas sus corridas buscan como si estuvieran
ahí. La API pide un código ISO 3166-1 alfa-2 y rechaza con 400 uno que no soporta, así que solo se aceptan los de esta
lista. NULL en la base quiere decir que no se fijó: así corrieron los experimentos de antes, con la ubicación por
omisión del proveedor, y así se reportan.
"""
from __future__ import annotations

import argparse

SEARCH_COUNTRIES: dict[str, str] = {
    "US": "United States",
    "MX": "Mexico",
    "CA": "Canada",
    "GB": "United Kingdom",
    "ES": "Spain",
    "DE": "Germany",
    "FR": "France",
    "BR": "Brazil",
    "AR": "Argentina",
    "CO": "Colombia",
    "CL": "Chile",
    "IN": "India",
    "AU": "Australia",
}
DEFAULT_SEARCH_COUNTRY = "US"
NOT_SET = "not set (provider default)"


def normalize_country(value: str | None) -> str:
    """El código en mayúsculas si está en la lista. Lanza `ValueError` con un mensaje para el usuario si no."""
    code = (value or "").strip().upper()
    if code not in SEARCH_COUNTRIES:
        shown = (value or "").strip() or "(empty)"
        raise ValueError(f"Unsupported search country: {shown}. Use one of: {', '.join(SEARCH_COUNTRIES)}.")
    return code


def search_location(code: str | None) -> str:
    """Cómo se dice el país en el reporte y en el admin: "United States (US)", o que no se fijó."""
    if code is None:
        return NOT_SET
    name = SEARCH_COUNTRIES.get(code)
    return f"{name} ({code})" if name else code


def country_arg(value: str) -> str:
    """El `type` de `--country` en los scripts: un país fuera de la lista es un error de argparse (sale con 2)."""
    try:
        return normalize_country(value)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None
