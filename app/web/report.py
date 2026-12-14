"""El reporte del cliente en su enlace secreto: la página (`/r/{token}`) y el CSV de corridas (`/r/{token}/runs.csv`).

El token es el secreto: no hace falta sesión, y `is_public` no cuenta (solo lista el experimento en el estudio).
La página muestra las mediciones del reporte guardado (`app.report.build_report`) y nunca texto de las respuestas
de Claude, así que no lleva citas. Las frases salen de aquí y la plantilla solo las acomoda.
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from app.countries import search_location
from app.extract import AliasMap
from app.report import LABEL_MOVES, LABEL_POSSIBLE, pct
from app.study import is_study
from app.web.common import render, runs_csv_response, store_of
from app.web.formatting import pts, pts_interval, rho, verdict

report_router = APIRouter(prefix="/r")

# `secrets.token_urlsafe` solo usa estas letras. Lo demás no llega a la base (un NUL haría fallar la consulta).
TOKEN = re.compile(r"[A-Za-z0-9_-]{1,64}")
NONE_MOVED = "None of your sources moved your recommendation rate detectably at this sample size."
LABEL_CLASSES = {LABEL_MOVES: "moves", LABEL_POSSIBLE: "possible"}  # para el estilo; la otra etiqueta va neutra
# El modelo que nombra el aviso del reporte, el mismo que el encabezado de report.html. Cada reporte mide un solo
# modelo; cuando la tarea del reporte use el modelo del experimento, este nombre sale de exp["model"].
REPORT_MODEL = "Claude Haiku 5.5"


async def _experiment_or_404(request: Request, token: str) -> dict:
    exp = await store_of(request).get_experiment_by_token(token) if TOKEN.fullmatch(token) else None
    if exp is None:
        raise HTTPException(404, "Report not found")
    return exp


@report_router.get("/{token}")
async def report_page(request: Request, token: str) -> Response:
    """El reporte si el experimento terminó; si no, solo su avance (R53: con error, que se detuvo)."""
    exp = await _experiment_or_404(request, token)
    progress = await store_of(request).progress(exp["id"])
    context: dict[str, Any] = {"exp": exp, "progress": progress, "report": None,
                               "search_location": search_location(exp["search_country"]),
                               "disclaimer_model": REPORT_MODEL}
    if exp["status"] == "done":
        if not exp["report"]:
            raise HTTPException(404, "Report not found")  # terminado sin reporte: no hay nada que mostrar
        context.update(report_view(exp, exp["report"]))
    else:
        context["progress_sentence"] = progress_sentence(exp, progress)
    return render(request, "report.html", context)


@report_router.get("/{token}/runs.csv")
async def report_runs_csv(request: Request, token: str) -> Response:
    """El mismo CSV que el admin, solo cuando la página muestra el reporte: terminado, con su reporte y con corridas
    (R64). Antes no: sus filas darían las tasas parciales que la página no muestra. Un reporte importado (R39) no
    trae corridas, así que no tiene CSV."""
    exp = await _experiment_or_404(request, token)
    store = store_of(request)
    if exp["status"] != "done" or not exp["report"] or not (await store.progress(exp["id"]))["planned"]:
        raise HTTPException(404, "No runs")
    response = await runs_csv_response(store, exp, "runs.csv")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"  # la URL lleva el token: que ningún buscador la guarde
    return response


def progress_sentence(exp: dict, progress: dict) -> str:
    """El avance de un experimento sin terminar (R53, R64).

    `planned` cuenta solo los brazos ya creados: ninguno hasta que el worker empieza, la línea base (B0 y SB) durante
    ella, y las intervenciones al terminarla. Por eso, en la línea base el total se presenta como el de esa fase.
    Uno pausado por un tope de gasto no corre: dice que está en pausa y que seguirá después, sin el tope ni su monto
    (dinero X1).
    """
    stopped, paused = exp["status"] == "error", exp["status"] == "paused_budget"
    if not progress["planned"]:
        if paused:
            return "This experiment is paused and will continue later."
        return "This experiment stopped before it started." if stopped else "This experiment hasn't started yet."
    count = f"{progress['ok']} of {progress['planned']} runs"
    if exp["phase"] == "baseline":
        count = f"baseline: {count}"
    if paused:
        return f"This experiment is paused and will continue later ({count} done)."
    return f"This experiment {'stopped before finishing' if stopped else 'is still running'} ({count})."


def report_view(exp: dict, report: dict) -> dict[str, Any]:
    """Lo que la plantilla necesita además del reporte: las frases, los nombres a mostrar y la curva de dosis."""
    client = _client_row(report)
    study = is_study(report)
    names, competitors = _brand_names(exp, report, study)
    brand = names.get(report["brand"], report["brand"])  # la marca analizada, con el nombre que se escribió
    subject = brand if study else None  # en modo estudio las frases nombran la marca: nadie la escribió
    dose = _dose_view(report["dose"], names, study, client_leads=client is not None and client["is_leader"])
    return {
        "report": report,
        "brand": brand,
        "study": study,
        "study_note": (f"Study mode: the analyzed brand is {brand}, the brand Claude recommended most in the baseline"
                       f"{tied_with([names.get(b, b) for b in report['leader_ties']])}.") if study else None,
        "headline": headline(report, subject),
        "sources_hint": sources_hint(subject),
        "brands": [_brand_row(b, names, competitors, study) for b in report["brands"]],
        "retrieval": {s["source"]: retrieval_note(s["freq_rank"], s["freq_tied"], s["b0_runs"], report["n_b0"])
                      for s in report["sources"]},
        "rivals": [_rival_view(r, names) for r in report.get("rivals") or []],  # un reporte viejo no las trae
        "placebo_line": placebo_line(report["placebos"], subject),
        "freq_vs_cause": freq_vs_cause(report["freq_vs_causal"], subject),
        "dose": dose,
        "chart": len(dose["doses"]) > 1,  # con solo B0 no hay curva
        "label_classes": LABEL_CLASSES,
    }


RIVAL_MOVES = "Moves their rate"  # "Moves your rate" habla de la marca analizada, no del competidor


def _rival_view(rival: dict, names: dict[str, str]) -> dict:
    """Un competidor en la sección "for your competitors": su nombre a mostrar y, si Claude nunca lo recomendó en B0,
    la frase que lo dice en vez de una tabla llena de ceros."""
    name = names.get(rival["brand"], rival["brand"])
    absent = rival["b0"]["k"] == 0
    sources = [{**x, "verdict": RIVAL_MOVES if x["label"] == LABEL_MOVES else x["label"]} for x in rival["sources"]]
    return {"name": name, "absent": absent, "sources": [] if absent else sources,
            "absent_line": f"Claude did not recommend {name} in the baseline, so there is nothing to remove."}


def _client_row(report: dict) -> dict | None:
    return next((b for b in report["brands"] if b["is_client"]), None)


def _whose(subject: str | None, *, start: bool = False) -> str:
    """De quién es la tasa en las frases: "your" en la página del cliente; en modo estudio, la marca ("HubSpot's")."""
    if subject is None:
        return "Your" if start else "your"
    return f"{subject}'s"


def headline(report: dict, subject: str | None = None) -> str:
    """El titular. Si alguna fuente mueve la tasa, la de mayor efecto: `freq_vs_causal.top_causal`, que sale del
    mismo conjunto (q < 0.10). La tasa de partida es la del cliente en B0; "rose" si el efecto es positivo.

    Si ninguna la mueve: con fuentes escritas, la frase del plan ("your sources"); sin ellas, las fuentes las eligió el
    pipeline (las más recuperadas en B0) y son "the tested sources". `subject` es la marca en modo estudio.
    """
    moving = [s for s in report["sources"] if s["label"] == LABEL_MOVES]
    if not moving:
        if report["mode"] == "client":
            return NONE_MOVED
        return f"None of the tested sources moved {_whose(subject)} recommendation rate detectably at this sample size."
    top = next((s for s in moving if s["source"] == report["freq_vs_causal"]["top_causal"]), moving[0])
    b0 = next(b["b0"]["rate"] for b in report["brands"] if b["is_client"])
    verb = "rose" if top["diff"] > 0 else "fell"
    return (f"{_whose(subject, start=True)} recommendation rate {verb} from {pct(b0)} to {pct(top['rate'])} "
            f"when {top['source']} was blocked.")


def sources_hint(subject: str | None = None) -> str:
    """La explicación bajo el título de la tabla de fuentes, con la q que va bajo cada etiqueta (S4). Con `subject`
    (modo estudio) la etiqueta se lee "Moves the leader's rate"."""
    moves = verdict(LABEL_MOVES, subject is not None)
    return (f"{_whose(subject, start=True)} recommendation rate with each source blocked, and the effect: that rate "
            f"minus {_whose(subject)} baseline rate, in percentage points, with a 95% interval. Each label comes with "
            f"q, the effect's p-value adjusted for testing several sources: “{moves}” needs q below 0.10.")


def and_list(items: list[str]) -> str:
    """Una lista en una frase: "A", "A and B", "A, B and C"."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def tied_with(names: list[str]) -> str:
    """Las marcas que empatan con el líder (R89): " (tied with Pipedrive)"; "" si no empata ninguna."""
    return f" (tied with {and_list(names)})" if names else ""


