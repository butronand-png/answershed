"""La página del reporte (/r/{token}) y su CSV (/r/{token}/runs.csv).

Como las del admin: httpx con ASGITransport (sin lifespan), el Store real de pruebas (`db`), `MemoryQueue` y
`MemoryHits`. El reporte es el de la Task 9, `build_report(EXP, scenario(), aliases=AL)`, guardado en un
experimento con las mismas entradas.
"""
from __future__ import annotations

import html
import json
import re
from contextlib import asynccontextmanager

import httpx
import pytest

from app.arms import ArmSpec, baseline_arms
from app.config import Settings
from app.engine import RunResult
from app.extract import AliasMap
from app.pricing import Usage
from app.queue import MemoryQueue
from app.report import build_report
from app.study import is_study
from app.web.main import WEB_DIR, create_app
from app.web.report import freq_vs_cause, tied_with
from app.web.security import MemoryHits
from tests.conftest import FORBIDDEN
from tests.test_report import DAY1, EXP, _study_ties, co_leader_runs, run, scenario, with_raws

PW = "report page test password"
# El reporte pasa disclaimer_model, así que su aviso nombra el modelo del experimento (spec del segundo motor §6).
NOTICES = (
    "Measures Claude Haiku 5.5 through the API with web search. It does not measure consumer AI apps, and a result "
    "for one model says little about another.",
    "AI outputs can be wrong, and they change over time.",
    "These are measured effects, not guarantees. A source with no detectable effect may still matter at a larger "
    "sample size.",
)
HEADLINE = "Your recommendation rate fell from 83% to 13% when g2.com was blocked."
NONE_MOVED = "None of your sources moved your recommendation rate detectably at this sample size."
# S7: los placebos se miden (con su intervalo y sin etiqueta), no "cambian" la tasa.
PLACEBO_INTRO = ("Placebo arms block domains Claude did not retrieve for this question, so they show ordinary "
                 "run-to-run variation.")
PLACEBO_LINE = (f"{PLACEBO_INTRO} Your rate in them differed from the baseline by +1 pt [−18, +18] pts "
                "(PL:placebo-a.com), +1 pt [−18, +18] pts (PL:placebo-b.com) and −3 pts [−22, +15] pts (P16).")
ROUNDING = ("Rates and effects are rounded separately, so an effect can differ by 1 point from the gap between the "
            "rates shown.")
SPEARMAN = ("Across the sources Claude retrieved in the baseline, retrieval frequency and effect size had a Spearman "
            "correlation of {}.")
# Por qué no hay Spearman (S10, R88): menos de 3 fuentes recuperadas y medidas, o rangos constantes de un lado.
NOTHING_TO_COMPARE = ("Fewer than 3 tested sources were retrieved in the baseline and have a measured effect, so "
                      "frequency and effect can't be compared.")
SAME_RETRIEVAL = ("The tested sources Claude retrieved in the baseline were all retrieved in the same number of runs, "
                  "so frequency and effect can't be compared.")
SAME_EFFECT = ("The tested sources Claude retrieved in the baseline all had the same measured effect, so frequency and "
               "effect can't be compared.")
NO_REFERRER = '<meta name="referrer" content="no-referrer">'
DOSE_DATA = re.compile(r'<script type="application/json" id="dose-data">(.*?)</script>', re.S)
# Un estudio en el que ninguna fuente mueve la tasa del líder: cada brazo recomienda a hubspot casi tanto como B0
# (38 de 40), con efectos distintos para que haya Spearman.
STUDY_STILL = {"SRC:g2.com": 27, "SRC:reddit.com": 29, "SRC:capterra.com": 26, "SRC:nobody.example": 28,
               "PL:placebo-a.com": 29, "PL:placebo-b.com": 29, "P16": 28}


def _app(store, tmp_path, **kw):
    args = dict(_env_file=None, admin_password=PW, product_name="Acme", replay_path=str(tmp_path / "demo.jsonl"))
    args.update(kw)
    return create_app(Settings(**args), store=store, queue=MemoryQueue(), hits=MemoryHits())


@asynccontextmanager
async def _client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _experiment(store, exp=EXP, *, status: str = "done", report: dict | None = None,
                      engine_mode: str = "replay", phase: str | None = None) -> tuple[int, str]:
    """Un experimento con las entradas de `exp`, en `status` y `phase`, con `report` guardado si se da."""
    eid, token = await store.create_experiment(
        query=exp["query"], brand=exp["brand"], brand_aliases=exp.get("brand_aliases", []),
        competitors=exp["competitors"], sources=exp["sources"], engine_mode=engine_mode, model=exp["model"],
        tool_version=exp["tool_version"], est_cost_usd=5.94)
    if report is not None:
        await store.save_report(eid, report)
    if status != "queued" or phase is not None:
        await store.set_status(eid, status, phase=phase)
    return eid, token


async def _one_run(store, eid: int) -> None:
    """Los brazos de la línea base (B0 y SB, 3 corridas) y una corrida ok: el avance es "1 of 3"."""
    await store.ensure_arms(eid, baseline_arms(2, 1))
    await store.finish_run(f"{eid}|B0|0", _result(), [], 0.0)


async def _done(store, exp=EXP, runs: list[dict] | None = None, **kw) -> tuple[int, str]:
    """Un experimento terminado con su reporte, calculado con los alias del experimento, como en el pipeline."""
    aliases = AliasMap.for_experiment(exp["brand"], exp.get("brand_aliases", []), exp["competitors"])
    report = build_report(exp, scenario() if runs is None else runs, aliases=aliases)
    return await _experiment(store, exp, report=report, **kw)


async def _get(store, tmp_path, path: str, **kw) -> httpx.Response:
    async with _client(_app(store, tmp_path, **kw)) as c:
        return await c.get(path)


def _rows(page: str) -> list[str]:
    """El texto de cada fila de tabla de la página: sin etiquetas, con los espacios juntos y sin escapes. Un <wbr>
    (dónde se puede partir un dominio) no es texto: se quita sin dejar espacio."""
    return [html.unescape(" ".join(re.sub(r"<[^>]+>", " ", tr.replace("<wbr>", "")).split()))
            for tr in re.findall(r"<tr>.*?</tr>", page, re.S)]


