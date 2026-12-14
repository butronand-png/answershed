"""El estudio público de CRMs: la agregación (`app.study.aggregate_study`), la página `/study` y
`scripts/create_study.py`.

La agregación usa el reporte de la Task 9 (`build_report(EXP, scenario(), aliases=AL)`), reportes armados desde sus
corridas con el B0 de 60 del plan (`_five_sources`) para los empates, y reportes armados a mano para los demás
desempates y los datos que faltan. La página y el script usan el Store real de pruebas (`db`), `MemoryQueue` y un
pool de arq falso: nada llama a la API ni encola en Redis.
"""
from __future__ import annotations

import asyncio
import html
import itertools
import json
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
import psycopg
import pytest

import scripts.create_study as create_study
import scripts.import_reports as import_reports
import scripts.launch as launch_mod
from app.config import Settings
from app.extract import AliasMap
from app.pricing import estimate_experiment_cost
from app.queue import MemoryQueue
from app.report import LABEL_MOVES, LABEL_NONE, LABEL_POSSIBLE, build_report
from app.study import aggregate_study, is_study
from app.web.main import WEB_DIR, create_app
from app.web.security import MemoryHits
from app.web.report import freq_vs_cause, headline
from app.web.study import detectable_sentence, histogram, summary_sentences
from tests.conftest import FORBIDDEN, TEST_DSN
from tests.test_report import AL, DAY1, EXP, _study_ties, co_leader_runs, run, scenario, with_raws
from tests.test_web_admin import _app as admin_app, _client as admin_client, csrf, login
from tests.test_web_report import NOTICES, _contrast, _recommend, _rows, _visible

QUERIES = [
    "What's the best CRM for a small marketing agency?",
    "What's the best CRM for startups?",
    "What's the best free CRM for a small business?",
    "What's the best CRM for real estate agents?",
    "What are the best alternatives to Salesforce for a small team?",
    "What are the best HubSpot alternatives?",
    "What's the best CRM for a B2B SaaS sales team?",
    "What's the easiest CRM for a non-technical team?",
    "What's the best CRM for consultants and freelancers?",
    "What's the best open-source CRM?",
]
NOT_AFFILIATED = "Not affiliated with or endorsed by Anthropic or any other AI developer."
# El estudio corre solo en Claude, así que su aviso nombra ese modelo (disclaimer_model, copy-final.md S1).
STUDY_NOTICES = (
    "Measures Claude Haiku 5.5 through the API with web search. It does not measure consumer AI apps, and a result "
    "for one model says little about another.",
    *NOTICES[1:],
)
CAPTION = ("Placebo arms block domains Claude did not retrieve for the question, so their effects show the normal "
           "run-to-run variation.")
NO_STUDY = "No study published yet"
STUDY_DATA = re.compile(r'<script type="application/json" id="study-data">(.*?)</script>', re.S)
DAILY_CAP = ("The daily cap (40.00 USD) will pause the study; resume it after 00:00 UTC or raise MAX_DAILY_USD for "
             "this run.")

# Estudios del escenario de la Task 9 con hubspot, el líder de B0 (38 de 40), como marca analizada. Cada número es en
# cuántas de las 30 corridas del brazo se recomienda a hubspot. En SAME la fuente con mayor efecto es la más recuperada
# en B0 (g2.com, #1); en DIFFERENT es capterra.com (#3) y es detectable; en STILL también es capterra.com, pero su
# efecto (−8 pts) no se detecta con esta muestra; en QUIET vuelve a ser g2.com, y tampoco se detecta (−8 pts).
PLACEBOS = {"PL:placebo-a.com": 29, "PL:placebo-b.com": 29, "P16": 28}
SAME = {"SRC:g2.com": 5, "SRC:capterra.com": 27, "SRC:reddit.com": 29, "SRC:nobody.example": 28, **PLACEBOS}
DIFFERENT = {"SRC:g2.com": 27, "SRC:capterra.com": 5, "SRC:reddit.com": 29, "SRC:nobody.example": 28, **PLACEBOS}
STILL = {"SRC:g2.com": 27, "SRC:capterra.com": 26, "SRC:reddit.com": 29, "SRC:nobody.example": 28, **PLACEBOS}
QUIET = {"SRC:g2.com": 26, "SRC:capterra.com": 27, "SRC:reddit.com": 29, "SRC:nobody.example": 28, **PLACEBOS}
HEADLINE = ("In {}, the source with the largest measured effect on the leader's recommendation rate was not among the "
            "sources Claude retrieved most often.")
# Por qué no se compara una pregunta cuyas fuentes medidas empatan en el conteo de B0 (R88).
TIED_ONE = ("1 question could not be compared: Claude retrieved all its tested sources with a measured effect in the "
            "same number of baseline runs, so frequency can't tell them apart.")
TIED_MANY = ("{} questions could not be compared: in each, Claude retrieved all the tested sources with a measured "
             "effect in the same number of baseline runs, so frequency can't tell them apart.")
NO_DATA = "No question could be compared for lack of data."
NOT_STUDY = ("experiment {} is not a study experiment (created by create_study, with no sources and the baseline leader "
             "as the analyzed brand)")
NOT_LISTED = ("Not listed: only study experiments (created by scripts.create_study, with no sources and the baseline "
              "leader as the analyzed brand) can be listed in the study.")
# El B0 de la pregunta 1 del día 1: las 5 fuentes del estudio salen en las 60 corridas; fluidcrm.io tiene el mayor
# efecto (−30 pts, detectable).
DAY1_KS = dict(zip(DAY1[:5], (22, 20, 23, 15, 21)))
NOISE_REST = "the rest may be run-to-run noise, so compare them with the placebo effects below."
STUDY_EXP = {**EXP, "brand": "hubspot", "sources": [], "competitors": []}  # lo que deja el pipeline (R28)
BINS_TO_ZERO = ["−80", "−70", "−60", "−50", "−40", "−30", "−20", "−10", "0"]


def _study_report(ks: dict[str, int], query: str = QUERIES[0], *, raws: list[str] | None = None, day: int = 12,
                  failed: tuple[str, ...] = ()) -> dict:
    """Un reporte en modo estudio con los conteos de `ks`; `raws`, cómo escribió Claude a hubspot en B0. Los brazos
    de `failed` no tienen corridas ok."""
    runs = _recommend(scenario(), "hubspot", ks)
    if raws:
        with_raws(runs, "hubspot", raws)
    for x in runs:
        if x["code"] in failed:
            x["status"] = "error"
    exp = {**STUDY_EXP, "query": query, "created_at": datetime(2026, 12, day, tzinfo=timezone.utc)}
    return build_report(exp, runs, aliases=AliasMap.for_experiment("hubspot", [], []))


def _five_sources(ks: dict[str, int], *, failed: tuple[str, ...] = ()) -> dict:
    """Un reporte del estudio armado desde sus corridas con `build_report`, con el B0 de 60 corridas del plan: hubspot,
    el líder, sale en 48. Las fuentes de `ks` son las 5 que Claude recuperó más en B0, en ese orden (la primera es la
    #1). Cada una se bloquea en 30 corridas y hubspot sale en las primeras `ks[fuente]`, así que su efecto es
    k/30 − 48/60. Las de `failed` no tienen corridas ok."""
    runs = [run("B0", "baseline", i, ["hubspot"] if i < 48 else [], [s for j, s in enumerate(ks) if i < 60 - 5 * j],
                dose=0) for i in range(60)]
    for source, k in ks.items():
        for i in range(30):
            x = run(f"SRC:{source}", "source", i, ["hubspot"] if i < k else [], target=source, blocked=[source])
            x["status"] = "error" if source in failed else "ok"
            runs.append(x)
    return build_report(STUDY_EXP, runs, aliases=AliasMap.for_experiment("hubspot", [], []))


