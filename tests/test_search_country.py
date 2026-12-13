"""País de búsqueda fijo por experimento: la lista de países, el `user_location` de la herramienta, el pipeline, el
Store (con NULL para los experimentos viejos), el formulario del admin, los scripts y el reporte.

Ninguna prueba toca la API de Anthropic: el motor usa el cliente falso de `tests.fakes`.
"""
from __future__ import annotations

import html
import re

import pytest

import scripts.create_study as create_study
import scripts.launch as launch_mod
from app.config import Settings
from app.countries import (DEFAULT_SEARCH_COUNTRY, SEARCH_COUNTRIES, normalize_country, search_location)
from app.engine import ClaudeEngine, ReplayEngine, RunRequest, RunResult
from app.inputs import validate_experiment_inputs
from app.limiter import NoopLimiter
from app.pipeline import run_experiment
from app.pricing import Usage
from app.queue import MemoryQueue, create_and_enqueue
from tests.fakes import B, fake_client, fake_message
from tests.test_pipeline import NeverExtractor, S, ScriptedEngine, _brands
from tests.test_web_admin import (_app as admin_app, _client as admin_client, _experiment as admin_experiment,
                                  login, new_form)
from tests.test_web_report import _done, _get, _text

Q = "What's the best CRM for a small marketing agency?"
TOOL_VERSIONS = ("web_search_20250305", "web_search_20260318")
EXPECTED_CODES = ["US", "MX", "CA", "GB", "ES", "DE", "FR", "BR", "AR", "CO", "CL", "IN", "AU"]
HINT = "Searches run as if from this country. Pick the market the customer sells in."


def _engine(client, tool_version="web_search_20260318"):
    return ClaudeEngine(client, model="claude-haiku-5-5", tool_version=tool_version, max_uses=5, max_tokens=4096)


# --- la lista de países ---

def test_the_allow_list_has_the_curated_codes_with_english_names():
    assert list(SEARCH_COUNTRIES) == EXPECTED_CODES
    assert SEARCH_COUNTRIES["US"] == "United States" and SEARCH_COUNTRIES["MX"] == "Mexico"
    assert SEARCH_COUNTRIES["GB"] == "United Kingdom"
    assert DEFAULT_SEARCH_COUNTRY == "US"


@pytest.mark.parametrize("raw, code", [("MX", "MX"), (" mx ", "MX"), ("gb", "GB"), ("Us", "US")])
def test_normalize_country_uppercases_and_accepts_the_listed_codes(raw, code):
    assert normalize_country(raw) == code


@pytest.mark.parametrize("raw", ["ZZ", "", "  ", "USA", "UK", "mex", None])
def test_normalize_country_rejects_anything_else(raw):
    with pytest.raises(ValueError, match="search country"):
        normalize_country(raw)


def test_search_location_wording():
    assert search_location("US") == "United States (US)"
    assert search_location("MX") == "Mexico (MX)"
    assert search_location(None) == "not set (provider default)"


# --- el motor ---

@pytest.mark.parametrize("version", TOOL_VERSIONS)
def test_tool_adds_user_location_only_with_a_country(version):
    eng = _engine(fake_client([]), version)
    with_country = eng.tool(("g2.com",), "MX")
    assert with_country["user_location"] == {"type": "approximate", "country": "MX"}
    assert with_country["blocked_domains"] == ["g2.com"]  # convive con blocked_domains
    assert "user_location" not in eng.tool(("g2.com",))
    assert "user_location" not in eng.tool((), None)
    rest = {k: v for k, v in with_country.items() if k not in ("user_location", "blocked_domains")}
    assert eng.tool((), None) == rest


def test_run_request_keeps_country_last_and_optional():
    assert RunRequest("q", "B0", 0).country is None
    assert RunRequest("q", "B0", 0, ("g2.com",), True, "MX").country == "MX"


@pytest.mark.parametrize("version", TOOL_VERSIONS)
async def test_run_sends_the_requests_country_in_the_tool(version):
    client = fake_client([fake_message([B(type="text", text="HubSpot", citations=None)], "end_turn")] * 2)
    eng = _engine(client, version)
    await eng.run(RunRequest("q", "B0", 0, ("g2.com",), True, "MX"))
    await eng.run(RunRequest("q", "B0", 1))
    first, second = (c["tools"][0] for c in client.messages.calls)
    assert first["user_location"] == {"type": "approximate", "country": "MX"}
    assert "user_location" not in second


async def test_no_search_run_sends_no_tools_even_with_a_country():
    client = fake_client([fake_message([B(type="text", text="HubSpot", citations=None)], "end_turn")])
    await _engine(client).run(RunRequest("q", "SB", 0, (), False, "MX"))
    assert "tools" not in client.messages.calls[0]


