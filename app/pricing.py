"""Modelo de costos de Claude con búsqueda web, por modelo. Funciones puras."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrices:
    """USD por token. Los `*_long` cobran toda la petición si pasa de LONG_PROMPT tokens de entrada."""

    input: float
    output: float
    input_long: float
    output_long: float


# Los topes de gasto cuentan con estos precios, así que solo un modelo de la tabla corre en vivo: ClaudeEngine y
# ClaudeExtractor no se construyen con otro (M2).
PRICES = {
    "claude-haiku-5-5": ModelPrices(input=0.10 / 1e6, output=0.50 / 1e6, input_long=0.50 / 1e6, output_long=2.50 / 1e6),
}
LONG_PROMPT = 100_000  # tokens de entrada por petición
PRICE_SEARCH = 10 / 1000

# Costo medio estimado por corrida con Haiku 5.5 (incluye ~1 búsqueda con resultados en el contexto).
# Las dos YA incluyen la extracción de marcas: no se les suma el costo de extraer otra vez.
COST_RUN_SEARCH = 0.0165
COST_RUN_NO_SEARCH = 0.0006


def model_prices(model: str) -> ModelPrices:
    """Los precios de `model`. ValueError si la tabla no los tiene: los topes contarían un costo equivocado."""
    prices = PRICES.get(model)
    if prices is None:
        raise ValueError(f"No prices for the model {model!r} in app/pricing.py, so it can't run in live mode: the "
                         "spending caps would count the wrong cost. Add its prices to PRICES first.")
    return prices


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    searches: int = 0

    def __add__(self, other: Usage) -> Usage:
        if not isinstance(other, Usage):
            return NotImplemented
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.searches + other.searches,
        )


def usage_from_sdk(u) -> Usage:
    """Convierte `usage` del SDK. Atributos ausentes o `None` cuentan como 0."""

    def n(obj, name: str) -> int:
        return getattr(obj, name, None) or 0

    stu = getattr(u, "server_tool_use", None)
    return Usage(
        input_tokens=n(u, "input_tokens") + n(u, "cache_creation_input_tokens") + n(u, "cache_read_input_tokens"),
        output_tokens=n(u, "output_tokens"),
        searches=n(stu, "web_search_requests") if stu is not None else 0,
    )


def usage_cost(u: Usage, model: str) -> float:
    """Costo en USD de UNA petición a `model`. Si pasa de 100k tokens de entrada, todo va a tarifa alta."""
    prices = model_prices(model)
    long = u.input_tokens > LONG_PROMPT
    p_in, p_out = (prices.input_long, prices.output_long) if long else (prices.input, prices.output)
    return u.input_tokens * p_in + u.output_tokens * p_out + u.searches * PRICE_SEARCH


def _n_intervention_arms(n_sources: int, *, n_doses: int, n_placebos: int, p16: bool, study_top: int) -> int:
    """Brazos de intervención: uno por fuente (`study_top` en modo estudio), las dosis, los PL y P16."""
    return (n_sources or study_top) + n_doses + n_placebos + (1 if p16 else 0)


def estimate_experiment_runs(
    n_sources: int,
    *,
    n_b0: int = 200,
    n_sb: int = 20,
    n_arm: int = 100,
    n_doses: int = 4,
    n_placebos: int = 2,
    p16: bool = True,
    study_top: int = 5,
) -> int:
    """Corridas planeadas: B0, SB y `n_arm` por brazo de intervención. Modo estudio con `n_sources == 0`."""
    arms = _n_intervention_arms(n_sources, n_doses=n_doses, n_placebos=n_placebos, p16=p16, study_top=study_top)
    return n_b0 + n_sb + arms * n_arm


def estimate_experiment_cost(
    n_sources: int,
    *,
    n_b0: int = 200,
    n_sb: int = 20,
    n_arm: int = 100,
    n_doses: int = 4,
    n_placebos: int = 2,
    p16: bool = True,
    study_top: int = 5,
) -> float:
    """Estimación previa del costo. Con `n_sources == 0` (modo estudio) se usan `study_top` fuentes."""
    arms = _n_intervention_arms(n_sources, n_doses=n_doses, n_placebos=n_placebos, p16=p16, study_top=study_top)
    with_search = n_b0 + arms * n_arm
    return with_search * COST_RUN_SEARCH + n_sb * COST_RUN_NO_SEARCH