def _not_studies() -> list[dict]:
    """Dos reportes que no son del estudio (`is_study`), de días que el estudio no tiene: uno del cliente, con sus
    fuentes, y uno sin fuentes con una marca escrita que no es el líder (modo "study", pero la marca analizada es
    monday y el líder de B0 es hubspot)."""
    client = {**EXP, "query": "What's the best CRM for my agency?",
              "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}
    typed = {**EXP, "query": "What's the best CRM like Monday?", "sources": [],
             "created_at": datetime(2026, 12, 2, tzinfo=timezone.utc)}
    return [build_report(client, scenario(), aliases=AL), build_report(typed, scenario(), aliases=AL)]


def _source(name: str, rank: int | None, diff: float | None, q: float | None, label: str = LABEL_NONE) -> dict:
    """Una fuente con su lugar en B0 sin empates: la #1 salió en 60 corridas, la #2 en 55, y así; sin lugar, en 0."""
    return {"source": name, "freq_rank": rank, "freq_tied": False, "b0_runs": 0 if rank is None else 65 - 5 * rank,
            "diff": diff, "q": q, "label": label}


def _report(sources: list[dict], *, placebos: tuple = (), brand: str = "hubspot", brands: list[dict] | None = None,
            spearman: float | None = None) -> dict:
    """Un reporte con solo lo que lee la agregación."""
    return {"query": "best crm?", "brand": brand, "brands": [{"brand": brand}] if brands is None else brands,
            "leader_ties": [], "n_b0": 60, "sources": sources,
            "placebos": [{"arm": f"PL:{i}", "diff": d} for i, d in enumerate(placebos)],
            "freq_vs_causal": {"spearman": spearman}}


# --- la agregación ---

def test_the_task9_report_twice_has_the_same_top_source_in_both_questions():
    report = build_report(EXP, scenario(), aliases=AL)
    study = aggregate_study([report, build_report(EXP, scenario(), aliases=AL)])
    assert study["n_queries"] == 2
    assert len(study["real_effects"]) == 4 + 4 and len(study["placebo_effects"]) == 3 + 3
    assert study["real_effects"] == [s["diff"] for s in report["sources"]] * 2  # en orden, reporte por reporte
    assert study["share_top_differs"] == 0.0
    assert (study["n_compared"], study["n_top_differs"], study["n_top_detectable"]) == (2, 0, 2)
    row = study["rows"][0]
    assert (row["query"], row["brand"], row["brand_display"]) == (EXP["query"], "monday", "monday")
    assert (row["most_retrieved"], row["top_by_effect"], row["top_by_effect_freq_rank"]) == (["g2.com"], "g2.com", 1)
    assert (row["most_retrieved_runs"], row["n_b0"], row["top_by_effect_b0_runs"], row["comparison"]) == (
        30, 40, 30, "compared")
    assert row["top_by_effect_label"] == LABEL_MOVES and row["top_by_effect_freq_tied"] is False
    assert row["max_effect"] == pytest.approx(-0.6917, abs=1e-4)  # con signo: bloquear g2.com baja la tasa
    assert row["spearman"] == pytest.approx(0.5)


def test_with_the_main_source_changed_half_the_questions_differ():
    # En el segundo reporte la fuente de mayor efecto pasa de g2.com (#1 en B0) a capterra.com (#3).
    changed = build_report(EXP, _recommend(scenario(), "monday", {"SRC:g2.com": 25, "SRC:capterra.com": 4}),
                           aliases=AL)
    study = aggregate_study([build_report(EXP, scenario(), aliases=AL), changed])
    assert study["n_queries"] == 2 and len(study["real_effects"]) == 4 + 4
    assert study["share_top_differs"] == 0.5
    assert (study["n_compared"], study["n_top_differs"], study["n_top_detectable"]) == (2, 1, 2)
    row = study["rows"][1]
    assert (row["most_retrieved"], row["top_by_effect"], row["top_by_effect_freq_rank"]) == (
        ["g2.com"], "capterra.com", 3)
    assert row["max_effect"] == pytest.approx(4 / 30 - 33 / 40) and row["top_by_effect_label"] == LABEL_MOVES


def test_the_largest_effect_breaks_ties_by_the_smaller_q_then_by_rank_then_by_name():
    tied = [_source("b.com", 2, -0.30, 0.20), _source("c.com", 3, 0.30, 0.05, LABEL_MOVES),
            _source("a.com", 1, 0.1, 0.5)]
    row = aggregate_study([_report(tied)])["rows"][0]
    assert (row["top_by_effect"], row["max_effect"], row["top_by_effect_label"]) == ("c.com", 0.30, LABEL_MOVES)
    # Con la misma q gana la más recuperada en B0 aunque su nombre vaya después; una sin lugar en B0 va al final.
    same_q = [_source("a.com", None, 0.30, 0.05), _source("b.com", 3, -0.30, 0.05), _source("c.com", 2, 0.30, 0.05)]
    assert aggregate_study([_report(same_q)])["rows"][0]["top_by_effect"] == "c.com"
    unranked = [_source("b.com", None, -0.30, 0.05), _source("a.com", None, 0.30, 0.05)]  # ninguna con lugar: nombre
    assert aggregate_study([_report(unranked)])["rows"][0]["top_by_effect"] == "a.com"
    no_q = [_source("a.com", 1, 0.30, None), _source("z.com", 2, -0.30, 0.95)]  # sin q cuenta como 2
    row = aggregate_study([_report(no_q)])["rows"][0]
    assert (row["top_by_effect"], row["top_by_effect_freq_rank"], row["max_effect"]) == ("z.com", 2, -0.30)


def test_when_the_most_retrieved_source_ties_the_largest_effect_the_question_does_not_differ():
    # B0 48/60; g2.com (#1) y capterra.com (#3) con 15 de 30: el mismo efecto (−30 pts) y la misma q. Gana la más
    # recuperada, así que la fila muestra g2.com y la pregunta no cuenta como distinta (el nombre no decide).
    report = _five_sources({"g2.com": 15, "reddit.com": 24, "capterra.com": 15, "forbes.com": 25, "zapier.com": 23})
    s = {x["source"]: x for x in report["sources"]}
    assert (s["g2.com"]["diff"], s["g2.com"]["q"]) == (s["capterra.com"]["diff"], s["capterra.com"]["q"])
    study = aggregate_study([report])
    row = study["rows"][0]
    assert (row["most_retrieved"], row["top_by_effect"], row["top_by_effect_freq_rank"]) == (["g2.com"], "g2.com", 1)
    assert row["max_effect"] == pytest.approx(-0.30) and row["top_by_effect_label"] == LABEL_MOVES
    assert (study["n_compared"], study["n_top_differs"], study["share_top_differs"]) == (1, 0, 0.0)


def test_a_tie_of_opposite_sign_goes_to_the_smaller_q_then_to_the_rank_not_to_the_last_bit():
    # k/30 − 48/60 con signo contrario: el mismo efecto en puntos, pero los flotantes difieren en el último bit.
    # Con 18 y 30 de 30, zapier.com (#3) tiene la menor q y gana aunque su |diff| en flotantes sea el menor, su lugar
    # peor y su nombre vaya después.
    by_q = _five_sources({"g2.com": 18, "reddit.com": 24, "zapier.com": 30, "forbes.com": 24, "capterra.com": 25})
    s = {x["source"]: x for x in by_q["sources"]}
    assert (s["g2.com"]["diff"], s["zapier.com"]["diff"]) == (18 / 30 - 48 / 60, 30 / 30 - 48 / 60)
    assert abs(s["g2.com"]["diff"]) > abs(s["zapier.com"]["diff"]) and s["zapier.com"]["q"] < s["g2.com"]["q"]
    study = aggregate_study([by_q])
    row = study["rows"][0]
    assert (row["top_by_effect"], row["top_by_effect_freq_rank"], row["top_by_effect_label"]) == (
        "zapier.com", 3, LABEL_MOVES)
    assert row["max_effect"] == pytest.approx(0.20) and study["n_top_differs"] == 1
    # Con 26 y 22 de 30 las dos q son 1.0: decide el lugar, y g2.com (#1) gana aunque su |diff| en flotantes sea el
    # menor y su nombre vaya después del de capterra.com.
    by_rank = _five_sources({"g2.com": 26, "reddit.com": 24, "capterra.com": 22, "forbes.com": 24, "zapier.com": 25})
    s = {x["source"]: x for x in by_rank["sources"]}
    assert (s["g2.com"]["diff"], s["capterra.com"]["diff"]) == (26 / 30 - 48 / 60, 22 / 30 - 48 / 60)
    assert abs(s["capterra.com"]["diff"]) > abs(s["g2.com"]["diff"]) and s["capterra.com"]["q"] == s["g2.com"]["q"]
    study = aggregate_study([by_rank])
    assert (study["rows"][0]["top_by_effect"], study["n_compared"], study["n_top_differs"]) == ("g2.com", 1, 0)


def test_the_report_and_the_study_row_name_the_same_largest_effect():
    # R74: el empate de R69. g2.com (la más recuperada: 60 corridas) y capterra.com (50) bajan a 15 de 30 contra 48
    # de 60 en B0: el mismo efecto (−30 pts) y la misma q. La fila de /study y el reporte enlazado (top_causal, el
    # titular y la frase) nombran la misma fuente, g2.com, porque comparten la llave (`app.report.effect_key`).
    report = _five_sources({"g2.com": 15, "reddit.com": 24, "capterra.com": 15, "forbes.com": 25, "zapier.com": 23})
    row = aggregate_study([report])["rows"][0]
    assert report["freq_vs_causal"]["top_causal"] == row["top_by_effect"] == "g2.com"
    assert headline(report, "HubSpot") == (
        "HubSpot's recommendation rate fell from 80% to 50% when g2.com was blocked.")
    assert freq_vs_cause(report["freq_vs_causal"], "HubSpot").startswith(
        "Of the sources that moved HubSpot's rate detectably, g2.com had the largest effect; it was #1 by how often")


def test_whenever_the_largest_effect_is_detectable_the_report_names_the_same_source():
    # La misma llave en los dos lados. Si la fila de /study lleva "Moves your rate", el reporte nombra esa fuente; si
    # no, el reporte elige solo entre las que mueven la tasa (S9) y la frase lo dice.
    names = ("g2.com", "reddit.com", "capterra.com", "forbes.com", "zapier.com")
    detectable = 0
    for ks in itertools.product((15, 18, 30), repeat=3):
        report = _five_sources(dict(zip(names, (*ks, 18, 24))))
        row = aggregate_study([report])["rows"][0]
        if row["top_by_effect_label"] == LABEL_MOVES:
            detectable += 1
            assert report["freq_vs_causal"]["top_causal"] == row["top_by_effect"], ks
    assert detectable >= 20  # casi todas: el barrido sí ejerce los empates de −30 y de ±20 puntos


def test_a_question_whose_most_retrieved_source_has_no_effect_is_listed_but_not_compared():
    # El brazo de g2.com (#1) no tuvo corridas ok: no se sabe si su efecto sería el mayor. La fila muestra el mayor
    # efecto medido (capterra.com, detectable), pero la pregunta queda fuera de m y de k.
    no_first = _five_sources({"g2.com": 15, "reddit.com": 24, "capterra.com": 15, "forbes.com": 25, "zapier.com": 23},
                             failed=("g2.com",))
    study = aggregate_study([no_first, _study_report(SAME)])
    row = study["rows"][0]
    assert (row["most_retrieved"], row["top_by_effect"], row["top_by_effect_freq_rank"], row["comparison"]) == (
        ["g2.com"], "capterra.com", 3, "no_data")
    assert row["top_by_effect_label"] == LABEL_MOVES and row["max_effect"] == pytest.approx(-0.30)
    assert (study["n_queries"], study["n_compared"], study["n_top_differs"], study["share_top_differs"]) == (
        2, 1, 0, 0.0)
    assert (study["n_top_detectable"], study["n_differs_detectable"]) == (1, 0)
    alone = aggregate_study([no_first])
    assert (alone["n_compared"], alone["n_top_differs"], alone["share_top_differs"]) == (0, 0, None)


def test_the_most_retrieved_source_is_the_lowest_rank_not_the_first_listed():
    # El reporte ordena sus fuentes por q, así que la #1 por frecuencia puede ir al final.
    sources = [_source("c.com", 3, -0.5, 0.01, LABEL_MOVES), _source("b.com", None, 0.2, 0.4, LABEL_POSSIBLE),
               _source("a.com", 1, 0.0, 0.9)]
    row = aggregate_study([_report(sources)])["rows"][0]
    assert (row["most_retrieved"], row["top_by_effect"], row["top_by_effect_freq_rank"]) == (["a.com"], "c.com", 3)


def test_missing_values_are_none_and_stay_out_of_the_share():
    reports = [
        _report([_source("a.com", 1, -0.4, 0.01, LABEL_MOVES), _source("b.com", 2, 0.1, 0.3)], spearman=0.2),
        _report([_source("a.com", 2, None, None), _source("b.com", None, None, None)]),  # ningún brazo con datos
        _report([_source("x.com", None, -0.2, 0.3, LABEL_POSSIBLE)]),  # ninguna fuente recuperada en B0
        _report([]),
    ]
    study = aggregate_study(reports)
    rows = study["rows"]
    assert rows[0]["spearman"] == 0.2 and rows[1]["spearman"] is None
    assert rows[1]["most_retrieved"] == ["a.com"]
    assert [rows[1][k] for k in ("top_by_effect", "top_by_effect_freq_rank", "top_by_effect_label", "max_effect")] == [
        None, None, None, None]
    assert (rows[2]["most_retrieved"], rows[2]["top_by_effect"], rows[2]["top_by_effect_freq_rank"]) == (
        [], "x.com", None)
    assert (rows[3]["most_retrieved"], rows[3]["top_by_effect"]) == ([], None)
    assert [r["comparison"] for r in rows] == ["compared", "no_data", "no_data", "no_data"]
    assert study["real_effects"] == [-0.4, 0.1, -0.2]
    assert (study["n_compared"], study["n_top_differs"], study["n_top_detectable"]) == (1, 0, 1)
    assert study["share_top_differs"] == 0.0
    assert aggregate_study(reports[1:])["share_top_differs"] is None  # ninguna pregunta tiene los dos valores
    assert aggregate_study([]) == {"n_queries": 0, "rows": [], "real_effects": [], "placebo_effects": [],
                                   "share_top_differs": None, "n_compared": 0, "n_top_differs": 0, "n_tied": 0,
                                   "n_top_detectable": 0, "n_differs_detectable": 0}


def test_a_question_whose_tested_sources_all_tie_in_retrieval_is_listed_but_not_compared():
    # S1 (R88): las 5 fuentes salen en las 60 corridas de B0, así que la frecuencia no distingue a ninguna. La pregunta
    # no entra en m ni en k, aunque el mayor efecto sea de fluidcrm.io, la cuarta por orden alfabético.
    study = aggregate_study([_study_ties(DAY1_KS, [list(DAY1)] * 60)])
    row = study["rows"][0]
    assert row["most_retrieved"] == list(DAY1[:5]) and (row["most_retrieved_runs"], row["n_b0"]) == (60, 60)
    assert (row["top_by_effect"], row["top_by_effect_freq_rank"], row["top_by_effect_freq_tied"]) == (
        "fluidcrm.io", 1, True)
    assert row["comparison"] == "tied" and row["top_by_effect_label"] == LABEL_MOVES
    assert (study["n_compared"], study["n_top_differs"], study["n_tied"], study["share_top_differs"]) == (0, 0, 1, None)
    assert summary_sentences(study) == [TIED_ONE]


def test_a_largest_effect_tied_for_the_most_retrieved_does_not_differ():
    # a.com y b.com salen en las 60 corridas de B0; c, d y e en menos. El mayor efecto es de b.com, empatada en la cima:
    # la pregunta se compara y no difiere (antes a.com era "la más recuperada" solo por su nombre).
    names = ("a.com", "b.com", "c.com", "d.com", "e.com")
    b0 = [[d for d, m in zip(names, (60, 60, 50, 45, 40)) if i < m] for i in range(60)]
    study = aggregate_study([_study_ties(dict(zip(names, (24, 15, 24, 25, 23))), b0)])
    row = study["rows"][0]
    assert (row["most_retrieved"], row["most_retrieved_runs"], row["comparison"]) == (
        ["a.com", "b.com"], 60, "compared")
    assert (row["top_by_effect"], row["top_by_effect_freq_rank"], row["top_by_effect_freq_tied"]) == ("b.com", 1, True)
    assert (study["n_compared"], study["n_top_differs"], study["n_tied"]) == (1, 0, 0)
    # Con la cima estricta el camino normal sigue igual: c.com, la tercera, tiene el mayor efecto y difiere.
    study = aggregate_study([_study_ties(dict(zip(names, (24, 24, 15, 25, 23))), b0)])
    assert (study["rows"][0]["top_by_effect"], study["n_compared"], study["n_top_differs"]) == ("c.com", 1, 1)
    b0 = [[d for d, m in zip(names, (60, 55, 50, 45, 40)) if i < m] for i in range(60)]
    study = aggregate_study([_study_ties(dict(zip(names, (24, 15, 24, 25, 23))), b0)])
    assert (study["rows"][0]["most_retrieved"], study["rows"][0]["top_by_effect"], study["n_top_differs"]) == (
        ["a.com"], "b.com", 1)


def test_a_question_with_a_single_measured_source_is_not_compared():
    # Con una sola fuente medida no hay con qué compararla: la pregunta queda fuera de m, por falta de datos.
    one = _report([_source("a.com", 1, -0.4, 0.01, LABEL_MOVES), _source("b.com", 2, None, None)])
    study = aggregate_study([one])
    assert (study["rows"][0]["comparison"], study["n_compared"], study["n_tied"]) == ("no_data", 0, 0)
    assert summary_sentences(study) == [NO_DATA]


def test_the_summary_says_why_the_other_questions_could_not_be_compared():
    tied = _study_ties(DAY1_KS, [list(DAY1)] * 60)
    no_first = _study_report(DIFFERENT, failed=("SRC:g2.com",))  # la más recuperada sin corridas ok
    study = aggregate_study([_study_report(SAME), tied, no_first, tied])
    assert (study["n_queries"], study["n_compared"], study["n_tied"]) == (4, 1, 2)
    assert summary_sentences(study) == [
        HEADLINE.format("0 of 1 question"), "That effect was detectable at this sample size.", TIED_MANY.format(2),
        "The remaining 1 question could not be compared for lack of data."]
    # Sin ninguna comparada, la de los empates va primero; si solo faltan datos, una sola frase.
    assert summary_sentences(aggregate_study([tied, no_first])) == [
        TIED_ONE, "The remaining 1 question could not be compared for lack of data."]
    assert summary_sentences(aggregate_study([tied, tied])) == [TIED_MANY.format(2)]
    assert summary_sentences(aggregate_study([no_first])) == [NO_DATA]


def test_placebo_effects_skip_arms_without_data():
    study = aggregate_study([_report([], placebos=(0.02, None, -0.05)), _report([], placebos=(0.1,))])
    assert study["placebo_effects"] == [0.02, -0.05, 0.1]


def test_a_row_names_its_brand_as_claude_wrote_it():
    # R65: "HubSpot" dos veces y "HubSpot CRM" una en las corridas ok de B0.
    row = aggregate_study([_study_report(SAME, raws=["HubSpot", "HubSpot CRM", "HubSpot"])])["rows"][0]
    assert (row["brand"], row["brand_display"]) == ("hubspot", "HubSpot")


def test_a_row_names_the_brands_tied_with_the_leader():
    # S3 (R89): HubSpot y Pipedrive empatan en B0; la fila analiza HubSpot y nombra a Pipedrive como Claude lo
    # escribió. Un reporte sin empate deja la lista vacía.
    report = build_report(STUDY_EXP, co_leader_runs(), aliases=AliasMap.for_experiment("hubspot", [], []))
    row = aggregate_study([report])["rows"][0]
    assert (row["brand"], row["brand_display"], row["leader_ties"]) == ("hubspot", "HubSpot", ["Pipedrive"])
    assert aggregate_study([_study_report(SAME)])["rows"][0]["leader_ties"] == []


def test_brand_display_falls_back_to_the_report_brand():
    saved_without = _report([], brands=[{"brand": "hubspot"}])  # reporte viejo o importado
    empty = _report([], brands=[{"brand": "hubspot", "display": ""}])
    no_row = _report([], brands=[])
    other = _report([], brands=[{"brand": "salesforce", "display": "Salesforce"},
                                {"brand": "hubspot", "display": "HubSpot"}])
    rows = aggregate_study([saved_without, empty, no_row, other])["rows"]
    assert [r["brand_display"] for r in rows] == ["hubspot", "hubspot", "hubspot", "HubSpot"]


# --- las frases y el histograma ---

@pytest.mark.parametrize("j, m, sentence", [
    (1, 1, "That effect was detectable at this sample size."),
    (0, 1, "That effect was not detectable at this sample size; it may be run-to-run noise, so compare it with the "
           "placebo effects below."),
    (0, 10, "None of these 10 largest effects were detectable at this sample size; they may be run-to-run noise, so "
            "compare them with the placebo effects below."),
    (1, 10, "1 of these 10 largest effects was detectable at this sample size; the rest may be run-to-run noise, so "
            "compare them with the placebo effects below."),
    (3, 10, "3 of these 10 largest effects were detectable at this sample size; the rest may be run-to-run noise, so "
            "compare them with the placebo effects below."),
    (10, 10, "All of these 10 largest effects were detectable at this sample size."),
])
def test_the_detectable_sentence(j, m, sentence):
    assert detectable_sentence(j, m) == sentence


def test_the_summary_counts_the_questions_behind_the_share():
    # La segunda frase cuenta, de las k preguntas que difieren, en cuántas se detecta el mayor efecto: SAME no difiere,
    # así que su efecto detectable no cuenta; de DIFFERENT y STILL solo se detecta el de DIFFERENT. Las 3 se comparan
    # (m == n_queries): no hay tercera frase.
    study = aggregate_study([_study_report(SAME), _study_report(DIFFERENT), _study_report(STILL)])
    assert (study["n_compared"], study["n_top_differs"], study["n_top_detectable"], study["n_differs_detectable"]) == (
        3, 2, 2, 1)
    assert summary_sentences(study) == [
        HEADLINE.format("2 of 3 questions"),
        f"1 of these 2 largest effects was detectable at this sample size; {NOISE_REST}",
    ]
    assert summary_sentences(aggregate_study([_study_report(SAME)])) == [
        HEADLINE.format("0 of 1 question"), "That effect was detectable at this sample size."]
    nothing = aggregate_study([_report([_source("x.com", None, -0.3, 0.01, LABEL_MOVES)])])
    assert summary_sentences(nothing) == [NO_DATA]


def test_when_no_question_differs_the_second_sentence_counts_the_compared_ones():
    # k == 0: la segunda frase cuenta sobre las m preguntas comparadas (SAME se detecta, QUIET no).
    study = aggregate_study([_study_report(SAME), _study_report(QUIET)])
    assert (study["n_compared"], study["n_top_differs"], study["n_top_detectable"], study["n_differs_detectable"]) == (
        2, 0, 1, 0)
    assert summary_sentences(study) == [
        HEADLINE.format("0 of 2 questions"),
        f"1 of these 2 largest effects was detectable at this sample size; {NOISE_REST}",
    ]


def test_the_questions_that_could_not_be_compared_get_a_third_sentence():
    no_first = _study_report(DIFFERENT, failed=("SRC:g2.com",))  # la #1 sin corridas ok
    one = aggregate_study([_study_report(SAME), _study_report(DIFFERENT), no_first])
    assert summary_sentences(one) == [
        HEADLINE.format("1 of 2 questions"), "That effect was detectable at this sample size.",
        "The remaining 1 question could not be compared for lack of data."]
    two = aggregate_study([_study_report(SAME), no_first, _report([])])  # la última sin fuentes
    assert summary_sentences(two) == [
        HEADLINE.format("0 of 1 question"), "That effect was detectable at this sample size.",
        "The remaining 2 questions could not be compared for lack of data."]


def test_histogram_bins_are_ten_points_wide_and_centered_on_zero():
    # Los efectos se cuentan en puntos enteros, con el redondeo de `pts`: −4 a +4 es 0, +5 a +14 es +10, y así.
    h = histogram([0.04, -0.04, 0.05, -0.05, 0.15, 1.0, -1.0], [0.0])
    ticks = [b["tick"] for b in h["bins"]]
    assert ticks == ["−100", *(f"−{c}" for c in range(90, 0, -10)), "0", *(f"+{c}" for c in range(10, 101, 10))]
    ranges = {b["tick"]: b["range"] for b in h["bins"]}
    assert (ranges["−100"], ranges["−10"], ranges["0"], ranges["+10"], ranges["+20"], ranges["+100"]) == (
        "−100 to −95", "−14 to −5", "−4 to +4", "+5 to +14", "+15 to +24", "+95 to +100")
    real, placebo = h["series"]
    counts = dict(zip(ticks, real["counts"]))
    assert {t: k for t, k in counts.items() if k} == {"−100": 1, "−10": 1, "0": 2, "+10": 1, "+20": 1, "+100": 1}
    assert (real["key"], real["n"], placebo["key"], placebo["n"]) == ("real", 7, "placebo", 1)
    assert real["shares"][ticks.index("0")] == pytest.approx(2 / 7) and placebo["counts"][ticks.index("0")] == 1
    assert (real["legend"], placebo["legend"]) == ("Tested sources (7 effects)", "Placebos (1 effect)")


def test_histogram_spans_only_the_bins_with_effects_and_zero():
    assert [b["tick"] for b in histogram([-0.3], [])["bins"]] == ["−30", "−20", "−10", "0"]
    h = histogram([0.25], [-0.01])
    assert [b["tick"] for b in h["bins"]] == ["0", "+10", "+20", "+30"]
    assert h["series"][1]["counts"] == [1, 0, 0, 0]
    empty = histogram([0.1], [])["series"][1]  # sin placebos: proporciones en 0, nunca una división entre 0
    assert (empty["n"], empty["counts"], empty["shares"]) == (0, [0, 0], [0.0, 0.0])
    assert histogram([], []) is None


# --- la página /study ---

def _app(store, tmp_path):
    settings = Settings(_env_file=None, product_name="Acme", replay_path=str(tmp_path / "demo.jsonl"))
    return create_app(settings, store=store, queue=MemoryQueue(), hits=MemoryHits())


@asynccontextmanager
async def _client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _get(store, tmp_path, path: str = "/study") -> httpx.Response:
    async with _client(_app(store, tmp_path)) as c:
        return await c.get(path)


async def _experiment(store, report: dict | None = None, *, status: str = "done", public: bool = False,
                      day: int = 13) -> tuple[int, str]:
    """Un experimento del estudio (sin marca escrita ni fuentes, creado por create_study: `public_study`) con `report`
    guardado, terminado el `day` de diciembre."""
    eid, token = await store.create_experiment(
        query=report["query"] if report else QUERIES[1], brand=report["brand"] if report else None,
        brand_aliases=[], competitors=[], sources=[], engine_mode="replay", model="claude-haiku-5-5",
        tool_version="web_search_20260318", est_cost_usd=estimate_experiment_cost(0), public_study=True)
    if report is not None:
        await store.save_report(eid, report)
    await store.set_public(eid, public)
    if status != "queued":
        await store.set_status(eid, status)
    await store._execute("UPDATE experiment SET finished_at = %s WHERE id = %s",
                         (datetime(2026, 12, day, 12, tzinfo=timezone.utc), eid))
    return eid, token


def _assert_public_page(page: str) -> None:
    low = page.lower()
    assert not [w for w in FORBIDDEN if w in low]
    assert "<title>CRM study · Acme</title>" in page and '<a href="/study">CRM study</a>' in page
    assert NOT_AFFILIATED in page.split("</main>")[1]


def _study_data(page: str) -> dict:
    m = STUDY_DATA.search(page)
    assert m, "no study data"
    return json.loads(m.group(1))


@pytest.mark.db
async def test_without_public_finished_experiments_the_page_says_no_study_yet(store, tmp_path):
    # Ni uno listado sin terminar ni uno terminado sin listar cuentan.
    await _experiment(store, _study_report(SAME), status="running", public=True)
    await _experiment(store, _study_report(DIFFERENT, QUERIES[1]), public=False)
    r = await _get(store, tmp_path)
    assert r.status_code == 200 and NO_STUDY in r.text
    _assert_public_page(r.text)
    assert QUERIES[0] not in html.unescape(r.text) and QUERIES[1] not in html.unescape(r.text)
    assert "study-data" not in r.text and "chart.umd.min.js" not in r.text and "study.js" not in r.text


@pytest.mark.db
async def test_one_public_experiment_shows_its_question_and_links_its_report(store, tmp_path):
    _, token = await _experiment(store, _study_report(SAME, raws=["HubSpot", "HubSpot CRM", "HubSpot"]), public=True)
    await _experiment(store, _study_report(DIFFERENT, QUERIES[1]), public=False)  # terminado pero sin listar
    r = await _get(store, tmp_path)
    page = r.text
    assert r.status_code == 200 and NO_STUDY not in page
    _assert_public_page(page)
    text = _visible(page)
    assert f'<a href="/r/{token}">{QUERIES[0]}</a>' in html.unescape(page) and QUERIES[1] not in text
    assert "Claude Haiku 5.5 via API · 1 question · 2026-12-12" in text
    rows = _rows(page)
    assert "Question Source with the largest effect Effect" in rows
    assert (f"{QUERIES[0]} Leader: HubSpot Most retrieved: g2.com, in 30 of 40 baseline runs Spearman: 0.50 g2.com "
            "Retrieved in baseline: #1, in 30 of 40 runs Moves the leader's rate −78 pts") in rows
    assert 'class="verdict verdict-moves"' in page
    assert ("In 0 of 1 question, the source with the largest measured effect on the leader's recommendation rate was "
            "not among the sources Claude retrieved most often. That effect was detectable at this sample size."
            ) in text
    # El histograma: el JSON para la gráfica y la misma tabla para leerlo sin JS.
    data = _study_data(page)
    assert [b["tick"] for b in data["bins"]] == BINS_TO_ZERO
    assert [b["range"] for b in data["bins"]][-3:] == ["−24 to −15", "−14 to −5", "−4 to +4"]
    real, placebo = data["series"]
    assert (real["n"], real["counts"]) == (4, [1, 0, 0, 0, 0, 0, 0, 1, 2])  # −78, −5, +2 y −2 pts
    assert (placebo["n"], placebo["counts"]) == (3, [0, 0, 0, 0, 0, 0, 0, 0, 3])  # +2, +2 y −2 pts
    assert "Effect Tested sources Placebos" in rows
    assert "−84 to −75 pts 1 (25%) 0 (0%)" in rows and "−4 to +4 pts 2 (50%) 3 (100%)" in rows and "Total 4 3" in rows
    assert 'src="/static/vendor/chart.umd.min.js"' in page and 'src="/static/study.js"' in page
    assert '<canvas id="study-chart"' in page
    main = page.split("<main")[1].split("</main>")[0]
    assert 'href="/methodology"' in main  # además del enlace del menú
    order = [html.escape(CAPTION, quote=False), *STUDY_NOTICES]
    positions = [page.find(marker) for marker in order]
    assert -1 not in positions and positions == sorted(positions), dict(zip(order, positions))
    assert "Measures Claude Haiku 5.5 and a second model" not in page  # el de dos modelos va sin disclaimer_model


@pytest.mark.db
async def test_the_summary_counts_the_questions_and_the_rows_go_newest_first(store, tmp_path):
    await _experiment(store, _study_report(SAME, QUERIES[0], day=13), public=True, day=13)
    await _experiment(store, _study_report(DIFFERENT, QUERIES[1], day=14), public=True, day=14)
    await _experiment(store, _study_report(STILL, QUERIES[2], day=15), public=True, day=15)
    page = (await _get(store, tmp_path)).text
    text = _visible(page)
    assert "Claude Haiku 5.5 via API · 3 questions · 2026-12-13 to 2026-12-15" in text
    assert (f"{HEADLINE.format('2 of 3 questions')} 1 of these 2 largest effects was detectable at this sample size; "
            f"{NOISE_REST} Questions") in text  # sin tercera frase: la tarjeta termina ahí
    assert "could not be compared" not in text
    rows = [row for row in _rows(page) if " Leader: " in row]
    assert rows == [
        f"{QUERIES[2]} Leader: hubspot Most retrieved: g2.com, in 30 of 40 baseline runs Spearman: −0.50 capterra.com "
        "Retrieved in baseline: #3, in 10 of 40 runs No detectable effect at this sample size −8 pts",
        f"{QUERIES[1]} Leader: hubspot Most retrieved: g2.com, in 30 of 40 baseline runs Spearman: −0.50 capterra.com "
        "Retrieved in baseline: #3, in 10 of 40 runs Moves the leader's rate −78 pts",
        f"{QUERIES[0]} Leader: hubspot Most retrieved: g2.com, in 30 of 40 baseline runs Spearman: 0.50 g2.com "
        "Retrieved in baseline: #1, in 30 of 40 runs Moves the leader's rate −78 pts",
    ]
    data = _study_data(page)
    assert [b["tick"] for b in data["bins"]] == BINS_TO_ZERO
    assert [s["counts"] for s in data["series"]] == [[2, 0, 0, 0, 0, 0, 0, 4, 6], [0, 0, 0, 0, 0, 0, 0, 0, 9]]
    assert "Total 12 9" in _rows(page)


@pytest.mark.db
async def test_the_leader_cell_names_the_brands_it_tied_with(store, tmp_path):
    report = build_report({**STUDY_EXP, "query": QUERIES[0]}, co_leader_runs(),
                          aliases=AliasMap.for_experiment("hubspot", [], []))
    await _experiment(store, report, public=True)
    page = (await _get(store, tmp_path)).text
    rows = [row for row in _rows(page) if " Leader: " in row]
    assert rows == [f"{QUERIES[0]} Leader: HubSpot (tied with Pipedrive) Most retrieved: g2.com, in 60 of 60 baseline "
                    "runs Spearman: no data g2.com Retrieved in baseline: #1, in 60 of 60 runs Moves the leader's rate "
                    "−33 pts"]
    assert ("The analyzed brand is the one Claude recommended most in those baseline runs, the leader; if several "
            "brands tie, the first name alphabetically is analyzed and the table names the others.") in _visible(page)


@pytest.mark.db
async def test_the_page_escapes_the_question(store, tmp_path):
    query = "<script>alert(1)</script> best crm?"
    await _experiment(store, _study_report(SAME, query), public=True)
    page = (await _get(store, tmp_path)).text
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt; best crm?</a>" in page


@pytest.mark.db
async def test_listed_experiments_that_are_not_studies_stay_off_the_page(store, tmp_path):
    # Listados por error (el botón del admin no revisa el modo): la página no los presenta como preguntas del estudio
    # ni publica su enlace secreto, que "Remove from the study" no podría revocar.
    others = _not_studies()
    tokens = [(await _experiment(store, report, public=True))[1] for report in others]
    page = (await _get(store, tmp_path)).text
    assert NO_STUDY in page and "study-data" not in page
    _, token = await _experiment(store, _study_report(SAME), public=True)
    page = (await _get(store, tmp_path)).text
    text = _visible(page)
    assert f'<a href="/r/{token}">{QUERIES[0]}</a>' in html.unescape(page)
    assert "Claude Haiku 5.5 via API · 1 question · 2026-12-12" in text and "In 0 of 1 question," in text
    assert [s["n"] for s in _study_data(page)["series"]] == [4, 3]  # solo los efectos de la pregunta del estudio
    for report, leaked in zip(others, tokens, strict=True):
        assert report["query"] not in text and leaked not in page


@pytest.mark.db
async def test_the_hints_describe_the_measured_effect(store, tmp_path):
    # Con 30 corridas por brazo el mayor efecto puede ser ruido (R63), y los placebos de la gráfica no deberían mover
    # nada: las explicaciones describen la medición, no dicen que bloquear una fuente cambió la tasa. El efecto tiene
    # signo, así que "el mayor" es en valor absoluto; y P16 bloquea 16 dominios a la vez, no uno (R71).
    await _experiment(store, _study_report(SAME), public=True)
    text = _visible((await _get(store, tmp_path)).text)
    assert ("Source with the largest effect: the tested source whose measured effect (the leader's recommendation "
            "rate with it blocked minus the baseline rate) is largest in absolute value, with its rank by retrieval "
            "and its effect in percentage points.") in text
    assert ("The measured effect of blocking each tested source and each set of placebo domains (the leader's rate "
            "with them blocked minus the baseline rate), in 10-point bins. Each group adds up to 100%, so groups of "
            "different sizes can be compared.") in text
    assert "changed" not in text.lower() and "blocking each domain" not in text


@pytest.mark.db
async def test_a_question_that_could_not_be_compared_is_listed_but_not_counted(store, tmp_path):
    # El brazo de g2.com (#1) no tuvo corridas ok: la fila sale con el mayor efecto medido, pero la pregunta no entra
    # en "In k of m", y una tercera frase dice cuántas quedaron fuera (R69, R70).
    await _experiment(store, _study_report(SAME, QUERIES[0], day=13), public=True, day=13)
    await _experiment(store, _study_report(DIFFERENT, QUERIES[1], day=14, failed=("SRC:g2.com",)), public=True, day=14)
    page = (await _get(store, tmp_path)).text
    text = _visible(page)
    assert "Claude Haiku 5.5 via API · 2 questions · 2026-12-13 to 2026-12-14" in text
    assert (f"{HEADLINE.format('0 of 1 question')} That effect was detectable at this sample size. The remaining 1 "
            "question could not be compared for lack of data. Questions") in text
    rows = [row for row in _rows(page) if " Leader: " in row]
    assert rows[0] == (f"{QUERIES[1]} Leader: hubspot Most retrieved: g2.com, in 30 of 40 baseline runs Spearman: no "
                       "data capterra.com Retrieved in baseline: #3, in 10 of 40 runs Moves the leader's rate −78 pts")


@pytest.mark.db
async def test_a_question_whose_sources_tie_lists_them_and_says_why_it_is_not_compared(store, tmp_path):
    # S1: la fila nombra hasta 3 de las fuentes empatadas en la cima, "and N more", con su conteo; la pregunta no
    # cuenta en "In k of m", y una frase dice por qué.
    await _experiment(store, _study_report(SAME, QUERIES[0], day=13), public=True, day=13)
    await _experiment(store, _study_ties(DAY1_KS, [list(DAY1)] * 60), public=True, day=14)
    page = (await _get(store, tmp_path)).text
    text = _visible(page)
    assert (f"{HEADLINE.format('0 of 1 question')} That effect was detectable at this sample size. {TIED_ONE} "
            "Questions") in text
    rows = [row for row in _rows(page) if " Leader: " in row]
    assert rows[0] == (
        f"{EXP['query']} Leader: hubspot Most retrieved: amworldgroup.com, bestcrmforconsultants.com, crmcompared.com "
        "and 2 more, each in 60 of 60 baseline runs Spearman: no data fluidcrm.io Retrieved in baseline: #1 (tied), in "
        "60 of 60 runs Moves the leader's rate −30 pts")
    assert "amworldgroup.<wbr>com, bestcrmforconsultants.<wbr>com, crmcompared.<wbr>com and 2 more" in page


async def test_the_histogram_script_is_served_and_its_colors_are_readable(tmp_path):
    async with _client(_app(None, tmp_path)) as c:
        js = await c.get("/static/study.js")
    assert js.status_code == 200 and "study-data" in js.text
    css = (WEB_DIR / "static" / "style.css").read_text(encoding="utf-8")
    backgrounds = [re.search(rf"{var}: #([0-9a-f]{{6}});", css).group(1) for var in ("--card", "--page")]
    colors = dict(re.findall(r'(real|placebo): \{ color: "#([0-9a-f]{6})" \}', js.text))
    report_js = (WEB_DIR / "static" / "report.js").read_text(encoding="utf-8")
    assert f'client: {{ color: "#{colors["real"]}"' in report_js  # las fuentes, en el azul del cliente del reporte
    assert "e76624" not in js.text.lower()  # nunca el naranja del líder
    gray = [int(colors["placebo"][i:i + 2], 16) for i in (0, 2, 4)]
    assert max(gray) - min(gray) <= 24  # los placebos, en un gris
    for color in colors.values():
        for bg in backgrounds:  # WCAG 1.4.11: 3:1 contra la tarjeta y contra el fondo de la página
            assert _contrast(color, bg) >= 3.0, (color, bg, round(_contrast(color, bg), 2))


# --- scripts/create_study.py ---

class FakePool:
    """El pool de arq: anota lo que se encola; nunca toca Redis."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.closed = False

    async def enqueue_job(self, *args, **kwargs):
        self.calls.append((args, kwargs))

    async def aclose(self):
        self.closed = True


def _settings(tmp_path, **kw) -> Settings:
    """La base de pruebas y un Redis que no existe: si algo abriera la cola real, fallaría en vez de encolar."""
    return Settings(_env_file=None, database_url=TEST_DSN, redis_url="redis://localhost:1/0",
                    replay_path=str(tmp_path / "demo.jsonl"), **kw)


def _fake_redis(monkeypatch) -> FakePool:
    pool = FakePool()

    async def fake_create_pool(redis_settings):
        return pool

    monkeypatch.setattr(launch_mod, "create_pool", fake_create_pool)
    return pool


def _no_services(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("nothing may be opened")

    monkeypatch.setattr(launch_mod.Store, "open", boom)
    monkeypatch.setattr(launch_mod, "create_pool", boom)


def test_the_committed_questions_are_the_ten_crm_questions():
    assert create_study.read_queries(create_study.QUERIES) == QUERIES
    inputs = create_study.study_inputs(QUERIES, Settings(_env_file=None, engine_mode="live"))
    assert {(x.brand, tuple(x.sources), tuple(x.competitors), tuple(x.brand_aliases)) for x in inputs} == {
        (None, (), (), ())}
    total = sum(x.est_cost_usd for x in inputs)
    assert total == pytest.approx(10 * estimate_experiment_cost(0)) and total == pytest.approx(231.12)  # 1,420 corridas cada una (200/100)


def test_read_queries_skips_blank_lines(tmp_path):
    f = tmp_path / "q.txt"
    f.write_text("\n  What's the best CRM?  \n\n\t\nWhat's the best CRM for dentists?\n", encoding="utf-8")
    assert create_study.read_queries(f) == ["What's the best CRM?", "What's the best CRM for dentists?"]


def test_live_without_yes_spend_prints_the_plan_and_creates_nothing(monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: Settings(_env_file=None, engine_mode="live"))
    _no_services(monkeypatch)
    assert create_study.main([]) == 0
    out = capsys.readouterr().out
    assert "Study: 10 questions in live mode." in out.splitlines()
    for i, q in enumerate(QUERIES, 1):
        assert f"  {i}. {q} (about 23.11 USD)" in out.splitlines()
    assert "Estimated total: 231.12 USD." in out.splitlines()
    assert DAILY_CAP in out.splitlines()
    assert "Live mode: nothing was created. Pass --yes-spend to launch the study." in out.splitlines()


def test_an_invalid_question_stops_before_anything_is_created(tmp_path, monkeypatch, capsys):
    f = tmp_path / "q.txt"
    f.write_text("What's the best CRM for startups?\nCRM?\n", encoding="utf-8")
    monkeypatch.setattr(create_study, "QUERIES", f)
    monkeypatch.setattr(create_study, "get_settings", lambda: Settings(_env_file=None, engine_mode="replay"))
    _no_services(monkeypatch)
    assert create_study.main([]) == 1
    assert "Question 2 is not valid: The question must be between 5 and 300 characters." in capsys.readouterr().out


@pytest.mark.db
async def test_replay_creates_and_enqueues_the_ten_questions(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path, engine_mode="replay"))
    pool = _fake_redis(monkeypatch)
    assert await asyncio.to_thread(create_study.main, ["--base-url", "https://example.org/"]) == 0
    exps = sorted(await store.list_experiments(), key=lambda e: e["id"])
    assert [e["query"] for e in exps] == QUERIES
    assert {(e["brand"], tuple(e["brand_aliases"]), tuple(e["competitors"]), tuple(e["sources"]), e["engine_mode"],
             e["status"], e["public_study"]) for e in exps} == {(None, (), (), (), "replay", "queued", True)}
    assert all(e["est_cost_usd"] == pytest.approx(estimate_experiment_cost(0), abs=1e-4) for e in exps)
    # Con el trabajo y el id que espera el worker (`create_and_enqueue` con `ArqQueue`), en el orden del archivo.
    assert pool.calls == [(("experiment_job", e["id"]), {"_job_id": f"exp-{e['id']}"}) for e in exps]
    assert pool.closed
    out = capsys.readouterr().out
    for e in exps:
        assert f"Experiment {e['id']} queued: https://example.org/r/{e['public_token']}" in out.splitlines()
    assert "Estimated total: 231.12 USD in live mode; replay mode does not call the API." in out.splitlines()
    assert "daily cap" not in out  # la repetición no gasta: el tope no pausa nada


class FlakyPool(FakePool):
    """Un pool de arq que se cae en el tercer encolado, como Redis a media corrida."""

    async def enqueue_job(self, *args, **kwargs):
        if len(self.calls) == 2:
            raise ConnectionError("Redis went away")
        await super().enqueue_job(*args, **kwargs)


@pytest.mark.db
@pytest.mark.parametrize("fails_at", ["create", "enqueue"])
async def test_a_failure_midway_says_which_experiments_are_already_queued(fails_at, store, tmp_path, monkeypatch,
                                                                           capsys):
    # En live, los experimentos ya encolados gastan aunque el ciclo se corte: cada uno se imprime en cuanto queda en la
    # cola, y el corte dice cuántos fueron para que nadie vuelva a lanzar el estudio a ciegas (R72).
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path, engine_mode="replay"))
    if fails_at == "create":  # Postgres se reinicia en la tercera pregunta
        pool = _fake_redis(monkeypatch)
        create, calls = launch_mod.Store.create_experiment, []

        async def flaky_create(self, **kw):
            calls.append(kw["query"])
            if len(calls) == 3:
                raise psycopg.OperationalError("the connection is lost")
            return await create(self, **kw)

        monkeypatch.setattr(launch_mod.Store, "create_experiment", flaky_create)
        error = "the connection is lost"
    else:
        pool = FlakyPool()

        async def fake_create_pool(redis_settings):
            return pool

        monkeypatch.setattr(launch_mod, "create_pool", fake_create_pool)
        error = "Redis went away"
    assert await asyncio.to_thread(create_study.main, []) == 1
    exps = sorted(await store.list_experiments(), key=lambda e: e["id"])
    queued = exps[:2]  # al caerse Redis, la tercera ya existe sin encolar: el admin la muestra
    assert [e["query"] for e in exps] == (QUERIES[:2] if fails_at == "create" else QUERIES[:3])
    assert pool.calls == [(("experiment_job", e["id"]), {"_job_id": f"exp-{e['id']}"}) for e in queued]
    assert pool.closed
    out = capsys.readouterr().out.splitlines()
    stop = out.index(f"Stopped after 2 of 10 questions: {error}")
    assert out[stop - 2:] == [
        *(f"Experiment {e['id']} queued: http://localhost:8000/r/{e['public_token']}" for e in queued),
        f"Stopped after 2 of 10 questions: {error}",
        "The experiments above are already queued; check /admin before running again.",
    ]


@pytest.mark.db
async def test_publish_refuses_unless_every_experiment_is_done_with_a_report(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path))
    done, _ = await _experiment(store, _study_report(SAME))
    running, _ = await _experiment(store, status="running")
    no_report, _ = await _experiment(store)
    argv = ["--publish", str(done), str(running), str(no_report), "9999"]
    assert await asyncio.to_thread(create_study.main, argv) == 1
    out = capsys.readouterr().out.splitlines()
    assert f"Cannot publish: experiment {running} is not done (status 'running')." in out
    assert f"Cannot publish: experiment {no_report} has no report." in out
    assert "Cannot publish: experiment 9999 not found." in out and "Nothing was published." in out
    assert [(await store.get_experiment(i))["is_public"] for i in (done, running, no_report)] == [False] * 3
    assert await asyncio.to_thread(create_study.main, ["--publish", str(done), str(done)]) == 0
    assert (await store.get_experiment(done))["is_public"] is True
    assert f"Listed in the public study: {done}." in capsys.readouterr().out.splitlines()


@pytest.mark.db
async def test_publish_refuses_an_experiment_that_is_not_a_study(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path))
    study, _ = await _experiment(store, _study_report(SAME))
    others = [(await _experiment(store, report))[0] for report in _not_studies()]
    assert await asyncio.to_thread(create_study.main, ["--publish", str(study), *map(str, others)]) == 1
    out = capsys.readouterr().out.splitlines()
    for exp_id in others:
        assert f"Cannot publish: {NOT_STUDY.format(exp_id)}." in out
    assert "Nothing was published." in out
    assert [(await store.get_experiment(i))["is_public"] for i in (study, *others)] == [False] * 3


@pytest.mark.db
async def test_export_writes_the_dumps_that_import_reports_reads(store, tmp_path, monkeypatch, capsys):
    settings = _settings(tmp_path)
    monkeypatch.setattr(create_study, "get_settings", lambda: settings)
    monkeypatch.setattr(import_reports, "get_settings", lambda: settings)
    first, _ = await _experiment(store, _study_report(SAME, QUERIES[0]), public=True)
    second, _ = await _experiment(store, _study_report(DIFFERENT, QUERIES[1]))
    saved = [(await store.get_experiment(i))["report"] for i in (first, second)]
    out = tmp_path / "study" / "reports.json"
    argv = ["--export", str(first), str(second), "--out", str(out)]
    assert await asyncio.to_thread(create_study.main, argv) == 0
    assert f"Wrote 2 experiments to {out}." in capsys.readouterr().out.splitlines()
    dumps = json.loads(out.read_text(encoding="utf-8"))
    assert [d["query"] for d in dumps] == QUERIES[:2]
    await store._execute("DELETE FROM experiment")  # la otra máquina: sin esos experimentos
    assert await asyncio.to_thread(import_reports.main, [str(out)]) == 0
    assert "Imported 2 of 2 (0 already present)" in capsys.readouterr().out
    imported = [await store.get_experiment_by_token(d["public_token"]) for d in dumps]
    assert [(e["status"], e["is_public"], e["public_study"]) for e in imported] == [("done", True, True),
                                                                                   ("done", False, True)]
    assert [e["report"] for e in imported] == saved
    page = (await _get(store, tmp_path)).text  # y la otra máquina lo lista en /study
    assert f'<a href="/r/{dumps[0]["public_token"]}">{QUERIES[0]}</a>' in html.unescape(page)


@pytest.mark.db
async def test_export_with_an_experiment_that_cannot_be_dumped_writes_nothing(store, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path / "settings"))
    done, _ = await _experiment(store, _study_report(SAME))
    running, _ = await _experiment(store, status="running")
    out_dir = tmp_path / "study"
    out_dir.mkdir()
    argv = ["--export", str(done), str(running), "--out", str(out_dir / "reports.json")]
    assert await asyncio.to_thread(create_study.main, argv) == 1
    out = capsys.readouterr().out.splitlines()
    assert f"Cannot export: experiment {running} is not done (status 'running')." in out
    assert "No file was written." in out
    assert list(out_dir.iterdir()) == []  # ni el archivo ni un temporal


@pytest.mark.db
async def test_export_refuses_an_experiment_that_is_not_a_study(store, tmp_path, monkeypatch, capsys):
    # El paso 3 sube el archivo al repo, que es público: un experimento del cliente no entra aunque esté listado, ni
    # su enlace secreto (R73b). Como --publish, es todo o nada.
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path / "settings"))
    study, _ = await _experiment(store, _study_report(SAME), public=True)
    others = [(await _experiment(store, report, public=True))[0] for report in _not_studies()]
    out_dir = tmp_path / "study"
    out_dir.mkdir()
    argv = ["--export", str(study), *map(str, others), "--out", str(out_dir / "reports.json")]
    assert await asyncio.to_thread(create_study.main, argv) == 1
    out = capsys.readouterr().out.splitlines()
    for exp_id in others:
        assert f"Cannot export: {NOT_STUDY.format(exp_id)}." in out
    assert "No file was written." in out
    assert list(out_dir.iterdir()) == []


@pytest.mark.db
async def test_export_includes_the_unlisted_studies_and_names_them(store, tmp_path, monkeypatch, capsys):
    # El plan exporta las 10 preguntas, también las que no se listan por una alerta de calidad: salen con
    # is_public=false, y el script avisa que sus enlaces quedan en el archivo.
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path))
    listed, _ = await _experiment(store, _study_report(SAME, QUERIES[0]), public=True)
    held = [(await _experiment(store, _study_report(ks, q)))[0] for ks, q in ((DIFFERENT, QUERIES[1]),
                                                                              (STILL, QUERIES[2]))]
    out = tmp_path / "reports.json"
    assert await asyncio.to_thread(create_study.main, ["--export", str(listed), "--out", str(out)]) == 0
    assert capsys.readouterr().out.splitlines() == [f"Wrote 1 experiment to {out}."]  # todas listadas: sin aviso
    argv = ["--export", str(listed), *map(str, held), "--out", str(out)]
    assert await asyncio.to_thread(create_study.main, argv) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"Wrote 3 experiments to {out}.",
        f"Exported unlisted: {held[0]}, {held[1]}. Their report links are in the file, so anyone who can read the repo "
        "can open them.",
    ]
    dumps = json.loads(out.read_text(encoding="utf-8"))
    assert [(d["query"], d["is_public"]) for d in dumps] == [(QUERIES[0], True), (QUERIES[1], False),
                                                             (QUERIES[2], False)]


# --- P1 (R90): un experimento del cliente nunca sale en el estudio público ---

TYPED_LEADER = {**EXP, "query": "What's the best CRM for an agency like ours?", "brand": "HubSpot",
                "brand_aliases": ["HubSpot CRM"], "competitors": ["Monday|monday.com", "Pipedrive"], "sources": [],
                "created_at": datetime(2026, 12, 3, tzinfo=timezone.utc)}


async def _typed_leader(store) -> tuple[int, str, dict]:
    """El caso de P1, creado como lo crea el admin: el cliente escribe su marca (HubSpot), un alias y dos competidores,
    deja las fuentes vacías, y su marca resulta la líder de B0."""
    runs = [x for x in scenario() if x["code"] in ("B0", "SB")]
    report = build_report(TYPED_LEADER, runs, aliases=AliasMap.for_experiment(
        TYPED_LEADER["brand"], TYPED_LEADER["brand_aliases"], TYPED_LEADER["competitors"]))
    eid, token = await store.create_experiment(
        query=TYPED_LEADER["query"], brand=TYPED_LEADER["brand"], brand_aliases=TYPED_LEADER["brand_aliases"],
        competitors=TYPED_LEADER["competitors"], sources=[], engine_mode="replay", model="claude-haiku-5-5",
        tool_version="web_search_20260318", est_cost_usd=estimate_experiment_cost(0))
    await store.save_report(eid, report)
    await store.set_status(eid, "done")
    return eid, token, report


@pytest.mark.db
async def test_a_client_whose_typed_brand_leads_the_baseline_is_never_published(store, tmp_path, monkeypatch,
                                                                                capsys):
    # Su reporte no se distingue del de un estudio (is_study): sin public_study, --export lo subiría al repo público,
    # con su pregunta, su marca, sus competidores y el enlace secreto a su reporte.
    eid, token, report = await _typed_leader(store)
    assert is_study(report)
    monkeypatch.setattr(create_study, "get_settings", lambda: _settings(tmp_path))
    out = tmp_path / "reports.json"
    assert await asyncio.to_thread(create_study.main, ["--export", str(eid), "--out", str(out)]) == 1
    assert await asyncio.to_thread(create_study.main, ["--publish", str(eid)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert f"Cannot export: {NOT_STUDY.format(eid)}." in lines and f"Cannot publish: {NOT_STUDY.format(eid)}." in lines
    assert not out.exists() and (await store.get_experiment(eid))["is_public"] is False
    # El admin no ofrece listarlo, y rechaza el POST hecho a mano.
    async with admin_client(admin_app(store, tmp_path)) as c:
        await login(c)
        page = (await c.get(f"/admin/experiments/{eid}")).text
        r = await c.post(f"/admin/experiments/{eid}/publish", data={"csrf": await csrf(c, "/admin"), "public": "1"})
    assert "List in the study" not in page
    assert r.status_code == 409 and NOT_LISTED in r.text
    assert (await store.get_experiment(eid))["is_public"] is False
    # Y /study no lo lista aunque esté marcado como público (por ejemplo, desde antes de este arreglo).
    await store.set_public(eid, True)
    page = (await _get(store, tmp_path)).text
    assert NO_STUDY in page and token not in page and TYPED_LEADER["query"] not in html.unescape(page)


@pytest.mark.parametrize("argv", (["--export", "1"], ["--out", "reports.json"],
                                  ["--publish", "1", "--export", "2", "--out", "reports.json"]))
def test_export_needs_out_and_the_actions_exclude_each_other(argv, monkeypatch, capsys):
    def boom():
        raise AssertionError("settings must not be read")

    monkeypatch.setattr(create_study, "get_settings", boom)
    with pytest.raises(SystemExit) as e:
        create_study.main(argv)
    assert e.value.code == 2
