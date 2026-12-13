import pytest

from app.config import Settings
from app.inputs import ExperimentInputs, validate_experiment_inputs
from app.pricing import estimate_experiment_cost


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def _ok(**over):
    args = dict(query="What's the best CRM?", brand="monday", aliases_text="", competitors_text="",
                sources_text="", settings=_settings())
    args.update(over)
    return validate_experiment_inputs(**args)


def test_valid_inputs_are_normalized():
    s = _settings()
    got = _ok(query="  What's the best CRM?  ", brand="  monday ", aliases_text="monday.com, Monday CRM\nmonday.com",
              competitors_text="HubSpot,\n Salesforce ,HubSpot", sources_text="g2.com, https://www.capterra.com/crm\n",
              settings=s)
    assert isinstance(got, ExperimentInputs)
    assert got.query == "What's the best CRM?" and got.brand == "monday"
    assert got.brand_aliases == ["monday.com", "Monday CRM"]
    assert got.competitors == ["HubSpot", "Salesforce"]
    assert got.sources == ["g2.com", "capterra.com/crm"]
    assert got.est_cost_usd == pytest.approx(estimate_experiment_cost(2, n_b0=s.n_b0, n_sb=s.n_sb, n_arm=s.n_arm))
    with pytest.raises(Exception):
        got.brand = "x"  # type: ignore[misc]


def test_study_mode_has_no_brand_and_estimates_with_study_top():
    s = _settings()
    got = _ok(brand="   ", sources_text="", settings=s)
    assert got.brand is None and got.sources == []
    assert got.est_cost_usd == pytest.approx(estimate_experiment_cost(0, n_b0=s.n_b0, n_sb=s.n_sb, n_arm=s.n_arm))
    assert _ok(brand=None).brand is None


@pytest.mark.parametrize("query", ["", "  abc ", "x" * 301])
def test_query_length_is_5_to_300(query):
    with pytest.raises(ValueError, match="between 5 and 300"):
        _ok(query=query)


def test_query_bounds_are_accepted():
    assert _ok(query="abcde").query == "abcde"
    assert _ok(query="x" * 300).query == "x" * 300


def test_brand_length_up_to_80():
    assert _ok(brand="b" * 80).brand == "b" * 80
    with pytest.raises(ValueError, match="at most 80"):
        _ok(brand="b" * 81)


def test_sources_need_a_brand():
    with pytest.raises(ValueError, match="brand"):
        _ok(brand="", sources_text="g2.com")


def test_sources_go_through_parse_sources():
    with pytest.raises(ValueError, match="Invalid source"):
        _ok(sources_text="not a domain")
    with pytest.raises(ValueError, match="Too many sources"):
        _ok(sources_text=",".join(f"site{i}.com" for i in range(11)))
    with pytest.raises(ValueError, match="Duplicate source"):
        _ok(sources_text="g2.com\nwww.g2.com")
    assert len(_ok(sources_text=",".join(f"site{i}.com" for i in range(10))).sources) == 10


def test_live_mode_rejects_estimates_over_the_cap():
    live = _settings(engine_mode="live", max_experiment_usd=1.0)
    with pytest.raises(ValueError, match="exceeds the .* limit"):
        _ok(sources_text="g2.com", settings=live)
    # En replay no se gasta nada: el tope no aplica.
    assert _ok(sources_text="g2.com", settings=_settings(engine_mode="replay", max_experiment_usd=1.0))
    # En vivo, dentro del tope, pasa.
    assert _ok(sources_text="g2.com", settings=_settings(engine_mode="live", max_experiment_usd=40.0))


def test_the_default_caps_fit_the_largest_experiment_we_sell():
    # 13 dic: se vende con 200 corridas de B0 y 100 por brazo; un Experiment de 10 fuentes estima ~31.4 USD.
    s = _settings(engine_mode="live")
    assert _ok(sources_text=",".join(f"site{i}.com" for i in range(10)), settings=s)
    assert estimate_experiment_cost(10, n_b0=s.n_b0, n_sb=s.n_sb, n_arm=s.n_arm) <= s.max_daily_usd