def _text(page: str) -> str:
    """El texto de la página sin etiquetas ni escapes, con los espacios juntos."""
    return html.unescape(" ".join(re.sub(r"<[^>]+>", "", page).split()))


def _visible(page: str) -> str:
    """Lo que se lee en la página: su texto sin el contenido de los <script> (el JSON de la curva)."""
    return _text(re.sub(r"<script\b.*?</script>", " ", page, flags=re.S))


def _recommend(runs: list[dict], brand: str, ks: dict[str, int]) -> list[dict]:
    """Reescribe los brazos de `ks`: las primeras k corridas de cada uno recomiendan `brand` y las demás, nada."""
    for x in runs:
        if x["code"] in ks:
            x["brands"] = [{"brand": brand, "label": "recommended", "rank": 1}] if x["idx"] < ks[x["code"]] else []
    return runs


def _luminance(color: str) -> float:
    """Luminancia relativa de WCAG 2 de un color "rrggbb"."""
    def channel(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def _contrast(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _dose(page: str) -> dict:
    m = DOSE_DATA.search(page)
    assert m, "no dose data"
    return json.loads(m.group(1))


def _result() -> RunResult:
    return RunResult(text="t", results=[{"url": "https://g2.com/a", "domain": "g2.com"}], cited=[],
                     usage=Usage(10, 5, 1), cost_usd=0.01, stop_reason="end_turn")


# --- el reporte ---

@pytest.mark.db
async def test_report_page_shows_the_report_in_order(store, tmp_path):
    eid, token = await _done(store)
    r = await _get(store, tmp_path, f"/r/{token}")  # sin sesión: el token es el secreto
    assert r.status_code == 200 and r.headers["content-type"] == "text/html; charset=utf-8"
    page = html.unescape(r.text)
    assert "<title>Acme · best crm for agencies?</title>" in page
    assert "Claude Haiku 5.5 via API · 390 runs · 2026-12-12" in page
    assert '<meta name="robots" content="noindex">' in page and '<meta name="referrer" content="no-referrer">' in page
    # Las secciones en el orden del brief: encabezado, titular, marcas, fuentes (y la nota del redondeo), placebos,
    # dosis, frecuencia contra causa, calidad y avisos.
    order = ["<h1>best crm for agencies?</h1>", HEADLINE, "Who Claude recommends", "not retrieved in baseline",
             ROUNDING, PLACEBO_LINE, "What holds up the leader",
             "Of the sources that moved your rate detectably, g2.com had the largest effect",
             "Measurement quality", *NOTICES]
    positions = [page.find(marker) for marker in order]
    assert -1 not in positions and positions == sorted(positions), dict(zip(order, positions))
    assert "Moves your rate" in page
    assert not any(word in page.lower() for word in FORBIDDEN)
    assert (await store.get_experiment(eid))["is_public"] is False  # publicar en el estudio no abre ni cierra el enlace


@pytest.mark.db
async def test_report_page_footer_says_it_is_not_affiliated_with_anthropic(store, tmp_path):
    _, token = await _done(store)
    async with _client(_app(store, tmp_path)) as c:
        page = (await c.get(f"/r/{token}")).text
    assert "Not affiliated with or endorsed by Anthropic or any other AI developer." in page.split("</main>")[1]


def test_the_site_wide_list_indent_does_not_reach_the_quality_alerts():
    """`.card ul` (0,1,1) le ganaba a `.alerts` (0,1,0) y sangraba los avisos 20 px: `.alerts` debe pesar más."""
    css = (WEB_DIR / "static/style.css").read_text()
    assert re.search(r"\.card ul\.alerts\s*\{[^}]*padding:\s*0\s*;", css)


async def test_brands_table_uses_the_typed_names_and_marks_the_roles(store, tmp_path):
    exp = {**EXP, "brand": "Monday", "competitors": ["HubSpot|HubSpot CRM"]}
    _, token = await _done(store, exp)
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    # Ordenadas por la tasa en B0; con búsqueda (B0) y sin búsqueda (SB), con sus intervalos.
    assert "HubSpot Competitor · Leader 95% [83%, 99%] 90% [70%, 97%]" in rows
    assert "Monday You 83% [68%, 91%] 10% [3%, 30%]" in rows
    assert rows.index("HubSpot Competitor · Leader 95% [83%, 99%] 90% [70%, 97%]") < rows.index(
        "Monday You 83% [68%, 91%] 10% [3%, 30%]")


@pytest.mark.db
async def test_a_brand_listed_among_its_own_competitors_is_only_you(store, tmp_path):
    # El formulario no lo impide: la marca sale una vez, con el nombre que escribió el usuario y sin "Competitor".
    _, token = await _done(store, {**EXP, "brand": "Monday", "competitors": ["monday", "HubSpot"]})
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    assert [row for row in rows if row.lower().startswith("monday")] == ["Monday You 83% [68%, 91%] 10% [3%, 30%]"]


@pytest.mark.db
async def test_a_leader_that_is_not_a_competitor_keeps_its_report_name(store, tmp_path):
    _, token = await _done(store, {**EXP, "competitors": []})
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "hubspot Leader 95% [83%, 99%] 90% [70%, 97%]" in rows and "monday You 83% [68%, 91%] 10% [3%, 30%]" in rows


@pytest.mark.db
async def test_sources_table_and_placebo_line(store, tmp_path):
    _, token = await _done(store)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    rows = _rows(page.split("What each source does for your competitors")[0])  # solo la tabla de la marca
    # Tres columnas: la etiqueta va bajo la fuente, junto a su lugar en B0 y con su q debajo (S4: el README promete un
    # q por fuente), para que a 390 px se lean la fuente, la etiqueta y el efecto sin desplazar la tabla.
    assert "Source Rate without it Effect" in rows
    assert [row for row in rows if row.split()[0].endswith((".com", ".example"))] == [
        "g2.com Retrieved in baseline: #1, in 30 of 40 runs Moves your rate q < 0.001 13% −69 pts [−81, −47] pts",
        "capterra.com Retrieved in baseline: #3, in 10 of 40 runs Possible effect q = 0.196 63% −19 pts [−39, +2] pts",
        "reddit.com Retrieved in baseline: #2, in 20 of 40 runs No detectable effect at this sample size q = 1.000 80% "
        "−3 pts [−22, +15] pts",
        "nobody.example not retrieved in baseline No detectable effect at this sample size q = 1.000 83% +1 pt "
        "[−18, +18] pts",
    ]
    assert ("Each label comes with q, the effect's p-value adjusted for testing several sources: "
            "“Moves your rate” needs q below 0.10.") in _visible(page)
    # Un dominio largo se parte solo después de sus puntos, para no ensanchar la tabla en un teléfono.
    assert '<th scope="row">nobody.<wbr>example <span class="sub">' in page
    # La nota del redondeo va justo bajo la tabla: el titular dice "83% to 13%" y la fila, "−69 pts".
    text = html.unescape(page)
    table_end = text.index("</table>", text.index("What blocking each source did"))
    assert table_end < text.index(ROUNDING) < text.index(PLACEBO_LINE)
    assert re.search(r'(src|href|action)="(https?:)?//', page) is None  # ni enlaces a las fuentes ni CDN


@pytest.mark.db
async def test_dose_curve_has_its_data_chart_and_table(store, tmp_path):
    _, token = await _done(store)
    async with _client(_app(store, tmp_path)) as c:
        page = (await c.get(f"/r/{token}")).text
        chart_js = await c.get("/static/vendor/chart.umd.min.js")
        report_js = await c.get("/static/report.js")
    dose = _dose(page)
    assert dose["doses"] == [0, 2, 4, 8, 16]
    assert [(s["label"], s["role"]) for s in dose["series"]] == [("monday (you)", "client"), ("HubSpot (leader)", "leader")]
    assert [p["k"] for p in dose["series"][0]["points"]] == [33, 25, 15, 10, 5]
    assert 'src="/static/vendor/chart.umd.min.js"' in page and 'src="/static/report.js"' in page
    assert '<canvas id="dose-chart"' in page
    assert chart_js.status_code == 200 and "Chart.js v4." in chart_js.text[:200]
    assert report_js.status_code == 200 and "dose-data" in report_js.text
    # Sin JS también se lee: la tabla de puntos y la p de tendencia de cada serie.
    rows = _rows(page)
    assert "0 (baseline) 83% [68%, 91%] 95% [83%, 99%]" in rows
    assert "16 17% [7%, 34%] 67% [49%, 81%]" in rows
    text = _text(page)
    assert "monday (you): trend p < 0.001, q < 0.001" in text and "HubSpot (leader): trend p < 0.001, q < 0.001" in text


@pytest.mark.db
async def test_dose_curve_that_starts_at_p16_says_so(store, tmp_path):
    # Desde el 13 dic cada D{k} se completa con los dominios de P16, que es el punto 0 de la curva.
    runs = scenario()
    filler = [e for i in range(16) for e in (f"x{i}.com", f"www.x{i}.com")]
    for x in runs:
        if x["code"] == "P16":
            x["blocked"] = filler
        elif x["kind"] == "dose" and x["dose"] < 16:
            x["blocked"] = [f"top{x['dose']}.com"] + filler[:2 * (16 - x["dose"])]
    _, token = await _done(store, runs=runs)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    dose = json.loads(html.unescape(DOSE_DATA.search(page).group(1)))
    assert dose["reference"] == "P16" and dose["series"][0]["points"][0]["k"] == 24
    assert any(row.startswith("0 (P16 placebo) 80%") for row in _rows(page))
    assert ("Every point blocks 16 domains: the k most retrieved, topped up with domains Claude didn't retrieve. At "
            "k = 0 it blocks only those (P16, a placebo), so every point sends a block list of the same length."
            ) in _text(page)
    # Un reporte guardado antes del 13 dic no trae "reference": su punto 0 sigue siendo la línea base.
    report = build_report(EXP, scenario(), aliases=AliasMap.for_experiment(EXP["brand"], [], EXP["competitors"]))
    del report["dose"]["reference"]
    _, old = await _experiment(store, EXP, report=report)
    assert any(row.startswith("0 (baseline) 83%") for row in _rows((await _get(store, tmp_path, f"/r/{old}")).text))


@pytest.mark.db
async def test_frequency_against_cause_and_quality(store, tmp_path):
    _, token = await _done(store)
    page = html.unescape((await _get(store, tmp_path, f"/r/{token}")).text)
    # S9: la frase dice entre cuáles elige, las que mueven la tasa, con la llave de /study (R74).
    assert ("Of the sources that moved your rate detectably, g2.com had the largest effect; it was #1 by how often "
            "Claude retrieved it in the baseline. Across the sources Claude retrieved in the baseline, retrieval "
            "frequency and effect size had a Spearman correlation of 0.50.") in " ".join(page.split())
    assert "Replay mode — no API cost" in page and "USD" not in page
    assert "No quality alerts." in page
    assert "<h2>Notes</h2>" not in page  # el reporte no trae notas


@pytest.mark.db
async def test_no_moving_source_still_shows_the_spearman(store, tmp_path):
    # g2.com baja a 22 de 30: ninguna fuente tiene q < 0.10, pero hay 3 fuentes recuperadas en B0 con efectos
    # distintos, así que el Spearman existe (spec 19.4) y se muestra.
    runs = _recommend(scenario(), "monday", {"SRC:g2.com": 22})
    _, token = await _done(store, runs=runs)
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert NONE_MOVED in text
    assert ("No source moved your rate detectably at this sample size. " + SPEARMAN.format("−0.50")) in text
    assert NOTHING_TO_COMPARE not in text


@pytest.mark.db
async def test_the_top_source_was_not_retrieved_in_the_baseline(store, tmp_path):
    # nobody.example (sin lugar en B0) baja a 4 de 30 y g2.com sube a 25: la fuente que más mueve no tiene rango.
    runs = _recommend(scenario(), "monday", {"SRC:g2.com": 25, "SRC:nobody.example": 4})
    _, token = await _done(store, runs=runs)
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "Your recommendation rate fell from 83% to 13% when nobody.example was blocked." in text
    assert ("Of the sources that moved your rate detectably, nobody.example had the largest effect; it was not "
            "retrieved in the baseline. " + SPEARMAN.format("−1.00")) in text


@pytest.mark.db
async def test_one_placebo_and_no_source_arms(store, tmp_path):
    # Solo B0 y un placebo: sin tabla de fuentes (ni su nota del redondeo) y un placebo sin "and".
    runs = [x for x in scenario() if x["code"] in ("B0", "PL:placebo-a.com")]
    _, token = await _done(store, runs=runs)
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "No source arms were run for this question." in text and ROUNDING not in text
    assert (f"{PLACEBO_INTRO} Your rate in them differed from the baseline by +1 pt [−18, +18] pts "
            "(PL:placebo-a.com).") in text
    assert NONE_MOVED in text
    assert f"No source moved your rate detectably at this sample size. {NOTHING_TO_COMPARE}" in text


@pytest.mark.db
async def test_a_placebo_without_ok_runs_shows_no_data(store, tmp_path):
    runs = scenario()
    for x in runs:
        if x["code"] == "P16":
            x.update(status="error", results=None, brands=None)
    _, token = await _done(store, runs=runs)
    text = _text((await _get(store, tmp_path, f"/r/{token}")).text)
    assert (f"{PLACEBO_INTRO} Your rate in them differed from the baseline by +1 pt [−18, +18] pts "
            "(PL:placebo-a.com), +1 pt [−18, +18] pts (PL:placebo-b.com) and no data (P16).") in text


def test_frequency_sentence_branches_name_the_brand_in_study_mode():
    def fvc(top: str | None, rank: int | None, spearman: float | None, why: str | None = None,
            tied: bool = False) -> dict:
        return {"top_causal": top, "top_causal_freq_rank": rank, "top_causal_freq_tied": tied, "spearman": spearman,
                "spearman_none": why}

    none_moved = "No source moved your rate detectably at this sample size. "
    assert freq_vs_cause(fvc(None, None, None, "fewer_than_3")) == none_moved + NOTHING_TO_COMPARE
    assert freq_vs_cause(fvc(None, None, None, "equal_retrieval")) == none_moved + SAME_RETRIEVAL
    assert freq_vs_cause(fvc(None, None, None, "equal_effects")) == none_moved + SAME_EFFECT
    assert freq_vs_cause(fvc(None, None, None, "fewer_than_3"), "HubSpot") == (
        "No source moved HubSpot's rate detectably at this sample size. " + NOTHING_TO_COMPARE)
    assert freq_vs_cause(fvc(None, None, 0.4), "HubSpot") == (
        "No source moved HubSpot's rate detectably at this sample size. " + SPEARMAN.format("0.40"))
    assert freq_vs_cause(fvc("g2.com", 2, None, "fewer_than_3"), "HubSpot") == (
        "Of the sources that moved HubSpot's rate detectably, g2.com had the largest effect; it was #2 by how often "
        "Claude retrieved it in the baseline. " + NOTHING_TO_COMPARE)
    assert freq_vs_cause(fvc("g2.com", 1, None, "equal_retrieval", tied=True), "HubSpot") == (
        "Of the sources that moved HubSpot's rate detectably, g2.com had the largest effect; it was tied for #1 by "
        "how often Claude retrieved it in the baseline. " + SAME_RETRIEVAL)
    assert freq_vs_cause(fvc("g2.com", None, -0.004)) == (
        "Of the sources that moved your rate detectably, g2.com had the largest effect; it was not retrieved in the "
        "baseline. " + SPEARMAN.format("0.00"))


@pytest.mark.db
async def test_rose_headline_and_the_sections_without_data(store, tmp_path):
    # Bloquear x.com sube la tasa: 10 de 40 en B0 y 25 de 30 sin x.com. Sin SB, sin dosis y sin placebos.
    runs = [run("B0", "baseline", i, ["monday"] if i < 10 else [], ["x.com"], dose=0) for i in range(40)]
    runs += [run("SRC:x.com", "source", i, ["monday"] if i < 25 else [], target="x.com", blocked=["x.com"])
             for i in range(30)]
    _, token = await _done(store, {**EXP, "sources": ["x.com"], "competitors": []}, runs)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    assert "Your recommendation rate rose from 25% to 83% when x.com was blocked." in page
    assert [row for row in _rows(page) if row.startswith("monday")] == ["monday You · Leader 25% [14%, 40%] no data"]
    assert "Placebo arms" not in page
    assert "No dose arms were run for this question." in page
    assert "dose-data" not in page and "chart.umd.min.js" not in page


@pytest.mark.db
async def test_brand_absent_from_the_baseline(store, tmp_path):
    _, token = await _done(store, {**EXP, "brand": "Pipedrive"})
    page = html.unescape((await _get(store, tmp_path, f"/r/{token}")).text)
    notice = "Claude did not recommend Pipedrive in the baseline runs."  # la marca como se escribió
    assert NONE_MOVED in page and notice in page and page.index(NONE_MOVED) < page.index(notice)
    # Sin fuente que mueva la tasa y sin Spearman: todos los efectos son 0, y la frase lo dice (S10).
    assert f"No source moved your rate detectably at this sample size. {SAME_EFFECT}" in page
    assert "Spearman" not in page and NOTHING_TO_COMPARE not in page
    assert "fell from" not in page


@pytest.mark.db
@pytest.mark.parametrize("n, rate", [
    (0, 0.0),  # lo que guarda build_report para un brazo sin corridas ok
    (0, None),
    (3, None),  # una tasa None con conteo: la página tampoco la formatea (pct(None) sería un 500)
])
async def test_a_source_arm_without_ok_runs_shows_no_data_and_no_verdict(store, tmp_path, n, rate):
    runs = scenario()
    for i in range(3):
        x = run("SRC:ghost.example", "source", i, [], target="ghost.example", blocked=["ghost.example"])
        x.update(status="error", results=None, brands=None)
        runs.append(x)
    exp = {**EXP, "sources": [*EXP["sources"], "ghost.example"]}
    report = build_report(exp, runs, aliases=AliasMap.for_experiment(exp["brand"], [], exp["competitors"]))
    ghost = next(s for s in report["sources"] if s["source"] == "ghost.example")
    # La etiqueta guardada no cambia (dice "No detectable effect…" de una muestra de 0); la página no la muestra.
    assert ghost["n"] == 0 and ghost["diff"] is None and ghost["label"] == "No detectable effect at this sample size"
    ghost.update(n=n, rate=rate)
    _, token = await _experiment(store, exp, report=report)
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "ghost.example not retrieved in baseline no data no data no data" in rows


@pytest.mark.db
async def test_sources_retrieved_in_every_baseline_run_share_first_place_on_the_page(store, tmp_path):
    # S1: como en la pregunta 1 del día 1, las 5 fuentes del estudio salen en las 60 corridas de B0. La página no
    # presenta el orden alfabético como frecuencia: todas son "#1 (tied)", y el Spearman no existe, con su razón.
    report = _study_ties(dict(zip(DAY1[:5], (22, 20, 23, 15, 21))), [list(DAY1)] * 60)
    _, token = await _experiment(store, {**EXP, "brand": "hubspot", "sources": [], "competitors": []}, report=report)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    sources = [row for row in _rows(page) if row.split()[0] in DAY1]
    assert len(sources) == 5 and all(" Retrieved in baseline: #1 (tied), in 60 of 60 runs " in row for row in sources)
    assert ("fluidcrm.io Retrieved in baseline: #1 (tied), in 60 of 60 runs Moves the leader's rate q = 0.033 50% "
            "−30 pts [−49, −9] pts") in sources
    assert ("Of the sources that moved hubspot's rate detectably, fluidcrm.io had the largest effect; it was tied for "
            "#1 by how often Claude retrieved it in the baseline. " + SAME_RETRIEVAL) in _visible(page)
    assert "Spearman" not in page


@pytest.mark.db
async def test_study_mode_names_the_analyzed_brand(store, tmp_path):
    # Modo estudio: sin marca ni fuentes; el pipeline deja como marca la más recomendada en B0 (aquí ya puesta).
    # En las fuentes del escenario nadie recomienda a hubspot, así que todas mueven su tasa, con el mismo efecto y la
    # misma q: el titular y la frase nombran la más recuperada en B0, g2.com, como la fila de /study (R74).
    _, token = await _done(store, {**EXP, "brand": "hubspot", "sources": [], "competitors": []})
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    text = _visible(page)
    assert "Study mode: the analyzed brand is hubspot, the brand Claude recommended most in the baseline." in text
    assert [row for row in _rows(page) if row.startswith("hubspot")] == ["hubspot Leader 95% [83%, 99%] 90% [70%, 97%]"]
    # Su única serie es la del líder: se llama así y lleva ese papel, que es el que elige el estilo en report.js.
    assert [(s["label"], s["role"]) for s in _dose(page)["series"]] == [("hubspot (leader)", "leader")]
    # Nadie escribió esta marca: ninguna frase dice "your"; nombran la marca analizada.
    assert re.search(r"\byour\b", text, re.I) is None, text
    assert "hubspot's recommendation rate fell from 95% to 0% when g2.com was blocked." in text
    assert ("hubspot's recommendation rate with each source blocked, and the effect: that rate minus hubspot's "
            "baseline rate, in percentage points, with a 95% interval. Each label comes with q, the effect's p-value "
            "adjusted for testing several sources: “Moves the leader's rate” needs q below 0.10.") in text
    assert ("g2.com Retrieved in baseline: #1, in 30 of 40 runs Moves the leader's rate q < 0.001 0% −95 pts "
            "[−99, −79] pts") in _rows(page)
    assert (f"{PLACEBO_INTRO} hubspot's rate in them differed from the baseline by −95 pts [−99, −79] pts "
            "(PL:placebo-a.com), −95 pts [−99, −79] pts (PL:placebo-b.com) and −95 pts [−99, −79] pts (P16).") in text
    assert ("Of the sources that moved hubspot's rate detectably, g2.com had the largest effect; it was #1 by how "
            "often Claude retrieved it in the baseline.") in text
    assert 'class="verdict verdict-moves"' in page  # la clase sigue a la etiqueta guardada


@pytest.mark.db
async def test_study_mode_names_the_brands_tied_with_the_leader(store, tmp_path):
    # S3 (R89): HubSpot y Pipedrive salen en las 60 corridas de B0. Se analiza HubSpot, la primera por orden
    # alfabético (R28), y la página dice el empate en la frase del modo estudio y con una fila para Pipedrive.
    _, token = await _done(store, {**EXP, "brand": "hubspot", "sources": [], "competitors": []}, co_leader_runs())
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    text = _visible(page)
    assert ("Study mode: the analyzed brand is HubSpot, the brand Claude recommended most in the baseline (tied with "
            "Pipedrive).") in text
    rows = _rows(page)
    leader, tied = "HubSpot Leader 100% [94%, 100%] no data", "Pipedrive 100% [94%, 100%] no data"
    assert leader in rows and tied in rows and rows.index(leader) < rows.index(tied)
    assert "HubSpot's recommendation rate fell from 100% to 67% when g2.com was blocked." in text


def test_tied_with_lists_the_brands():
    assert tied_with([]) == ""
    assert tied_with(["Pipedrive"]) == " (tied with Pipedrive)"
    assert tied_with(["Pipedrive", "Zoho"]) == " (tied with Pipedrive and Zoho)"
    assert tied_with(["Pipedrive", "Salesforce", "Zoho"]) == " (tied with Pipedrive, Salesforce and Zoho)"


@pytest.mark.db
async def test_study_mode_uses_a_typed_competitor_name_and_never_says_your(store, tmp_path):
    # Un estudio con un competidor escrito, "HubSpot", que resulta ser el líder: el pipeline guardó la marca
    # normalizada ("hubspot"), pero el nombre escrito gana en todas partes. Ninguna fuente mueve su tasa.
    exp = {**EXP, "brand": "hubspot", "sources": [], "competitors": ["HubSpot"]}
    _, token = await _done(store, exp, _recommend(scenario(), "hubspot", STUDY_STILL))
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    text = _visible(page)
    assert "hubspot" not in text and re.search(r"\byour\b", text, re.I) is None, text
    assert "Study mode: the analyzed brand is HubSpot, the brand Claude recommended most in the baseline." in text
    assert "None of the tested sources moved HubSpot's recommendation rate detectably at this sample size." in text
    assert "HubSpot Leader 95% [83%, 99%] 90% [70%, 97%]" in _rows(page)
    assert (f"{PLACEBO_INTRO} HubSpot's rate in them differed from the baseline by +2 pts [−12, +13] pts "
            "(PL:placebo-a.com), +2 pts [−12, +13] pts (PL:placebo-b.com) and −2 pts [−17, +11] pts (P16).") in text
    assert ("No source moved HubSpot's rate detectably at this sample size. " + SPEARMAN.format("−0.50")) in text
    assert [(s["label"], s["role"]) for s in _dose(page)["series"]] == [("HubSpot (leader)", "leader")]
    assert "HubSpot (leader): trend" in text


@pytest.mark.db
@pytest.mark.parametrize("brand, row, headline", [
    ("Monday", "Monday You 83% [68%, 91%] 10% [3%, 30%]", HEADLINE),
    # Nunca recomendada en B0. Las fuentes las eligió el pipeline (las más recuperadas), no el cliente.
    ("Pipedrive", "Pipedrive You 0% [0%, 9%] 0% [0%, 16%]",
     "None of the tested sources moved your recommendation rate detectably at this sample size."),
])
async def test_a_typed_brand_without_sources_is_the_client_not_a_study(store, tmp_path, brand, row, headline):
    # Sin fuentes el reporte dice mode "study" (se bloquean las 5 más recuperadas en B0), pero la marca la escribió
    # el usuario y no es el líder: la página es la del cliente, sin la frase del modo estudio.
    _, token = await _done(store, {**EXP, "brand": brand, "sources": []})
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    assert "Study mode" not in page
    rows = _rows(page)
    assert row in rows and "HubSpot Competitor · Leader 95% [83%, 99%] 90% [70%, 97%]" in rows
    assert [(s["label"], s["role"]) for s in _dose(page)["series"]] == [
        (f"{brand} (you)", "client"), ("HubSpot (leader)", "leader")]
    text = _text(page)
    assert f"{brand} (you): trend" in text and "HubSpot (leader): trend" in text
    # Las demás frases siguen diciendo "your".
    assert headline in text and NONE_MOVED not in text
    assert f"{PLACEBO_INTRO} Your rate in them differed from the baseline by" in text


@pytest.mark.db
async def test_a_client_that_leads_is_labeled_you_and_leader(store, tmp_path):
    # Sin hubspot en B0, Monday es el líder: una sola serie, con el estilo del cliente.
    runs = scenario()
    for x in runs:
        if x["code"] == "B0":
            x["brands"] = [b for b in x["brands"] if b["brand"] != "hubspot"]
    _, token = await _done(store, {**EXP, "brand": "Monday"}, runs)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    assert "Monday You · Leader 83% [68%, 91%] 10% [3%, 30%]" in _rows(page)
    assert [(s["label"], s["role"]) for s in _dose(page)["series"]] == [("Monday (you, leader)", "client")]
    assert "Domains blocked Monday (you, leader)" in _rows(page)
    assert "Monday (you, leader): trend p < 0.001, q < 0.001" in _text(page)


@pytest.mark.db
async def test_a_study_names_its_brand_as_claude_wrote_it(store, tmp_path):
    # R65: un estudio no escribe marca ni competidores, y el pipeline guarda "hubspot". La página usa la forma que más
    # escribió Claude en las corridas ok de B0: "HubSpot" (2) y no "HubSpot CRM" (1).
    runs = with_raws(scenario(), "hubspot", ["HubSpot", "HubSpot CRM", "HubSpot"])
    _, token = await _done(store, {**EXP, "brand": "hubspot", "sources": [], "competitors": []}, runs)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    text = _visible(page)
    assert "Study mode: the analyzed brand is HubSpot, the brand Claude recommended most in the baseline." in text
    assert "HubSpot's recommendation rate fell from 95% to 0% when g2.com was blocked." in text
    assert "HubSpot Leader 95% [83%, 99%] 90% [70%, 97%]" in _rows(page)
    assert [s["label"] for s in _dose(page)["series"]] == ["HubSpot (leader)"]
    assert "hubspot" not in text and "HubSpot CRM" not in text


@pytest.mark.db
async def test_typed_names_win_over_the_display_and_an_untyped_leader_uses_it(store, tmp_path):
    runs = with_raws(with_raws(scenario(), "hubspot", ["HubSpot CRM"] * 3), "monday", ["monday.com"] * 3)
    _, token = await _done(store, {**EXP, "brand": "Monday", "competitors": []}, runs)
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "HubSpot CRM Leader 95% [83%, 99%] 90% [70%, 97%]" in rows  # nadie escribió al líder
    assert "Monday You 83% [68%, 91%] 10% [3%, 30%]" in rows  # la marca escrita gana
    _, token = await _done(store, {**EXP, "brand": "Monday", "competitors": ["Hubspot"]}, runs)
    rows = _rows((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "Hubspot Competitor · Leader 95% [83%, 99%] 90% [70%, 97%]" in rows  # el competidor escrito gana
    # El límite aceptado de la Task 14: una marca escrita, sin fuentes, que es el líder, se lee como estudio; su
    # nombre escrito difiere del normalizado que guardaría el pipeline, así que gana.
    _, token = await _done(store, {**EXP, "brand": "HubSpot", "sources": [], "competitors": []}, runs)
    text = _visible((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "Study mode: the analyzed brand is HubSpot, the brand Claude recommended most in the baseline." in text
    assert "HubSpot CRM" not in text


@pytest.mark.db
async def test_a_report_saved_without_display_shows_the_normalized_name(store, tmp_path):
    # Un reporte viejo o importado no trae `display`: la página muestra el nombre normalizado.
    exp = {**EXP, "brand": "hubspot", "sources": [], "competitors": []}
    report = build_report(exp, with_raws(scenario(), "hubspot", ["HubSpot"]),
                          aliases=AliasMap.for_experiment("hubspot", [], []))
    for b in report["brands"]:
        del b["display"]
    _, token = await _experiment(store, exp, report=report)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    text = _visible(page)
    assert "Study mode: the analyzed brand is hubspot, the brand Claude recommended most in the baseline." in text
    assert "hubspot Leader 95% [83%, 99%] 90% [70%, 97%]" in _rows(page)


def test_is_study_only_when_the_analyzed_brand_is_the_leader_without_sources():
    def report(brand: str, sources: list[str]) -> dict:
        exp = {**EXP, "brand": brand, "sources": sources}
        return build_report(exp, scenario(), aliases=AliasMap.for_experiment(brand, [], exp["competitors"]))

    assert is_study(report("hubspot", [])) is True  # el pipeline dejó al líder como marca
    assert is_study(report("monday", [])) is False  # mode "study", pero la marca escrita no es el líder
    assert is_study(report("hubspot", ["g2.com"])) is False  # con fuentes es del cliente, aunque sea el líder
    assert is_study(report("!!!", [])) is False  # sin letras ni números se normaliza a "": no hay fila del cliente


@pytest.mark.db
async def test_live_cost_alerts_and_notes(store, tmp_path):
    runs = scenario()
    leaky = next(x for x in runs if x["code"] == "SRC:g2.com")
    leaky["results"] = [{"url": "https://www.g2.com/categories/crm", "domain": "g2.com"}]  # 1 de 30: fuga
    note = "D16 skipped: only 4 domains retrieved in baseline"
    _, token = await _done(store, {**EXP, "notes": [note]}, runs, engine_mode="live")
    page = html.unescape((await _get(store, tmp_path, f"/r/{token}")).text)
    assert "6.44 USD" in page and "Replay mode" not in page  # 390 corridas de 0.0165
    # S10 (b): una fuente puede ser una página, así que la fuga es "a domain or page that arm blocked".
    assert ("Leak in SRC:g2.com: 3% of runs retrieved a domain or page that arm blocked" in page
            and "No quality alerts." not in page)
    assert "3% of the runs in the worst arm still retrieved a domain or page that arm blocked." in page
    assert page.index("Measurement quality") < page.index("<h2>Notes</h2>") < page.index(note) < page.index(NOTICES[0])


@pytest.mark.db
async def test_report_escapes_what_the_user_typed(store, tmp_path):
    exp = {**EXP, "query": "<script>alert(1)</script> best crm?", "brand": "<b>Monday</b>"}
    _, token = await _done(store, exp)  # la marca así escrita nunca sale recomendada: brand_absent
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    assert "<script>alert(1)</script>" not in page and "<b>Monday</b>" not in page
    assert "<title>Acme · &lt;script&gt;alert(1)&lt;/script&gt; best crm?</title>" in page
    assert "Claude did not recommend &lt;b&gt;Monday&lt;/b&gt; in the baseline runs." in page
    assert _dose(page)["series"][0]["label"] == "<b>Monday</b> (you)"  # dentro del JSON, escapado por tojson


# --- experimentos sin terminar y enlaces desconocidos ---

@pytest.mark.db
@pytest.mark.parametrize("status, phase, arms, sentence", [
    # `planned` cuenta solo los brazos ya creados: antes del worker no hay ninguno.
    ("queued", None, False, "This experiment hasn't started yet."),
    # En la línea base solo existen B0 y SB: el total crece después, así que se dice de qué fase es.
    ("running", "baseline", True, "This experiment is still running (baseline: 1 of 3 runs)."),
    ("running", "interventions", True, "This experiment is still running (1 of 3 runs)."),
    # Pausado por un tope de gasto (dinero X1): no corre, así que no dice "still running", ni el tope ni su monto.
    ("paused_budget", "baseline", True, "This experiment is paused and will continue later (baseline: 1 of 3 runs "
                                        "done)."),
    ("paused_budget", "interventions", True, "This experiment is paused and will continue later (1 of 3 runs done)."),
    ("paused_budget", None, False, "This experiment is paused and will continue later."),
    ("error", "baseline", True, "This experiment stopped before finishing (baseline: 1 of 3 runs)."),
    ("error", "interventions", True, "This experiment stopped before finishing (1 of 3 runs)."),
    ("error", None, False, "This experiment stopped before it started."),  # cancelado antes de empezar
])
async def test_unfinished_experiment_shows_only_its_progress(store, tmp_path, status, phase, arms, sentence):
    eid, token = await _experiment(store, status=status, phase=phase)
    if arms:
        await _one_run(store, eid)
    r = await _get(store, tmp_path, f"/r/{token}")
    assert r.status_code == 200 and sentence in _text(r.text)
    assert len(re.findall(r"This experiment", r.text)) == 1
    assert "<title>Acme · best crm for agencies?</title>" in r.text and 'content="noindex"' in r.text
    for body in ("recommendation rate", "Who Claude recommends", "dose-data", "runs.csv", NOTICES[0]):
        assert body not in r.text, body
    if status == "paused_budget":
        text = _text(r.text)
        assert "still running" not in text and re.search(r"\bcaps?\b|USD|budget|spend", text, re.I) is None, text


@pytest.mark.db
async def test_an_error_experiment_with_a_saved_report_still_shows_only_its_progress(store, tmp_path):
    # Cancelado mientras se armaba el reporte: el reporte quedó guardado, pero el experimento no terminó.
    eid, token = await _done(store, status="error", phase="report")
    await _one_run(store, eid)
    page = (await _get(store, tmp_path, f"/r/{token}")).text
    assert "This experiment stopped before finishing (1 of 3 runs)." in page and HEADLINE not in page


@pytest.mark.db
async def test_unknown_token_is_404(store, tmp_path):
    await _done(store)
    async with _client(_app(store, tmp_path)) as c:
        for path in ("/r/not-a-token", "/r/not-a-token/runs.csv", "/r/%00", "/r/a%00b/runs.csv", "/r/" + "x" * 300):
            r = await c.get(path)
            assert r.status_code == 404, path
            assert "Not found." in r.text and 'content="noindex"' in r.text and NO_REFERRER in r.text, path


@pytest.mark.db
async def test_done_without_a_report_is_404(store, tmp_path):
    _, token = await _experiment(store, status="done")
    assert (await _get(store, tmp_path, f"/r/{token}")).status_code == 404


# --- CSV ---

@pytest.mark.db
async def test_runs_csv_is_the_admin_csv(store, tmp_path):
    eid, token = await _done(store)
    src = ArmSpec("SRC:g2.com", "source", ("g2.com", "www.g2.com"), "g2.com", None, True, 1)
    await store.ensure_arms(eid, [*baseline_arms(2, 1), src])
    await store.finish_run(f"{eid}|B0|0", _result(), [{"brand": "monday", "label": "recommended", "rank": 1}], 0.0)
    await store.fail_run(f"{eid}|B0|1", "boom", 0.002)
    async with _client(_app(store, tmp_path)) as c:
        page = (await c.get(f"/r/{token}")).text
        client_csv = await c.get(f"/r/{token}/runs.csv")
        login = await c.get("/admin/login")
        csrf = re.search(r'name="csrf" value="([^"]+)"', login.text).group(1)
        assert (await c.post("/admin/login", data={"password": PW, "csrf": csrf})).status_code == 303
        admin_csv = await c.get(f"/admin/experiments/{eid}/runs.csv")
    assert f'<a href="/r/{token}/runs.csv" rel="nofollow">' in page
    assert client_csv.status_code == 200 and admin_csv.status_code == 200
    assert client_csv.content == admin_csv.content and len(client_csv.text.splitlines()) == 5
    assert client_csv.headers["content-type"] == "text/csv; charset=utf-8"
    assert client_csv.headers["content-disposition"] == 'attachment; filename="runs.csv"'
    assert client_csv.headers["x-robots-tag"] == "noindex, nofollow"  # un buscador no indexa el CSV ni su enlace


@pytest.mark.db
@pytest.mark.parametrize("status, saved_report", [
    ("queued", False), ("running", False), ("paused_budget", False), ("error", False),
    ("error", True),  # con reporte guardado, pero la página no lo muestra
    ("done", False),  # terminado sin reporte: la página es un 404
])
async def test_runs_csv_is_404_unless_the_page_shows_the_report(store, tmp_path, status, saved_report):
    if saved_report:
        eid, token = await _done(store, status=status)
    else:
        eid, token = await _experiment(store, status=status)
    await _one_run(store, eid)  # tiene corridas: lo que cierra el CSV es el estado
    r = await _get(store, tmp_path, f"/r/{token}/runs.csv")
    assert r.status_code == 404 and "Not found." in r.text and NO_REFERRER in r.text
    assert "text/csv" not in r.headers["content-type"]


@pytest.mark.db
async def test_an_imported_report_has_no_runs_csv(store, tmp_path):
    _, token = await _done(store)  # sin corridas, como un reporte importado (R39)
    async with _client(_app(store, tmp_path)) as c:
        page = (await c.get(f"/r/{token}")).text
        r = await c.get(f"/r/{token}/runs.csv")
    assert HEADLINE in page and "runs.csv" not in page
    assert r.status_code == 404 and "Not found." in r.text


# --- la gráfica ---

def test_the_series_colors_have_3_to_1_contrast_with_the_page():
    # WCAG 1.4.11: una línea o un punto de la gráfica necesita 3:1 contra lo que tiene detrás, la tarjeta blanca
    # (--card), y también contra el fondo de la página (--page). La banda lo–hi usa el mismo color, translúcido.
    js = (WEB_DIR / "static" / "report.js").read_text(encoding="utf-8")
    css = (WEB_DIR / "static" / "style.css").read_text(encoding="utf-8")
    backgrounds = [re.search(rf"{var}: #([0-9a-f]{{6}});", css).group(1) for var in ("--card", "--page")]
    for role in ("client", "leader"):
        m = re.search(rf'{role}: {{ color: "#([0-9a-f]{{6}})", band: "rgba\((\d+), (\d+), (\d+), 0\.10\)"', js)
        assert m, role
        color = m.group(1)
        assert tuple(int(color[i:i + 2], 16) for i in (0, 2, 4)) == tuple(int(x) for x in m.group(2, 3, 4)), role
        for bg in backgrounds:
            assert _contrast(color, bg) >= 3.0, (role, color, bg, round(_contrast(color, bg), 2))


@pytest.mark.db
async def test_finished_report_can_be_saved_as_pdf(store, tmp_path):
    """Idea 8 del tablero: un botón que abre el diálogo de imprimir del navegador ("Guardar como PDF"), con su JS en
    un archivo propio (sin JS en línea) y una hoja de impresión que esconde la navegación y el botón mismo."""
    _, token = await _done(store)
    async with _client(_app(store, tmp_path)) as c:
        page = (await c.get(f"/r/{token}")).text
        print_js = await c.get("/static/print.js")
        css = (await c.get("/static/style.css")).text
    assert '<button type="button" id="print-report" class="no-print" hidden>Download PDF</button>' in page
    assert 'src="/static/print.js"' in page and "onclick" not in page
    assert print_js.status_code == 200 and "window.print()" in print_js.text and "print-report" in print_js.text
    assert "@media print" in css and ".no-print" in css


@pytest.mark.db
async def test_unfinished_report_has_no_pdf_button(store, tmp_path):
    eid, token = await _experiment(store, status="running", phase="b0")
    r = await _get(store, tmp_path, f"/r/{token}")
    assert "print-report" not in r.text and "print.js" not in r.text


@pytest.mark.db
async def test_report_shows_what_each_source_does_for_competitors(store, tmp_path):
    """Idea 4 del tablero: debajo de la tabla de la marca, la misma lectura para cada competidor, con su nombre escrito."""
    from tests.test_report import rival_scenario
    exp = {**EXP, "competitors": ["HubSpot", "Pipedrive"]}
    _, token = await _done(store, exp, rival_scenario())
    page = await _get(store, tmp_path, f"/r/{token}")
    text = _visible(page.text)
    assert "What each source does for your competitors" in text
    section = text[text.index("What each source does for your competitors"):text.index("What holds up the leader")]
    assert "HubSpot" in section and "g2.com" in section
    assert "Moves their rate" in section and "Moves your rate" not in section
    assert "Claude did not recommend Pipedrive in the baseline, so there is nothing to remove." in section


@pytest.mark.db
async def test_saved_report_without_rivals_still_renders(store, tmp_path):
    aliases = AliasMap.for_experiment(EXP["brand"], [], EXP["competitors"])
    report = build_report(EXP, scenario(), aliases=aliases)
    del report["rivals"]  # un reporte guardado antes de la idea 4
    _, token = await _experiment(store, EXP, report=report)
    page = await _get(store, tmp_path, f"/r/{token}")
    assert page.status_code == 200 and "for your competitors" not in page.text