def placebo_line(placebos: list[dict], subject: str | None = None) -> str | None:
    """La diferencia de cada placebo con B0, con su intervalo del 95 % y su brazo, sin etiqueta (S7): "+1 pt
    [−18, +18] pts (PL:a.com) and no data (P16)". Se dice como medición, no como causa: un placebo no debería mover
    nada, así que su diferencia es la variación normal entre corridas."""
    if not placebos:
        return None
    listed = and_list([f"{pts(p['diff'])} {pts_interval(p['diff_lo'], p['diff_hi'])} ({p['arm']})"
                       if p["diff"] is not None else f"no data ({p['arm']})" for p in placebos])
    return ("Placebo arms block domains Claude did not retrieve for this question, so they show ordinary run-to-run "
            f"variation. {_whose(subject, start=True)} rate in them differed from the baseline by {listed}.")


def retrieval_note(rank: int | None, tied: bool, runs: int, n_b0: int) -> str:
    """El lugar de una fuente por frecuencia en B0 y en cuántas corridas salió (R88): "Retrieved in baseline: #1
    (tied), in 60 of 60 runs"; "not retrieved in baseline" (spec 19.4) si ninguna corrida la recuperó."""
    if rank is None:
        return "not retrieved in baseline"
    return f"Retrieved in baseline: #{rank}{' (tied)' if tied else ''}, in {runs} of {n_b0} runs"