async def test_replay_ignores_the_country():
    res = RunResult(text="t", results=[], cited=[], usage=Usage(), cost_usd=0.0, stop_reason="end_turn", brands=[])
    eng = ReplayEngine([{"query": "q", "arm_code": "B0", "idx": 0, "result": res.to_json()}])
    assert (await eng.run(RunRequest("q", "B0", 0, (), True, "MX"))).text == "t"


# --- el pipeline ---

class CountryEngine(ScriptedEngine):
    """El motor guionado de test_pipeline que además anota el país de cada corrida."""

    def __init__(self, brands_for):
        super().__init__(brands_for)
        self.countries: list[str | None] = []

    async def run(self, req):
        self.countries.append(req.country)
        return await super().run(req)


async def _new(store, **kw):
    eid, _ = await store.create_experiment(query="q", brand="monday", brand_aliases=[], competitors=[],
                                           sources=["g2.com"], engine_mode="replay", model="m", tool_version="t",
                                           est_cost_usd=1, **kw)
    await store.add_to_pool([f"p{i}.com" for i in range(20)])
    return eid


@pytest.mark.db
@pytest.mark.parametrize("country", ["MX", None])
async def test_pipeline_passes_the_experiments_country_to_every_run(store, country):
    eid = await _new(store, search_country=country)
    eng = CountryEngine(_brands)
    kw = dict(store=store, engine=eng, extractor=NeverExtractor(), limiter=NoopLimiter(), settings=S())
    assert await run_experiment(eid, **kw) == "done"
    assert eng.countries and set(eng.countries) == {country}


# --- el Store ---

@pytest.mark.db
async def test_store_round_trip_and_null_when_not_given(store):
    with_country = await _new(store, search_country="MX")
    without = await _new(store)
    assert (await store.get_experiment(with_country))["search_country"] == "MX"
    assert (await store.get_experiment(without))["search_country"] is None
    listed = {e["id"]: e["search_country"] for e in await store.list_experiments()}
    assert listed == {with_country: "MX", without: None}
    token = (await store.get_experiment(with_country))["public_token"]
    assert (await store.get_experiment_by_token(token))["search_country"] == "MX"


@pytest.mark.db
async def test_schema_adds_the_column_to_an_existing_database_without_backfilling(store):
    await store._execute("ALTER TABLE experiment DROP COLUMN search_country")
    await store._execute(
        """INSERT INTO experiment (public_token, query, engine_mode, model, tool_version)
           VALUES ('old', 'old question', 'replay', 'm', 't')""")
    await store.apply_schema()  # el arranque de una base que ya existía
    assert (await store.get_experiment_by_token("old"))["search_country"] is None


async def _done_study(store, country):
    eid, _ = await store.create_experiment(
        query="best crm?", brand=None, brand_aliases=None, competitors=None, sources=None, engine_mode="live",
        model="m", tool_version="t", est_cost_usd=1.0, public_study=True, search_country=country)
    await store.save_report(eid, {"verdict": "ok"})
    await store.set_status(eid, "done")
    return eid


@pytest.mark.db
async def test_dump_carries_the_country_and_an_old_dump_imports_as_not_set(store):
    eid = await _done_study(store, "MX")
    dump = await store.dump_experiment(eid)
    assert dump["search_country"] == "MX"
    await store._execute("DELETE FROM experiment WHERE id = %s", (eid,))
    assert await store.import_experiment(dump) is True
    assert (await store.get_experiment_by_token(dump["public_token"]))["search_country"] == "MX"

    old = {k: v for k, v in dump.items() if k != "search_country"}
    old["public_token"] = "from-an-old-dump"
    assert await store.import_experiment(old) is True
    assert (await store.get_experiment_by_token("from-an-old-dump"))["search_country"] is None

    with pytest.raises(ValueError, match="search_country"):
        await store.import_experiment(dict(dump, public_token="bad", search_country="Mexico"))


# --- las entradas y la cola ---

def test_inputs_default_to_us_and_normalize():
    settings = Settings(_env_file=None)
    base = dict(query=Q, brand="Monday", aliases_text="", competitors_text="", sources_text="g2.com",
                settings=settings)
    assert validate_experiment_inputs(**base).search_country == "US"
    assert validate_experiment_inputs(**base, country="mx").search_country == "MX"
    with pytest.raises(ValueError, match="search country"):
        validate_experiment_inputs(**base, country="ZZ")


@pytest.mark.db
async def test_create_and_enqueue_stores_the_country(store, tmp_path):
    settings = Settings(_env_file=None, replay_path=str(tmp_path / "demo.jsonl"))
    inputs = validate_experiment_inputs(query=Q, brand=None, aliases_text=None, competitors_text=None,
                                        sources_text=None, settings=settings, country="CO")
    exp_id, _, _ = await create_and_enqueue(store, MemoryQueue(), settings, inputs)
    assert (await store.get_experiment(exp_id))["search_country"] == "CO"


# --- el admin ---

