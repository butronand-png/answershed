import pytest

from app.pricing import (COST_RUN_NO_SEARCH, COST_RUN_SEARCH, PRICES, Usage, estimate_experiment_cost,
                         estimate_experiment_runs, model_prices, usage_cost, usage_from_sdk)
from tests.fakes import B


def test_usage_cost_short_and_long_prompt():
    assert usage_cost(Usage(23_213, 900, 1), "claude-haiku-5-5") == pytest.approx(0.0127713)
    assert usage_cost(Usage(120_000, 1_000, 2), "claude-haiku-5-5") == pytest.approx(0.0825)


def test_prices_are_keyed_by_model_and_only_haiku_5_5_has_them():
    # Los del plan, sin cambios: 0.10 / 0.50 USD por millón, y 0.50 / 2.50 si la petición pasa de 100k de entrada.
    assert set(PRICES) == {"claude-haiku-5-5"}
    haiku = model_prices("claude-haiku-5-5")
    assert (haiku.input, haiku.output, haiku.input_long, haiku.output_long) == pytest.approx(
        (0.10e-6, 0.50e-6, 0.50e-6, 2.50e-6))


@pytest.mark.parametrize("call", [lambda: model_prices("claude-opus-5-5"),
                                  lambda: usage_cost(Usage(1_000, 100, 1), "claude-opus-5-5")])
def test_a_model_without_prices_has_no_cost(call):
    # Con otro modelo, los topes contarían el costo de Haiku: 5 a 10 veces menos de lo que cobra la API (M2).
    with pytest.raises(ValueError, match="No prices for the model 'claude-opus-5-5' in app/pricing.py"):
        call()


def test_estimate_experiment_cost():
    assert estimate_experiment_cost(10) == pytest.approx(31.362)  # 1,900 con búsqueda + 20 SB
    assert estimate_experiment_cost(0) == pytest.approx(23.112)  # modo estudio: top 5


def test_estimate_experiment_runs():
    assert estimate_experiment_runs(10) == 1920  # 200 B0 + 20 SB + 17 brazos de 100 (tamaño de venta, 13 dic)
    assert estimate_experiment_runs(0) == 1420  # modo estudio: los 5 dominios más recuperados en B0
    assert estimate_experiment_runs(2, n_b0=6, n_sb=2, n_arm=3, n_doses=1, n_placebos=0, p16=False) == 6 + 2 + 3 * 3


@pytest.mark.parametrize("kw", [{}, {"n_b0": 6, "n_sb": 2, "n_arm": 3}, {"n_doses": 2, "n_placebos": 1, "p16": False},
                                {"study_top": 3}])
@pytest.mark.parametrize("n_sources", [0, 1, 10])
def test_cost_and_runs_count_the_same_arms(n_sources, kw):
    """El costo cobra con búsqueda todas las corridas menos las de SB: mismos brazos que el conteo."""
    n_sb = kw.get("n_sb", 20)
    with_search = estimate_experiment_runs(n_sources, **kw) - n_sb
    assert estimate_experiment_cost(n_sources, **kw) == pytest.approx(
        with_search * COST_RUN_SEARCH + n_sb * COST_RUN_NO_SEARCH)


def test_usage_adds():
    assert Usage(1, 2, 3) + Usage(10, 20, 30) == Usage(11, 22, 33)


def test_usage_from_sdk_sums_cache_and_reads_searches():
    u = B(input_tokens=100, output_tokens=50, cache_creation_input_tokens=20, cache_read_input_tokens=3,
          server_tool_use=B(web_search_requests=2))
    assert usage_from_sdk(u) == Usage(123, 50, 2)


def test_usage_from_sdk_tolerates_missing_and_none():
    assert usage_from_sdk(B(input_tokens=None, output_tokens=7)) == Usage(0, 7, 0)
    assert usage_from_sdk(B(input_tokens=5, output_tokens=6, server_tool_use=None)) == Usage(5, 6, 0)
    assert usage_from_sdk(B(input_tokens=5, output_tokens=6, server_tool_use=B(web_search_requests=None))) == Usage(5, 6, 0)