# Por qué no hay Spearman (S10, R88), con la razón que tiene el código.
NO_SPEARMAN = {
    "fewer_than_3": "Fewer than 3 tested sources were retrieved in the baseline and have a measured effect, so "
                    "frequency and effect can't be compared.",
    "equal_retrieval": "The tested sources Claude retrieved in the baseline were all retrieved in the same number of "
                       "runs, so frequency and effect can't be compared.",
    "equal_effects": "The tested sources Claude retrieved in the baseline all had the same measured effect, so "
                     "frequency and effect can't be compared.",
}


def freq_vs_cause(fvc: dict, subject: str | None = None) -> str:
    """De las fuentes que mueven la tasa (q < 0.10), la de mayor efecto (`effect_key`, la llave de /study) y su lugar
    por frecuencia en B0 (compartido si empata, R88). La frase dice entre cuáles se elige (S9): /study toma el mayor
    efecto de todas las fuentes medidas. Luego el Spearman siempre que lo hay (spec 19.4: con al menos 3 fuentes
    recuperadas en B0), aunque ninguna fuente haya movido la tasa (R64); si no lo hay, por qué."""
    whose = _whose(subject)
    top, spearman = fvc["top_causal"], fvc["spearman"]
    if top is not None:
        rank = fvc["top_causal_freq_rank"]
        place = f"tied for #{rank}" if fvc["top_causal_freq_tied"] else f"#{rank}"
        where = (f"it was {place} by how often Claude retrieved it in the baseline" if rank is not None
                 else "it was not retrieved in the baseline")
        text = f"Of the sources that moved {whose} rate detectably, {top} had the largest effect; {where}."
    else:
        text = f"No source moved {whose} rate detectably at this sample size."
    if spearman is None:
        return f"{text} {NO_SPEARMAN[fvc['spearman_none']]}"
    return (f"{text} Across the sources Claude retrieved in the baseline, retrieval frequency and effect size had a "
            f"Spearman correlation of {rho(spearman)}.")