def _select(page: str) -> str:
    m = re.search(r'<select[^>]*\bname="country"[^>]*>(.*?)</select>', page, re.S)
    assert m, "no country select"
    return m.group(1)


@pytest.mark.db
async def test_new_form_has_the_country_select_defaulting_to_us(store, tmp_path):
    async with admin_client(admin_app(store, tmp_path)) as c:
        await login(c)
        page = (await c.get("/admin/new")).text
    options = re.findall(r'<option value="([A-Z]{2})"( selected)?>([^<]+)</option>', _select(page))
    assert [code for code, _, _ in options] == EXPECTED_CODES
    assert [code for code, selected, _ in options if selected] == ["US"]
    assert ("MX", "", "Mexico (MX)") in options
    assert HINT in html.unescape(page) and "Search country" in page


@pytest.mark.db
async def test_admin_create_stores_the_country_and_defaults_to_us(store, tmp_path):
    queue = MemoryQueue()
    async with admin_client(admin_app(store, tmp_path, queue=queue)) as c:
        await login(c)
        r1 = await c.post("/admin/experiments", data=await new_form(c, country="mx"))
        r2 = await c.post("/admin/experiments", data=await new_form(c))  # sin el campo: US
        detail = await c.get(r1.headers["location"])
    assert r1.status_code == r2.status_code == 303
    countries = [(await store.get_experiment(i))["search_country"] for i in queue.ids]
    assert countries == ["MX", "US"]
    assert "Mexico (MX)" in _text(detail.text)


@pytest.mark.db
async def test_admin_rejects_an_unknown_country(store, tmp_path):
    queue = MemoryQueue()
    async with admin_client(admin_app(store, tmp_path, queue=queue)) as c:
        await login(c)
        r = await c.post("/admin/experiments", data=await new_form(c, country="ZZ"))
    assert r.status_code == 400 and "search country" in html.unescape(r.text)
    assert queue.ids == [] and await store.list_experiments() == []


@pytest.mark.db
async def test_admin_detail_says_not_set_for_an_old_experiment(store, tmp_path):
    eid = await admin_experiment(store)  # creado sin país, como los de antes
    async with admin_client(admin_app(store, tmp_path)) as c:
        await login(c)
        page = await c.get(f"/admin/experiments/{eid}")
    assert "Search country" in page.text and "not set (provider default)" in _text(page.text)


# --- el reporte ---

@pytest.mark.db
async def test_report_shows_the_search_location(store, tmp_path):
    eid, token = await _done(store)
    await store._execute("UPDATE experiment SET search_country = 'US' WHERE id = %s", (eid,))
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "Search location: United States (US)" in text


@pytest.mark.db
async def test_report_says_not_set_for_an_experiment_without_a_country(store, tmp_path):
    _, token = await _done(store)
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "Search location: not set (provider default)" in text


# --- los scripts ---

def test_launch_rejects_an_unknown_country(monkeypatch, capsys):
    monkeypatch.setattr(launch_mod, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    with pytest.raises(SystemExit) as e:
        launch_mod.main(["--query", "best crm for agencies?", "--country", "ZZ"])
    assert e.value.code == 2 and "search country" in capsys.readouterr().err


@pytest.mark.parametrize("argv, code", [([], "US"), (["--country", "mx"], "MX")])
def test_launch_passes_the_country(monkeypatch, capsys, argv, code):
    seen = []

    async def fake_launch_main(settings, inputs, base_url):
        seen.append(inputs.search_country)
        return 7, f"{base_url}/r/tok", False

    monkeypatch.setattr(launch_mod, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    monkeypatch.setattr(launch_mod, "_launch_main", fake_launch_main)
    assert launch_mod.main(["--query", "best crm for agencies?", *argv]) == 0
    assert seen == [code]
    assert f"Search country: {search_location(code)}." in capsys.readouterr().out.splitlines()


def test_create_study_rejects_an_unknown_country(monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    with pytest.raises(SystemExit) as e:
        create_study.main(["--country", "ZZ"])
    assert e.value.code == 2 and "search country" in capsys.readouterr().err


@pytest.mark.parametrize("argv, code", [([], "US"), (["--country", "br"], "BR")])
def test_create_study_passes_the_country(monkeypatch, capsys, argv, code):
    seen = []

    async def fake_create_all(settings, inputs, base_url):
        seen.extend(x.search_country for x in inputs)
        return 0

    monkeypatch.setattr(create_study, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    monkeypatch.setattr(create_study, "_create_all", fake_create_all)
    assert create_study.main(argv) == 0
    assert seen and set(seen) == {code}
    assert f"Search country: {search_location(code)}." in capsys.readouterr().out.splitlines()


def test_study_inputs_default_to_us():
    inputs = create_study.study_inputs(["What's the best CRM?"], Settings(_env_file=None))
    assert [x.search_country for x in inputs] == ["US"]
