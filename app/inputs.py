"""Validación de lo que el usuario escribe para lanzar un experimento (script de línea de comandos y formulario web)."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import Settings
from app.countries import DEFAULT_SEARCH_COUNTRY, normalize_country
from app.domains import parse_sources
from app.pricing import estimate_experiment_cost

MAX_SOURCES = 10


@dataclass(frozen=True)
class ExperimentInputs:
    query: str
    brand: str | None  # None = modo estudio
    brand_aliases: list[str]
    competitors: list[str]
    sources: list[str]  # etiquetas de Source ("g2.com" o "g2.com/categories")
    est_cost_usd: float
    search_country: str = DEFAULT_SEARCH_COUNTRY  # el user_location de cada búsqueda (app.countries)


def split_list(text: str | None) -> list[str]:
    """Separa por comas y saltos de línea, recorta y quita repetidos conservando el orden."""
    out: list[str] = []
    for chunk in re.split(r"[\n,]", text or ""):
        item = chunk.strip()
        if item and item not in out:
            out.append(item)
    return out


def validate_experiment_inputs(
    *, query: str, brand: str | None, aliases_text: str | None, competitors_text: str | None,
    sources_text: str | None, settings: Settings, country: str | None = DEFAULT_SEARCH_COUNTRY,
) -> ExperimentInputs:
    """Lanza `ValueError` con un mensaje para el usuario si algo no es válido. `country` se normaliza a mayúsculas y
    debe estar en `app.countries.SEARCH_COUNTRIES`."""
    q = (query or "").strip()
    if not 5 <= len(q) <= 300:
        raise ValueError("The question must be between 5 and 300 characters.")
    b = (brand or "").strip() or None
    if b is not None and len(b) > 80:
        raise ValueError("The brand must be at most 80 characters.")
    search_country = normalize_country(country)
    sources = [s.label for s in parse_sources(sources_text or "", limit=MAX_SOURCES)]
    if sources and b is None:
        raise ValueError("Sources need a brand: leave both empty for study mode, or give a brand.")
    est = estimate_experiment_cost(len(sources), n_b0=settings.n_b0, n_sb=settings.n_sb, n_arm=settings.n_arm)
    if settings.engine_mode == "live" and est > settings.max_experiment_usd:
        raise ValueError(
            f"The estimated cost, {est:.2f} USD, exceeds the {settings.max_experiment_usd:.2f} USD limit per "
            "experiment. Use fewer sources.")
    return ExperimentInputs(
        query=q, brand=b, brand_aliases=split_list(aliases_text), competitors=split_list(competitors_text),
        sources=sources, est_cost_usd=est, search_country=search_country)