def _brand_names(exp: dict, report: dict, study: bool) -> tuple[dict[str, str], set[str]]:
    """El nombre a mostrar de cada marca del reporte, que vienen normalizadas ("hubspot"), y cuáles son competidores.

    Un nombre escrito gana (R64): los competidores van como los escribió el usuario (lo que va antes de la barra),
    reconocidos con la misma regla que `app.report._brands`, y la marca del cliente va como la escribió y gana sobre
    un competidor con el mismo nombre. En un estudio la marca del experimento es el nombre normalizado que guardó el
    pipeline: no la escribió nadie, así que no cuenta como escrita, y un competidor escrito gana sobre ella.

    Las marcas sin nombre escrito usan el `display` de su fila, la forma que más escribió Claude en B0 (R65). Un
    reporte guardado sin `display` (viejo o importado) muestra el nombre normalizado.
    """
    aliases = AliasMap.for_experiment(exp["brand"], exp["brand_aliases"] or [], exp["competitors"] or [])
    names: dict[str, str] = {}
    for entry in exp["competitors"] or []:
        typed = entry.split("|")[0].strip()
        names.setdefault(aliases.canonical(typed), typed)
    competitors = set(names)
    if exp["brand"] and not study:
        names[report["brand"]] = exp["brand"]
    elif exp["brand"] and exp["brand"] != report["brand"]:
        # El límite aceptado de `is_study`: una marca escrita, sin fuentes, que resultó ser el líder. Lo escrito gana.
        names.setdefault(report["brand"], exp["brand"])
    for b in report["brands"]:
        names.setdefault(b["brand"], b.get("display") or b["brand"])
    return names, competitors


def _brand_row(b: dict, names: dict[str, str], competitors: set[str], study: bool) -> dict:
    """Una fila de la tabla de marcas. En modo estudio no hay "You": la marca analizada es el líder.

    Los papeles van unidos por " · " con un espacio sin corte antes del punto, para que en pantallas angostas
    una línea nunca empiece con el punto.
    """
    roles = []
    if b["is_client"] and not study:
        roles.append("You")
    if b["brand"] in competitors and not b["is_client"]:
        roles.append("Competitor")
    if b["is_leader"]:
        roles.append("Leader")
    return {"name": names.get(b["brand"], b["brand"]), "roles": "\u00a0· ".join(roles), "b0": b["b0"], "sb": b["sb"]}


def _dose_view(dose: dict, names: dict[str, str], study: bool, *, client_leads: bool) -> dict:
    """La curva de dosis con el nombre de cada serie: la marca y su papel, "(you)", "(leader)" o "(you, leader)".

    En modo estudio la única serie es la del líder (el cliente es el líder): lleva el papel "leader", que también
    elige su estilo en la gráfica. Si el cliente que escribió su marca es el líder, su única serie dice
    "(you, leader)" y conserva el papel y el estilo del cliente.
    """
    series = []
    for s in dose["series"]:
        role = "leader" if study else s["role"]
        tag = "leader" if role == "leader" else "you, leader" if client_leads else "you"
        series.append({**s, "role": role, "label": f"{names.get(s['brand'], s['brand'])} ({tag})"})
    # El punto 0: B0, o P{m} desde el 13 dic (los reportes guardados antes no traen "reference").
    reference = dose.get("reference", "B0")
    size = int(reference[1:]) if reference != "B0" and reference[1:].isdigit() else None
    return {"doses": dose["doses"], "reference": reference, "reference_size": size, "series": series}
